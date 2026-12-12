#!/usr/bin/env python3
"""Run the actual shared PMIC driver against a local regulator/SPMI API shim."""
import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=ROOT/'work/kernel-ack-6.18/ufs-port/supply-tests'
SHIM=r'''
#ifndef LYA_SUPPLY_SHIM
#define LYA_SUPPLY_SHIM
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define THIS_MODULE NULL
#define REGCACHE_NONE 0
#define REGULATOR_VOLTAGE 0
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((int)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x)>=(uintptr_t)-4095)
#define MODULE_DEVICE_TABLE(a,b)
#define MODULE_DESCRIPTION(x)
#define MODULE_LICENSE(x)
#define module_spmi_driver(d) static void *driver_used __attribute__((unused))=&d
struct device_node {const char*name,*compatible;bool on,available;u32 minimum,maximum;struct device_node*children[2];};
struct device {struct device_node*of_node;bool adopt,power;};
struct spmi_device {unsigned int usid;struct device dev;};
struct regmap_config {const char*name;unsigned int reg_bits,val_bits,max_register,cache_type;bool(*readable_reg)(struct device*,unsigned int);bool(*writeable_reg)(struct device*,unsigned int);};
struct regmap {unsigned int values[0x2e5],reads,fail,writes,fail_write,drop_write;};
struct regulator_dev {int id;struct regmap*map;bool exclusive;const struct regulator_desc*desc;};
struct regulator {struct regulator_dev*rdev;};
struct regulator_ops {int(*is_enabled)(struct regulator_dev*);int(*get_voltage)(struct regulator_dev*);int(*list_voltage)(struct regulator_dev*,unsigned int);int(*enable)(struct regulator_dev*);int(*disable)(struct regulator_dev*);};
struct regulator_desc {const char*name,*of_match,*regulators_node;unsigned int id,type,n_voltages,fixed_uV,min_uV,enable_time,off_on_delay;void*owner;const struct regulator_ops*ops;};
struct regulator_config {struct device*dev;struct regmap*regmap;};
struct of_device_id {const char*compatible;};
struct spmi_driver {int(*probe)(struct spmi_device*);struct{const char*name;const struct of_device_id*of_match_table;bool suppress_bind_attrs;}driver;};
static struct regmap storage;
static bool board=true;
static unsigned int created,registered,registration_fail;
static const struct regmap_config*map_config;
static struct regulator_dev rdevs[2];
static inline bool of_machine_is_compatible(const char*s){assert(!strcmp(s,"huawei,lya"));return board;}
static inline bool device_property_read_bool(struct device*d,const char*s){if(!strcmp(s,"hisilicon,adopt-enabled-ufs-usb"))return d->adopt;assert(!strcmp(s,"hisilicon,enable-ufs-power-control"));return d->power;}
static inline bool of_device_is_compatible(struct device_node*n,const char*s){return n&&n->compatible&&!strcmp(n->compatible,s);}
static inline struct device_node*of_get_child_by_name(struct device_node*p,const char*s){if(!p)return NULL;for(unsigned int i=0;i<2;i++)if(p->children[i]&&!strcmp(p->children[i]->name,s))return p->children[i];return NULL;}
static inline bool of_device_is_available(struct device_node*p){return p->available;}
static inline void of_node_put(struct device_node*p){(void)p;}
static inline int of_property_read_u32(struct device_node*p,const char*s,u32*v){if(!strcmp(s,"regulator-min-microvolt"))*v=p->minimum;else if(!strcmp(s,"regulator-max-microvolt"))*v=p->maximum;else return -EINVAL;return 0;}
static inline bool of_property_read_bool(struct device_node*p,const char*s){assert(!strcmp(s,"regulator-always-on"));return p->on;}
static inline struct regmap*devm_regmap_init_spmi_ext(struct spmi_device*d,const struct regmap_config*c){(void)d;created++;map_config=c;return &storage;}
static inline int regmap_read(struct regmap*m,unsigned int r,unsigned int*v){assert(r<0x2e5&&map_config->readable_reg(NULL,r));if(++m->reads==m->fail)return -EIO;*v=m->values[r];return 0;}
static inline int regmap_update_bits(struct regmap*m,unsigned int r,unsigned int mask,unsigned int val){assert(map_config->writeable_reg(NULL,r));assert(r==0x24&&mask==1);m->writes++;if(m->writes!=m->drop_write)m->values[r]=(m->values[r]&~mask)|(val&mask);return m->writes==m->fail_write?-EIO:0;}
static inline struct regmap*rdev_get_regmap(struct regulator_dev*r){return r->map;}
static inline int rdev_get_id(struct regulator_dev*r){return r->id;}
static inline int regulator_list_voltage_linear(struct regulator_dev*r,unsigned int sel){(void)r;(void)sel;return 0;}
static inline struct regulator_dev*devm_regulator_register(struct device*d,const struct regulator_desc*desc,const struct regulator_config*c){(void)d;assert(registered<2);if(registered+1==registration_fail)return ERR_PTR(-EIO);struct regulator_dev*r=&rdevs[registered++];r->id=desc->id;r->map=c->regmap;r->desc=desc;r->exclusive=false;assert(desc->ops->is_enabled(r)==1);assert(desc->ops->get_voltage(r)==(int)desc->fixed_uV);return r;}
#define EXPORT_SYMBOL_GPL(x)
static unsigned int delays[8],delay_count;
static inline void udelay(unsigned int n){assert(delay_count<8);delays[delay_count++]=n;}
static inline void usleep_range(unsigned int n,unsigned int hi){assert(hi==n+100);udelay(n);}
static inline int regulator_is_enabled(struct regulator*r){return r->rdev->desc->ops->is_enabled(r->rdev);}
static inline int regulator_get_voltage(struct regulator*r){return r->rdev->desc->ops->get_voltage(r->rdev);}
#define IS_ERR_OR_NULL(p) (!(p)||IS_ERR(p))
static inline int dev_err_probe(struct device*d,int e,const char*s,...){(void)d;(void)s;return e;}
#define dev_info(...) ((void)0)
#endif
'''
TEST=r'''
#include <stdio.h>
#include "lya-ufs-pmic-adopt.c"
#include "actual-regulator-hw.inc"
#include "lya-ufs-vcc-ack.c"
static struct device_node l15={.name="ldo15",.on=true,.available=true,.minimum=2950000,.maximum=2950000};
static struct device_node l23={.name="ldo23",.on=true,.available=true,.minimum=3200000,.maximum=3200000};
static struct device_node regulators={.name="regulators",.children={&l15,&l23}};
static struct device_node pmic={.name="pmic@9",.children={&regulators}};
static void reset(void){memset(&storage,0,sizeof(storage));storage.values[0x24]=0x11;storage.values[0x67]=14;storage.values[0x2a]=0x11;storage.values[0x6d]=6;created=registered=registration_fail=0;map_config=NULL;board=true;l15.on=l23.on=true;pmic.compatible=NULL;delay_count=0;}
int main(void){struct spmi_device dev={.usid=9,.dev={.of_node=&pmic,.adopt=true}};
 reset();assert(lya_joint_probe(&dev)==0&&created==1&&registered==2);for(unsigned int a=0;a<128;a++){assert(!map_config->writeable_reg(NULL,a));assert(map_config->readable_reg(NULL,a)==(a==0x24||a==0x67||a==0x2a||a==0x6d));}
 for(unsigned int sid=0;sid<16;sid++)if(sid!=9){reset();dev.usid=sid;assert(lya_joint_probe(&dev)==-EINVAL&&!created&&!registered);}
 dev.usid=9;
 reset();dev.dev.adopt=false;assert(lya_joint_probe(&dev)==-EINVAL&&!created);dev.dev.adopt=true;
 reset();board=false;assert(lya_joint_probe(&dev)==-EINVAL&&!created);
 reset();l15.on=false;assert(lya_joint_probe(&dev)==-EINVAL&&!created&&!registered);
 for(unsigned int r=0;r<4;r++){reset();unsigned int regs[]={0x24,0x67,0x2a,0x6d};storage.values[regs[r]]=0;assert(lya_joint_probe(&dev)==-ERANGE&&registered==0);}
 for(unsigned int n=1;n<=4;n++){reset();storage.fail=n;assert(lya_joint_probe(&dev)==-EIO&&registered==0);}
 reset();registration_fail=2;assert(lya_joint_probe(&dev)==-EIO&&registered==1);
 reset();assert(lya_joint_probe(&dev)==0);storage.values[0x24]=0;assert(rail_voltage(&rdevs[0])==-ENODEV);storage.values[0x24]=1;storage.values[0x67]=15;assert(rail_voltage(&rdevs[0])==-ERANGE);
 unsigned int cycles=0;
 reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";dev.dev.power=false;
 assert(lya_joint_probe(&dev)==-EINVAL&&created==0);
 dev.dev.power=true;
 assert(lya_joint_probe(&dev)==0&&storage.writes==0);
 assert(rdevs[1].desc->ops->enable==NULL&&rdevs[1].desc->ops->disable==NULL);
 for(unsigned int a=0;a<=0x2e4;a++)assert(active_writeable(NULL,a)==(a==0x24||a==0x43||a==0x2e3));
 struct regulator consumer={.rdev=&rdevs[0]};
 struct lya_ufs_vcc_policy policy={0};struct lya_ufs_vcc_result result;
 assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==-EOPNOTSUPP&&storage.writes==0);
 for(unsigned int ctrl=1;ctrl<256;ctrl+=2){
  reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";
  assert(lya_joint_probe(&dev)==0);rdevs[0].exclusive=true;storage.values[0x24]=ctrl;
  assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==0&&result.completed);
  assert(storage.writes==2&&storage.values[0x24]==ctrl);
  assert(storage.values[0x2a]==0x11&&storage.values[0x6d]==6);
  assert(delay_count==3&&delays[0]==10&&delays[1]==20000&&delays[2]==200);cycles++;
 }
 for(unsigned int fail=1;fail<=2;fail++){
  reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";
  assert(lya_joint_probe(&dev)==0);rdevs[0].exclusive=true;storage.fail_write=fail;
  assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==-EIO&&!result.completed);
  assert(storage.writes==2&&storage.values[0x24]==0x11);
  assert(delays[1]==20000);cycles++;
 }
 reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";
 assert(lya_joint_probe(&dev)==0);rdevs[0].exclusive=true;storage.drop_write=2;
 assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==-EIO&&result.restore_error==-EIO);
 assert(!(storage.values[0x24]&1));cycles++;
 for(unsigned int fail=1;fail<=7;fail++){
  reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";
  assert(lya_joint_probe(&dev)==0);rdevs[0].exclusive=true;storage.fail=storage.reads+fail;
  assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==-EIO&&!result.completed);
  assert(storage.writes<=2&&storage.values[0x2a]==0x11);cycles++;
 }
 reset();pmic.compatible="hisilicon,hi6421v700-lya-usb-ufs-active";
 assert(lya_joint_probe(&dev)==0);rdevs[0].exclusive=true;storage.values[0x67]=15;
 assert(lya_ufs_vcc_ack_cycle(&consumer,&policy,&result)==-ERANGE&&!storage.writes);cycles++;
 printf("ACTUAL_REGULATOR_VCC_CYCLE_PASS %u cases\n",cycles);
 puts("ACTUAL_SHARED_SUPPLY_TEST_PASS SID/constraints/rail state/read errors/read-only ops");}
'''

