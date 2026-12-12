/* Exercise the actual watchdog with mocked syscalls. Never reboot the host. */
#define LYA_RETURN_WATCHDOG_TEST
#include "watchdog-under-test.c"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int uid, parent, probe, timer, set_error, pipe_error, interruptions, read_size;
static unsigned long long ticks;
static unsigned creates, armed, ready, reads, pipe_closed, timer_closed, syncs, reboots;

long lya_watchdog_syscall(long n, long a, long b, long c, long d, long e, long f)
{
 (void)e;
 (void)f;
 if (n == __NR_getuid) return uid;
 if (n == __NR_getppid) return parent;
 if (n == __NR_clock_getres) {
  assert(a == CLOCK_BOOTTIME_ALARM && b);
  return probe;
 }
 if (n == __NR_timerfd_create) {
  assert(a == (probe ? CLOCK_BOOTTIME : CLOCK_BOOTTIME_ALARM) && !b && !ready);
  creates++;
  return timer;
 }
 if (n == __NR_timerfd_settime) {
  const struct itimerspec *duration = (void *)c;
  assert(creates == 1 && a == timer && !b && !d && !ready);
  assert(duration->it_value.tv_sec == LYA_RETURN_WATCHDOG_SECONDS && !duration->it_value.tv_nsec);
  assert(!duration->it_interval.tv_sec && !duration->it_interval.tv_nsec);
  if (!set_error) armed++;
  return set_error;
 }
 if (n == __NR_write) {
  if (a == 3) {
   assert(armed == 1 && c == 1 && *(char *)b == 'R');
   if (pipe_error) return -EIO;
   ready++;
  } else {
   assert(a == 2 && c > 0);
   if (!reads) assert(!!strstr((const char *)b, "without RTC wake") == !!probe);
  }
  return c;
 }
 if (n == __NR_close) {
  if (a == 3 && ready) pipe_closed++;
  else { assert(a == timer); timer_closed++; }
  return 0;
 }
 if (n == __NR_read) {
  assert(ready == 1 && pipe_closed == 1 && a == timer && c == sizeof(ticks));
  reads++;
  if (interruptions) { interruptions--; return -EINTR; }
  *(unsigned long long *)b = ticks;
  return read_size;
 }
 if (n == __NR_sync) {
  assert(reads && read_size == sizeof(ticks) && ticks == 1 && timer_closed == 1);
  syncs++;
  return 0;
 }
 if (n == __NR_reboot) {
  assert(syncs == 1 && a == (long)LINUX_REBOOT_MAGIC1 && b == (long)LINUX_REBOOT_MAGIC2);
  assert(c == (long)LINUX_REBOOT_CMD_RESTART2 && !strcmp((char *)d, "recovery"));
  reboots++;
  return -1;
 }
 assert(!"Unexpected syscall");
 return -1;
}

static void reset(void)
{
 uid = 0;
 parent = 1;
 timer = 4;
 ticks = 1;
 read_size = sizeof(ticks);
 probe = set_error = pipe_error = interruptions = 0;
 creates = armed = ready = reads = pipe_closed = timer_closed = syncs = reboots = 0;
}

int main(void)
{
 unsigned long stack[] = {1};

 reset(); assert(lya_watchdog_main(stack) == 1 && reboots == 1 && reads == 1);
 reset(); interruptions = 3; assert(lya_watchdog_main(stack) == 1 && reboots == 1 && reads == 4);
 reset(); probe = -EINVAL; assert(lya_watchdog_main(stack) == 1 && reboots == 1);
 reset(); stack[0] = 2; assert(lya_watchdog_main(stack) == 77 && !creates); stack[0] = 1;
 reset(); uid = 2000; assert(lya_watchdog_main(stack) == 77 && !creates);
 reset(); parent = 200; assert(lya_watchdog_main(stack) == 77 && !creates);
 reset(); probe = -EIO; assert(lya_watchdog_main(stack) == 1 && !creates);
 reset(); timer = -EPERM; assert(lya_watchdog_main(stack) == 1 && !ready && !reboots);
 reset(); timer = 3; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !ready);
 reset(); set_error = -EINVAL; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !ready);
 reset(); pipe_error = 1; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !reads);
 reset(); read_size = 0; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !reboots);
 reset(); ticks = 0; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !reboots);
 reset(); ticks = 2; assert(lya_watchdog_main(stack) == 1 && timer_closed == 1 && !reboots);
 puts("PASS 14 watchdog arming, RTC fallback, interruption and rejection cases");
}
