#!/usr/bin/env python3
"""Execute maintained cold BC1.2 code with source, detach and MMIO fault models."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from import_lya_battery_lookup import function

ROOT = Path(__file__).resolve().parents[1]
USB = ROOT/'device/huawei/lya/ack/usb'
WORK = ROOT/'work/ack-usb-bc12-host'
PRE = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
typedef uint32_t u32;
#define BIT(n) (1U<<(n))
'''
MODEL = r'''
static u32 regs[3][1024], initial[3][1024];
static unsigned calls,writes,delays,now,drop_at,fail_at,stuck_at,status_reads;
static int source;
static bool dcd_high,intermittent;
static unsigned mask(unsigned bank,u32 off) {
 if(bank==LYA_U2_SC && off==LYA_BC_CTRL2)return LYA_BC_BIAS;
 if(bank==LYA_U2_MISC && off==LYA_BC_CTRL0)return LYA_BC_SUSPEND_N|LYA_BC_DM_PULL;
 if(bank==LYA_U2_MISC && off==LYA_BC_CTRL1)return LYA_BC_MODE;
 return 0;
}
static int read_reg(void *ctx,unsigned bank,u32 off,u32 *v) {
 assert(ctx && bank<3 && !(off&3) && off<4096);
 if(++calls==fail_at)return -EIO;
 if(bank==LYA_U2_MISC && off==LYA_BC_STS0) {
  status_reads++;*v=0; /* Reproduce actual LYA: SESSION low even while PMIC VBUS high. */
  u32 bias=regs[LYA_U2_SC][LYA_BC_CTRL2/4];
  if(bias&LYA_BC_DCD) {
   if(dcd_high || (intermittent && now<150 && status_reads%5==0))*v|=LYA_BC_DP_HIGH;
  } else if(bias&LYA_BC_VDAT) {
   if((bias&LYA_BC_SELECT)?source==LYA_BC12_DCP:source!=LYA_BC12_SDP)*v|=LYA_BC_CHGDET;
  }
 } else *v=regs[bank][off/4];
 return 0;
}
static int read_vbus(void *ctx,bool *present) {
 assert(ctx);if(++calls==fail_at)return -EIO;
 *present=now<drop_at;return 0;
}
static int state_dummy;
static const struct lya_bc12_vbus vbus={.read=read_vbus,.ctx=&state_dummy};
static int write_reg(void *ctx,unsigned bank,u32 off,u32 v) {
 assert(ctx);unsigned m=mask(bank,off);assert(lya_usb2_read_allowed(bank,off) && lya_usb2_write_mask(bank,off)==m);assert(m && !((v^regs[bank][off/4])&~m));
 writes++;
 if(++calls==fail_at)return -EIO;
 if(writes!=stuck_at)regs[bank][off/4]=v;
 return 0;
}
static void delay_ms(void *ctx,unsigned us) {
 assert(ctx && (us==10000 || us==40000 || us==50000));delays++;now+=us/1000;
}
static struct lya_u2_io io={.read=read_reg,.write=write_reg,.delay=delay_ms};
static struct lya_u2_state state;
static void reset(int src) {
 memset(regs,0,sizeof(regs));
 regs[LYA_U2_CRG][0x00c/4]=LYA_U2_HCLK_BIT;
 regs[LYA_U2_CRG][0x04c/4]=LYA_U2_ACLK_REF;
 regs[LYA_U2_MISC][LYA_BC_CTRL0/4]=0xa51300a5 & ~(LYA_BC_DM_PULL|LYA_BC_SUSPEND_N);
 regs[LYA_U2_MISC][LYA_BC_CTRL1/4]=0xa5a500a4;
 regs[LYA_U2_SC][LYA_BC_CTRL2/4]=0x5a5a5ae1; /* ACA bit preserved */
 memcpy(initial,regs,sizeof(regs));
 state=(struct lya_u2_state){.io=&io,.ctx=&state,.active=true,.leased=true};
 calls=writes=delays=now=status_reads=fail_at=stuck_at=0;
 drop_at=~0U;source=src;dcd_high=intermittent=false;
}
static void clean(void) {assert(!memcmp(initial,regs,sizeof(regs)));}
struct mutex {bool held;};
static void mutex_lock(struct mutex*m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex*m){assert(m->held);m->held=false;}
struct lya_usb2_phy {void *dev;struct lya_u2_state state;bool bc12_held;u32 bc12_saved_ctrl0;};
struct phy {struct mutex mutex;unsigned init_count,power_count;struct lya_usb2_phy *data;};
static void *phy_get_drvdata(struct phy*p){return p->data;}
static int health_error;
#define dev_err(...) ((void)0)
static int lya_usb2_health(void*p){(void)p;return health_error;}
'''
MAIN = r'''
int main(void) {
 unsigned cases=0;
 assert(!lya_usb2_read_allowed(LYA_U2_MISC,0x38) && !lya_usb2_write_mask(LYA_U2_MISC,0x38));
 assert(!(lya_usb2_write_mask(LYA_U2_SC,LYA_BC_CTRL2)&BIT(0)));
 enum lya_bc12_type type;
 for(int src=LYA_BC12_SDP;src<=LYA_BC12_DCP;src++) {
  for(int suspend=0;suspend<2;suspend++) {
   reset(src);if(suspend)regs[LYA_U2_MISC][LYA_BC_CTRL0/4]|=LYA_BC_SUSPEND_N;
   memcpy(initial,regs,sizeof(regs));
   assert(!lya_bc12_detect(&state,&vbus,&type) && type==(enum lya_bc12_type)src);
   assert(now==(src==LYA_BC12_SDP?190U:230U) && !state.faulted);clean();cases++;
  }
  reset(src);intermittent=true;
  assert(!lya_bc12_detect(&state,&vbus,&type) && type==(enum lya_bc12_type)src && now>=250);clean();cases++;
  reset(src);assert(!lya_bc12_detect(&state,&vbus,&type));unsigned transfers=calls,write_count=writes;
  /* Every transfer failure: type invalidated, unrelated bits untouched;
   * a cleanup failure latches a fault even if later writes contain the bias.
   */
  for(unsigned i=1;i<=transfers;i++) {
   reset(src);fail_at=i;type=LYA_BC12_DCP;
   assert(lya_bc12_detect(&state,&vbus,&type)<0 && type==LYA_BC12_UNKNOWN);
   if(!state.faulted)clean();else assert(state.cleanup_error<0);
   for(unsigned b=0;b<3;b++)for(unsigned r=0;r<1024;r++)
    assert(!((regs[b][r]^initial[b][r])&~mask(b,r*4)));
   cases++;
  }
  /* Every silently dropped write must either be detected or be an idempotent
   * write of bits already at the requested value. */
  for(unsigned i=1;i<=write_count;i++) {
   reset(src);stuck_at=i;int ret=lya_bc12_detect(&state,&vbus,&type);
   if(ret)assert(type==LYA_BC12_UNKNOWN);
   else {assert(type==(enum lya_bc12_type)src);clean();}
   if(!state.faulted)clean();cases++;
  }
  for(unsigned t=0;t<=240;t+=10) {
   reset(src);drop_at=t;int ret=lya_bc12_detect(&state,&vbus,&type);
   if(t<= (src==LYA_BC12_SDP?190U:230U))assert(ret==-ENOLINK && type==LYA_BC12_UNKNOWN);
   else assert(!ret && type==(enum lya_bc12_type)src);
   clean();cases++;
  }
 }
 reset(LYA_BC12_DCP);dcd_high=true;
 assert(lya_bc12_detect(&state,&vbus,&type)==-ETIMEDOUT && now==910 && type==LYA_BC12_UNKNOWN);clean();cases++;
 for(unsigned b=0;b<3;b++) {
  reset(LYA_BC12_DCP);
  if(b==0)regs[LYA_U2_MISC][LYA_BC_CTRL0/4]|=LYA_BC_DM_PULL;
  if(b==1)regs[LYA_U2_MISC][LYA_BC_CTRL1/4]|=LYA_BC_MODE;
  if(b==2)regs[LYA_U2_SC][LYA_BC_CTRL2/4]|=LYA_BC_DCD;
  memcpy(initial,regs,sizeof(regs));
  assert(lya_bc12_detect(&state,&vbus,&type)==-EBUSY && !writes && !delays);clean();cases++;
 }
 reset(LYA_BC12_DCP);
 assert(lya_bc12_detect(&state,NULL,&type)==-EINVAL && !calls);cases++;
 struct lya_bc12_vbus invalid={0};
 assert(lya_bc12_detect(&state,&invalid,&type)==-EINVAL && !calls);cases++;
 reset(LYA_BC12_DCP);state.active=false;
 assert(lya_bc12_detect(&state,&vbus,&type)==-EHOSTDOWN && !calls);cases++;
 reset(LYA_BC12_DCP);state.faulted=true;
 assert(lya_bc12_detect(&state,&vbus,&type)==-EHOSTDOWN && !calls);cases++;
 reset(LYA_BC12_DCP);regs[LYA_U2_CRG][0x00c/4]=0;
 assert(lya_bc12_detect(&state,&vbus,&type)<0 && !writes && !delays);cases++;
 struct lya_usb2_phy provider;struct phy phy={.data=&provider};
 for(unsigned i=0;i<4;i++)for(unsigned p=0;p<4;p++) {
  reset(LYA_BC12_SDP);provider.state=state;phy.init_count=i;phy.power_count=p;
  int ret=lya_usb2_phy_bc12_diagnostic(&phy,&vbus,&type);
  if(i==1 && p==1)assert(!ret && type==LYA_BC12_SDP);
  else assert(ret==-EBUSY && !calls && type==LYA_BC12_UNKNOWN);
  assert(!phy.mutex.held);cases++;
 }
 reset(LYA_BC12_SDP);provider.state=state;phy.init_count=phy.power_count=1;health_error=-EIO;
 assert(lya_usb2_phy_bc12_diagnostic(&phy,&vbus,&type)==-EIO && !calls && type==LYA_BC12_UNKNOWN && !phy.mutex.held);cases++;

 health_error=0;
 for(int kind=LYA_BC12_SDP;kind<=LYA_BC12_DCP;kind++) {
  reset(kind);provider=(struct lya_usb2_phy){.state=state};phy.init_count=phy.power_count=1;
  assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type)&&type==(enum lya_bc12_type)kind);
  assert(provider.bc12_held==(kind==LYA_BC12_DCP));cases++;
  if(kind==LYA_BC12_DCP) {
   assert((regs[LYA_U2_SC][LYA_BC_CTRL2/4]&LYA_BC_BIAS)==LYA_BC_VDAT);
   assert(regs[LYA_U2_MISC][LYA_BC_CTRL1/4]&LYA_BC_MODE);
   unsigned saved=calls;
   assert(lya_usb2_phy_bc12_begin(&phy,&vbus,&type)==-EBUSY&&calls==saved&&type==LYA_BC12_UNKNOWN);cases++;
   phy.init_count=2;assert(lya_usb2_phy_bc12_end(&phy)==-EBUSY&&calls==saved&&provider.bc12_held);cases++;
   phy.init_count=1;
  }
  assert(!lya_usb2_phy_bc12_end(&phy)&&!provider.bc12_held&&!phy.mutex.held);clean();cases++;
  unsigned saved=calls;assert(!lya_usb2_phy_bc12_end(&phy)&&calls==saved);cases++;
 }
 reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};
 assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));unsigned transfers=calls;
 assert(!lya_usb2_phy_bc12_end(&phy));
 for(unsigned i=1;i<=transfers;i++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};fail_at=i;
  assert(lya_usb2_phy_bc12_begin(&phy,&vbus,&type)<0&&type==LYA_BC12_UNKNOWN&&!provider.bc12_held&&!phy.mutex.held);
  if(!provider.state.faulted)clean();else assert(provider.state.cleanup_error<0);
  cases++;
 }

 struct lya_bc12_snapshot snapshot,unchanged;
 reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};phy.init_count=phy.power_count=1;
 assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));
 unsigned first=calls,write_before=writes;
 assert(!lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)&&writes==write_before&&!phy.mutex.held);cases++;
 unsigned check_calls=calls-first;
 assert(!(snapshot.ctrl0&(LYA_BC_SUSPEND_N|LYA_BC_DM_PULL))&&(snapshot.ctrl1&1)&&(snapshot.ctrl2&LYA_BC_BIAS)==LYA_BC_VDAT);cases++;
 for(unsigned i=1;i<=check_calls;i++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));
  memset(&snapshot,0x5a,sizeof(snapshot));unchanged=snapshot;fail_at=calls+i;write_before=writes;
  assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-EIO&&writes==write_before&&!memcmp(&snapshot,&unchanged,sizeof(snapshot))&&!phy.mutex.held);cases++;
 }
 const unsigned changes[][3]={{LYA_U2_MISC,LYA_BC_CTRL0,LYA_BC_DM_PULL},{LYA_U2_MISC,LYA_BC_CTRL0,LYA_BC_SUSPEND_N},
  {LYA_U2_MISC,LYA_BC_CTRL1,LYA_BC_MODE},{LYA_U2_SC,LYA_BC_CTRL2,LYA_BC_DCD},
  {LYA_U2_SC,LYA_BC_CTRL2,LYA_BC_SELECT},{LYA_U2_SC,LYA_BC_CTRL2,BIT(3)},{LYA_U2_SC,LYA_BC_CTRL2,BIT(4)}};
 for(unsigned i=0;i<sizeof(changes)/sizeof(changes[0]);i++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));
  regs[changes[i][0]][changes[i][1]/4]^=changes[i][2];write_before=writes;
  assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-EIO&&writes==write_before&&!phy.mutex.held);cases++;
 }
 for(unsigned i=0;i<4;i++)for(unsigned p=0;p<4;p++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state,.bc12_held=true};phy.init_count=i;phy.power_count=p;
  if(i==1&&p==1)continue;
  assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-EBUSY&&!calls&&!phy.mutex.held);cases++;
 }
 phy.init_count=phy.power_count=1;
 reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};
 assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-EBUSY&&!calls);cases++;
 assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));health_error=-EIO;first=calls;
 assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-EIO&&calls==first);cases++;
 health_error=0;drop_at=0;write_before=writes;
 assert(lya_usb2_phy_bc12_check(&phy,&vbus,&snapshot)==-ENOLINK&&writes==write_before);cases++;

 /* A failed clock-owner health check must not attempt cleanup MMIO. */
 health_error=0;reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};phy.init_count=phy.power_count=1;
 assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));write_before=writes;first=calls;health_error=-EIO;
 assert(lya_usb2_phy_bc12_end(&phy)==-EIO&&writes==write_before&&calls==first&&provider.bc12_held&&!phy.mutex.held);cases++;
 health_error=0;

 assert(provider.state.faulted&&provider.state.cleanup_error==-EIO);cases++;
 /* End and generic PHY exit share the same gate, preserving held resources. */
 for(int exit_path=0;exit_path<2;exit_path++)for(int bad=0;bad<6;bad++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};phy.init_count=phy.power_count=1;
  assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));
  if(bad==0)regs[LYA_U2_CRG][0x00c/4]=0;
  if(bad==1)regs[LYA_U2_CRG][0x04c/4]=0;
  if(bad==2)regs[LYA_U2_CRG][0x098/4]=LYA_U2_RESETS;
  if(bad==3)provider.state.active=false;
  if(bad==4)provider.state.leased=false;
  if(bad==5)health_error=-EUCLEAN;
  write_before=writes;
  int ret=exit_path?lya_usb2_exit(&phy):lya_usb2_phy_bc12_end(&phy);
  assert(ret<0&&writes==write_before&&provider.bc12_held&&provider.state.faulted&&provider.state.cleanup_error==ret&&!phy.mutex.held);cases++;
  health_error=0;
 }
 /* Every access-check/cleanup I/O failure must retain the held-state marker. */
 reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};
 assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));first=calls;
 assert(!lya_usb2_phy_bc12_end(&phy));unsigned release_calls=calls-first;
 for(unsigned i=1;i<=release_calls;i++) {
  reset(LYA_BC12_DCP);provider=(struct lya_usb2_phy){.state=state};
  assert(!lya_usb2_phy_bc12_begin(&phy,&vbus,&type));fail_at=calls+i;
  assert(lya_usb2_phy_bc12_end(&phy)==-EIO&&provider.bc12_held&&provider.state.faulted&&provider.state.cleanup_error==-EIO&&!phy.mutex.held);cases++;
 }
 printf("ACK_USB_BC12_CASES=%u\n",cases);
 return 0;
}
'''


def without_includes(path):
    return re.sub(r'^#include .*\n', '', path.read_text(), flags=re.M)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    references = ROOT/'reports/huawei-bc12-reference.json'
    for item in json.loads(references.read_text())['sources']:
        assert hashlib.sha256((ROOT/item['path']).read_bytes()).hexdigest() == item['sha256'], item['path']
    source = (USB/'lya-usb2-phy.c').read_text()
    api = source[source.index('int lya_usb2_phy_bc12_diagnostic('):source.index('EXPORT_SYMBOL_GPL(lya_usb2_phy_bc12_diagnostic);')]
    body = PRE+without_includes(USB/'lya-usb2-phy-core.h')+without_includes(USB/'lya-usb2-phy.h')
    body += without_includes(USB/'lya-usb2-bc12.h')
    body += source[source.index('static bool lya_usb2_read_allowed('):source.index('static int lya_usb2_read(')]
    body += source[source.index('static u32 lya_usb2_write_mask('):source.index('static int lya_usb2_write(')]
    api = function(source,'lya_usb2_bc12_release')+api
    api += function(source,'lya_usb2_exit')+function(source,'lya_usb2_phy_bc12_begin')+function(source,'lya_usb2_phy_bc12_end')+function(source,'lya_usb2_phy_bc12_check')
    body += MODEL+api+MAIN
    (WORK/'test.c').write_text(body)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
               '-Wno-misleading-indentation', '-fsanitize=address,undefined',
               '-fno-sanitize-recover=undefined', str(WORK/'test.c'), '-o', str(WORK/'test')]
    subprocess.run(command, check=True)
    env = os.environ | {'ASAN_OPTIONS': 'detect_leaks=0'}
    result = subprocess.run([str(WORK/'test')], check=True, text=True, capture_output=True, env=env)
    glue = (USB/'lya-usb2-glue.c').read_text()
    probe = glue[glue.index('static int lya_usb2_glue_probe'):glue.index('static void lya_usb2_glue_teardown')]
    assert probe.index('lya_usb2_get(dev, g)') < probe.index('lya_usb2_initial_bc12') < probe.index('ret = of_platform_populate')
    assert glue.count('lya_usb2_phy_bc12_diagnostic') == 1
    assert 'ret != -ENOLINK && ret != -ETIMEDOUT' in probe
    report = {'status': 'cold_bc12_classification_cleanup_detach_and_fault_models_passed',
              'hardware_tested': False, 'grants_charging_current': False,
              'cases': int(result.stdout.strip().split('=')[1]), 'command': command,
              'inputs': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in [Path(__file__).resolve(), references, *[USB/n for n in
                             ['lya-usb2-bc12.h', 'lya-usb2-phy-core.h', 'lya-usb2-phy.c', 'lya-usb2-phy.h', 'lya-usb2-glue.c']]]}}
    (ROOT/'reports/ack-usb-bc12-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout.strip())


if __name__ == '__main__':
    main()
