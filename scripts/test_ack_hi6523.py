#!/usr/bin/env python3
"""Check fixed Hi6523 reads and decode against pinned Huawei driver/registers."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from ack_compile_object import compile_object
from import_lya_battery_lookup import function

ROOT=Path(__file__).resolve().parents[1]
FILES=ROOT/'device/huawei/lya/ack/battery'
BASE=ROOT/'work/reference/huawei-lya-harmony4'
SELECTED=BASE/'selected/Code_Opensource/kernel'
WORK=ROOT/'work/touch-battery-port/hi6523'

STUBS=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include "lya-hi6523.h"
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define I2C_M_RD 1
struct i2c_adapter {int unused;};
struct i2c_client {unsigned short addr;struct i2c_adapter *adapter;};
struct i2c_msg {u16 addr,flags,len;u8 *buf;};
struct lya_hi6523 {struct i2c_client *client;};
static unsigned int calls,mode,fail_call;
static int transfer_return=2;
static u8 chip_id=1;
static int i2c_transfer(struct i2c_adapter *adapter,struct i2c_msg *msgs,int count) {
 assert(adapter&&count==2&&msgs[0].addr==0x6b&&msgs[1].addr==0x6b);
 assert(msgs[0].flags==0&&msgs[0].len==1&&msgs[1].flags==I2C_M_RD);
 u8 reg=msgs[0].buf[0];assert((reg==4&&msgs[1].len==1)||(reg==6&&msgs[1].len==2));
 calls++;if(calls==fail_call)return -EREMOTEIO;
 if(transfer_return!=2)return transfer_return;
 if(reg==4)msgs[1].buf[0]=chip_id;
 else {
  msgs[1].buf[0]=(mode==1||(mode==2&&calls<=3))?(u8)(0x80+(calls%2)):0xb0;
  msgs[1].buf[1]=2;
 }
 return 2;
}
#define CHG_STATUS0_REG 6
#define CHG_STATUS1_REG 7
#define HI6523_CHG_BUCK_OK 0x80
#define HI6523_CHG_STAT_CHARGE_DONE 0x30
#define HI6523_CHG_STAT_MASK 0x30
#define HI6523_CHG_STAT_SHIFT 4
#define HI6523_WATCHDOG_OK 2
#define CHAGRE_STATE_NOT_PG 1
#define CHAGRE_STATE_CHRG_DONE 2
#define CHAGRE_STATE_WDT_FAULT 4
#define scharger_err(...) ((void)0)
static u8 reference_status[2];
static int hi6523_read_byte(u8 reg,u8 *value) {
 assert(reg==6||reg==7);*value=reference_status[reg-6];return 0;
}
'''

MAIN=r'''
int main(void) {
 unsigned int decoded=0,samples=0,rejected=0,transfers=0;
 for(unsigned int a=0;a<256;a++)for(unsigned int b=0;b<256;b++) {
  struct lya_hi6523_status s;lya_hi6523_decode(a,b,&s);
  reference_status[0]=a;reference_status[1]=b;unsigned int state=0;
  assert(hi6523_get_charge_state(&state)==0);
  assert(s.buck_ok==!(state&CHAGRE_STATE_NOT_PG));
  assert(s.charge_done==!!(state&CHAGRE_STATE_CHRG_DONE));
  assert(s.watchdog_fault==!!(state&CHAGRE_STATE_WDT_FAULT));
  assert((s.buck_ok&&s.charge_done)==hi6523_get_charger_state());
  SOC_SCHARGER_STATUS0_UNION hw0={.value=a};SOC_SCHARGER_STATUS1_UNION hw1={.value=b};
  assert(s.charge_phase==hw0.reg.chg_chgstate&&s.otg_on==hw0.reg.otg_on);
  assert(s.thermal_limited==hw0.reg.chg_therm_state&&s.input_current_limited==hw0.reg.chg_acl_state);
  assert(s.input_voltage_limited==hw0.reg.chg_dpm_state&&s.battery_fet_overcurrent==hw1.reg.chg_batfet_ocp);
  decoded++;
 }
 struct i2c_adapter adapter;struct i2c_client client={0x6b,&adapter};struct lya_hi6523 charger={&client};
 for(unsigned int reg=0;reg<256;reg++)for(unsigned int length=0;length<4;length++) {
  if((reg==4&&length==1)||(reg==6&&length==2))continue;
  u8 value[4]={1,2,3,4};calls=0;
  assert(lya_hi6523_read(&client,reg,value,length)==-EINVAL&&calls==0);rejected++;
 }
 calls=0;u8 output[2];client.addr=0x6a;
 assert(lya_hi6523_read(&client,4,output,1)==-EINVAL&&calls==0);rejected++;
 client.addr=0x6b;assert(lya_hi6523_read(&client,4,NULL,1)==-EINVAL&&calls==0);rejected++;
 const int returns[]={2,0,1,-EIO,-EREMOTEIO};
 for(unsigned int i=0;i<5;i++) {
  transfer_return=returns[i];calls=0;
  int ret=lya_hi6523_read(&client,6,output,2);
  assert(calls==1&&ret==(returns[i]==2?0:returns[i]<0?returns[i]:-EIO));transfers++;
 }
 transfer_return=2;
 for(chip_id=1;chip_id<=3;chip_id++) {
  for(mode=0;mode<3;mode++) {
   calls=0;u8 chip=0xaa,status[2]={0xbb,0xcc};
   int ret=lya_hi6523_sample(&charger,&chip,status);
   if(mode==1)assert(ret==-EAGAIN&&calls==7&&chip==0xaa&&status[0]==0xbb&&status[1]==0xcc);
   else assert(ret==0&&calls==(mode==0?3:5)&&chip==chip_id&&status[0]==0xb0&&status[1]==2);
   samples++;
  }
  mode=1;
  for(fail_call=1;fail_call<=7;fail_call++) {
   calls=0;u8 chip=0xaa,status[2]={0xbb,0xcc};
   assert(lya_hi6523_sample(&charger,&chip,status)==-EREMOTEIO&&calls==fail_call);
   assert(chip==0xaa&&status[0]==0xbb&&status[1]==0xcc);samples++;
  }
  fail_call=0;
 }
 for(unsigned int id=0;id<256;id++) {
  if(id==1||id==2||id==3)continue;
  chip_id=id;calls=0;u8 chip=0xaa,status[2]={0xbb,0xcc};
  assert(lya_hi6523_sample(&charger,&chip,status)==-ENODEV&&calls==1);
  assert(chip==0xaa&&status[0]==0xbb&&status[1]==0xcc);samples++;
 }
 printf("HI6523_DECODE=%u SAMPLES=%u REJECTED_SHAPES=%u TRANSFERS=%u\n",decoded,samples,rejected,transfers);
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    driver=FILES/'lya-hi6523-observe.c';header=FILES/'lya-hi6523.h'
    vendor=SELECTED/'drivers/power/hisi/charger/schargerV300/hisi_scharger_v300.c'
    vendor_header=vendor.with_suffix('.h')
    registers=SELECTED/'drivers/hisi/ap/platform/kirin980/soc_schargerV300_interface.h'
    manifest_path=BASE/'charger-selected-manifest.json';manifest=json.loads(manifest_path.read_text())
    for path in (vendor,vendor_header,registers):
        assert manifest[str(path.relative_to(BASE/'selected'))]['sha256']==sha(path)
    text=registers.read_text()
    for name,value in (('CHIP_VERSION_4',4),('STATUS0',6),('STATUS1',7)):
        match=re.search(r'#define SOC_SCHARGER_'+name+r'_ADDR\(base\).*?\(0x([0-9A-Fa-f]+)\)',text)
        assert match and int(match.group(1),16)==value
    for name,value in (('STATUS0_buck_ok',7),('STATUS0_chg_chgstate',4),('STATUS0_otg_on',6),
                       ('STATUS1_wdt_time_out_n',1)):
        assert re.search(r'#define SOC_SCHARGER_'+name+r'_START \('+str(value)+r'\)',text)
    for name,value in (('CHIP_ID0','03'),('CHIP_ID1','01'),('CHIP_ID2','02')):
        assert re.search(r'#define '+name+r'\s+0x'+value+r'\b',vendor_header.read_text())
    includes=WORK/'include/linux';includes.mkdir(parents=True,exist_ok=True)
    (includes/'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t u8;typedef uint16_t u16;\n')
    functions='\n'.join(function(driver.read_text(),name) for name in ('lya_hi6523_read','lya_hi6523_sample'))
    reference='\n'.join(function(vendor.read_text(),name) for name in ('hi6523_get_charge_state','hi6523_get_charger_state'))
    src=WORK/'test.c';src.write_text(STUBS+'\n#include "'+str(registers)+'"\n'+functions+reference+MAIN)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-sign-compare',
             '-I'+str(includes.parent),'-I'+str(FILES),'-fsanitize=address,undefined',
             '-fno-omit-frame-pointer','-g',str(src),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'test')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='HI6523_DECODE=65536 SAMPLES=283 REJECTED_SHAPES=1024 TRANSFERS=5'
    compiled=compile_object(driver,WORK/'lya-hi6523-observe.o','drivers/soc/hisilicon')
    inputs=[Path(__file__).resolve(),ROOT/'scripts/import_lya_battery_lookup.py',
            ROOT/'scripts/ack_compile_object.py',driver,header,vendor,vendor_header,registers,manifest_path]
    report={'status':'fixed_read_transport_and_status_decode_match_official_huawei_host_checks',
            'hardware_tested':False,'included_in_kernel_image':False,'charger_state_verified':False,
            'decode_cases':65536,'sample_cases':283,'rejected_transfer_shapes':1024,'transfer_cases':5,
            'registers_read':[4,6,7],'register_values_written':False,
            'arbitrary_register_interface':False,'watchdog_service_or_charge_control':False,
            'command':command,'stdout':result.stdout,'arm64_compile':compiled,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-hi6523-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':
    main()
