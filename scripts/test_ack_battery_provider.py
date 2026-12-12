#!/usr/bin/env python3
"""Check coherent read-only Coul/NTC publication and charger-lock wrappers."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import struct

from import_lya_battery_lookup import ROOT, function
from collect_lya_usb_reference import fdt_nodes

FILES=ROOT/'device/huawei/lya/ack/battery'
WORK=ROOT/'work/touch-battery-port/power-provider'

STUBS=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-battery-providers.h"
#include "lya-coul-v700.h"
#include "lya-battery-ntc.h"
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct spmi_device {int unused;};
struct lya_usb_voltage {int unused;};
struct lya_coul_observer {struct spmi_device *pmic;struct lya_coul_calibration calibration;struct lya_usb_voltage *adc;};
static const unsigned int regs[]={0x2f8,0x2fa,0x2f7,0x2fd,0x4012,0x400d,0x4017,0x401b,0x4037,0x4034};
static const unsigned int lengths[]={2,2,1,1,5,5,4,4,3,3};
static const u64 baseline[]={21887,240,43,0,32067,129012,179,312,5603545,147};
static u64 values[10];static unsigned int calls,adc_calls,fail_call,change_call;
static int adc_error,adc_raw=1438;
static int vbus_error;static unsigned int vbus_raw,vbus_calls;
static int lya_coul_read(struct spmi_device *pmic,u16 reg,size_t length,u64 *value) {
 if(reg==6){assert(pmic&&length==1);vbus_calls++;if(vbus_error)return vbus_error;*value=vbus_raw;return 0;}
 assert(pmic&&calls<14);unsigned int i=calls<10?calls:calls-10;
 assert(reg==regs[i]&&length==lengths[i]);calls++;
 if(calls==fail_call)return -EIO;
 *value=values[i]+(calls==change_call);return 0;
}
static int lya_battery_adc_read(struct lya_usb_voltage *adc,int *value) {
 assert(adc&&calls==10);adc_calls++;if(adc_error)return adc_error;*value=adc_raw;return 0;
}
struct mutex {bool held;};
struct lya_hi6523 {struct mutex mutex;};
static void mutex_lock(struct mutex *m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex *m){assert(m->held);m->held=false;}
static unsigned int charger_calls;static int charger_error;
static int lya_hi6523_sample(struct lya_hi6523 *charger,u8 *chip,u8 status[2]) {
 assert(charger->mutex.held);charger_calls++;
 if(charger_error)return charger_error;
 *chip=2;status[0]=128;status[1]=3;return 0;
}
'''

MAIN=r'''
int main(void) {
 struct spmi_device pmic;struct lya_usb_voltage adc;
 struct lya_coul_observer coul={&pmic,{1001609,-16798,980200,0,2},&adc};
 struct lya_battery_sample sample;unsigned int cases=0,charger_cases=0;
 memcpy(values,baseline,sizeof(values));memset(&sample,0x6d,sizeof(sample));
 assert(lya_battery_coul_read(&coul,&sample)==0&&calls==14&&adc_calls==1);
 /* These are real normalized values captured in V38, independently pinned below. */
 assert(sample.voltage_uv==4332153&&sample.current_out_ua==1116&&sample.net_out_uah==51);
 assert(sample.saved_ocv_uv==4331786&&sample.saved_temperature_decic==240&&sample.temperature_millic==25722);
 assert(sample.charge_in_raw==32067&&sample.charge_out_raw==129012&&sample.gauge_flags==43);cases++;
 for(fail_call=1;fail_call<=14;fail_call++) {
  calls=adc_calls=0;memset(&sample,0x6d,sizeof(sample));struct lya_battery_sample before=sample;
  assert(lya_battery_coul_read(&coul,&sample)==-EIO&&calls==fail_call);
  assert(!memcmp(&sample,&before,sizeof(sample)));cases++;
 }
 fail_call=0;
 for(change_call=11;change_call<=14;change_call++) {
  calls=adc_calls=0;memset(&sample,0x6d,sizeof(sample));struct lya_battery_sample before=sample;
  assert(lya_battery_coul_read(&coul,&sample)==-EAGAIN&&calls==change_call);
  assert(!memcmp(&sample,&before,sizeof(sample)));cases++;
 }
 change_call=0;
 for(unsigned int fault=0;fault<8;fault++) {
  memcpy(values,baseline,sizeof(values));adc_raw=1438;adc_error=0;
  if(fault==0)values[2]=11;
  if(fault==1)values[1]=32767;
  if(fault==2)values[0]=0;
  if(fault==3)values[8]=0x800000;
  if(fault==4)values[9]=0x7fffff;
  if(fault==5)adc_error=-ETIMEDOUT;
  if(fault==6)adc_raw=0;
  if(fault==7)values[8]=0;
  calls=adc_calls=0;memset(&sample,0x6d,sizeof(sample));struct lya_battery_sample before=sample;
  int ret=lya_battery_coul_read(&coul,&sample);
  assert(ret==(fault==0?-ENODATA:fault==5?-ETIMEDOUT:-ERANGE));
  assert(!memcmp(&sample,&before,sizeof(sample)));cases++;
 }
 calls=0;assert(lya_battery_coul_read(NULL,&sample)==-EINVAL&&calls==0);cases++;
 assert(lya_battery_coul_read(&coul,NULL)==-EINVAL&&calls==0);cases++;
 coul.adc=NULL;assert(lya_battery_coul_read(&coul,&sample)==-EINVAL&&calls==0);cases++;
 struct lya_hi6523 charger={0};u8 chip=0xaa,status[2]={0xbb,0xcc};
 assert(lya_battery_charger_read(&charger,&chip,status)==0&&chip==2&&status[0]==128&&status[1]==3&&!charger.mutex.held);charger_cases++;
 charger_error=-EIO;chip=0xaa;status[0]=0xbb;status[1]=0xcc;
 assert(lya_battery_charger_read(&charger,&chip,status)==-EIO&&!charger.mutex.held);
 assert(chip==0xaa&&status[0]==0xbb&&status[1]==0xcc);charger_cases++;
 charger_calls=0;
 assert(lya_battery_charger_read(NULL,&chip,status)==-EINVAL);charger_cases++;
 assert(lya_battery_charger_read(&charger,NULL,status)==-EINVAL);charger_cases++;
 assert(lya_battery_charger_read(&charger,&chip,NULL)==-EINVAL);charger_cases++;
 assert(charger_calls==0&&!charger.mutex.held);
 bool present=false;
 for(vbus_raw=0;vbus_raw<256;vbus_raw++) {
  assert(lya_battery_vbus_read(&coul,&present)==0&&present==!!(vbus_raw&2));
 }
 present=true;vbus_error=-EIO;assert(lya_battery_vbus_read(&coul,&present)==-EIO&&present);
 present=false;assert(lya_battery_vbus_read(&coul,&present)==-EIO&&!present);
 vbus_calls=0;
 assert(lya_battery_vbus_read(NULL,&present)==-EINVAL);
 assert(lya_battery_vbus_read(&coul,NULL)==-EINVAL&&vbus_calls==0);
 printf("COUL_PROVIDER_CASES=%u CHARGER_API_CASES=%u\n",cases,charger_cases);return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    include=WORK/'include/linux';include.mkdir(parents=True,exist_ok=True)
    (include/'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef long long s64;typedef unsigned long long u64;typedef uint32_t u32;typedef int32_t s32;typedef uint16_t u16;typedef int16_t s16;typedef uint8_t u8;\n')
    (include/'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n#define EIO 5\n#define EAGAIN 11\n#define ENODATA 61\n#define ETIMEDOUT 110\n')
    (include/'math64.h').write_text('#pragma once\n#include <linux/types.h>\nstatic inline s64 div_s64(s64 a,int b){return a/b;}\n')
    coul=FILES/'lya-battery-coul-provider.inc';charger=FILES/'lya-battery-charger-provider.inc'
    fixture=ROOT/'reports/kernel-ack-keymint-test-v38-device.json';device=json.loads(fixture.read_text())
    frame=device['charger_samples'][0]
    assert [frame[k] for k in ('voltage_uv','current_out_ua','net_out_uah','saved_ocv_uv','saved_ocv_temp_decic','ntc_millic')]==[4332153,1116,51,4331786,240,25722]
    for path,info in device['evidence'].items():
        if path.endswith('charger-battery-samples.txt'):assert sha(ROOT/path)==info['sha256']
    text=STUBS+function(coul.read_text(),'lya_battery_vbus_read')+function(coul.read_text(),'lya_battery_coul_read')+function(charger.read_text(),'lya_battery_charger_read')+MAIN
    source=WORK/'test.c';source.write_text(text)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-sign-compare','-I'+str(include.parent),
             '-I'+str(FILES),'-fsanitize=address,undefined','-fno-sanitize-recover=undefined',
             '-fno-omit-frame-pointer','-g',str(source),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'test')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='COUL_PROVIDER_CASES=30 CHARGER_API_CASES=5'
    inputs=[Path(__file__).resolve(),ROOT/'scripts/import_lya_battery_lookup.py',
            coul,charger,FILES/'lya-battery-providers.h',FILES/'lya-coul-v700.h',FILES/'lya-battery-ntc.h',fixture]
    live_dt=ROOT/'work/touch-battery-reference/live.dtb'
    nodes=fdt_nodes(live_dt.read_bytes())
    assert nodes['/spmi@FFF24000/pmic@0']['hisilicon,hisi-pmic-vbus']==struct.pack('>II',6,1)
    modern=ROOT/'work/reference/huawei-lya-harmony4'
    register_manifest=modern/'battery-register-selected-manifest.json'
    inventory=json.loads(register_manifest.read_text())
    key='Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/pmic_interface.h'
    newer=modern/'selected'/key
    assert sha(newer)==inventory[key]['sha256']
    older=ROOT/'work/kernel/source/drivers/hisi/ap/platform/kirin980/pmic_interface.h'
    for header in (newer,older):
        text=header.read_text()
        addresses=re.findall(r'#define PMIC_STATUS0_ADDR\(base\).*?\(0x([0-9a-fA-F]+)',text)
        assert addresses and all(int(x,16)==6 for x in addresses)
        assert re.search(r'#define PMIC_STATUS0_st_vbus_det_insert_d20m_START\s+\(1\)',text)
    inputs.extend((live_dt,newer,older,register_manifest,ROOT/'scripts/collect_lya_usb_reference.py'))
    report={'status':'coherent_shared_provider_reads_error_paths_and_output_atomicity_passed',
            'hardware_tested':False,'coul_provider_cases':30,'charger_api_cases':5,
            'vbus_cases':260,'vbus_register':6,'vbus_bit':1,
            'vbus_matches_installed_dt_and_both_huawei_headers':True,
            'captured_v38_fixture_used':True,'command':command,'stdout':result.stdout,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-battery-provider-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':
    main()
