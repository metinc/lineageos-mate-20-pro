#!/usr/bin/env python3
"""Differential checks of V700 charge/OCV against the pinned Huawei source."""
import hashlib
import json
from pathlib import Path
import subprocess

from test_ack_coul_observer import FILES, MODERN, STUBS
from test_ack_rmi_hwlock import function

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'work/touch-battery-port/coul-charge'

MAIN = r'''
int main(void) {
 unsigned int ocv_cases=0,charge_cases=0,net_cases=0;
 u64 random=0x123456789ULL;
 const struct lya_coul_calibration sets[]={
  {1000000,0,1000000,0,2}, {1001609,-16798,980200,0,2},
  {999243,2450,2000000,-1300,1}};
 for(unsigned int set=0;set<sizeof(sets)/sizeof(sets[0]);set++) {
  calibration=sets[set];g_r_coul_mohm=calibration.sense_milliohm;
  for(unsigned int raw=0;raw<65536;raw++) {
   int expected=coul_convert_ocv_regval2uv((short)raw),value=123;
   int ret=lya_coul_v700_saved_ocv(raw,&calibration,&value);
   if(expected>=2500000&&expected<=5000000)assert(ret==0&&value==expected);
   else assert(ret==-ERANGE&&value==123);
   ocv_cases++;
  }
  for(unsigned int i=0;i<10000;i++) {
   random=random*6364136223846793005ULL+1;
   u64 raw=random&0xffffffffffULL;
   int expected=coul_hardware_convert_regval2uah(raw),value=123;
   int ret=lya_coul_v700_charge(raw,&calibration,&value);
   if(expected>=0)assert(ret==0&&value==expected);
   else assert(ret==-ERANGE&&value==123);
   charge_cases++;
   /* Keep the vendor's int intermediate arithmetic in its defined range. */
   u64 in=raw/16,out=(random>>20)&0xffffffffULL;
   u32 in_seconds=i*123,out_seconds=i*97;
   int expected_in=coul_hardware_convert_regval2uah(in);
   int expected_out=coul_hardware_convert_regval2uah(out);
   expected_in-=div_s64((s64)in_seconds*calibration.c_offset,3600);
   expected_out+=div_s64((s64)out_seconds*calibration.c_offset,3600);
   assert(lya_coul_v700_net_charge(in,out,in_seconds,out_seconds,&calibration,&value)==0);
   assert(value==expected_out-expected_in);net_cases++;
  }
 }
 int value=123;
 assert(lya_coul_v700_charge(0x10000000000ULL,&calibration,&value)==-EINVAL&&value==123);
 assert(lya_coul_v700_charge(0xffffffffffULL,&calibration,&value)==-ERANGE&&value==123);
 assert(lya_coul_v700_net_charge(0,0,0xffffffff,0xffffffff,&calibration,&value)==-ERANGE&&value==123);
 calibration.c_gain=0;
 assert(lya_coul_v700_saved_ocv(22000,&calibration,&value)==-EINVAL&&value==123);
 assert(lya_coul_v700_charge(1,&calibration,&value)==-EINVAL&&value==123);
 printf("OCV_CASES=%u CHARGE_CASES=%u NET_CASES=%u\n",ocv_cases,charge_cases,net_cases);
 return 0;
}
'''

