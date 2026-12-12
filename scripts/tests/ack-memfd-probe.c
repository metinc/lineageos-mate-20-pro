/* ACK ARM64 Linux UAPI probe: private, non-executable shared memory only. */
static long sc(long n, long a, long b, long c, long d, long e, long f) {
    register long x0 __asm__("x0") = a, x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e, x5 __asm__("x5") = f;
    register long x8 __asm__("x8") = n;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
                     "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
    return x0;
}
__attribute__((noreturn)) void _start(void) {
    long r[10];
    for (int i = 0; i < 10; ++i) r[i] = -9999;
    long fd = sc(279, (long)"lya-ack-memfd-probe", 3, 0, 0, 0, 0);
    r[0] = fd < 0 ? fd : 0;
    if (fd >= 0) {
        r[1] = sc(46, fd, 4096, 0, 0, 0, 0);
        long rw = sc(222, 0, 4096, 3, 1, fd, 0);
        r[2] = rw < 0 ? rw : 0;
        if (rw >= 0) {
            *(volatile unsigned int *)rw = 0x4c594131;
            r[3] = sc(25, fd, 1033, 6, 0, 0, 0); /* seal shrink/grow */
            r[4] = sc(25, fd, 1033, 16, 0, 0, 0); /* FUTURE_WRITE */
            r[5] = sc(25, fd, 1034, 0, 0, 0, 0);
            long blocked = sc(222, 0, 4096, 3, 1, fd, 0);
            r[6] = blocked < 0 ? blocked : 0;
            if (blocked >= 0) sc(215, blocked, 4096, 0, 0, 0, 0);
            long ro = sc(222, 0, 4096, 1, 1, fd, 0);
            r[7] = ro < 0 ? ro : (*(volatile unsigned int *)ro == 0x4c594131 ? 0 : -9998);
            if (ro >= 0) sc(215, ro, 4096, 0, 0, 0, 0);
            r[8] = sc(46, fd, 8192, 0, 0, 0, 0);
            r[9] = sc(46, fd, 0, 0, 0, 0, 0);
            sc(215, rw, 4096, 0, 0, 0, 0);
        }
        sc(57, fd, 0, 0, 0, 0, 0);
    }
    const long expected[10] = {0, 0, 0, 0, 0, 22, -1, 0, -1, -1};
    int failed = 0;
    for (int i = 0; i < 10; ++i) failed |= r[i] != expected[i];
    sc(64, 1, (long)r, sizeof(r), 0, 0, 0);
    sc(93, failed, 0, 0, 0, 0, 0);
    for (;;) __asm__ volatile("wfe");
}
