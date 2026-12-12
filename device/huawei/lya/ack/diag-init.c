/* SPDX-License-Identifier: GPL-2.0-only */
/* Freestanding AArch64 init: no partitions, firmware or reboot writes. */
typedef unsigned long size_t;
static long syscall6(long nr, long a, long b, long c, long d, long e, long f)
{
 register long x0 __asm__("x0") = a;
 register long x1 __asm__("x1") = b;
 register long x2 __asm__("x2") = c;
 register long x3 __asm__("x3") = d;
 register long x4 __asm__("x4") = e;
 register long x5 __asm__("x5") = f;
 register long x8 __asm__("x8") = nr;
 __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
                  "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
 return x0;
}
static long logfd;
static void message(const char *s)
{
 size_t len = 0;
 while (s[len]) ++len;
 while (len) {
  long n = syscall6(64, logfd, (long)s, len, 0, 0, 0);
  if (n == -4) continue; /* EINTR */
  if (n <= 0) return;
  s += n; len -= n;
 }
}
static void mount_ram_fs(const char *name, const char *path)
{
 long rc = syscall6(40, (long)name, (long)path, (long)name, 0, 0, 0);
 message(rc ? "<3>LYA ACK INIT: RAM filesystem mount failed\n" :
              "<6>LYA ACK INIT: RAM filesystem mounted\n");
}
__attribute__((noreturn)) void diag_main(void)
{
 /* /dev/kmsg and /dev/console are static nodes in the built-in cpio. */
 logfd = syscall6(56, -100, (long)"/dev/kmsg", 1, 0, 0, 0);
 if (logfd < 0) logfd = syscall6(56, -100, (long)"/dev/console", 1, 0, 0, 0);
 message("<6>LYA ACK INIT: AARCH64 USERSPACE REACHED\n");
 mount_ram_fs("proc", "/proc");
 mount_ram_fs("sysfs", "/sys");
 message("<6>LYA ACK INIT: no storage/USB drivers; holding for inspection\n");
 for (;;) {
  struct { long sec, nsec; } delay = {10, 0}, remaining;
  while (syscall6(101, (long)&delay, (long)&remaining, 0, 0, 0, 0) == -4)
   delay = remaining;
  message("<6>LYA ACK INIT: heartbeat (timer + scheduling + userspace)\n");
 }
}
__asm__(".text\n.global _start\n.type _start,%function\n_start:\n"
        "mov x29, xzr\nmov x30, xzr\nbl diag_main\nb .\n");
