// SPDX-License-Identifier: Apache-2.0
#include <linux/magic.h>
#include <linux/mount.h>
#include <linux/openat2.h>
#include <sys/statfs.h>
#include <sys/syscall.h>

#include "modem-tree-mounts.h"

// The caller has verified the persistent mount and armed the return watchdog.
static bool lya_modem_nv_bind() {
    constexpr char path[] = "/sys/module/balong_modem/parameters/private_nv";
    int fd = open(path, O_WRONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t result = write(fd, "1\n", 2);
    int error = close(fd);
    return result == 2 && !error && handoff_read_equals(path, "1");
}

// Transfer ownership and leave only the destination FD open across exec.
static bool lya_keep_modem_mount(int fd, int destination) {
    const bool kept = fd == destination ? fcntl(fd, F_SETFD, 0) == 0 :
                                         dup3(fd, destination, 0) == destination;
    if (!kept || fd != destination) close(fd);
    return kept;
}

static bool lya_prepare_modem_trees() {
    for (const auto& tree : lya_modem::trees) {
        if (fcntl(tree.fd, F_GETFD) >= 0 || errno != EBADF) return false;
    }

    int stage = open(lya_modem::staging_mount, O_PATH | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (stage < 0) return false;
    struct statfs fs = {};
    bool valid = !fstatfs(stage, &fs) && fs.f_type == F2FS_SUPER_MAGIC;
    for (const auto& tree : lya_modem::trees) {
        if (!valid) break;
        const open_how how = {
            O_PATH | O_DIRECTORY | O_CLOEXEC, 0,
            RESOLVE_BENEATH | RESOLVE_NO_XDEV | RESOLVE_NO_SYMLINKS,
        };
        int directory = syscall(__NR_openat2, stage, tree.source, &how, sizeof(how));
        if (directory < 0) {
            valid = false;
            break;
        }
        struct stat info = {};
        int mount_fd = -1;
        if (!fstat(directory, &info) && !info.st_uid && !info.st_gid &&
            (info.st_mode & 07777) == tree.mode) {
            mount_fd = syscall(__NR_open_tree, directory, "",
                               AT_EMPTY_PATH | OPEN_TREE_CLONE | OPEN_TREE_CLOEXEC);
        }
        close(directory);
        if (mount_fd < 0) {
            valid = false;
            break;
        }
        valid = lya_keep_modem_mount(mount_fd, tree.fd);
    }
    close(stage);
    if (!valid) {
        for (const auto& tree : lya_modem::trees) close(tree.fd);
    }
    return valid;
}
