#!/usr/bin/env python3
"""Exercise the production GPU temperature conversion and guard boundaries."""
from pathlib import Path
import subprocess
import tempfile
from import_lya_battery_lookup import function

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'device/huawei/lya/ack/gpu/lya-gpu-resources.c').read_text()
limits = '\n'.join(line for line in source.splitlines() if line.startswith(
    ('#define LYA_GPU_START_LIMIT_MC ', '#define LYA_GPU_RUNTIME_IDLE_LIMIT_MC ')))
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <limits.h>
#include "lya-cpu-temperature-convert.h"
''' + limits + r'''
struct lya_gpu_resources {void *sensor; int lock; bool faulted;};
struct regulator {struct lya_gpu_resources *data;};
static void *regulator_get_drvdata(struct regulator *supply) {return supply->data;}
static void mutex_lock(int *lock) {assert(!(*lock)++);}
static void mutex_unlock(int *lock) {assert((*lock)-- == 1);}
static unsigned long sample;
static int read_error;
static int lya_gpu_temperature_read(void *sensor, int *temp) {
 (void)sensor;
 return read_error ? read_error : lya_gpu_temperature_convert(sample, temp);
}
''' + function(source,'lya_gpu_check_temperature') + function(source,'lya_gpu_runtime_idle_ready') + r'''
int main(void) {
 struct lya_gpu_resources r={0}; int t=0;
 struct regulator supply={.data=&r};
 sample=739; assert(!lya_gpu_temperature_convert(sample,&t) && t==72000);
 assert(lya_gpu_runtime_idle_ready(&supply) && !r.lock);
 sample=741; assert(!lya_gpu_temperature_convert(sample,&t) && t==73000);
 assert(!lya_gpu_runtime_idle_ready(&supply) && !r.lock);
 sample=499; assert(!lya_gpu_runtime_idle_ready(&supply) && !r.lock);
 sample=739; r.faulted=true;
 assert(!lya_gpu_runtime_idle_ready(&supply) && !r.lock);
 r.faulted=false; read_error=-EIO;
 assert(!lya_gpu_runtime_idle_ready(&supply) && !r.lock);
 read_error=0;
 assert(!lya_gpu_runtime_idle_ready(&(struct regulator){0}));
 sample=744; assert(!lya_gpu_temperature_convert(sample,&t) && t==74000);
 assert(!lya_gpu_check_temperature(&r,75000));
 sample=745; assert(!lya_gpu_temperature_convert(sample,&t) && t==75000);
 assert(lya_gpu_check_temperature(&r,75000)==-EOVERFLOW);
 sample=765; assert(!lya_gpu_temperature_convert(sample,&t) && t==84000);
 assert(!lya_gpu_check_temperature(&r,85000));
 sample=766; assert(!lya_gpu_temperature_convert(sample,&t) && t==85000);
 assert(lya_gpu_check_temperature(&r,85000)==-EOVERFLOW);
 sample=499; assert(lya_gpu_check_temperature(&r,85000)==-ERANGE);
 sample=852; assert(lya_gpu_check_temperature(&r,85000)==-ERANGE);
 sample=ULONG_MAX; assert(lya_gpu_check_temperature(&r,85000)==-ERANGE);
 sample=600; read_error=-EIO; assert(lya_gpu_check_temperature(&r,85000)==-EIO);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-temp-') as temp:
    directory = Path(temp)
    (directory / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/cpufreq'),
                    str(directory / 'test.c'), '-o', str(directory / 'test')], check=True)
    subprocess.run([str(directory / 'test')], check=True)
print('GPU_TEMPERATURE_GUARD_BOUNDARIES_PASSED')