def main():
 OUT.mkdir(parents=True,exist_ok=True);inc=OUT/'include';(inc/'linux/regulator').mkdir(parents=True,exist_ok=True)
 (inc/'shim.h').write_text(SHIM)
 for n in ['module.h','of.h','property.h','regmap.h','regulator/driver.h','regulator/consumer.h','spmi.h','err.h','delay.h']:(inc/'linux'/n).write_text('#include "shim.h"\n')
 core=ROOT/'work/kernel-ack-6.18/common/drivers/regulator/core.c'
 text=core.read_text();begin=text.index('int regulator_hardware_enable(');end=text.index('EXPORT_SYMBOL_GPL(regulator_hardware_enable);',begin)
 actual=OUT/'actual-regulator-hw.inc';actual.write_text(text[begin:end])
 test=OUT/'test.c';test.write_text(TEST);exe=OUT/'test'
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=address,undefined','-I'+str(inc),'-I'+str(UFS),'-I'+str(OUT),str(test),str(UFS/'lya-ufs-reset.c'),'-o',str(exe)],check=True)
 result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
 r={'status':'actual_shared_supply_driver_host_tests_passed','stdout':result,'hardware_tested':False,
    'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [UFS/'lya-ufs-pmic-adopt.c',UFS/'lya-ufs-vcc-ack.c',UFS/'lya-ufs-vcc-ack.h',UFS/'lya-ufs-reset.c',UFS/'lya-ufs-reset.h',UFS/'lya-ufs-sequence.h',core,actual,test,inc/'shim.h',Path(__file__)]},
    'limits':['Kernel regulator core, SPMI and firmware are stubbed.','No voltage, rail, timing or actual resource ownership proved.','Partial registration is modeled; real devres cleanup remains kernel-owned.']}
 (ROOT/'reports/kernel-ack-ufs-supply-tests.json').write_text(json.dumps(r,indent=2)+'\n');print(result,end='')
if __name__=='__main__':main()
