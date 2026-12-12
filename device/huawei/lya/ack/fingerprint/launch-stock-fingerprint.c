// SPDX-License-Identifier: GPL-2.0-only
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

static int bind_readonly(const char *source, const char *target)
{
    if (mount(source, target, NULL, MS_BIND, NULL) == 0) {
        if (mount(NULL, target, NULL, MS_BIND | MS_REMOUNT | MS_RDONLY | MS_NOSUID | MS_NODEV,
                  NULL) == 0)
            return EXIT_SUCCESS;
        int error = errno;
        if (umount2(target, MNT_DETACH) < 0)
            perror("detach failed biometric bind mount");
        errno = error;
    }
    perror("bind biometric file read-only");
    return EXIT_FAILURE;
}

int main(int argc, char **argv)
{
    const gid_t groups[] = {1000, 1004};
    const char *context = "u:r:hal_fingerprint_default:s0";
    char *args[] = {
        "/vendor/bin/hw/vendor.huawei.hardware.biometrics.fingerprint@2.1-service", NULL,
    };
    size_t context_size;
    int fd;

    if (getuid() != 0)
        return EXIT_FAILURE;
    if (argc == 4 && !strcmp(argv[1], "bind-readonly"))
        return bind_readonly(argv[2], argv[3]);
    if (argc == 4 && !strcmp(argv[1], "bind-device")) {
        struct stat source, target;

        if (stat(argv[2], &source) < 0 || stat(argv[3], &target) < 0 ||
            !S_ISCHR(source.st_mode) || !S_ISCHR(target.st_mode) ||
            source.st_rdev != target.st_rdev)
            return EXIT_FAILURE;
        if (mount(argv[2], argv[3], NULL, MS_BIND, NULL) == 0)
            return EXIT_SUCCESS;
        perror("bind guest fingerprint device");
        return EXIT_FAILURE;
    }
    if (argc == 2 && !strcmp(argv[1], "gatekeeper")) {
        context = "u:r:hal_gatekeeper_default:s0";
        args[0] = "/vendor/bin/hw/android.hardware.gatekeeper@1.0-service";
    } else if (argc == 2 && !strcmp(argv[1], "fingerprint-cpu0")) {
        cpu_set_t mask;

        CPU_ZERO(&mask);
        CPU_SET(0, &mask);
        if (sched_setaffinity(0, sizeof(mask), &mask) < 0) {
            perror("pin fingerprint trial service to CPU0");
            return EXIT_FAILURE;
        }
    } else if (argc != 1) {
        return EXIT_FAILURE;
    }
    context_size = strlen(context) + 1;
    fd = open("/proc/self/attr/exec", O_WRONLY | O_CLOEXEC);
    if (fd < 0 || write(fd, context, context_size) != (ssize_t)context_size || close(fd) < 0) {
        perror("set biometric service SELinux context");
        return EXIT_FAILURE;
    }
    if (setgroups(sizeof(groups) / sizeof(groups[0]), groups) < 0 ||
        setgid(1000) < 0 || setuid(1000) < 0) {
        perror("set biometric service identity");
        return EXIT_FAILURE;
    }
    execv(args[0], args);
    perror("exec biometric service");
    return EXIT_FAILURE;
}
