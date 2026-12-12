// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <initializer_list>
#include <linux/magic.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/statfs.h>
#include <sys/statvfs.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static int staging_statfs(int fd, struct statfs* fs) {
    int result = fstatfs(fd, fs);
    // The host test runs in an unprivileged mount namespace using tmpfs.
    if (!result && fs->f_type == TMPFS_MAGIC) fs->f_type = F2FS_SUPER_MAGIC;
    return result;
}

[[maybe_unused]] static bool handoff_read_equals(const char*, const char*) {
    return false;
}

#define fstatfs staging_statfs
#include "modem-nv-handoff.h"
#undef fstatfs
#include "modem-tree-first-stage.h"

int main(int argc, char** argv) {
    if (argc == 2 && !strcmp(argv[1], lya_modem::first_stage_arg)) {
        // The parent created a private namespace and retained the mount FDs.
        for (const auto& tree : lya_modem::trees) assert(fcntl(tree.fd, F_GETFD) == 0);
        assert(fcntl(lya_modem::firmware_fd, F_GETFD) == 0);
        assert(lya_attach_modem_trees() == 0);
        for (const auto& tree : lya_modem::trees) {
            assert(fcntl(tree.fd, F_GETFD) < 0 && errno == EBADF);
        }
        assert(fcntl(lya_modem::firmware_fd, F_GETFD) < 0 && errno == EBADF);
        return 0;
    }
    assert(unshare(CLONE_NEWNS) == 0);
    assert(mount(nullptr, "/", nullptr, MS_REC | MS_PRIVATE, nullptr) == 0);
    assert(mount("tmpfs", "/mnt", "tmpfs", MS_NODEV | MS_NOSUID | MS_NOEXEC, "mode=0755") == 0);
    assert(mkdir(lya_modem::staging_mount, 0700) == 0);
    assert(mount("tmpfs", lya_modem::staging_mount, "tmpfs",
                 MS_NODEV | MS_NOSUID | MS_NOEXEC, "mode=0700") == 0);
    int stage = open(lya_modem::staging_mount, O_PATH | O_DIRECTORY);
    assert(stage >= 0);
    for (const char* path : {"unencrypted", "unencrypted/lya-ack",
                             "unencrypted/lya-ack/modem-nv-v1", "unencrypted/lya-ack/modem-secure-v1"}) {
        assert(mkdirat(stage, path, 0700) == 0);
    }
    for (const auto& tree : lya_modem::trees) {
        assert(mkdirat(stage, tree.source, tree.mode) == 0);
    }
    const auto& secure = lya_modem::trees[1];
    assert(renameat(stage, secure.source, stage, "saved") == 0);
    assert(symlinkat("../../../saved", stage, secure.source) == 0);
    assert(!lya_prepare_modem_trees());
    assert(unlinkat(stage, secure.source, 0) == 0);
    assert(renameat(stage, "saved", stage, secure.source) == 0);
    for (const auto& tree : lya_modem::trees) {
        assert(fcntl(tree.fd, F_GETFD) < 0 && errno == EBADF);
    }
    assert(lya_prepare_modem_trees());
    for (const auto& tree : lya_modem::trees) assert(fcntl(tree.fd, F_GETFD) == 0);
    int context = syscall(__NR_fsopen, "tmpfs", FSOPEN_CLOEXEC);
    assert(context >= 0);
    assert(!syscall(__NR_fsconfig, context, FSCONFIG_SET_FLAG, "ro", nullptr, 0));
    assert(!syscall(__NR_fsconfig, context, FSCONFIG_CMD_CREATE, nullptr, nullptr, 0));
    constexpr unsigned int attributes =
        MOUNT_ATTR_RDONLY | MOUNT_ATTR_NODEV | MOUNT_ATTR_NOSUID | MOUNT_ATTR_NOEXEC;
    int mount_fd = syscall(__NR_fsmount, context, FSMOUNT_CLOEXEC, attributes);
    assert(mount_fd >= 0 && close(context) == 0);
    assert(lya_keep_modem_mount(mount_fd, lya_modem::firmware_fd));
    assert(umount2(lya_modem::staging_mount, MNT_DETACH) == 0);
    assert(mount("tmpfs", "/mnt", "tmpfs", MS_NODEV | MS_NOSUID | MS_NOEXEC, "mode=0755") == 0);
    assert(mkdir("/mnt/vendor", 0755) == 0);
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        execl("/proc/self/exe", argv[0], lya_modem::first_stage_arg, nullptr);
        _exit(1);
    }
    int status = 0;
    assert(waitpid(child, &status, 0) == child);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    for (const auto& tree : lya_modem::trees) {
        assert(close(tree.fd) == 0);
        struct stat before = {}, after = {};
        assert(fstatat(stage, tree.source, &before, AT_SYMLINK_NOFOLLOW) == 0);
        assert(stat(tree.target, &after) == 0);
        assert(before.st_ino == after.st_ino && before.st_dev == after.st_dev);
        struct statvfs flags = {};
        assert(statvfs(tree.target, &flags) == 0);
        constexpr unsigned long restrictions = ST_NODEV | ST_NOSUID | ST_NOEXEC;
        assert((flags.f_flag & (restrictions | ST_RDONLY)) == restrictions);

        int working = open(tree.target, O_RDONLY | O_DIRECTORY);
        assert(working >= 0);
        int marker = openat(working, "write-check", O_CREAT | O_EXCL | O_WRONLY, 0600);
        assert(marker >= 0 && write(marker, "ok", 2) == 2 && close(marker) == 0);
        assert(close(working) == 0);
        int original = openat(stage, tree.source, O_RDONLY | O_DIRECTORY);
        assert(original >= 0);
        marker = openat(original, "write-check", O_RDONLY);
        char stored[2] = {};
        assert(marker >= 0 && read(marker, stored, sizeof(stored)) == sizeof(stored));
        assert(!memcmp(stored, "ok", sizeof(stored)) && close(marker) == 0);
        assert(close(original) == 0);
    }
    constexpr unsigned long restrictions = ST_NODEV | ST_NOSUID | ST_NOEXEC | ST_RDONLY;
    struct statvfs firmware_flags = {};
    assert(statvfs(lya_modem::firmware_target, &firmware_flags) == 0);
    assert((firmware_flags.f_flag & restrictions) == restrictions);
    int firmware = open(lya_modem::firmware_target, O_RDONLY | O_DIRECTORY);
    assert(firmware >= 0);
    assert(openat(firmware, "write-check", O_CREAT | O_EXCL | O_WRONLY, 0600) < 0 && errno == EROFS);
    assert(close(firmware) == 0 && close(lya_modem::firmware_fd) == 0);
    assert(close(stage) == 0);
    puts("Writable private NV trees and read-only firmware attached after exec and /mnt replacement");
}
