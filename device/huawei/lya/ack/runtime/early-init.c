/* SPDX-License-Identifier: Apache-2.0 */
/* Static AArch64 PID1 bridge. No libc, mounts, MMIO, storage or RNG seeding. */
typedef unsigned long lya_size;
struct lya_timespec { long sec, nsec; };

enum {
    LYA_NR_FCNTL = 25, LYA_NR_DUP3 = 24, LYA_NR_OPENAT = 56,
    LYA_NR_CLOSE = 57, LYA_NR_READ = 63, LYA_NR_WRITE = 64,
    LYA_NR_PPOLL = 73, LYA_NR_EXIT_GROUP = 94, LYA_NR_CLOCK_GETTIME = 113,
    LYA_NR_CLOCK_NANOSLEEP = 115, LYA_NR_GETPID = 172, LYA_NR_GETUID = 174,
    LYA_NR_CLONE = 220, LYA_NR_EXECVE = 221, LYA_NR_WAIT4 = 260,
    LYA_NR_GETRANDOM = 278,
    LYA_AT_FDCWD = -100, LYA_O_RDONLY = 0, LYA_O_WRONLY = 1,
    /* arm64 overrides DIRECTORY/NOFOLLOW from asm-generic/fcntl.h. */
    LYA_O_NONBLOCK = 2048, LYA_O_DIRECTORY = 16384,
    LYA_O_NOFOLLOW = 32768, LYA_O_CLOEXEC = 524288,
    LYA_F_SETFD = 2, LYA_F_DUPFD_CLOEXEC = 1030,
    LYA_CLOCK_MONOTONIC = 1, LYA_TIMER_ABSTIME = 1,
    LYA_SIGCHLD = 17, LYA_GRND_NONBLOCK = 1, LYA_WNOHANG = 1,
};

#ifdef LYA_EARLY_INIT_TEST
extern long lya_test_syscall(long, long, long, long, long, long, long);
#define lya_syscall lya_test_syscall
#else
static long lya_syscall(long number, long a, long b, long c, long d, long e, long f)
{
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    register long x8 __asm__("x8") = number;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
                     "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
    return x0;
}
#endif

static long lya_logfd = -1;
static const unsigned lya_deadlines[] = { 5, 15, 30, 60 };

static lya_size lya_append(char *buffer, lya_size pos, const char *text)
{
    while (*text && pos < 1000) buffer[pos++] = *text++;
    return pos;
}

static lya_size lya_number(char *buffer, lya_size pos, long value)
{
    char digits[24];
    unsigned count = 0;
    unsigned long magnitude;
    if (value < 0) {
        buffer[pos++] = '-';
        magnitude = (unsigned long)(-(value + 1)) + 1;
    } else magnitude = (unsigned long)value;
    do { digits[count++] = (char)('0' + magnitude % 10); magnitude /= 10; } while (magnitude);
    while (count && pos < 1000) buffer[pos++] = digits[--count];
    return pos;
}

static void lya_write(const char *buffer, lya_size length)
{
    /* Bound retries even if logging itself is interrupted or fails. */
    for (unsigned retry = 0; length && retry < 16; ++retry) {
        long n = lya_syscall(LYA_NR_WRITE, lya_logfd >= 0 ? lya_logfd : 2,
                             (long)buffer, (long)length, 0, 0, 0);
        if (n == -4) continue;
        if (n <= 0 || (unsigned long)n > length) break;
        buffer += n;
        length -= (lya_size)n;
    }
}

static void lya_record(const char *stage, long result)
{
    char buffer[1024];
    lya_size n = lya_append(buffer, 0, "<5>LYA_EARLY_INIT ");
    n = lya_append(buffer, n, stage);
    n = lya_append(buffer, n, " rc=");
    n = lya_number(buffer, n, result);
    buffer[n++] = '\n';
    lya_write(buffer, n);
}

__attribute__((noreturn)) static void lya_exit(long code)
{
    lya_syscall(LYA_NR_EXIT_GROUP, code, 0, 0, 0, 0, 0);
    for (;;) {} /* exit_group cannot return. */
}

static int lya_wait_until(const struct lya_timespec *start, unsigned seconds)
{
    struct lya_timespec deadline;
    deadline.sec = start->sec + seconds;
    deadline.nsec = start->nsec;
    long rc = -4;
    for (unsigned retry = 0; rc == -4 && retry < 8; ++retry)
        rc = lya_syscall(LYA_NR_CLOCK_NANOSLEEP, LYA_CLOCK_MONOTONIC,
                         LYA_TIMER_ABSTIME, (long)&deadline, 0, 0, 0);
    if (rc) lya_record("clock_nanosleep", rc);
    return rc == 0;
}

