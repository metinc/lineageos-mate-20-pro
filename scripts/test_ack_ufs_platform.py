#!/usr/bin/env python3
"""Execute the platform's actual callbacks with model IO/ownership checks."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=BASE/'ufs-port/platform-tests'
PRE=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <setjmp.h>
#include <errno.h>
typedef uint32_t u32;
#define __iomem
#define BIT(x) (1U<<(x))
#define READ_ONCE(x) (x)
#define dev_err(...) ((void)0)
#define dev_info(...) ((void)0)
#define UFSHCI_QUIRK_BROKEN_HCE BIT(8)
#define UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL BIT(29)
#define UFSHCD_QUIRK_VOPS_ERRORS_FATAL BIT(30)
#define UFSHCD_QUIRK_BROKEN_AUTO_HIBERN8 BIT(11)
#define UFS_PM_LVL_0 0
#define REG_INTERRUPT_ENABLE 0x24
#define REG_CONTROLLER_ENABLE 0x34
#define CONTROLLER_ENABLE 1
enum ufs_notify_change_status {PRE_CHANGE,POST_CHANGE};
enum lya_ufs_host_phase {LYA_UFS_HOST_COLD,LYA_UFS_HOST_SOC_READY,LYA_UFS_HOST_HCE_PRE,LYA_UFS_HOST_HCE_READY,LYA_UFS_HOST_FAILED};
struct device {void*platform;};
struct mutex {bool held;};
struct clk {int refs,fail;};
struct regulator {int refs,disable_error;};
struct ufs_hba {struct device*dev;void*variant;void*mmio_base;void*ufs_device_wlun;
 unsigned int quirks,caps,rpm_lvl,spm_lvl,vcc_off_delay_us,irq;};
struct lya_ufs_soc_ack {struct clk*subsystem_clock;struct regulator*vcc;
 bool subsystem_clock_held,faulted;};
struct lya_ufs_host_ack {struct ufs_hba*hba;struct lya_ufs_soc_ack*soc;enum lya_ufs_host_phase phase;};
struct lya_ufs_link_ack {struct ufs_hba*hba;struct lya_ufs_soc_ack*soc;struct{unsigned int rhold;}phy_options;};
static unsigned int reads,writes,syncs,soc_calls,pre_calls,post_calls,reset_calls,put_calls,disables,panics;
static int soc_error,pre_error,post_error,reset_error,hce_error;
static bool stuck;
static jmp_buf abort_env;
static void mutex_lock(struct mutex*m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex*m){assert(m->held);m->held=false;}
static void*dev_get_platdata(struct device*d){return d->platform;}
static void ufshcd_set_variant(struct ufs_hba*h,void*p){h->variant=p;}
static void*ufshcd_get_variant(struct ufs_hba*h){return h->variant;}
static int clk_prepare_enable(struct clk*c){if(c->fail)return c->fail;c->refs++;return 0;}
static void clk_disable_unprepare(struct clk*c){assert(c->refs>0);c->refs--;}
static void ufshcd_writel(struct ufs_hba*h,u32 value,unsigned int reg){
 assert((reg==0x24||reg==0x34)&&value==0);writes++;
 if(!stuck||reg!=0x34)((u32*)h->mmio_base)[reg/4]=value;}
static u32 readl(void*p){reads++;return *(u32*)p;}
static u32 ufshcd_readl(struct ufs_hba*h,unsigned int reg){return readl(h->mmio_base+reg);}
#define readl_poll_timeout(addr,value,cond,delay,timeout) ({ \
 assert((delay)==10&&(timeout)==25000);int result=-ETIMEDOUT; \
 for(int i=0;i<4;i++){(value)=readl(addr);if(cond){result=0;break;}} result; })
static void panic(const char*message){(void)message;panics++;longjmp(abort_env,1);}
static void synchronize_irq(unsigned int irq){assert(irq==17);syncs++;}
static int lya_ufs_host_ack_init(struct lya_ufs_host_ack*h){soc_calls++;
 if(soc_error)return soc_error;h->phase=LYA_UFS_HOST_SOC_READY;
 h->soc->subsystem_clock_held=true;h->soc->subsystem_clock->refs++;return 0;}
static int lya_ufs_host_ack_hce_notify(struct lya_ufs_host_ack*h,enum ufs_notify_change_status s){
 assert(h->hba);(void)s;return hce_error;}
static int lya_ufs_link_ack_pre(struct lya_ufs_link_ack*l){assert(l->hba);pre_calls++;return pre_error;}
static int lya_ufs_link_ack_post(struct lya_ufs_link_ack*l){assert(l->hba);post_calls++;return post_error;}
static int lya_ufs_soc_ack_device_reset(struct lya_ufs_soc_ack*s){assert(s->subsystem_clock_held);reset_calls++;return reset_error;}
static int regulator_disable(struct regulator*r){disables++;if(r->disable_error)return r->disable_error;
 assert(r->refs==1);r->refs--;return 0;}
static void regulator_put(struct regulator*r){assert(!r->refs);put_calls++;}
'''
POST=r'''
struct fixture {struct device dev;struct clk parent,subsys;struct regulator vcc;
 u32 regs[64],sctrl[64];struct ufs_hba hba;struct lya_ufs_platform p;};
static struct fixture f;
static void init(void){memset(&f,0,sizeof(f));
 reads=writes=syncs=soc_calls=pre_calls=post_calls=reset_calls=put_calls=disables=panics=0;
 soc_error=pre_error=post_error=reset_error=hce_error=0;stuck=false;
 f.dev.platform=&f.p;f.hba=(struct ufs_hba){.dev=&f.dev,.mmio_base=f.regs,.irq=17};
 f.p.dev=&f.dev;f.p.parent=&f.parent;f.p.sctrl=f.sctrl;
 f.p.soc.subsystem_clock=&f.subsys;f.p.soc.vcc=&f.vcc;
 f.p.host.soc=f.p.link.soc=&f.p.soc;f.regs[0x34/4]=1;}
int main(void){unsigned int cases=0;
 for(unsigned int rhold=0;rhold<2;rhold++){
  init();f.sctrl[2]=rhold?BIT(22):0;
  assert(lya_platform_init(&f.hba)==0&&soc_calls==1&&f.parent.refs==1&&f.subsys.refs==1);
  assert(!f.regs[0x34/4]&&!f.regs[0x24/4]&&syncs==1);
  assert(f.p.link.phy_options.rhold==rhold&&!f.p.lock.held);
  assert(f.hba.caps==0&&f.hba.vcc_off_delay_us==20000);
  assert(!(f.hba.quirks&UFSHCI_QUIRK_BROKEN_HCE));
  lya_platform_exit(&f.hba);assert(!f.parent.refs&&!f.subsys.refs&&f.p.exited);
  unsigned int count=writes;lya_platform_exit(&f.hba);assert(writes==count);cases++;
 }
 init();f.parent.fail=-EIO;assert(lya_platform_init(&f.hba)==-EIO&&!soc_calls&&!writes&&!f.parent.refs);
 lya_platform_exit(&f.hba);assert(!writes);cases++;
 init();soc_error=-EIO;assert(lya_platform_init(&f.hba)==-EIO&&f.parent.refs==1);
 lya_platform_exit(&f.hba);assert(!f.parent.refs&&!f.subsys.refs);cases++;
 init();f.hba.variant=&f.p;f.p.host.hba=&f.hba;f.parent.refs=1;f.p.parent_held=true;
 stuck=true;
 if(!setjmp(abort_env)){lya_platform_exit(&f.hba);assert(0);}
 assert(panics==1&&f.parent.refs==1&&!f.p.exited);cases++;
 for(unsigned int stage=0;stage<3;stage++)for(unsigned int phase=0;phase<5;phase++)
 for(unsigned int fault=0;fault<2;fault++){
  init();f.hba.variant=&f.p;f.p.link.hba=&f.hba;f.p.host.phase=phase;f.p.soc.faulted=fault;
  if(stage==POST_CHANGE)f.p.link_prepared=true;
  int ret=lya_platform_link(&f.hba,stage);
  if(phase==LYA_UFS_HOST_HCE_READY&&!fault&&stage<2){assert(!ret);
   assert(stage==PRE_CHANGE?pre_calls==1:post_calls==1);}
  else assert(ret<0&&!pre_calls&&!post_calls&&f.p.soc.faulted);
  assert(!f.p.lock.held);cases++;
 }
 init();f.hba.variant=&f.p;f.p.link.hba=&f.hba;f.p.host.phase=LYA_UFS_HOST_HCE_READY;
 f.hba.ufs_device_wlun=&f;assert(lya_platform_link(&f.hba,PRE_CHANGE)<0&&!pre_calls);cases++;
 for(unsigned int failure=0;failure<2;failure++){
  init();f.hba.variant=&f.p;f.p.link.hba=&f.hba;f.p.host.phase=LYA_UFS_HOST_HCE_READY;
  if(failure)post_error=-EIO;else pre_error=-EIO;
  f.p.link_prepared=failure;
  assert(lya_platform_link(&f.hba,failure?POST_CHANGE:PRE_CHANGE)==-EIO&&f.p.soc.faulted);cases++;
 }
 for(unsigned int phase=0;phase<5;phase++){
  init();f.hba.variant=&f.p;f.p.host.phase=phase;f.p.soc.subsystem_clock_held=true;
  int ret=lya_platform_reset(&f.hba);
  if(phase==LYA_UFS_HOST_SOC_READY)assert(!ret&&reset_calls==1);
  else assert(ret==-EOPNOTSUPP&&!reset_calls&&f.p.soc.faulted);cases++;
 }
 for(unsigned int uncertain=0;uncertain<2;uncertain++)for(unsigned int error=0;error<2;error++){
  init();f.vcc.refs=1;f.p.vcc_vote=true;f.p.vcc_uncertain=uncertain;f.vcc.disable_error=error?-EIO:0;
  lya_vcc_put(&f.p);
  if(uncertain||error)assert(!put_calls&&f.vcc.refs==1);else assert(put_calls==1&&!f.vcc.refs);
  if(uncertain)assert(!disables);cases++;
 }
 printf("ACTUAL_NATIVE_PLATFORM_CALLBACK_TEST_PASS %u cases\n",cases);
}
'''


def function(text,name):
    # Find the declaration containing this identifier, then its balanced body.
    start=text.rfind('\nstatic ',0,text.index(name))+1
    end=text.index('{',text.index(name))+1;depth=1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]+'\n'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source=UFS/'lya-ufs-platform.c';text=source.read_text()
    begin=text.index('struct lya_ufs_platform {');end=text.index('\n};',begin)+3
    names=['lya_platform_stop','lya_platform_init','lya_platform_exit','lya_platform_hce',
           'lya_platform_link','lya_platform_reset','lya_vcc_put']
    test=OUT/'test.c'
    test.write_text(PRE+text[begin:end]+'\n'+''.join(function(text,name) for name in names)+POST)
    exe=OUT/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                    '-Wno-unused-function','-Wno-misleading-indentation','-fsanitize=address,undefined',str(test),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
    report={'status':'actual_native_platform_callbacks_host_tests_passed','stdout':result,
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,Path(__file__),test)},
            'extracted_functions':names,'hardware_tested':False,
            'limits':['Mocked IO, clock and regulator counters; no real CCF/regulator/IRQ/DMA execution.',
                      'The full probe and real OF supplier binding are not exercised by this harness.',
                      'A modeled stuck HCI verifies the panic boundary, not actual hardware DMA-stop behavior.']}
    (ROOT/'reports/kernel-ack-ufs-platform-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
