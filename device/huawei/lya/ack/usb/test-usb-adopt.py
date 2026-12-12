#!/usr/bin/env python3
"""Compile the complete read-only LDO adoption driver against faulting mocks."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MOCK = r'''
#ifndef MOCK_KERNEL
#define MOCK_KERNEL
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define THIS_MODULE NULL
#define REGCACHE_NONE 0
#define REGULATOR_VOLTAGE 0
#define MODULE_DEVICE_TABLE(a,b)
#define module_spmi_driver(a)
#define MODULE_DESCRIPTION(a)
#define MODULE_LICENSE(a)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((int)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x) >= (uintptr_t)-4095)
struct device_node { int which; };
struct device { struct device_node *of_node; };
struct spmi_device { struct device dev; unsigned usid; };
struct regmap { int unused; };
struct regulator_dev { struct regmap *regmap; };
struct regmap_config {
 unsigned reg_bits, val_bits, max_register, cache_type;
 bool (*readable_reg)(struct device *, unsigned);
 bool (*writeable_reg)(struct device *, unsigned);
};
struct regulator_ops {
 int (*is_enabled)(struct regulator_dev *);
 int (*get_voltage)(struct regulator_dev *);
 int (*list_voltage)(struct regulator_dev *, unsigned);
 int (*enable)(struct regulator_dev *);
 int (*disable)(struct regulator_dev *);
 int (*set_voltage)(struct regulator_dev *, int, int, unsigned *);
 int (*set_voltage_sel)(struct regulator_dev *, unsigned);
};
struct regulator_desc {
 const char *name,*of_match,*regulators_node; unsigned id,type;
 void *owner; const struct regulator_ops *ops;
 unsigned n_voltages,fixed_uV,min_uV,uV_step;
};
struct regulator_config { struct device *dev; struct regmap *regmap; };
struct of_device_id { const char *compatible; };
struct spmi_driver {
 int (*probe)(struct spmi_device *);
 struct { const char *name; const struct of_device_id *of_match_table;
          bool suppress_bind_attrs; } driver;
};
static struct device_node pmic={0}, regs={1}, ldo={2};
static struct regmap map;
static struct regulator_dev rdev={&map};
static unsigned ctrl,vsel,minimum,maximum,reads,registrations,references,cases;
static bool board,adopt,always_on,have_regs,have_ldo;
static int map_error,read_error,register_error;
static const struct regmap_config *actual_map;
static bool of_machine_is_compatible(const char *s) { (void)s;return board; }
static bool device_property_read_bool(struct device *d,const char *s) {
 (void)d;assert(!strcmp(s,"hisilicon,adopt-enabled-ldo23"));return adopt;
}
static struct device_node *of_get_child_by_name(struct device_node *n,const char *s) {
 assert(n);struct device_node *result=NULL;
 if(n==&pmic && !strcmp(s,"regulators") && have_regs)result=&regs;
 if(n==&regs && !strcmp(s,"ldo23") && have_ldo)result=&ldo;
 if(result)references++;
 return result;
}
static void of_node_put(struct device_node *n) { if(n){assert(references);references--;} }
static int of_property_read_u32(struct device_node *n,const char *s,unsigned *v) {
 assert(n==&ldo);
 if(!strcmp(s,"regulator-min-microvolt"))*v=minimum;
 else if(!strcmp(s,"regulator-max-microvolt"))*v=maximum;
 else return -EINVAL;
 return 0;
}
static bool of_property_read_bool(struct device_node *n,const char *s) {
 assert(n==&ldo && !strcmp(s,"regulator-always-on"));return always_on;
}
static int dev_err_probe(struct device *d,int e,const char *s) {(void)d;(void)s;return e;}
#define dev_info(...) ((void)0)
static struct regmap *devm_regmap_init_spmi_ext(struct spmi_device *d,const struct regmap_config *c) {
 (void)d;actual_map=c;return map_error?ERR_PTR(map_error):&map;
}
static int regmap_read(struct regmap *m,unsigned address,unsigned *value) {
 assert(m==&map && actual_map->readable_reg(NULL,address));reads++;
 if((int)reads==read_error)return -EIO;
 *value=address==0x2a?ctrl:vsel;return 0;
}
static struct regmap *rdev_get_regmap(struct regulator_dev *r) {return r->regmap;}
static const struct regulator_desc *actual_desc;
static int regulator_list_voltage_linear(struct regulator_dev *r,unsigned selector) {
 (void)r;return selector<actual_desc->n_voltages?
 (int)(actual_desc->min_uV+actual_desc->uV_step*selector):-EINVAL;
}
static struct regulator_dev *devm_regulator_register(struct device *d,const struct regulator_desc *desc,
                                                     const struct regulator_config *c) {
 (void)d;assert(c->regmap==&map);actual_desc=desc;registrations++;
 assert(!desc->ops->enable && !desc->ops->disable && !desc->ops->set_voltage && !desc->ops->set_voltage_sel);
 assert(desc->ops->is_enabled(&rdev)==1 && desc->ops->get_voltage(&rdev)==3200000);
 assert(desc->ops->list_voltage(&rdev,0)==3200000 && desc->ops->list_voltage(&rdev,1)==-EINVAL);
 for(unsigned address=0;address<65536;address++)assert(!actual_map->writeable_reg(NULL,address));
 return register_error?ERR_PTR(register_error):&rdev;
}
#endif
'''
TEST = r'''
#include "hi6421v700-usb-adopt.c"
static void reset(void) {
 ctrl=3;vsel=6;minimum=maximum=3200000;reads=registrations=references=0;
 board=adopt=always_on=have_regs=have_ldo=true;
 map_error=read_error=register_error=0;actual_map=NULL;actual_desc=NULL;
}
static void run(int expected,bool registered) {
 struct spmi_device device={.dev={.of_node=&pmic},.usid=9};
 assert(lya_ldo23_adopt_probe(&device)==expected);
 assert(registrations==(unsigned)registered && references==0);cases++;
}
int main(void) {
 reset();run(0,true);
 reset();board=false;run(-EINVAL,false);assert(!reads);
 reset();adopt=false;run(-EINVAL,false);assert(!reads);
 reset();have_regs=false;run(-EINVAL,false);assert(!reads);
 reset();have_ldo=false;run(-EINVAL,false);assert(!reads);
 reset();minimum=3100000;run(-EINVAL,false);assert(!reads);
 reset();maximum=3300000;run(-EINVAL,false);assert(!reads);
 reset();always_on=false;run(-EINVAL,false);assert(!reads);
 reset();ctrl=2;run(-EINVAL,false);
 reset();vsel=7;run(-EINVAL,false);
 reset();map_error=-ENOMEM;run(-ENOMEM,false);assert(!reads);
 reset();read_error=1;run(-EIO,false);assert(reads==1);
 reset();read_error=2;run(-EIO,false);assert(reads==2);
 reset();register_error=-ENOMEM;run(-ENOMEM,true);
 reset();ctrl=0xff;vsel=0xfe;run(0,true);
 reset();struct spmi_device wrong={.dev={.of_node=&pmic},.usid=8};
 assert(lya_ldo23_adopt_probe(&wrong)==-EINVAL && !reads);cases++;
 reset();run(0,true);ctrl=0;assert(lya_adopt_enabled(&rdev)==0);cases++;
 unsigned before=reads;
 assert(lya_adopt_voltage(&rdev)==-ENODEV && reads==before+1);cases++;
 ctrl=3;
 vsel=5;assert(lya_adopt_voltage(&rdev)==-EINVAL);cases++;
 before=reads;read_error=reads+1;
 assert(lya_adopt_voltage(&rdev)==-EIO && reads==before+1);cases++;
 before=reads;read_error=reads+2;
 assert(lya_adopt_voltage(&rdev)==-EIO && reads==before+2);cases++;
 printf("{\"status\":\"passed_full_driver_adoption_mocks\",\"cases\":%u,"
        "\"register_write_callbacks\":0,\"readonly_regmap_addresses_checked_per_registration\":65536}\n",cases);
 return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='lya-ldo-adopt-') as temporary:
    root = Path(temporary)
    (root/'linux/regulator').mkdir(parents=True)
    (root/'mock-kernel.h').write_text(MOCK)
    for name in ['module.h', 'of.h', 'property.h', 'regmap.h', 'spmi.h', 'regulator/driver.h']:
        (root/'linux'/name).write_text('#include "mock-kernel.h"\n')
    (root/'test.c').write_text(TEST)
    binary = root/'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-Wno-unused-variable', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    '-I'+str(root), '-I'+str(HERE), str(root/'test.c'), '-o', str(binary)], check=True)
    result = json.loads(subprocess.check_output([str(binary)], text=True,
                                               env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0')))
result['driver_sha256'] = hashlib.sha256((HERE/'hi6421v700-usb-adopt.c').read_bytes()).hexdigest()
result['test_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
result['scope'] = 'Complete production driver against mocked kernel APIs; no real regulator core, firmware or device execution.'
print(json.dumps(result, indent=2))
