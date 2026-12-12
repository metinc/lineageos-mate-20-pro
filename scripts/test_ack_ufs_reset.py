#!/usr/bin/env python3
"""Exercise reset policy and actual SoC adapter with a local kernel-API shim."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=ROOT/'work/kernel-ack-6.18/ufs-port/reset-tests'
SHIM=r'''
#ifndef LYA_TEST_SHIM_H
#define LYA_TEST_SHIM_H
#include <assert.h>
#include <stdbool.h>
#define __iomem
#define EIO 5
#define EINVAL 22
#define ENODEV 19
#define EUCLEAN 117
#define ERANGE 34
#define EPROBE_DEFER 517
#define REGCACHE_NONE 0
#define ERR_PTR(e) ((void *)(long)(e))
#define IS_ERR_OR_NULL(p) (!(p) || (void *)(p)==(void *)-1)
struct device {int unused;bool bound;};
static inline bool device_is_bound(struct device*d){return d->bound;}
struct spmi_device {unsigned int usid;struct device dev;};
struct regmap_config {const char *name;unsigned int reg_bits,val_bits,max_register,cache_type;bool (*readable_reg)(struct device *,unsigned int);bool (*writeable_reg)(struct device *,unsigned int);};
static bool test_machine_lya=true;
static const struct regmap_config *test_pmic_config;
static inline bool of_machine_is_compatible(const char *s){(void)s;return test_machine_lya;}
struct mutex {int locked;};
struct clk {int refs,fail,health,fail_after_prepare,fail_release;};
static inline int clk_prepare_enable(struct clk*c){if(c->fail)return -EIO;c->refs++;if(c->fail_after_prepare)c->health=-EIO;return 0;}
static inline void clk_disable_unprepare(struct clk*c){assert(c->refs>0);c->refs--;if(c->fail_release)c->health=-EIO;}
static inline int lya_ufs_subsystem_clock_health(struct clk*c){return c?c->health:-EINVAL;}
static inline int mutex_is_locked(struct mutex *m){return m->locked;}
#define lockdep_assert_held(m) assert((m)->locked)
#define might_sleep() ((void)0)
static unsigned int test_mmio_writes;
static inline unsigned int readl(void *p){return *(unsigned int *)p;}
static inline void writel(unsigned int v,void *p){*(unsigned int *)p=v;++test_mmio_writes;}
static inline void udelay(unsigned int n){assert(n>0&&n<=40000);}
static inline void usleep_range(unsigned int lo,unsigned int hi){assert(lo>0&&hi>=lo);}
struct regmap {unsigned int values[1024],calls,fail;};
static struct regmap *test_joint_map;
static inline struct regmap *dev_get_regmap(struct device*d,const char*n){(void)d;(void)n;return test_joint_map;}
struct regulator {int on,voltage,exclusive;};
static inline int regulator_is_enabled(struct regulator*r){return r->on;}
static inline int regulator_get_voltage(struct regulator*r){return r->voltage;}
static inline int regulator_hardware_enable(struct regulator*r,bool on){if(!r->exclusive)return -95;r->on=on;return 0;}
static inline int regmap_write(struct regmap *m,unsigned int reg,unsigned int v){assert(reg<1024);if(++m->calls==m->fail)return -EIO;m->values[reg]=v;return 0;}
static inline int regmap_read(struct regmap *m,unsigned int reg,unsigned int *v){assert(reg<1024);if(++m->calls==m->fail)return -EIO;*v=m->values[reg];return 0;}
static inline struct regmap *devm_regmap_init_spmi_ext(struct spmi_device *s,const struct regmap_config *c){static struct regmap m;(void)s;test_pmic_config=c;return &m;}
#endif
'''


def identity(p):
    return {'path':str(p.relative_to(ROOT)), 'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    include=OUT/'include';(include/'linux').mkdir(parents=True,exist_ok=True)
    (include/'shim.h').write_text(SHIM)
    for name in ['io.h','mutex.h','regmap.h','delay.h','err.h','errno.h','lockdep.h','of.h','spmi.h','clk.h','regulator/consumer.h']:
        (include/'linux'/name).parent.mkdir(parents=True,exist_ok=True)
        (include/'linux'/name).write_text('#include "shim.h"\n')
    api=include/'linux/soc/hisilicon/lya-usb-gates.h'
    api.parent.mkdir(parents=True,exist_ok=True)
    api.write_text('#include "shim.h"\n')
    environment={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'}
    sources=[UFS/'lya-ufs-reset-test.c',UFS/'tests/soc-adapter-test.c',UFS/'tests/pmic-map-test.c',UFS/'lya-ufs-sequence-test.c']
    results=[]
    for index,test in enumerate(sources):
        exe=OUT/f'test-{index}'
        argv=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
              '-fsanitize=address,undefined','-I'+str(UFS)]
        if index:
            argv+=['-I'+str(include)]
        argv+=[str(test),str(UFS/'lya-ufs-reset.c'),str(UFS/'lya-ufs-sequence.c')]
        if index:
            argv+=[str(UFS/'lya-ufs-vcc-ack.c')]
        argv+=['-o',str(exe)]
        subprocess.run(argv,check=True)
        run=subprocess.run([str(exe)],capture_output=True,text=True,env=environment,check=True)
        results.append({'test':identity(test),'stdout':run.stdout})
    vendor=ROOT/'work/kernel-screen-log/kernel/source'
    source=vendor/'drivers/scsi/ufs/ufs-kirin.c'
    header=vendor/'include/linux/mfd/hisi_pmic.h'
    impl=vendor/'drivers/mfd/hisi_pmic_spmi.c'
    if 'hisi_pmic_reg_write(value & ~BIT(0), reg_offset)' not in source.read_text():
        raise RuntimeError('Reviewed vendor reset call changed')
    if 'void hisi_pmic_reg_write(int addr, int val)' not in header.read_text() or 'void hisi_pmic_reg_write(int addr, int val)' not in impl.read_text():
        raise RuntimeError('Reviewed PMIC ABI changed')
    report={'status':'reset_policy_and_actual_adapter_host_tests_passed',
            'tests':results,'kernel_api_shim':identity(include/'shim.h'),
            'vendor_argument_order_mismatch_confirmed':True,
            'inputs':[identity(p) for p in [source,header,impl,UFS/'lya-ufs-reset.c',UFS/'lya-ufs-soc-ack.c',
                      UFS/'lya-ufs-soc-ack.h',UFS/'lya-ufs-sequence.c',UFS/'lya-ufs-sequence.h',
                      UFS/'lya-ufs-vcc-ack.c',UFS/'lya-ufs-vcc-ack.h',Path(__file__)]],
            'hardware_tested':False,
            'limits':['Mocked register semantics; no real PMIC, SPMI, clock or reset electrical behaviour.',
                      'A successful device reset intentionally retains an earlier SoC fault latch.',
                      'Register/rail ownership and full SoC recovery remain variant obligations.']}
    (ROOT/'reports/kernel-ack-ufs-reset-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    for r in results:
        print(r['stdout'],end='')


if __name__=='__main__':
    main()
