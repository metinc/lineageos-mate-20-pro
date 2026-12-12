/* SPDX-License-Identifier: Apache-2.0 */
/* Fixed 180-second return for an explicit PID1 handoff trial. No arguments.
 * Requires UID0, parent PID1 and an inherited readiness pipe at FD3.
 */
#include <asm-generic/unistd.h>
#include <linux/errno.h>
#include <linux/reboot.h>
#include <linux/time.h>
#ifndef LYA_RETURN_WATCHDOG_SECONDS
#define LYA_RETURN_WATCHDOG_SECONDS 180
#endif
#define LYA_STRINGIFY(x) #x
#define LYA_SECONDS(x) LYA_STRINGIFY(x)
#ifdef LYA_RETURN_WATCHDOG_TEST
extern long lya_watchdog_syscall(long,long,long,long,long,long,long);
#define call lya_watchdog_syscall
#else
static long call(long n,long a,long b,long c,long d,long e,long f) {
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f,x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");
 return x0;
}
#endif
int lya_watchdog_main(unsigned long *stack) {
 if(stack[0]!=1 || call(__NR_getuid,0,0,0,0,0,0) || call(__NR_getppid,0,0,0,0,0,0)!=1)return 77;
 struct timespec resolution;
 long probe=call(__NR_clock_getres,CLOCK_BOOTTIME_ALARM,(long)&resolution,0,0,0,0);
 /* The alarm clock reports EINVAL when no wake-capable RTC is registered.
  * BOOTTIME still counts suspend and returns on the next independent wake.
  */
 if(probe && probe!=-EINVAL)return 1;
 long timer=call(__NR_timerfd_create,probe?CLOCK_BOOTTIME:CLOCK_BOOTTIME_ALARM,0,0,0,0,0);
 if(timer<0)return 1;
 const struct itimerspec duration={.it_value={.tv_sec=LYA_RETURN_WATCHDOG_SECONDS}};
 if(timer<=3 || call(__NR_timerfd_settime,timer,0,(long)&duration,0,0,0) ||
    call(__NR_write,3,(long)"R",1,0,0,0)!=1){
  call(__NR_close,timer,0,0,0,0,0);
  return 1;
 }
 call(__NR_close,3,0,0,0,0,0);
 static const char rtc_armed[]="<5>LYA ANDROID17: RTC return watchdog armed for " LYA_SECONDS(LYA_RETURN_WATCHDOG_SECONDS) " seconds\n";
 static const char fallback[]="<5>LYA ANDROID17: BOOTTIME return watchdog armed for " LYA_SECONDS(LYA_RETURN_WATCHDOG_SECONDS) " seconds without RTC wake\n";
 call(__NR_write,2,(long)(probe?fallback:rtc_armed),probe?sizeof(fallback)-1:sizeof(rtc_armed)-1,0,0,0);
 unsigned long long expirations=0;
 long bytes;
 do {
  bytes=call(__NR_read,timer,(long)&expirations,sizeof(expirations),0,0,0);
 } while(bytes==-EINTR);
 call(__NR_close,timer,0,0,0,0,0);
 if(bytes!=(long)sizeof(expirations) || expirations!=1)return 1;
 static const char notice[]="<5>LYA ANDROID17: watchdog requesting reference recovery boot\n";
 call(__NR_write,2,(long)notice,sizeof(notice)-1,0,0,0);
 call(__NR_sync,0,0,0,0,0,0);
 call(__NR_reboot,LINUX_REBOOT_MAGIC1,LINUX_REBOOT_MAGIC2,LINUX_REBOOT_CMD_RESTART2,(long)"recovery",0,0);
 static const char failed[]="<3>LYA ANDROID17: watchdog reboot syscall returned\n";
 call(__NR_write,2,(long)failed,sizeof(failed)-1,0,0,0);
 return 1;
}
#ifndef LYA_RETURN_WATCHDOG_TEST
__attribute__((naked,noreturn)) void _start(void){
 __asm__ volatile("mov x0, sp\nbl lya_watchdog_main\nmov x8, #94\nsvc #0\nb .");
}
#endif
