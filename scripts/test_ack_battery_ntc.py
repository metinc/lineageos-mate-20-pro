#!/usr/bin/env python3
"""Exhaust the battery ADC range against the actual official Huawei converter."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

from collect_lya_usb_reference import fdt_nodes
from test_ack_rmi_hwlock import function

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(text, name):
    body=re.search(r'\b'+name+r'\[\]\[2\]\s*=\s*{(.*?)};',text,re.S).group(1)
    return [tuple(map(int,p)) for p in re.findall(r'{\s*(-?\d+)\s*,\s*(\d+)\s*}',body)]


def main():
    work=ROOT/'work/touch-battery-port/ntc';work.mkdir(parents=True,exist_ok=True)
    modern=ROOT/'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/power/hisi/coul/coul_temp.c'
    old=ROOT/'work/kernel-screen-log/kernel/source/drivers/power/hisi/coul/hisi_coul_core.c'
    header=ROOT/'device/huawei/lya/ack/battery/lya-battery-ntc.h'
    dt=ROOT/'work/touch-battery-reference/live.dtb'
    manifest_path=ROOT/'work/reference/huawei-lya-harmony4/coul-selected-manifest.json'
    manifest=json.loads(manifest_path.read_text())
    key='Code_Opensource/kernel/drivers/power/hisi/coul/coul_temp.c'
    assert manifest[key]['sha256']==sha(modern)
    nodes=fdt_nodes(dt.read_bytes());assert 'ntc_table' not in nodes['/coul_core']
    assert struct.unpack('>I',nodes['/coul_core']['adc_batt_temp'])==(10,)
    points=table(modern.read_text(),'g_t_v_table')
    assert points==table(old.read_text(errors='replace'),'T_V_TABLE')
    assert table(header.read_text(),'lya_battery_ntc')==points[1:-1]
    assert len(points)==32
    reference='static int g_t_v_table[][2] = '+re.search(r'g_t_v_table\[\]\[2\]\s*=\s*({.*?});',modern.read_text(),re.S).group(1)+';\n'
    reference+=function(modern.read_text(),'adc_to_temp_permille')
    code='''#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
typedef int64_t s64;
static inline s64 div_s64(s64 v,int d){return v/d;}
#define T_V_ARRAY_LENGTH 31
#define PERMILLAGE 1000
'''
    # Include the actual maintained function/table, substituting kernel headers
    # only. Never duplicate the converter logic in a model of itself.
    actual=re.sub(r'^#include <linux/[^>]+>\n','',header.read_text(),flags=re.M)
    code+=actual+reference+'''
int main(void){
 unsigned int valid=0,invalid=0;
 for(int adc=0;adc<=4095;adc++){
  int value=123456789,ret=lya_battery_ntc_millic(adc,&value);
  if(adc<110||adc>3764){assert(ret==-ERANGE&&value==123456789);invalid++;}
  else{assert(ret==0&&value==adc_to_temp_permille(adc));valid++;}
 }
 int value=12;assert(lya_battery_ntc_millic(-1,&value)==-ERANGE&&value==12);
 assert(lya_battery_ntc_millic(65536,&value)==-ERANGE&&value==12);
 printf("NTC_VALID=%u NTC_REJECTED=%u\\n",valid,invalid+2);return 0;
}
'''
    src=work/'test.c';src.write_text(code)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(src),'-o',str(work/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(work/'test')],text=True,capture_output=True,check=True)
    assert result.stdout.strip()=='NTC_VALID=3655 NTC_REJECTED=443'
    report={'status':'all_12_bit_adc_codes_checked_against_actual_modern_huawei_function',
            'hardware_tested':False,'included_in_v35':False,'temperature_ipc_implemented':False,
            'charge_current_compensation_implemented':False,
            'valid_adc_codes':3655,'invalid_codes_rejected':443,
            'default_table_matches_old_and_modern_sources':True,'reference_dt_has_no_ntc_override':True,
            'invalid_measurements_not_replaced_with_25_celsius':True,
            'command':command,'stdout':result.stdout,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in (Path(__file__).resolve(),modern,old,header,dt,manifest_path,ROOT/'scripts/test_ack_rmi_hwlock.py')}}
    (ROOT/'reports/kernel-ack-battery-ntc-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':
    main()
