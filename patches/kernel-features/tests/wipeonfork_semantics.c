/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Userspace regression probe for the running kernel, not a kernel simulator.
 * A host run validates this test/oracle only, not the Huawei candidate.
 * Build for/run on the target only during a separately authorized boot test.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#ifndef MADV_WIPEONFORK
#define MADV_WIPEONFORK 18
#define MADV_KEEPONFORK 19
#endif

static size_t page;
static void require(int ok, const char *what)
{
    if (!ok) {
        fprintf(stderr, "FAIL: %s (errno=%d)\n", what, errno);
        exit(1);
    }
}

static unsigned char *mapping(size_t bytes)
{
    void *p = mmap(NULL, bytes, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    require(p != MAP_FAILED, "anonymous mmap");
    return p;
}

static int filled(const unsigned char *p, size_t size, unsigned char value)
{
    for (size_t i = 0; i < size; i++)
        if (p[i] != value)
            return 0;
    return 1;
}

static void child_ok(pid_t pid)
{
    int status = 0;
    require(waitpid(pid, &status, 0) == pid, "waitpid");
    require(WIFEXITED(status) && WEXITSTATUS(status) == 0, "child success");
}

static pid_t do_fork(void)
{
    pid_t pid = fork();
    require(pid >= 0, "fork");
    return pid;
}

static void inherited_wipe_and_keep(void)
{
    unsigned char *p = mapping(page);
    memset(p, 0xa5, page);
    require(madvise(p, page, MADV_WIPEONFORK) == 0, "enable WIPEONFORK");
    pid_t first = do_fork();
    if (!first) {
        require(filled(p, page, 0), "child is zero, still mapped");
        memset(p, 0x42, page);
        pid_t second = do_fork();
        if (!second)
            _exit(filled(p, page, 0) ? 0 : 1);
        child_ok(second);
        require(filled(p, page, 0x42), "grandchild did not clear parent");
        require(madvise(p, page, MADV_KEEPONFORK) == 0, "disable inherited wipe");
        second = do_fork();
        if (!second)
            _exit(filled(p, page, 0x42) ? 0 : 1);
        child_ok(second);
        _exit(0);
    }
    child_ok(first);
    require(filled(p, page, 0xa5), "original parent contents preserved");
    require(madvise(p, page, MADV_KEEPONFORK) == 0, "KEEPONFORK in parent");
    first = do_fork();
    if (!first)
        _exit(filled(p, page, 0xa5) ? 0 : 1);
    child_ok(first);
    require(munmap(p, page) == 0, "unmap");
}

static void partial_range_and_dontfork(void)
{
    unsigned char *p = mapping(3 * page);
    memset(p, 0x31, 3 * page);
    require(madvise(p + page, page, MADV_WIPEONFORK) == 0, "split middle VMA");
    pid_t pid = do_fork();
    if (!pid) {
        require(filled(p, page, 0x31), "left VMA retained");
        require(filled(p + page, page, 0), "middle VMA wiped");
        require(filled(p + 2 * page, page, 0x31), "right VMA retained");
        _exit(0);
    }
    child_ok(pid);
    require(madvise(p + page, page, MADV_DONTFORK) == 0, "DONTFORK plus wipe");
    pid = do_fork();
    if (!pid) {
        unsigned char resident;
        errno = 0;
        require(mincore(p + page, page, &resident) == -1 && errno == ENOMEM,
                "DONTFORK removes mapping despite WIPEONFORK");
        _exit(0);
    }
    child_ok(pid);
    require(madvise(p + page, page, MADV_DOFORK) == 0, "DOFORK retains wipe flag");
    pid = do_fork();
    if (!pid)
        _exit(filled(p + page, page, 0) ? 0 : 1);
    child_ok(pid);
    require(munmap(p, 3 * page) == 0, "unmap partial-range mapping");
}

static void rejected_mappings(void)
{
    void *shared = mmap(NULL, page, PROT_READ | PROT_WRITE,
                        MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    require(shared != MAP_FAILED, "shared anonymous mmap");
    errno = 0;
    require(madvise(shared, page, MADV_WIPEONFORK) == -1 && errno == EINVAL,
            "reject shared anonymous VMA");
    require(munmap(shared, page) == 0, "unmap shared mapping");
    FILE *file = tmpfile();
    require(file != NULL, "temporary backing file");
    require(ftruncate(fileno(file), (off_t)page) == 0, "backing-file size");
    void *private_file = mmap(NULL, page, PROT_READ | PROT_WRITE,
                             MAP_PRIVATE, fileno(file), 0);
    require(private_file != MAP_FAILED, "private file mmap");
    errno = 0;
    require(madvise(private_file, page, MADV_WIPEONFORK) == -1 && errno == EINVAL,
            "reject private file-backed VMA");
    require(munmap(private_file, page) == 0, "unmap private file");
    require(fclose(file) == 0, "close temporary file");
    unsigned char *p = mapping(page);
    errno = 0;
    require(madvise(p + 1, page - 1, MADV_WIPEONFORK) == -1 && errno == EINVAL,
            "reject unaligned address");
    require(munmap(p, page) == 0, "unmap alignment fixture");
}

int main(void)
{
    long size = sysconf(_SC_PAGESIZE);
    require(size > 0, "page size");
    page = (size_t)size;
    inherited_wipe_and_keep();
    partial_range_and_dontfork();
    rejected_mappings();
    puts("PASS: child zeroing, parent retention, inherited wipe, KEEPONFORK, partial range, DONTFORK/DOFORK, rejected mappings");
    return 0;
}
