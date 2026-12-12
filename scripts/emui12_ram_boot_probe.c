/* SPDX-License-Identifier: Apache-2.0 */
/* AArch64 PID 1 for a temporary boot. Only procfs and sysfs are mounted. */
static long call(long n, long a, long b, long c, long d, long e)
{
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x8 __asm__("x8") = n;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
                     "r"(x4), "r"(x8) : "memory", "cc");
    return x0;
}

static void message(long log, const char *text)
{
    long len = 0;
    while (text[len])
        len++;
    call(64, log, (long)text, len, 0, 0);
}

void probe_main(void)
{
    if (call(172, 0, 0, 0, 0, 0) != 1) {
        call(93, 64, 0, 0, 0, 0);
        return;
    }
    char version[6][65];
    const long delay[] = {1, 0};
    long log = call(56, -100, (long)"/dev/kmsg", 1, 0, 0);
    if (log < 0)
        log = call(56, -100, (long)"/dev/console", 1, 0, 0);

    message(log, "<3>LYA_EMUI12_RAM_PROBE entered PID 1\n");
    if (!call(160, (long)version, 0, 0, 0, 0)) {
        message(log, "<3>LYA_EMUI12_RAM_PROBE kernel release follows\n");
        message(log, version[2]);
    }
    call(40, (long)"proc", (long)"/proc", (long)"proc", 1, 0);
    if (!call(40, (long)"sysfs", (long)"/sys", (long)"sysfs", 1, 0)) {
        for (int second = 0; second < 15; second++) {
            long node = call(56, -100, (long)"/sys/class/block/sdd67/uevent", 0, 0, 0);
            if (node >= 0) {
                call(57, node, 0, 0, 0, 0);
                message(log, "<3>LYA_EMUI12_RAM_PROBE sdd67 enumerated\n");
                break;
            }
            call(101, (long)delay, 0, 0, 0, 0);
        }
    }
    message(log, "<3>LYA_EMUI12_RAM_PROBE restarting to installed firmware\n");
    call(142, 0xfee1dead, 672274793, 0x1234567, 0, 0);
    for (;;)
        call(101, (long)delay, 0, 0, 0, 0);
}

__attribute__((naked, noreturn)) void _start(void)
{
    __asm__ volatile("bl probe_main\nb .");
}