ANCHOR_STUBS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include "lya-coul-v700.h"
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct device_attribute {int unused;};
struct spmi_device {int unused;};
struct lya_coul_observer {struct spmi_device *pmic;struct lya_coul_calibration calibration;};
struct device {struct lya_coul_observer *data;};
static struct lya_coul_observer *dev_get_drvdata(struct device *d){return d->data;}
#define sysfs_emit(buf,...) snprintf(buf,4096,__VA_ARGS__)
static unsigned int calls,fail_call,change_call;
static u64 values[]={22000,0xff88,0x20,0,1000000,2000000,10,20};
static int lya_coul_read(struct spmi_device *pmic,u16 address,size_t length,u64 *out) {
 const unsigned int addresses[]={0x2f8,0x2fa,0x2f7,0x2fd,0x4012,0x400d,0x4017,0x401b};
 const unsigned int lengths[]={2,2,1,1,5,5,4,4};
 unsigned int i=calls<8?calls:calls-8;
 assert(pmic&&calls<12&&address==addresses[i]&&length==lengths[i]);calls++;
 if(calls==fail_call)return -EIO;
 *out=values[i]+(calls==change_call);return 0;
}
'''

ANCHOR_MAIN = r'''
int main(void) {
 struct spmi_device pmic;
 struct lya_coul_observer observer={&pmic,{1001609,-16798,980200,0,2}};
 struct device device={&observer};char buf[4096];unsigned int cases=0;
 calls=0;assert(charge_anchor_show(&device,0,buf)>0&&calls==12);
 assert(strstr(buf,"saved_ocv_temp_decic=-120 "));
 assert(strstr(buf,"cc_in_raw=1000000 cc_out_raw=2000000 charge_seconds=10 load_seconds=20 "));
 int expected;assert(lya_coul_v700_net_charge(1000000,2000000,10,20,&observer.calibration,&expected)==0);
 char field[64];snprintf(field,sizeof(field),"net_out_uah=%d\n",expected);assert(strstr(buf,field));cases++;
 for(fail_call=1;fail_call<=12;fail_call++) {
  calls=0;strcpy(buf,"unchanged");
  assert(charge_anchor_show(&device,0,buf)==-EIO&&calls==fail_call&&!strcmp(buf,"unchanged"));cases++;
 }
 fail_call=0;
 for(change_call=9;change_call<=12;change_call++) {
  calls=0;strcpy(buf,"unchanged");
  assert(charge_anchor_show(&device,0,buf)==-EAGAIN&&calls==change_call&&!strcmp(buf,"unchanged"));cases++;
 }
 change_call=0;values[0]=0;calls=0;strcpy(buf,"unchanged");
 assert(charge_anchor_show(&device,0,buf)==-ERANGE&&!strcmp(buf,"unchanged"));cases++;
 printf("ANCHOR_CASES=%u\n",cases);return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    includes=WORK/'include';linux=includes/'linux';linux.mkdir(parents=True,exist_ok=True)
    (linux/'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\n'
        'typedef uint8_t u8;typedef uint16_t u16;typedef int16_t s16;typedef uint32_t u32;'
        'typedef int32_t s32;typedef unsigned long long u64;typedef long long s64;\n')
    (linux/'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n#define EIO 5\n#define EAGAIN 11\n')
    (linux/'math64.h').write_text('#pragma once\n#include <linux/types.h>\nstatic inline s64 div_s64(s64 a,s32 b){return a/b;}\n')
    reference=MODERN/'drivers/power/hisi/coul/pmic6xxx/pmic6xxx_coul.c'
    manifest_path=MODERN.parents[2]/'coul-selected-manifest.json'
    manifest=json.loads(manifest_path.read_text())
    assert manifest[str(reference.relative_to(MODERN.parents[2]/'selected'))]['sha256']==sha(reference)
    refs='\n'.join(function(reference.read_text(),name) for name in
                   ('coul_convert_ocv_regval2uv','coul_hardware_convert_regval2uah'))
    # Drop unrelated SPMI read mocks; exercise the maintained conversion header.
    stubs=STUBS.split('struct spmi_device')[0]+'\n#define INVALID_TO_UPDATE_FCC 0x8000\n'
    test=WORK/'test.c';test.write_text(stubs+refs+MAIN)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-sign-compare',
             '-I'+str(includes),'-I'+str(FILES),'-fsanitize=address,undefined',
             '-fno-omit-frame-pointer','-g',str(test),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'test')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='OCV_CASES=196608 CHARGE_CASES=30000 NET_CASES=30000'
    driver=FILES/'lya-coul-observe.c'
    anchor=WORK/'anchor.c'
    anchor.write_text(ANCHOR_STUBS+function(driver.read_text(),'charge_anchor_show')+ANCHOR_MAIN)
    anchor_command=[str(anchor) if item==str(test) else str(WORK/'anchor') if item==str(WORK/'test') else item
                    for item in command]
    anchor_command.insert(5,'-Wno-unused-parameter')
    subprocess.run(anchor_command,check=True)
    anchor_result=subprocess.run([str(WORK/'anchor')],capture_output=True,text=True,check=True)
    assert anchor_result.stdout.strip()=='ANCHOR_CASES=18'
    inputs=[Path(__file__).resolve(),ROOT/'scripts/test_ack_coul_observer.py',
            ROOT/'scripts/test_ack_rmi_hwlock.py',FILES/'lya-coul-v700.h',driver,reference,manifest_path]
    report={'status':'saved_ocv_and_charge_conversions_match_official_v700_source',
            'hardware_tested':False,'live_soc_supported':False,
            'ocv_cases':196608,'charge_cases':30000,'net_cases':30000,
            'anchor_read_cases':18,'anchor_change_and_io_errors_rejected':True,
            'overflow_and_invalid_calibration_rejected':True,
            'command':command,'stdout':result.stdout,
            'anchor_command':anchor_command,'anchor_stdout':anchor_result.stdout,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-coul-charge-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':
    main()
