#!/usr/bin/env python3
"""Exercise PID1 watchdog/gate order using the real diagnostic-arm routine."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/android-init/gpu-diagnostic-arm.h').read_text()
src=src[src.index('static pid_t lya_gpu_diagnostic_watchdog'):]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <sys/types.h>
#include <errno.h>
#include <string.h>
#include <setjmp.h>
#include <stdarg.h>
#define WNOHANG 1
#define PR_GET_SECCOMP 21
#define SYS_reboot 142
#define LINUX_REBOOT_MAGIC1 1
#define LINUX_REBOOT_MAGIC2 2
#define LINUX_REBOOT_CMD_RESTART2 3
#define LYA_REFERENCE_KERNEL_SHA "kernel"
#define LYA_REFERENCE_RAMDISK_SHA "ramdisk"
#define LYA_RETURN_WATCHDOG_SHA "watchdog"
static int request,fail,hashes,watchdog_starts,gate_writes,probes,watchdog_dead,reboots,armed;
static jmp_buf reset_jump;
static void log_message(const char *fmt,...) {(void)fmt;}
static pid_t fake_getpid(void) {return 1;}
static int fake_getuid(void) {return 0;}
static int fake_getgid(void) {return 0;}
static int fake_prctl(int x) {(void)x;return 0;}
static pid_t fake_waitpid(pid_t p,int *status,int flags) {(void)status;assert(p==42 && flags==WNOHANG);if(watchdog_dead){errno=ECHILD;return -1;}return 0;}
static void fake_sync(void) {}
static long fake_syscall(long n,...) {assert(n==SYS_reboot);reboots++;return 0;}
static void delay(void) {longjmp(reset_jump,1);}
static bool handoff_request(const char *path,const char *value) {(void)path;(void)value;int r=request;request=0;return r;}
static bool handoff_read_equals(const char *path,const char *value) {
 if (strstr(path,"/parameters/armed")) return !strcmp(value,armed?"Y":"N");
 (void)value;return fail!=1;
}
static bool handoff_hash(const char *path,const char *value) {(void)path;(void)value;hashes++;return fail!=2;}
static pid_t handoff_start_watchdog(void) {watchdog_starts++;return fail==3?-1:42;}
static int write_text(const char *path,const char *value) {
 if (strstr(path,"/parameters/armed")) {assert(!strcmp(value,"1\n"));gate_writes++;if(fail==4)return -1;armed=1;return 0;}
 assert(!strcmp(path,"/sys/bus/platform/drivers_probe"));probes++;return 0;
}
#define getpid fake_getpid
#define getuid fake_getuid
#define getgid fake_getgid
#define prctl fake_prctl
#define waitpid fake_waitpid
#define syscall fake_syscall
#define sync fake_sync
''' + src + r'''
static void reset(void) {lya_gpu_diagnostic_watchdog=-1;lya_gpu_diagnostic_started=false;request=fail=hashes=watchdog_starts=gate_writes=probes=watchdog_dead=reboots=armed=0;}
int main(void) {
 reset();maybe_lya_gpu_diagnostic_arm();assert(!watchdog_starts && !gate_writes);
 for(fail=1;fail<=3;fail++) {request=1;maybe_lya_gpu_diagnostic_arm();assert(!lya_gpu_diagnostic_started && !gate_writes);}
 reset();fail=4;request=1;maybe_lya_gpu_diagnostic_arm();assert(lya_gpu_diagnostic_started && watchdog_starts==1 && gate_writes==1 && !probes);
 maybe_lya_gpu_diagnostic_arm();assert(watchdog_starts==1);
 reset();request=1;maybe_lya_gpu_diagnostic_arm();assert(lya_gpu_diagnostic_started && watchdog_starts==1 && armed && probes==2 && hashes==3);
 maybe_lya_gpu_diagnostic_arm();assert(watchdog_starts==1 && probes==2);
 watchdog_dead=1;if(!setjmp(reset_jump))maybe_lya_gpu_diagnostic_arm();assert(reboots==1);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-supervisor-') as tmp:
    p=Path(tmp);(p/'test.cpp').write_text(code)
    subprocess.run(['c++','-std=gnu++17','-Wall','-Wextra','-Werror',str(p/'test.cpp'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('GPU diagnostic PID1: recovery hashes, watchdog-before-gate and watchdog-loss path passed')
