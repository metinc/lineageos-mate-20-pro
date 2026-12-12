#!/usr/bin/env python3
"""Run actual exclusive acquisition, checking error unwind and legacy paths."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'ufs-port/exclusive-tests'
PATCH=ROOT/'device/huawei/lya/ack/ufs/0004-regulator-exclusive-status-error.patch'
STUBS=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#define EPROBE_DEFER 517
#define ERR_PTR(e) ((void*)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p)||IS_ERR(p))
#define dev_warn(...) ((void)0)
#define fallthrough __attribute__((fallthrough))
#define DL_FLAG_STATELESS 1
enum regulator_get_type {NORMAL_GET,EXCLUSIVE_GET,OPTIONAL_GET};
struct device {int refs;};
struct device_link {int unused;};
struct regulator {struct regulator_dev*rdev;int enable_count;bool device_link;};
struct regulator_dev {struct device dev;bool exclusive;int open_count,use_count,state;
 struct {int n_resolved,n_coupled;}coupling_desc;void*owner;struct regulator*supply;};
static struct regulator_dev*dummy_regulator_rdev;
static int regulator_list_mutex,locks,modules,allocations,debug_links,reads;
static bool create_fail,module_fail;
static int resolve_error,supply_error;
static struct regulator allocated;
static bool have_full_constraints(void){return true;}
static void get_device(struct device*d){d->refs++;}
static void put_device(struct device*d){assert(d->refs>0);d->refs--;}
static void mutex_lock(int*m){(void)m;assert(!locks);locks++;}
static void mutex_unlock(int*m){(void)m;assert(locks==1);locks--;}
static void regulator_lock(struct regulator_dev*r){(void)r;mutex_lock(&regulator_list_mutex);}
static void regulator_unlock(struct regulator_dev*r){(void)r;mutex_unlock(&regulator_list_mutex);}
static int regulator_resolve_supply(struct regulator_dev*r){(void)r;return resolve_error;}
static bool try_module_get(void*p){(void)p;if(module_fail)return false;modules++;return true;}
static void module_put(void*p){(void)p;assert(modules>0);modules--;}
static struct regulator*create_regulator(struct regulator_dev*r,struct device*d,const char*id){
 (void)d;(void)id;if(create_fail)return NULL;assert(!allocations);allocations++;
 allocated=(struct regulator){.rdev=r};return &allocated;}
static void link_and_create_debugfs(struct regulator*r,struct regulator_dev*v,struct device*d){
 (void)r;(void)v;(void)d;debug_links++;}
static void destroy_regulator(struct regulator*r){assert(allocations==1&&debug_links==1);
 allocations--;debug_links--;r->rdev->exclusive=false;r->rdev->open_count--;}
static int _regulator_is_enabled(struct regulator_dev*r){reads++;return r->state;}
static int regulator_enable(struct regulator*r){(void)r;return supply_error;}
static struct device_link*device_link_add(struct device*a,struct device*b,int flags){
 static struct device_link link;(void)a;(void)b;assert(flags==1);return &link;}
'''
TEST=r'''
static void reset(void){locks=modules=allocations=debug_links=reads=0;create_fail=module_fail=false;
 resolve_error=supply_error=0;dummy_regulator_rdev=NULL;}
static void release(struct regulator*r){destroy_regulator(r);module_put(r->rdev->owner);put_device(&r->rdev->dev);}
int main(void){unsigned int cases=0;struct device consumer={0};
 int states[]={-EIO,-EPERM,-ETIMEDOUT,-EPROBE_DEFER,0,1,2};
 for(unsigned int mode=0;mode<3;mode++)for(unsigned int i=0;i<7;i++)
 for(unsigned int use=0;use<3;use++)for(unsigned int supply=0;supply<2;supply++){
  struct regulator parent={0};
  struct regulator_dev r={.dev={1},.use_count=use,.state=states[i],.supply=supply?&parent:NULL};
  reset();struct regulator*old=baseline_get(&r,&consumer,"vcc",mode);
  assert(!IS_ERR(old));int old_use=r.use_count,old_enable=old->enable_count,old_reads=reads;
  if(mode==EXCLUSIVE_GET&&states[i]<0)assert(!old_use&&!old_enable&&r.exclusive);
  release(old);assert(!modules&&!debug_links&&!allocations&&!r.dev.refs&&!r.open_count);
  reset();r=(struct regulator_dev){.dev={1},.use_count=use,.state=states[i],.supply=supply?&parent:NULL};
  struct regulator*now=patched_get(&r,&consumer,"vcc",mode);
  if(mode==EXCLUSIVE_GET&&states[i]<0){
   assert(IS_ERR(now)&&PTR_ERR(now)==states[i]&&r.use_count==(int)use);
   assert(!r.exclusive&&!r.open_count&&!r.dev.refs&&!modules&&!allocations&&!debug_links&&reads==1);
   /* A corrected retry must acquire normally: no leaked exclusive flag. */
   r.dev.refs=1;r.state=1;now=patched_get(&r,&consumer,"vcc",mode);
   assert(!IS_ERR(now)&&now->enable_count==1&&r.exclusive);release(now);
  }else{assert(!IS_ERR(now)&&r.use_count==old_use&&now->enable_count==old_enable&&reads==old_reads);release(now);}
  assert(!locks&&!modules&&!allocations&&!debug_links&&!r.dev.refs);cases++;
 }
 for(unsigned int failure=0;failure<6;failure++)for(unsigned int variant=0;variant<2;variant++){
  reset();struct regulator parent={0};struct regulator_dev r={.dev={1},.state=1};
  switch(failure){case 0:r.exclusive=true;break;case 1:r.open_count=1;break;
  case 2:module_fail=true;break;case 3:create_fail=true;break;
  case 4:resolve_error=-EIO;break;case 5:r.supply=&parent;supply_error=-EIO;break;}
  struct regulator*result=variant?patched_get(&r,&consumer,"vcc",EXCLUSIVE_GET):baseline_get(&r,&consumer,"vcc",EXCLUSIVE_GET);
  assert(IS_ERR(result)&&!r.dev.refs&&!modules&&!allocations&&!debug_links&&!locks);cases++;
 }
 printf("ACTUAL_EXCLUSIVE_REGULATOR_TEST_PASS %u cases\n",cases);
}
'''


def extract(text,name):
    begin=text.index('struct regulator *_regulator_get_common(')
    end=text.index('\n/* Internal regulator request function */',begin)
    return text[begin:end].replace('_regulator_get_common(',name+'(',1)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source=BASE/'common/drivers/regulator/core.c'
    with tempfile.TemporaryDirectory(prefix='lya-exclusive-') as tmp:
        dest=Path(tmp)/'drivers/regulator/core.c';dest.parent.mkdir(parents=True)
        dest.write_bytes(source.read_bytes())
        subprocess.run(['git','apply',str(PATCH)],cwd=tmp,check=True)
        patched=dest.read_bytes()
    test=OUT/'test.c'
    test.write_text(STUBS+extract(source.read_text(),'baseline_get')+extract(patched.decode(),'patched_get')+TEST)
    exe=OUT/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(test),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
    report={'status':'actual_exclusive_regulator_acquisition_tests_passed','stdout':result,
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (source,PATCH,Path(__file__),test)},
            'patched_core_sha256':hashlib.sha256(patched).hexdigest(),
            'hardware_tested':False,
            'limits':['Actual acquisition function, but lookup, references, locks and allocations are mocked.',
                      'Does not test physical PMIC, regulator disable or concurrent driver binding.']}
    (ROOT/'reports/kernel-ack-regulator-exclusive-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
