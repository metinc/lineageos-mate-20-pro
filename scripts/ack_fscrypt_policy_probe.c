/* SPDX-License-Identifier: Apache-2.0 */
/* AArch64 libc-free read-only FS_IOC_GET_ENCRYPTION_POLICY probe. */
static long call(long n, long a, long b, long c) {
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x8 __asm__("x8") = n;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x8) : "memory", "cc");
    return x0;
}
int probe_main(unsigned long* stack) {
    if (stack[0] != 2) return 64;
    long fd = call(56, -100, (long)stack[2], 0x20000 | 0x80000);
    if (fd < 0) return 65;
    unsigned char policy[12] = {0};
    /* Historical UAPI uses _IOW even though the policy is returned to caller. */
    long result = call(29, fd, 0x400c6615UL, (long)policy);
    call(57, fd, 0, 0);
    if (result != -61) return 66;
    static const char ok[] = "FSCRYPT_POLICY_ENODATA\n";
    call(64, 1, (long)ok, sizeof(ok) - 1);
    return 0;
}
__attribute__((naked, noreturn)) void _start(void) {
    __asm__ volatile("mov x0, sp\nbl probe_main\nmov x8, #93\nsvc #0\nb .");
}
