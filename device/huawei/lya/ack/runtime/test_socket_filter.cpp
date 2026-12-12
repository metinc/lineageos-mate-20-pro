// SPDX-License-Identifier: Apache-2.0
// Native regression; the production AArch64 branch uses the same BPF program.
#define LYA_FILTER_HOST_TEST
#include "socket_filter.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static void check() {
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    assert(fd >= 0);
    close(fd);
    int pair[2];
    assert(!socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, pair));
    close(pair[0]); close(pair[1]);
    const int families[] = {AF_INET, AF_INET6, AF_VSOCK, AF_PACKET, AF_NETLINK};
    for (int family : families) {
        errno = 0;
        assert(socket(family, SOCK_STREAM, 0) == -1 && errno == EPERM);
        errno = 0;
        assert(socketpair(family, SOCK_STREAM, 0, pair) == -1 && errno == EPERM);
    }
}
int main(int argc, char** argv) {
    if (argc == 2 && !strcmp(argv[1], "--inherited")) {
        check();
        puts("LYA_SOCKET_FILTER_EXEC_INHERITANCE_OK");
        return 0;
    }
    assert(!lya_install_socket_filter());
    check();
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        execl("/proc/self/exe", "test_socket_filter", "--inherited", static_cast<char*>(nullptr));
        _exit(3);
    }
    int status = 0;
    assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
    puts("LYA_SOCKET_FILTER_UNIX_ONLY_OK checks=24");
}
