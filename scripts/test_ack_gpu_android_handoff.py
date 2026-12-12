#!/usr/bin/env python3
"""Exercise the guarded GPU Android handoff readiness check."""
from pathlib import Path
import subprocess
import tempfile
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'device/huawei/lya/ack/android-init/gpu-diagnostic-arm.h').read_text()
start = source.index('static bool lya_gpu_android_handoff_ready()')
end = source.index('\n#endif\n\nstatic void maybe_lya_gpu_diagnostic_arm', start)
code = r'''
#include <cassert>
#include <cstring>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#define WNOHANG 1
static bool lya_gpu_diagnostic_started;
static pid_t lya_gpu_diagnostic_watchdog;
static int dead,gate,missing,bad_link,links;
#ifdef LYA_KBASE_ANDROID_HANDOFF
static mode_t gpu_mode;
static int fake_stat(const char *p, struct stat *info) {
    assert(!strcmp(p, "/dev/mali0"));
    info->st_mode = gpu_mode;
    return gpu_mode ? 0 : -1;
}
#define stat(...) fake_stat(__VA_ARGS__)
#endif
static pid_t fake_waitpid(pid_t p,int *status,int flags) {(void)status;assert(p==42 && flags==WNOHANG);return dead?42:0;}
static bool handoff_read_equals(const char *path,const char *value) {
 assert(!strcmp(path,"/sys/module/lya_gpu_diag_gate/parameters/armed") && !strcmp(value,"Y"));return gate;
}
static int fake_access(const char *p,int mode) {(void)p;assert(mode==F_OK);return missing?-1:0;}
static ssize_t fake_readlink(const char *path,char *buffer,size_t size) {
 const char *target=nullptr;
 if(strstr(path,"lya-gpu-power"))target="../../../bus/platform/drivers/lya-gpu-resources";
 if(strstr(path,"e82c0000.gpu"))
#ifdef LYA_KBASE_ANDROID_HANDOFF
   target="../../../bus/platform/drivers/mali";
#else
   target="../../../bus/platform/drivers/panfrost";
#endif
 if(strstr(path,"e8612000.dss-irq"))target="../../../bus/platform/drivers/lya-dss-irq";
 if(strstr(path,"e8650000.boot-display"))target="../../../bus/platform/drivers/lya-boot-display";
 assert(target);links++;if(bad_link==links)return -1;
 size_t n=strlen(target);assert(n<size);memcpy(buffer,target,n);return n;
}
#define waitpid fake_waitpid
#define access fake_access
#define readlink fake_readlink
''' + source[start:end] + r'''
int main() {
 assert(!lya_gpu_android_handoff_ready());
 lya_gpu_diagnostic_started=true;lya_gpu_diagnostic_watchdog=42;gate=1;
 dead=1;assert(!lya_gpu_android_handoff_ready());dead=0;
 gate=0;assert(!lya_gpu_android_handoff_ready());gate=1;
 missing=1;assert(!lya_gpu_android_handoff_ready());missing=0;
#ifdef LYA_KBASE_ANDROID_HANDOFF
 assert(!lya_gpu_android_handoff_ready());
 gpu_mode=S_IFREG;assert(!lya_gpu_android_handoff_ready());
 gpu_mode=S_IFCHR;
#endif
 for(int n=1;n<=4;n++){links=0;bad_link=n;assert(!lya_gpu_android_handoff_ready());}
 links=0;bad_link=0;assert(lya_gpu_android_handoff_ready() && links==4);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-handoff-') as tmp:
    src = Path(tmp) / 'test.cpp'
    binary = Path(tmp) / 'test'
    src.write_text(code)
    for mode in ([], ['-DLYA_KBASE_ANDROID_HANDOFF']):
        subprocess.run(['c++', '-std=gnu++17', '-Wall', '-Wextra', '-Werror',
                        *mode, str(src), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
print('GPU Android handoff: Panfrost and KBase readiness guards passed')
inputs = [ROOT / 'device/huawei/lya/ack/android-init/gpu-diagnostic-arm.h', Path(__file__).resolve()]
report = {'status': 'gpu_android_handoff_guard_host_tested_not_device_tested',
          'inputs': {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs},
          'hardware_tested': False,
          'backends': ['panfrost', 'kbase'],
          'limits': ['The model does not execute Android PID1, SELinux, the GPU or the real watchdog.']}
(ROOT / 'reports/ack-gpu-android-handoff-host.json').write_text(json.dumps(report, indent=2) + '\n')