static void lya_proc_sample(long procfd, const char *name)
{
    /* proc syscall/stack reads can wait for exec_update_lock despite NONBLOCK.
     * This marker distinguishes a blocked sample from a stopped observer. */
    char begin[1024];
    lya_size before = lya_append(begin, 0, "<5>LYA_EARLY_INIT watch begin /proc/1/");
    before = lya_append(begin, before, name);
    begin[before++] = '\n';
    lya_write(begin, before);
    long fd = lya_syscall(LYA_NR_OPENAT, procfd, (long)name,
                          LYA_O_RDONLY | LYA_O_CLOEXEC | LYA_O_NOFOLLOW | LYA_O_NONBLOCK, 0, 0, 0);
    char data[512], buffer[1024];
    long count = fd < 0 ? fd : lya_syscall(LYA_NR_READ, fd, (long)data, sizeof(data), 0, 0, 0);
    if (fd >= 0) lya_syscall(LYA_NR_CLOSE, fd, 0, 0, 0, 0, 0);
    lya_size n = lya_append(buffer, 0, "<5>LYA_EARLY_INIT watch /proc/1/");
    n = lya_append(buffer, n, name);
    n = lya_append(buffer, n, " rc=");
    n = lya_number(buffer, n, count);
    n = lya_append(buffer, n, " data=");
    if (count > 0 && count <= (long)sizeof(data)) {
        for (long i = 0; i < count; ++i) {
            unsigned char ch = (unsigned char)data[i];
            buffer[n++] = ch >= 32 && ch < 127 ? (char)ch : ' ';
        }
    }
    buffer[n++] = '\n';
    lya_write(buffer, n);
}

__attribute__((noreturn)) static void lya_watchdog(const struct lya_timespec *start)
{
    /* devkmsg rate limits each open file description. The child's observer
     * must not share its budget with PID1's inherited stdout/stderr. */
    long private_log = lya_syscall(LYA_NR_OPENAT, LYA_AT_FDCWD, (long)"/dev/kmsg",
                                   LYA_O_WRONLY | LYA_O_CLOEXEC | LYA_O_NOFOLLOW, 0, 0, 0);
    if (private_log >= 0) {
        long inherited = lya_logfd;
        lya_logfd = private_log;
        if (inherited >= 3 && inherited != private_log)
            lya_syscall(LYA_NR_CLOSE, inherited, 0, 0, 0, 0, 0);
    } else lya_record("watchdog private kmsg unavailable", private_log);
    lya_record("watchdog pid", lya_syscall(LYA_NR_GETPID, 0, 0, 0, 0, 0, 0));
    for (unsigned i = 0; i < sizeof(lya_deadlines) / sizeof(lya_deadlines[0]); ++i) {
        if (!lya_wait_until(start, lya_deadlines[i])) lya_exit(1);
        lya_record("watch seconds", lya_deadlines[i]);
        long fd = lya_syscall(LYA_NR_OPENAT, LYA_AT_FDCWD, (long)"/proc/1",
                              LYA_O_RDONLY | LYA_O_DIRECTORY | LYA_O_CLOEXEC | LYA_O_NOFOLLOW, 0, 0, 0);
        if (fd < 0) { lya_record("watch /proc/1 unavailable", fd); continue; }
        lya_proc_sample(fd, "wchan");
        lya_proc_sample(fd, "syscall");
        lya_proc_sample(fd, "stack");
        lya_syscall(LYA_NR_CLOSE, fd, 0, 0, 0, 0, 0);
    }
    lya_record("watchdog complete", 0);
    lya_exit(0);
}

__attribute__((noreturn)) static void lya_hold(const char *reason)
{
    lya_record(reason, -1);
    struct lya_timespec start;
    long rc = lya_syscall(LYA_NR_CLOCK_GETTIME, LYA_CLOCK_MONOTONIC, (long)&start, 0, 0, 0, 0);
    if (!rc) {
        for (unsigned i = 0; i < sizeof(lya_deadlines) / sizeof(lya_deadlines[0]); ++i) {
            if (!lya_wait_until(&start, lya_deadlines[i])) break;
            lya_record("failure heartbeat seconds", lya_deadlines[i]);
            while (lya_syscall(LYA_NR_WAIT4, -1, 0, LYA_WNOHANG, 0, 0, 0) > 0) {}
        }
    } else lya_record("failure clock_gettime", rc);
    lya_record("failure hold; no more heartbeat output", 0);
    /* PID1 must never return/exit/reboot on an exec failure. */
    for (;;) lya_syscall(LYA_NR_PPOLL, 0, 0, 0, 0, 8, 0);
}

