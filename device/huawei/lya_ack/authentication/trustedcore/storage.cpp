// SPDX-License-Identifier: Apache-2.0

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/properties.h>
#include <android-base/scopeguard.h>
#include <android-base/unique_fd.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/fscrypt.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstring>
#include <fstream>
#include <sstream>

namespace {

using android::base::unique_fd;
constexpr char kBackingDir[] = "/data/unencrypted/lya-trustedcore";
constexpr char kImageName[] = "secure_storage.img";
constexpr char kSeedImage[] = "/system/etc/lya-trustedcore/empty-store.img";
constexpr char kMountPoint[] = "/sec_storage";
constexpr char kSeedReady[] = "sys.lya.trustedcore.seed_ready";
constexpr char kStoreReady[] = "sys.lya.trustedcore.storage_ready";
constexpr off_t kStoreBytes = 12 * 1024 * 1024;
constexpr off_t kExt4MagicOffset = 1024 + 0x38;

struct Mount {
    std::string device;
    std::string flags;
    std::string filesystem;
    std::string source;
    std::string options;
};

Mount findMount(const char* path) {
    std::ifstream mounts("/proc/self/mountinfo");
    Mount result;
    for (std::string line; std::getline(mounts, line);) {
        std::istringstream fields(line);
        std::string id, parent, root, point, field;
        Mount entry;
        if (!(fields >> id >> parent >> entry.device >> root >> point >> entry.flags) ||
            point != path) {
            continue;
        }
        while (fields >> field && field != "-") {}
        if (!(fields >> entry.filesystem >> entry.source >> entry.options) ||
            !result.filesystem.empty()) {
            return {};
        }
        result = std::move(entry);
    }
    return result;
}

bool validImage(int fd) {
    struct stat status {};
    unsigned char magic[2] = {};
    if (fstat(fd, &status) || !S_ISREG(status.st_mode) || status.st_uid || status.st_gid ||
        (status.st_mode & 0777) != 0600 || status.st_nlink != 1 || status.st_size != kStoreBytes ||
        TEMP_FAILURE_RETRY(pread(fd, magic, sizeof(magic), kExt4MagicOffset)) != sizeof(magic) ||
        magic[0] != 0x53 || magic[1] != 0xef) {
        LOG(ERROR) << "Unexpected TrustedCore backing image metadata or filesystem";
        return false;
    }
    fscrypt_policy_v1 policy{};
    if (ioctl(fd, FS_IOC_GET_ENCRYPTION_POLICY, &policy) != -1 || errno != ENODATA) {
        LOG(ERROR) << "TrustedCore backing image requires an inode without Fscrypt policy";
        return false;
    }
    return true;
}

bool provision(int directory) {
    unique_fd existing(openat(directory, kImageName, O_RDONLY | O_CLOEXEC | O_NOFOLLOW));
    if (existing.ok()) {
        return validImage(existing.get());
    }
    if (errno != ENOENT) {
        PLOG(ERROR) << "Cannot open the existing TrustedCore store";
        return false;
    }

    unique_fd seed(open(kSeedImage, O_RDONLY | O_CLOEXEC | O_NOFOLLOW));
    if (!seed.ok()) {
        PLOG(ERROR) << "Cannot open the packaged TrustedCore seed";
        return false;
    }
    // The exclusive directory lock also covers cleanup of a copy interrupted before rename.
    constexpr char kTemporary[] = ".seed.new";
    if (unlinkat(directory, kTemporary, 0) && errno != ENOENT) {
        PLOG(ERROR) << "Cannot remove an interrupted seed copy";
        return false;
    }
    unique_fd copy(openat(directory, kTemporary,
                          O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600));
    if (!copy.ok()) {
        PLOG(ERROR) << "Cannot create the TrustedCore backing image";
        return false;
    }
    auto cleanup = android::base::make_scope_guard([&] { unlinkat(directory, kTemporary, 0); });
    std::string image;
    if (!android::base::ReadFdToString(seed, &image) || image.size() != kStoreBytes ||
        !android::base::WriteStringToFd(image, copy) || !validImage(copy.get()) ||
        fsync(copy.get()) || renameat(directory, kTemporary, directory, kImageName) ||
        fsync(directory)) {
        LOG(ERROR) << "Cannot install the TrustedCore seed";
        return false;
    }
    cleanup.Disable();
    return true;
}

bool prepare() {
    const Mount data = findMount("/data");
    if (data.filesystem != "f2fs" || data.source != "/dev/block/sdd67" ||
        !data.flags.starts_with("rw,")) {
        LOG(ERROR) << "TrustedCore requires the mounted LYA userdata partition";
        return false;
    }
    unique_fd directory(open(kBackingDir, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
    struct stat status {};
    if (!directory.ok() || fstat(directory.get(), &status) || status.st_uid || status.st_gid ||
        (status.st_mode & 0777) != 0700 || flock(directory.get(), LOCK_EX)) {
        PLOG(ERROR) << "Cannot lock the private TrustedCore backing directory";
        return false;
    }
    return provision(directory.get()) && android::base::SetProperty(kSeedReady, "1");
}

bool verify() {
    const Mount store = findMount(kMountPoint);
    if (store.filesystem != "ext4" || !store.flags.starts_with("rw,") ||
        store.flags.find(",nodev") == std::string::npos ||
        store.flags.find(",nosuid") == std::string::npos ||
        store.flags.find(",noexec") == std::string::npos ||
        store.options.find("data=journal") == std::string::npos ||
        !store.source.starts_with("/dev/block/loop")) {
        LOG(ERROR) << "TrustedCore requires a writable journaled EXT4 loop mount";
        return false;
    }
    std::string backing;
    const std::string path = "/sys/dev/block/" + store.device + "/loop/backing_file";
    if (!android::base::ReadFileToString(path, &backing)) {
        PLOG(ERROR) << "Cannot read TrustedCore loop backing file";
        return false;
    }
    const std::string expected = std::string(kBackingDir) + "/" + kImageName + "\n";
    if (backing != expected) {
        LOG(ERROR) << "Unexpected TrustedCore loop backing file";
        return false;
    }
    return android::base::SetProperty(kStoreReady, "1");
}

}  // namespace

int main(int argc, char** argv) {
    android::base::InitLogging(argv, android::base::LogdLogger(android::base::SYSTEM));
    if (argc == 2 && !strcmp(argv[1], "prepare")) {
        return prepare() ? 0 : 1;
    }
    if (argc == 2 && !strcmp(argv[1], "verify")) {
        return verify() ? 0 : 1;
    }
    return 1;
}
