// SPDX-License-Identifier: Apache-2.0
#include <linux/magic.h>
#include <sys/sysmacros.h>
#include <sys/vfs.h>

#include "radio-extension-id.h"
#include "radio-extension-mounts.h"

static bool lya_prepare_radio_extension() {
    for (const auto& item : lya_radio::mounts) {
        if (fcntl(item.fd, F_GETFD) >= 0 || errno != EBADF) return false;
    }
    if (!handoff_read_equals("/sys/class/block/loop3/ro", "1") ||
        !handoff_read_equals("/sys/class/block/loop3/size", LYA_RADIO_EXTENSION_SECTORS) ||
        !handoff_read_equals("/sys/class/block/loop3/loop/backing_file", LYA_RADIO_EXTENSION_BACKING) ||
        !handoff_hash("/dev/loop3", LYA_RADIO_EXTENSION_SHA)) {
        return false;
    }

    int root = open(lya_radio::inspection, O_PATH | O_NOFOLLOW | O_DIRECTORY | O_CLOEXEC);
    if (root < 0) return false;
    struct statfs fs = {};
    struct stat info = {};
    bool valid = !fstatfs(root, &fs) && fs.f_type == EXT4_SUPER_MAGIC &&
                 !fstat(root, &info) && info.st_dev == makedev(7, 3);
    for (const auto& item : lya_radio::mounts) {
        if (!valid) break;
        int fd = openat(root, item.source, O_PATH | O_NOFOLLOW | O_CLOEXEC);
        int copy = -1;
        struct stat file = {};
        if (fd >= 0 && !fstat(fd, &file) && file.st_dev == info.st_dev &&
            (item.directory ? S_ISDIR(file.st_mode) : S_ISREG(file.st_mode)) &&
            !file.st_uid && !file.st_gid && !(file.st_mode & 0022)) {
            copy = syscall(__NR_open_tree, fd, "", AT_EMPTY_PATH | OPEN_TREE_CLONE | OPEN_TREE_CLOEXEC);
        }
        if (fd >= 0) close(fd);
        valid = copy >= 0 && lya_keep_modem_mount(copy, item.fd);
    }
    close(root);
    if (valid && !umount(lya_radio::inspection)) return true;
    for (const auto& item : lya_radio::mounts) close(item.fd);
    return false;
}