static int lya_dup_standard(long from, long to)
{
    /* dup3(old, old, 0) is EINVAL; clear CLOEXEC explicitly for fd0 reuse. */
    long rc = from == to ? lya_syscall(LYA_NR_FCNTL, to, LYA_F_SETFD, 0, 0, 0, 0) :
                          lya_syscall(LYA_NR_DUP3, from, to, 0, 0, 0, 0);
    if (rc < 0) lya_record("standard descriptor repair", rc);
    return rc >= 0;
}

__attribute__((noreturn, visibility("hidden"))) void lya_early_main(void)
{
    long pid = lya_syscall(LYA_NR_GETPID, 0, 0, 0, 0, 0, 0);
    if (pid != 1) lya_exit(77); /* QEMU-user/host invocation has no side effects. */
    long uid = lya_syscall(LYA_NR_GETUID, 0, 0, 0, 0, 0, 0);
    if (uid != 0) lya_exit(78);
    long fd = lya_syscall(LYA_NR_OPENAT, LYA_AT_FDCWD, (long)"/dev/kmsg",
                          LYA_O_WRONLY | LYA_O_CLOEXEC | LYA_O_NOFOLLOW, 0, 0, 0);
    lya_logfd = fd;
    lya_record("entered pid", pid);
    lya_record("uid", uid);
    if (fd < 0) { lya_record("open /dev/kmsg", fd); lya_hold("kmsg unavailable"); }
    long reserved = lya_syscall(LYA_NR_FCNTL, fd, LYA_F_DUPFD_CLOEXEC, 3, 0, 0, 0);
    if (reserved < 0) { lya_record("reserve logging descriptor", reserved); lya_hold("fd reserve failed"); }
    lya_logfd = reserved;
    lya_syscall(LYA_NR_CLOSE, fd, 0, 0, 0, 0, 0);
    long input = lya_syscall(LYA_NR_OPENAT, LYA_AT_FDCWD, (long)"/dev/null",
                             LYA_O_RDONLY | LYA_O_CLOEXEC | LYA_O_NOFOLLOW, 0, 0, 0);
    if (input < 0) { lya_record("open /dev/null", input); lya_hold("stdin unavailable"); }
    if (!lya_dup_standard(input, 0) || !lya_dup_standard(reserved, 1) || !lya_dup_standard(reserved, 2))
        lya_hold("stdio repair failed");
    if (input > 2) lya_syscall(LYA_NR_CLOSE, input, 0, 0, 0, 0, 0);
    lya_record("stdio ready", 0);
    /* Zero bytes, nonblocking: log readiness/error only, never secret data. */
    lya_record("getrandom zero-byte nonblocking", lya_syscall(LYA_NR_GETRANDOM, 0, 0, LYA_GRND_NONBLOCK, 0, 0, 0));
    struct lya_timespec start;
    long rc = lya_syscall(LYA_NR_CLOCK_GETTIME, LYA_CLOCK_MONOTONIC, (long)&start, 0, 0, 0, 0);
    if (!rc) {
        long child = lya_syscall(LYA_NR_CLONE, LYA_SIGCHLD, 0, 0, 0, 0, 0);
        if (!child) lya_watchdog(&start);
        lya_record("watchdog clone", child);
    } else lya_record("watchdog clock_gettime", rc);
    static char *const argv[] = { (char *)"/sbin/lya-usb-init", (char *)0 };
    static char *const env[] = { (char *)"HOME=/", (char *)"PATH=/system/bin",
        (char *)"LD_LIBRARY_PATH=/system/lib64", (char *)"TERM=linux", (char *)"TMPDIR=/tmp", (char *)0 };
    lya_record("exec /sbin/lya-usb-init", 0);
    rc = lya_syscall(LYA_NR_EXECVE, (long)argv[0], (long)argv, (long)env, 0, 0, 0);
    lya_record("execve returned", rc);
    lya_hold("dynamic PID1 exec failed");
}

#ifndef LYA_EARLY_INIT_TEST
__asm__(".section .text.entry,\"ax\"\n"
        ".balign 16\n.global _start\n.type _start,%function\n_start:\n"
        "mov x29, xzr\nmov x30, xzr\nbl lya_early_main\n1: b 1b\n"
        ".size _start, .-_start\n.section .note.GNU-stack,\"\",%progbits\n");
#endif
