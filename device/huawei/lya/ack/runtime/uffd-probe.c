/* SPDX-License-Identifier: Apache-2.0 */
/* Probe ART's kernel feature prerequisites in this process's anonymous RAM.
 * No files, block devices, firmware interfaces or privileged UFFD mode.
 */
#include <asm-generic/unistd.h>
#include <linux/fcntl.h>
#include <linux/ioctl.h>
#include <linux/mman.h>
#include <linux/userfaultfd.h>

static long call(long n, long a, long b, long c, long d, long e, long f) {
 register long x0 __asm__("x0")=a, x1 __asm__("x1")=b, x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d, x4 __asm__("x4")=e, x5 __asm__("x5")=f;
 register long x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");
 return x0;
}

static void number(const char *label, long value) {
 long len=0;
 while (label[len]) len++;
 call(__NR_write,1,(long)label,len,0,0,0);
 char buf[32]; unsigned used=sizeof(buf); unsigned long v;
 buf[--used]='\n';
 v=value<0 ? 0UL-(unsigned long)value : (unsigned long)value;
 do { buf[--used]='0'+v%10; v/=10; } while(v);
 if(value<0) buf[--used]='-';
 call(__NR_write,1,(long)(buf+used),sizeof(buf)-used,0,0,0);
}

int lya_uffd_probe(void) {
 number("UID=",call(__NR_getuid,0,0,0,0,0,0));
 long mem=call(__NR_mmap,0,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
 if(mem<0) { number("MMAP_ERROR=",mem); return 5; }
 long moved=call(__NR_mremap,mem,4096,4096,MREMAP_MAYMOVE|MREMAP_DONTUNMAP,0,0);
 number("MREMAP_DONTUNMAP_RESULT=",moved<0 ? moved : 0);
 call(__NR_munmap,mem,4096,0,0,0,0);
 if(moved<0) return 5;
 call(__NR_munmap,moved,4096,0,0,0,0);

 long fd=call(__NR_userfaultfd,O_CLOEXEC|UFFD_USER_MODE_ONLY,0,0,0,0,0);
 number("USERFAULTFD_RESULT=",fd<0 ? fd : 0);
 if(fd<0) { number("KERNEL_SUPPORTS_ART_UFFD=",0); return fd==-38 ? 2 : 3; }
 struct uffdio_api api={.api=UFFD_API,.features=0,.ioctls=0};
 long rc=call(__NR_ioctl,fd,UFFDIO_API,(long)&api,0,0,0);
 call(__NR_close,fd,0,0,0,0,0);
 number("UFFDIO_API_RESULT=",rc);
 if(rc<0) { number("KERNEL_SUPPORTS_ART_UFFD=",0); return 3; }
 number("UFFD_FEATURES=",api.features);
 int supported=(api.features & UFFD_FEATURE_SIGBUS)!=0;
 number("KERNEL_SUPPORTS_ART_UFFD=",supported);
 return supported ? 0 : 4;
}

__attribute__((naked,noreturn)) void _start(void) {
 __asm__ volatile("bl lya_uffd_probe\nmov x8, #94\nsvc #0\nb .");
}
