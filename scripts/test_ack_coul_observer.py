#!/usr/bin/env python3
"""Test V700 conversions against official Huawei code and torn-read handling."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from ack_compile_object import compile_object
from test_ack_rmi_hwlock import function

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/battery'
MODERN = ROOT / 'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel'
WORK = ROOT / 'work/touch-battery-port/coul-observer'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


STUBS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-coul-v700.h"
#define CONFIG_COUL_PMIC6X21V700 1
#define DEFAULT_V_OFF_A 1000000
#define DEFAULT_V_OFF_B 0
#define DEFAULT_C_OFF_A 1000000
#define DEFAULT_C_OFF_B 0
#define COUL_BIT_MASK 0x800000
#define COUL_NEG_EXPAND 0xff000000
#define COUL_HARDWARE_DBG(...) ((void)0)
static struct lya_coul_calibration calibration;
static int g_r_coul_mohm;
static void get_coul_cali_params(int *va,int *vb,int *ca,int *cb)
{if(va)*va=calibration.v_gain;if(vb)*vb=calibration.v_offset;if(ca)*ca=calibration.c_gain;if(cb)*cb=calibration.c_offset;}
struct spmi_device {int unused;};
static unsigned int calls,mode;
static int spmi_ext_register_readl(struct spmi_device *pmic,u16 address,u8 *buf,size_t length)
{
 assert(pmic);assert(lya_coul_read_allowed(address,length));
 calls++;
 if((mode==3&&calls==1)||(mode==4&&calls==2))return -EIO;
 for(size_t i=0;i<length;i++)buf[i]=0x12+i;
 if(mode==1||(mode==2&&calls<=2))buf[0]+=calls%2;
 return 0;
}
'''

MAIN = r'''
int main(void) {
 unsigned int conversions=0,reads=0;u32 random=0x12345678;
 const struct lya_coul_calibration sets[]={
  {1000000,0,1000000,0,2}, {1001609,-16798,980200,0,2},
  {999243,2450,1010000,-1300,3}};
 for(unsigned int set=0;set<sizeof(sets)/sizeof(sets[0]);set++) {
  calibration=sets[set];g_r_coul_mohm=calibration.sense_milliohm;
  for(unsigned int i=0;i<5000;i++) {
   random=random*1664525U+1013904223U;u32 code=random&0xffffff;
   if(code==0x800000)continue;
   for(int current=0;current<2;current++) {
    int value=0;assert(lya_coul_v700_convert(code,&calibration,current,&value)==0);
    int expected=current?coul_hardware_convert_regval2ua(code):coul_hardware_convert_regval2uv(code);
    assert(value==expected);conversions++;
   }
  }
  int unchanged=123;
  assert(lya_coul_v700_convert(0x800000,&calibration,false,&unchanged)==-ERANGE&&unchanged==123);
  assert(lya_coul_v700_convert(0x1000000,&calibration,true,&unchanged)==-EINVAL&&unchanged==123);
 }
 for(unsigned int i=0;i<5;i++) {
  struct lya_coul_calibration bad=calibration;
  if(i==0)bad.sense_milliohm=0;
  if(i==1)bad.v_gain=0;
  if(i==2)bad.c_gain=3000000;
  if(i==3)bad.v_offset=2000000;
  if(i==4)bad.c_offset=-2000000;
  int value=999;assert(lya_coul_v700_convert(1,&bad,true,&value)==-EINVAL&&value==999);
 }
 struct spmi_device pmic;
 const unsigned int regs[][2]={{0x4034,3},{0x4037,3},{0x400d,5},{0x4012,5},{0x2fc,1},
  {0x4017,4},{0x401b,4},{0x2f8,2},{0x2fa,2},{0x2f7,1},{0x2fd,1},{0x006,1}};
 for(unsigned int r=0;r<sizeof(regs)/sizeof(regs[0]);r++)for(mode=0;mode<5;mode++) {
  u64 value=0xdeadbeef,expected=0;calls=0;
  int ret=lya_coul_read(&pmic,regs[r][0],regs[r][1],&value);
  if(mode==0||mode==2) {
   for(unsigned int i=0;i<regs[r][1];i++)expected|=(u64)(0x12+i)<<(8*i);
   assert(ret==0&&value==expected&&calls==(mode==0?2:4));
  } else if(mode==1)assert(ret==-EAGAIN&&value==0xdeadbeef&&calls==6);
  else assert(ret==-EIO&&value==0xdeadbeef&&calls==(mode==3?1:2));
  reads++;
 }
 for(unsigned int address=0;address<0x4100;address++) {
  if(lya_coul_read_allowed(address,3))continue;
  u64 value=0xdead;calls=0;
  assert(lya_coul_read(&pmic,address,3,&value)==-EINVAL&&calls==0&&value==0xdead);
 }
 printf("COUL_REFERENCE_CONVERSIONS=%u COUL_READ_CASES=%u\n",conversions,reads);return 0;
}
'''


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    includes = WORK / 'include/linux'; includes.mkdir(parents=True, exist_ok=True)
    (includes / 'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t u8;typedef uint16_t u16;typedef int16_t s16;typedef uint32_t u32;typedef int32_t s32;typedef uint64_t u64;typedef int64_t s64;\n')
    (includes / 'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n#define EIO 5\n#define EAGAIN 11\n')
    (includes / 'math64.h').write_text('#pragma once\n#include <linux/types.h>\nstatic inline s64 div_s64(s64 a,s32 b){return a/b;}\n')
    header = FILES / 'lya-coul-v700.h'; driver = FILES / 'lya-coul-observe.c'
    shutil.copyfile(header, WORK / header.name)
    reference = MODERN / 'drivers/power/hisi/coul/pmic6xxx/pmic6xxx_coul.c'
    register_header = MODERN / 'drivers/hisi/ap/platform/kirin980/pmic_interface.h'
    constants = MODERN / 'drivers/power/hisi/coul/pmic6xxx/pmic6xxx_coul.h'
    const_text = constants.read_text()
    assert re.search(r'#define COUL_BIT_MASK\s+0x800000\b', const_text)
    assert re.search(r'#define COUL_NEG_EXPAND\s+0xff000000\b', const_text)
    pmic_text = register_header.read_text()
    for name, expected in (('CURRENT_0',0x4034),('V_OUT_0',0x4037),('CL_IN0',0x4012),('CL_OUT0',0x400d),('HRST_REG6',0x2fc),
                           ('CHG_TIMER0',0x4017),('LOAD_TIMER0',0x401b),('HRST_REG2',0x2f8),
                           ('HRST_REG4',0x2fa),('HRST_REG1',0x2f7),('HRST_REG7',0x2fd)):
        found = re.findall(r'#define PMIC_' + name + r'_ADDR\(base\)\s+\(\(base\)\s*\+\s*\(0x([0-9a-fA-F]+)',pmic_text)
        assert found and all(int(value,16)==expected for value in found), (name,found)
    # Validate selected files against the archive extraction inventory.
    base = MODERN.parents[2]
    manifests = [json.loads((base / name).read_text()) for name in ('coul-selected-manifest.json','battery-register-selected-manifest.json')]
    for path in (reference, register_header, constants):
        key = str(path.relative_to(base / 'selected'))
        assert any(key in manifest and manifest[key]['sha256']==sha(path) for manifest in manifests), key
    refs = '\n'.join(function(reference.read_text(), name) for name in
                     ('coul_hardware_convert_regval2uv','coul_hardware_convert_regval2ua'))
    functions = '\n'.join(function(driver.read_text(), name) for name in ('lya_coul_read_allowed','lya_coul_read'))
    assert 'spmi_ext_register_writel' not in driver.read_text()
    test = WORK / 'test.c'; test.write_text('static _Bool lya_coul_read_allowed(unsigned short, __SIZE_TYPE__);\n'+STUBS + refs + functions + MAIN)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare',
               '-I'+str(WORK/'include'), '-I'+str(WORK), '-fsanitize=address,undefined',
               '-fno-omit-frame-pointer', '-g', str(test), '-o', str(WORK/'test')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK/'test')], text=True, capture_output=True, check=True)
    assert result.stdout.strip()=='COUL_REFERENCE_CONVERSIONS=30000 COUL_READ_CASES=60'
    configuration=ROOT/'work/lya-wifi-private-build/.config'
    compiled = compile_object(driver, WORK / 'lya-coul-observe.o', 'drivers/soc/hisilicon', configuration=configuration)
    inputs = [Path(__file__).resolve(), ROOT/'scripts/ack_compile_object.py', ROOT/'scripts/test_ack_rmi_hwlock.py',
              header, driver, reference, register_header, constants, configuration]
    report = {'status':'v700_conversions_match_official_huawei_and_read_only_observer_host_checks_passed',
              'hardware_tested':False,'kernel_link_tested':False,'included_in_v33':False,
              'conversion_cases':30000,'read_cases':60,'all_other_three_byte_addresses_rejected':True,
              'full_scale_code_rejected_instead_of_false_zero':True,'power_supply_registered':False,
              'soc_temperature_charging_status_implemented':False,'command':command,'stdout':result.stdout,
              'arm64_compile':compiled,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-coul-observer-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':
    main()
