#!/usr/bin/env python3
"""Test actual one-way probe gate logic with modeled DT and parameter calls."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/gpu/lya-gpu-diag-gate.c').read_text()
begin=src.index('static bool armed;');end=src.index('\nMODULE_LICENSE',begin)
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
struct device {void *of_node;};
struct kernel_param {void *arg;};
struct kernel_param_ops {int (*set)(const char *,const struct kernel_param *);int (*get)(char *,const struct kernel_param *);};
#define WRITE_ONCE(x,v) ((x)=(v))
#define READ_ONCE(x) (x)
#define module_param_cb(name,ops,arg,perm)
#define MODULE_PARM_DESC(name,text)
#define EXPORT_SYMBOL_GPL(name)
static bool property;
static bool of_property_read_bool(void *node,const char *name) {(void)node;assert(!strcmp(name,"huawei,diagnostic-defer-until-armed"));return property;}
static int sysfs_streq(const char *a,const char *b) {return !strcmp(a,b) || (!strcmp(a,"1\n") && !strcmp(b,"1"));}
static int param_get_bool(char *s,const struct kernel_param *p) {(void)s;(void)p;return 0;}
''' + src[begin:end] + r'''
int main(void) {
 struct device d={0};struct kernel_param p={&armed};
 assert(!lya_gpu_diag_probe_allowed(NULL));
 assert(lya_gpu_diag_probe_allowed(&d));property=true;
 assert(!lya_gpu_diag_probe_allowed(&d));
 assert(lya_gpu_diag_param_ops.set("0",&p)==-EINVAL && !armed);
 assert(lya_gpu_diag_param_ops.set("garbage",&p)==-EINVAL && !armed);
 assert(!lya_gpu_diag_param_ops.set("1\n",&p) && armed && lya_gpu_diag_probe_allowed(&d));
 assert(lya_gpu_diag_param_ops.set("0",&p)==-EINVAL && armed);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-gate-') as tmp:
    p=Path(tmp);(p/'test.c').write_text(code)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('GPU/DSS probe gate: opt-in, one-way arming and invalid writes passed')
