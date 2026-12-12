// SPDX-License-Identifier: Apache-2.0
/* Stream raw 48kHz stereo S16_LE stdin to the bounded LYA speaker endpoint. */
#include <asm-generic/unistd.h>
#include <linux/fcntl.h>
static long syscall6(long n,long a,long b,long c,long d,long e,long f)
{
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f,x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");
 return x0;
}
static void message(const char *s)
{
 unsigned long len=0;while(s[len])len++;
 syscall6(__NR_write,2,(long)s,len,0,0,0);
}
static char buffer[4096];
void _start(void)
{
 long fd=syscall6(__NR_openat,AT_FDCWD,(long)"/dev/lya-speaker",O_WRONLY|O_CLOEXEC,0,0,0);
 int status=1;
 if(fd<0){message("SPEAKER_OPEN_FAILED\n");goto done;}
 for(;;){
  long size=syscall6(__NR_read,0,(long)buffer,sizeof(buffer),0,0,0),offset=0;
  if(size==-4)continue;
  if(size<0){message("INPUT_READ_FAILED\n");break;}
  if(!size){message("SPEAKER_PLAYBACK_COMPLETE\n");status=0;break;}
  while(offset<size){
   long result=syscall6(__NR_write,fd,(long)(buffer+offset),size-offset,0,0,0);
   if(result==-4)continue;
   if(result<=0){message("SPEAKER_WRITE_FAILED\n");goto close;}
   offset+=result;
  }
 }
close:
 if(syscall6(__NR_close,fd,0,0,0,0,0)<0){message("SPEAKER_CLOSE_FAILED\n");status=1;}
done:
 syscall6(__NR_exit_group,status,0,0,0,0,0);__builtin_unreachable();
}
