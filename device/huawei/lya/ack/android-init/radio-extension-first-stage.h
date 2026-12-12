// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <sys/statfs.h>
#include <sys/sysmacros.h>
#include <sys/statvfs.h>

#include "radio-extension-mounts.h"

static int lya_attach_radio_extension() {
    for (const auto& item : lya_radio::mounts) {
        const int target = open(item.target, O_PATH | O_NOFOLLOW | O_CLOEXEC);
        if (target < 0) return -1;
        struct stat base = {}, extension = {};
        struct statfs fs = {};
        constexpr unsigned long restrictions = ST_RDONLY | ST_NODEV | ST_NOSUID | ST_NOEXEC;
        bool valid = !fstat(target, &base) && (item.directory ? S_ISDIR(base.st_mode) : S_ISREG(base.st_mode)) &&
                     !fstat(item.fd, &extension) && extension.st_dev == makedev(7, 3) &&
                     !fstatfs(item.fd, &fs) && (static_cast<unsigned long>(fs.f_flags) & restrictions) == restrictions;
        const int result = valid ? syscall(__NR_move_mount, item.fd, "", target, "",
                                           MOVE_MOUNT_F_EMPTY_PATH | MOVE_MOUNT_T_EMPTY_PATH) : -1;
        close(target);
        close(item.fd);
        if (result < 0) return -1;
    }
    return 0;
}
