/* SPDX-License-Identifier: Apache-2.0 */
/* Observe real Android socket hooks as an unprivileged client. No BPF loading,
 * connections, packets, file writes or changes to other processes' cgroups.
 */
#include <asm-generic/unistd.h>
static long sys(long n,long a,long b,long c,long d,long e,long f) {
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f;
 register long x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");return x0;
}
static void number(const char *s,long value) {
 unsigned len=0;while(s[len])len++;sys(__NR_write,1,(long)s,len,0,0,0);
 char b[32];unsigned n=sizeof(b);unsigned long v=value<0 ? 0UL-value : (unsigned long)value;
 b[--n]='\n';do {b[--n]='0'+v%10;v/=10;}while(v);
 if(value<0)b[--n]='-';sys(__NR_write,1,(long)(b+n),sizeof(b)-n,0,0,0);
}
void client(void) {
 number("SOCKOPT_CLIENT_UID=",sys(__NR_getuid,0,0,0,0,0,0));
 long last=1,lastsmall=1;unsigned long lastvalue=1;
 for(unsigned i=0;i<3600;i++) {
  long fd=sys(__NR_socket,10,2|0x80000,0,0,0,0);
  unsigned long value=0xDEADC0DEDEADBEEFUL;unsigned len=8;
  long result=fd,small=fd;
  if(fd>=0) {
   result=sys(__NR_getsockopt,fd,1,0xAD01D01,(long)&value,(long)&len,0);
   len=7;small=sys(__NR_getsockopt,fd,1,0xAD01D01,(long)&value,(long)&len,0);
   sys(__NR_close,fd,0,0,0,0,0);
  }
  if(i%100==0 || result!=last || small!=lastsmall || value!=lastvalue) {
   struct {long sec,nsec;} now={0};sys(__NR_clock_gettime,1,(long)&now,0,0,0,0);
   number("SAMPLE=",i);number("MONOTONIC_SEC=",now.sec);number("SOCKET_RESULT=",fd<0 ? fd : 0);
   number("GETSOCKOPT_8_RESULT=",result);number("GETSOCKOPT_8_VALUE=",value);number("GETSOCKOPT_7_RESULT=",small);
   last=result;lastsmall=small;lastvalue=value;
  }
  struct {long sec,nsec;} delay={0,100000000};sys(__NR_nanosleep,(long)&delay,0,0,0,0,0);
 }
 sys(__NR_exit_group,0,0,0,0,0,0);for(;;){}
}
__attribute__((naked,noreturn)) void _start(void) {__asm__ volatile("bl client\nb .");}
