#!/usr/bin/env python3
"""Exercise the actual fixed Hi6523 control core and charging hysteresis."""
import hashlib
import json
import re
from pathlib import Path
import subprocess
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/battery'
WORK = ROOT / 'work/ack-charging-control'

TEST = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-hi6523-control.h"
#include "lya-charge-policy.h"
struct bus {
 u8 regs[256];
 int calls,fail_at,persistent,drop_write,ambiguous,enable_writes,terminate,high_current,high_voltage,headroom;
 int fast_input_code,fast_current_code;
};
static int fail(struct bus *b) {b->calls++;return b->fail_at&&(b->calls==b->fail_at||(b->persistent&&b->calls>b->fail_at));}
static int read_reg(void *context,u8 reg,u8 *value) {
 struct bus *b=context;if(fail(b))return -EIO;*value=b->regs[reg];return 0;
}
static int write_reg(void *context,u8 reg,u8 value) {
 struct bus *b=context;int failed=fail(b);
 assert(reg==0x60||reg==0x90||reg==0x91||reg==0x92||reg==0x94||reg==0xe8||reg==0xe9||reg==0xa3);
 if(failed&&!b->ambiguous)return -EIO;
 if(reg==0x90&&(value&0x20)) {
  int input_code = b->fast_input_code ? b->fast_input_code : b->headroom ? 3 : b->high_current ? 2 : 0;
  int current_code = b->fast_current_code ? b->fast_current_code : b->high_current ? 3 : 0;
  assert((b->regs[0x60]&0x7c)==input_code*4&&(b->regs[0x91]&31)==current_code&&!(b->regs[0xa3]&1));
  assert((b->regs[0x92]&0x7f)==(b->high_voltage?0x65:0x45)&&(b->regs[0x94]&4)==(b->terminate?4:0)&&(b->regs[0xe9]&3)==2);
  b->enable_writes++;
 }
 if(!b->drop_write)b->regs[reg]=value;
 return failed?-EIO:0;
}
int main(void) {
 unsigned int cases=0,policy_cases=0;int stop;
 struct bus b;memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.terminate=1;
 struct lya_hi6523_control_io io={&b,read_reg,write_reg};
 assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==0&&stop==0);cases++;
 assert(b.regs[0x60]==0x83&&b.regs[0x91]==0xe0&&b.regs[0x92]==0xc5&&b.regs[0xe9]==0xfe);cases++;
 assert((b.regs[0x90]&0x20)&&b.regs[0x94]==255&&b.enable_writes==1);cases++;
 int operations=b.calls;
 b.calls=0;b.enable_writes=0;
 assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==0&&b.enable_writes==0);cases++;
 assert(lya_hi6523_control_apply(&io,0,0,4200,0,&stop)==0&&!(b.regs[0x90]&0x20)&&!(b.regs[0xe9]&3));cases++;
 for(int ambiguous=0;ambiguous<2;ambiguous++)for(int at=1;at<=operations;at++) {
  memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.fail_at=at;b.ambiguous=ambiguous;b.terminate=1;
  assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==-EIO&&stop==0&&!(b.regs[0x90]&0x20));cases++;
 }
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.fail_at=1;b.persistent=1;
 assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==-EIO&&stop==-EIO);cases++;
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.regs[0x90]&=~0x20;b.drop_write=1;
 assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==-EIO&&stop==-EIO&&!(b.regs[0x90]&0x20));cases++;
 memset(&b,0,sizeof(b));
 assert(lya_hi6523_control_apply(&io,400,100,4200,0,&stop)==-EINVAL&&b.calls==0);cases++;
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
 assert(lya_hi6523_control_apply(&io,100,100,4200,0,&stop)==0&&!(b.regs[0x94]&4));cases++;
 b.terminate=1;
 assert(lya_hi6523_control_apply(&io,100,100,4200,1,&stop)==0&&(b.regs[0x94]&4));cases++;
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.high_current=1;b.terminate=1;
 assert(lya_hi6523_control_apply(&io,400,470,4200,1,&stop)==0&&(b.regs[0x60]&0x7c)==8&&(b.regs[0x91]&31)==3);cases++;
 int high_operations=b.calls;
 struct bus running=b;
 assert(lya_hi6523_control_apply(&io,0,0,4200,0,&stop)==0&&(b.regs[0xa3]&1)&&!(b.regs[0x90]&0x20));cases++;
 int withdraw_operations=b.calls-high_operations;
 for(int at=1;at<=withdraw_operations;at++) {
  b=running;b.calls=0;b.fail_at=at;
  assert(lya_hi6523_control_apply(&io,0,0,4200,0,&stop)==-EIO&&stop==0&&!(b.regs[0x90]&0x20)&&(b.regs[0xa3]&1));cases++;
 }
 for(int at=1;at<=high_operations;at++) {
  memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));b.high_current=1;b.terminate=1;b.fail_at=at;
  assert(lya_hi6523_control_apply(&io,400,470,4200,1,&stop)==-EIO&&stop==0&&!(b.regs[0x90]&0x20)&&(b.regs[0x60]&0x7c)==8);cases++;
 }
 /* High CV requires exact V200; every read/write failure must stop. */
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
 b.regs[4]=2;b.regs[5]=0;b.high_current=1;b.high_voltage=1;
 assert(lya_hi6523_control_apply(&io,400,470,4400,0,&stop)==0);cases++;
 int high_voltage_operations=b.calls;
 for(int at=1;at<=high_voltage_operations;at++) {
  memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
  b.regs[4]=2;b.regs[5]=0;b.high_current=1;b.high_voltage=1;b.fail_at=at;
  assert(lya_hi6523_control_apply(&io,400,470,4400,0,&stop)==-EIO&&stop==0&&!(b.regs[0x90]&0x20));cases++;
 }
 memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
 b.regs[4]=2;b.regs[5]=0;b.high_current=1;b.high_voltage=1;b.headroom=1;
 assert(lya_hi6523_control_apply(&io,400,900,4400,0,&stop)==0&&(b.regs[0x60]&0x7c)==12);cases++;
 int headroom_operations=b.calls;
 for(int at=1;at<=headroom_operations;at++) {
  memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
  b.regs[4]=2;b.regs[5]=0;b.high_current=1;b.high_voltage=1;b.headroom=1;b.fail_at=at;
  assert(lya_hi6523_control_apply(&io,400,900,4400,0,&stop)==-EIO&&stop==0&&!(b.regs[0x90]&0x20)&&(b.regs[0x60]&0x7c)==8);cases++;
 }
 b.calls=0;b.fail_at=0;
 assert(lya_hi6523_control_apply(&io,0,900,4200,0,&stop)==-EINVAL&&b.calls==0);cases++;
 assert(lya_hi6523_control_apply(&io,400,900,4200,0,&stop)==-EINVAL&&b.calls==0);cases++;
 const int fast[][4] = {{470,400,2,3},{900,1000,3,9},{1200,2000,6,14},{1600,3000,10,24}};
 for (unsigned i=0;i<sizeof(fast)/sizeof(fast[0]);i++) {
  memset(&b,0,sizeof(b));
  memset(b.regs,255,sizeof(b.regs));
  b.regs[4]=2;b.regs[5]=0;b.high_voltage=1;
  b.fast_input_code=fast[i][2];b.fast_current_code=fast[i][3];
  assert(lya_hi6523_control_apply_mode(&io,fast[i][1],fast[i][0],4400,0,1,&stop)==0);
  assert((b.regs[0x60]&0x7c)==fast[i][2]*4&&lya_hi6523_charge_ma(b.regs[0x91]&31)==fast[i][1]);cases++;
 }
 int fast_operations=b.calls;
 for (int at=1;at<=fast_operations;at++) {
  memset(&b,0,sizeof(b));
  memset(b.regs,255,sizeof(b.regs));
  b.regs[4]=2;b.regs[5]=0;b.high_voltage=1;
  b.fast_input_code=10;b.fast_current_code=24;b.fail_at=at;
  assert(lya_hi6523_control_apply_mode(&io,3000,1600,4400,0,1,&stop)==-EIO&&stop==0);
  assert(!(b.regs[0x90]&0x20)&&(b.regs[0xa3]&1));cases++;
 }
 b.calls=0;b.fail_at=0;
 assert(lya_hi6523_control_apply(&io,3000,1600,4400,0,&stop)==-EINVAL&&b.calls==0);cases++;
 const int revisions[]={0,0x201,0x300,0x310,0xffff};
 for(unsigned i=0;i<sizeof(revisions)/sizeof(revisions[0]);i++) {
  memset(&b,0,sizeof(b));memset(b.regs,255,sizeof(b.regs));
  b.regs[4]=revisions[i]>>8;b.regs[5]=revisions[i];
  assert(lya_hi6523_control_apply(&io,400,470,4400,0,&stop)==-ENODEV&&stop==0&&!(b.regs[0x90]&0x20));cases++;
 }
 const int allowances[][4] = {
  {-1,250,0,0},{0,250,0,0},{2,250,0,0},{99,250,0,0},
  {100,250,100,100},{499,250,100,100},{500,250,470,400},
  {900,250,470,400},{500,99,470,100},{500,100,470,400},
  {500,399,470,400},{500,400,470,100},
 };
 for(unsigned int i=0;i<sizeof(allowances)/sizeof(allowances[0]);i++) {
  const int *a=allowances[i];
  struct lya_charge_policy p={0};lya_charge_policy_update(&p,1,1,0,a[1],4100000);
  assert(lya_charge_input_limit(a[0])==a[2]&&lya_charge_current_limit(a[0],p.derated)==a[3]);policy_cases++;
 }
 for(int temp=-400;temp<=1250;temp++)for(int hot=0;hot<2;hot++)for(int cold=0;cold<2;cold++) {
  struct lya_charge_policy p={.hot=hot,.cold=cold};
  int target=lya_charge_policy_update(&p,1,1,0,temp,4100000);
  int want_hot=temp>=450?1:temp<=430?0:hot;
  int want_cold=temp<=0?1:temp>=20?0:cold;
  assert(p.hot==want_hot&&p.cold==want_cold&&target==(!want_hot&&!want_cold?100:0));policy_cases++;
 }
 struct lya_charge_policy p={0};
 assert(lya_charge_policy_update(&p,1,1,0,250,4450000)==0&&p.overvoltage);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,0,250,4350001)==0);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,0,250,4350000)==100);policy_cases++;
 assert(lya_charge_policy_update(&p,0,1,0,250,4100000)==0&&p.hot&&p.cold&&p.overvoltage);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,0,250,4100000)==100);policy_cases++;
 assert(lya_charge_policy_update(&p,1,0,0,250,4100000)==0);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,1,250,4100000)==0);policy_cases++;
 const int derate[][2]={{400,100},{390,100},{380,400},{99,100},{110,100},{120,400}};
 for(unsigned int i=0;i<sizeof(derate)/sizeof(derate[0]);i++) {
  lya_charge_policy_update(&p,1,1,0,derate[i][0],4100000);
  assert(lya_charge_current_limit(500,p.derated)==derate[i][1]);policy_cases++;
 }
 /* Lower ceiling inhibits immediately; a safe normal ceiling releases it. */
 assert(lya_charge_policy_update(&p,1,1,0,400,4300000)==0&&p.voltage_mv==4200&&p.overvoltage);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,0,390,4300000)==0);policy_cases++;
 assert(lya_charge_policy_update(&p,1,1,0,380,4300000)==100&&p.voltage_mv==4400&&!p.overvoltage);policy_cases++;
 /* Diagnostics cannot raise a real current/voltage limit, including inhibit. */
 for(int temp=-400;temp<=1250;temp++)for(int current=0;current<=400;current+=100)
  for(int cv=4200;cv<=4400;cv+=200) {
   struct lya_charge_policy diagnostic={0};int restricted=current,voltage=cv;
   lya_charge_policy_restrict(&diagnostic,temp,4300000,500,&restricted,&voltage);
   assert(restricted<=current&&voltage<=cv&&restricted>=0);
   if(temp<=0||temp>=450)assert(restricted==0);
   if(temp<100||temp>=400)assert(voltage==4200&&restricted==0);
   policy_cases++;
  }
 printf("CONTROL_CASES=%u POLICY_CASES=%u\n",cases,policy_cases);
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    source = WORK / 'test.c'
    source.write_text(TEST)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
               '-fsanitize=address,undefined', '-fno-sanitize-recover=undefined',
               '-fno-omit-frame-pointer', '-g', '-I'+str(FILES), str(source), '-o', str(WORK/'test')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK/'test')], capture_output=True, text=True, check=True)
    modern = ROOT/'work/reference/huawei-lya-harmony4'
    inventory_path = modern/'charger-selected-manifest.json'
    inventory = json.loads(inventory_path.read_text())
    inputs = [Path(__file__).resolve(), FILES/'lya-hi6523-control.h', FILES/'lya-charge-policy.h', inventory_path]
    # Pin the actual source functions and register definitions used for review.
    for name, entry in inventory.items():
        path = modern/'selected'/name
        assert sha(path) == entry['sha256']
        inputs.append(path)
    old = ROOT/'work/kernel/source'
    for name in ('drivers/power/hisi/charger/schargerV300/hisi_scharger_v300.c',
                 'drivers/hisi/ap/platform/kirin980/soc_schargerV300_interface.h'):
        inputs.append(old/name)
    live_dt=ROOT/'work/kernel-ack-6.18/device-reference/live.dtb'
    nodes=fdt_nodes(live_dt.read_bytes())
    ratings={name: struct.unpack('>I',props['vbat_max'])[0]
             for name,props in nodes.items() if '_4100_' in name and 'vbat_max' in props}
    assert len(ratings)==4 and set(ratings.values())=={4400}
    inputs.append(live_dt)
    ack=ROOT/'work/kernel-ack-6.18/keymint-kernel'
    inputs.extend(ack/name for name in ('drivers/usb/dwc3/core.c','drivers/usb/dwc3/gadget.c',
                                      'drivers/usb/gadget/composite.c'))
    for base in (old, modern/'selected/Code_Opensource/kernel'):
        header=(base/'drivers/hisi/ap/platform/kirin980/soc_schargerV300_interface.h').read_text()
        for name, value in {'BUCK_REG0':0x60,'CHG_REG0':0x90,'CHG_REG1':0x91,
                            'CHG_REG2':0x92,'CHG_REG4':0x94,
                            'WATCHDOG_SOFT_RST':0xe8,'WATCHDOG_CTRL':0xe9,'SCHG_LOGIC_CTRL':0xa3}.items():
            match=re.search(r'#define SOC_SCHARGER_'+name+r'_ADDR\(base\).*?\(0x([0-9a-fA-F]+)',header)
            assert match and int(match[1],16)==value
        for name, value in {'BUCK_REG0_buck_ilimit':2,'CHG_REG0_chg_en':5,
                            'CHG_REG1_chg_fast_ichg':0,'CHG_REG2_chg_fast_vchg':3,
                            'CHG_REG2_chg_term_ichg':0,'CHG_REG4_chg_en_term':2,
                            'WATCHDOG_CTRL_watchdog_timer':0,'WATCHDOG_SOFT_RST_wd_rst_n':0,'SCHG_LOGIC_CTRL_buck_enb':0}.items():
            assert re.search(r'#define SOC_SCHARGER_'+name+r'_START\s+\('+str(value)+r'\)',header)
    report = {'hardware_tested': False, 'status': 'fixed_control_transactions_and_policy_host_passed',
              'input_limit_ma': [0,100,470], 'charge_limit_ma': [0,100,400], 'cv_mv': [4200,4400],
              'qualified_high_cv_revision': '0x0200', 'installed_battery_max_mv': ratings,
              'watchdog_seconds': 20, 'command': command, 'stdout': result.stdout,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs}}
    (ROOT/'reports/ack-charging-control-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout.strip())


if __name__ == '__main__':
    main()
