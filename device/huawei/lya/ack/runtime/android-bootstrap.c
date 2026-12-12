/* SPDX-License-Identifier: Apache-2.0 */
/* Fixed child-only Android17 linker tests in a private, read-only root.
 * No PID1 transition, arbitrary executable, storage write or reboot syscall.
 */
#include <asm-generic/unistd.h>
#include <linux/mount.h>
#include <linux/sched.h>
static long call(long n,long a,long b,long c,long d,long e,long f) {
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f,x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");return x0;
}
static int equal(const char*a,const char*b){while(*a && *a==*b){++a;++b;}return *a==*b;}
static int check(const char*stage,long rc){
 char buf[128],digits[24];unsigned n=0,k=0;while(*stage && n<95)buf[n++]=*stage++;
 buf[n++]=' ';unsigned long v=rc;if(rc<0){buf[n++]='-';v=-(unsigned long)rc;}
 do{digits[k++]='0'+v%10;v/=10;}while(v);while(k)buf[n++]=digits[--k];buf[n++]='\n';
 call(__NR_write,1,(long)buf,n,0,0,0);return rc!=0;
}
int bootstrap_main(unsigned long*stack){
 if(stack[0]!=2 || call(__NR_getuid,0,0,0,0,0,0) || call(__NR_getpid,0,0,0,0,0,0)<=1)return 77;
 const char*mode=(const char*)stack[2];int help=equal(mode,"help"),list=equal(mode,"list"),simple=equal(mode,"true"),init_arg=equal(mode,"init-argument");
 if(!help && !list && !simple && !init_arg)return 77;
 const unsigned long no_core[]={0,0};
 if(check("BOOTSTRAP_NO_CORE",call(__NR_prlimit64,0,4,(long)no_core,0,0,0)))return 1;
 if(check("BOOTSTRAP_UNSHARE",call(__NR_unshare,CLONE_NEWNS,0,0,0,0,0)))return 1;
 if(check("BOOTSTRAP_PRIVATE",call(__NR_mount,0,(long)"/",0,MS_REC|MS_PRIVATE,0,0)))return 1;
 const char*root="/mnt/lya-a17-system";
 if(check("BOOTSTRAP_BIND_IMAGE",call(__NR_mount,(long)root,(long)root,0,MS_BIND,0,0)))return 1;
 if(check("BOOTSTRAP_RO_EXEC",call(__NR_mount,0,(long)root,0,MS_REMOUNT|MS_BIND|MS_RDONLY|MS_NODEV|MS_NOSUID,0,0)))return 1;
 if(check("BOOTSTRAP_BIND_DEV",call(__NR_mount,(long)"/dev",(long)"/mnt/lya-a17-system/dev",0,MS_BIND,0,0)))return 1;
 if(check("BOOTSTRAP_BIND_PROC",call(__NR_mount,(long)"/proc",(long)"/mnt/lya-a17-system/proc",0,MS_BIND,0,0)))return 1;
 if(check("BOOTSTRAP_CHDIR",call(__NR_chdir,(long)root,0,0,0,0,0)))return 1;
 if(check("BOOTSTRAP_CHROOT",call(__NR_chroot,(long)".",0,0,0,0,0)))return 1;
 if(check("BOOTSTRAP_ROOT",call(__NR_chdir,(long)"/",0,0,0,0,0)))return 1;
 for(int fd=3;fd<1024;++fd)call(__NR_close,fd,0,0,0,0,0);
 const char*linker="/system/bin/bootstrap/linker64";
 const char*args_help[]={linker,"--help",0};
 const char*args_list[]={linker,"--list","/system/bin/init",0};
 const char*args_true[]={linker,"/system/bin/toybox","true",0};
 const char*args_init[]={"/system/bin/init","lya-bootstrap-invalid-argument",0};
 const char*env[]={"PATH=/system/bin",0,0};
 if(simple)env[1]="LD_LIBRARY_PATH=/system/lib64/bootstrap";
 check("BOOTSTRAP_EXEC",0);
 long rc=call(__NR_execve,(long)(init_arg?args_init[0]:linker),
              (long)(help?args_help:list?args_list:init_arg?args_init:args_true),(long)env,0,0,0);
 check("BOOTSTRAP_EXEC_FAILED",rc);return 1;
}
__attribute__((naked,noreturn)) void _start(void){
 __asm__ volatile("mov x0, sp\nbl bootstrap_main\nmov x8, #94\nsvc #0\nb .");
}
