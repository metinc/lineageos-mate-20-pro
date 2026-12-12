// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <fcntl.h>
#include <linux/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#include "modem-tree-mounts.h"

// The native supervisor uses detached bind mounts so the original F2FS
// staging mount can be detached before FirstStageMain creates /mnt.
static int lya_move_modem_mount(int fd, const char* target) {
    if (mkdir(target, 0700) ||
        syscall(__NR_move_mount, fd, "", AT_FDCWD, target, MOVE_MOUNT_F_EMPTY_PATH) < 0) {
        return -1;
    }
    return close(fd);
}

static int lya_attach_modem_trees() {
    if (mkdir(lya_modem::mount_parent, 0700)) return -1;
    for (const auto& tree : lya_modem::trees) {
        if (lya_move_modem_mount(tree.fd, tree.target)) return -1;
    }
    return lya_move_modem_mount(lya_modem::firmware_fd, lya_modem::firmware_target);
}
