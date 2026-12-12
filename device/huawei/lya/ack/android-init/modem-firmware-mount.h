// SPDX-License-Identifier: Apache-2.0
#include <linux/fs.h>
#include <sys/ioctl.h>

#include "modem-firmware-id.h"

static bool lya_prepare_modem_firmware() {
    constexpr char node[] = "/dev/sdd47";
    constexpr char read_only[] = "/sys/class/block/sdd47/ro";
    if (fcntl(lya_modem::firmware_fd, F_GETFD) >= 0 || errno != EBADF ||
        !handoff_read_equals(read_only, "1") ||
        !handoff_hash(node, LYA_MODEM_FIRMWARE_SHA)) {
        return false;
    }

    int block = open(node, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (block < 0) return false;
    struct stat device = {};
    unsigned long long bytes = 0;
    int readonly = 0;
    bool valid = !fstat(block, &device) && S_ISBLK(device.st_mode) &&
                 !ioctl(block, BLKROGET, &readonly) && readonly == 1 &&
                 !ioctl(block, BLKGETSIZE64, &bytes) && bytes == LYA_MODEM_FIRMWARE_BYTES;
    int mount_fd = -1;
    if (valid) {
        char source[64];
        snprintf(source, sizeof(source), "/proc/self/fd/%d", block);
        int context = syscall(__NR_fsopen, "ext4", FSOPEN_CLOEXEC);
        if (context >= 0) {
            if (!syscall(__NR_fsconfig, context, FSCONFIG_SET_STRING, "source", source, 0) &&
                !syscall(__NR_fsconfig, context, FSCONFIG_SET_FLAG, "ro", nullptr, 0) &&
                !syscall(__NR_fsconfig, context, FSCONFIG_SET_FLAG, "noload", nullptr, 0) &&
                !syscall(__NR_fsconfig, context, FSCONFIG_CMD_CREATE, nullptr, nullptr, 0)) {
                constexpr unsigned int attrs =
                    MOUNT_ATTR_RDONLY | MOUNT_ATTR_NODEV | MOUNT_ATTR_NOSUID | MOUNT_ATTR_NOEXEC;
                mount_fd = syscall(__NR_fsmount, context, FSMOUNT_CLOEXEC, attrs);
            }
            close(context);
        }
    }
    close(block);
    if (mount_fd < 0) return false;

    struct stat root = {};
    if (fstat(mount_fd, &root) || !S_ISDIR(root.st_mode) || root.st_dev != device.st_rdev) {
        close(mount_fd);
        return false;
    }
    return lya_keep_modem_mount(mount_fd, lya_modem::firmware_fd);
}
