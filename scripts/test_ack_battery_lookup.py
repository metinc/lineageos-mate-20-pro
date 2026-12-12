#!/usr/bin/env python3
"""Check imported OCV/FCC lookups against the actual Huawei implementation."""
import hashlib
import json
from pathlib import Path
import subprocess

from ack_compile_object import compile_object
from import_lya_battery_lookup import ROOT, SOURCE, BASE, NAMES, function, render
from lya_battery_profiles import profiles, c_initializer

WORK=ROOT/'work/touch-battery-port/model'
HEADER=ROOT/'device/huawei/lya/ack/battery/lya-battery-lookup.h'

MAIN=r'''
int main(void) {
 unsigned int ocv_cases=0,fcc_cases=0,rejections=0,remaining_cases=0;
 const int ages[]={0,52,99,100,9999,10000,50000,149999,150000,999999};
 for(unsigned int p=0;p<4;p++) {
  struct battery_data data={.pc_temp_ocv_lut=&models[p],.pc_sf_lut=&pc_scale,
                           .fcc_temp_lut=&temperatures[p],.fcc_sf_lut=&aging[p]};
  for(int t=-400;t<=850;t+=10) {
   for(int mv=2500;mv<=5000;mv++) {
    int expected=interpolate_pc(&models[p],t,mv),actual=-123;
    assert(lya_battery_ocv_permille(&models[p],t,mv*1000,&actual)==0&&actual==expected);
    ocv_cases++;
   }
   for(unsigned int a=0;a<sizeof(ages)/sizeof(ages[0]);a++) {
    int actual=-123;
    struct smartstar_coul_device reference={.batt_data=&data,.batt_temp=t,.batt_chargecycles=ages[a]};
    assert(lya_battery_full_uah(&temperatures[p],&aging[p],t,ages[a],&actual)==0);
    assert(actual==calculate_fcc_uah(&reference));fcc_cases++;
   }
  }
  const int extra_temp[]={-399,-101,-99,-9,9,249,251,1250};
  const int extra_uv[]={2500000,3199999,3500999,4099999,4331984,4368000,5000000};
  for(unsigned int t=0;t<8;t++)for(unsigned int v=0;v<7;v++) {
   int actual=-123;
   assert(lya_battery_ocv_permille(&models[p],extra_temp[t],extra_uv[v],&actual)==0);
   assert(actual==interpolate_pc(&models[p],extra_temp[t],extra_uv[v]/1000));ocv_cases++;
  }
  const int counters[]={-1000000,-50,0,99,1000000,4500000};
  for(unsigned int t=0;t<8;t++)for(unsigned int v=0;v<7;v++)for(unsigned int c=0;c<6;c++) {
   int live=extra_temp[(t+3)%8];struct lya_battery_charge_estimate actual;
   assert(lya_battery_remaining_charge(&models[p],&temperatures[p],&aging[p],
          extra_temp[t],extra_uv[v],live,52,counters[c],&actual)==0);
   struct smartstar_coul_device device={.batt_data=&data,.batt_ocv=extra_uv[v],
        .batt_ocv_temp=extra_temp[t],.batt_chargecycles=52,.batt_temp=live};
   int expected_fcc=calculate_fcc_uah(&device);
   int expected_pc=interpolate_pc(&models[p],extra_temp[t],extra_uv[v]/1000);
   assert(actual.nominal_fcc_uah==expected_fcc&&actual.ocv_permille==expected_pc);
   assert(actual.remaining_uah==calc_rm_chg_uah(&device,expected_fcc)-counters[c]);remaining_cases++;
  }
 }
 for(unsigned int fault=0;fault<14;fault++) {
  struct lya_battery_ocv_lut bad=models[0];int value=123;
  if(fault==0)bad.rows=0;
  if(fault==1)bad.rows=30;
  if(fault==2)bad.cols=1;
  if(fault==3)bad.cols=7;
  if(fault==4)bad.temp[1]=bad.temp[0];
  if(fault==5)bad.temp[0]=-41;
  if(fault==6)bad.temp[5]=126;
  if(fault==7)bad.percent[0]=99;
  if(fault==8)bad.percent[28]=1;
  if(fault==9)bad.percent[2]=bad.percent[1];
  if(fault==10)bad.ocv[0][0]=0;
  if(fault==11)bad.ocv[0][0]=5001;
  if(fault==12)bad.ocv[2][3]=bad.ocv[1][3];
  if(fault==13)bad.percent[27]=-1;
  assert(lya_battery_ocv_permille(&bad,250,4000000,&value)==-EINVAL&&value==123);rejections++;
 }
 const int bad_temp[]={-401,1251,-2147483647,2147483647};
 const int bad_volt[]={2499999,5000001,-2147483647,2147483647};
 int value=123;
 for(unsigned int i=0;i<4;i++) {
  assert(lya_battery_ocv_permille(&models[0],bad_temp[i],4000000,&value)==-ERANGE&&value==123);rejections++;
  assert(lya_battery_ocv_permille(&models[0],250,bad_volt[i],&value)==-ERANGE&&value==123);rejections++;
 }
 assert(lya_battery_ocv_permille(NULL,250,4000000,&value)==-EINVAL&&value==123);rejections++;
 assert(lya_battery_ocv_permille(&models[0],250,4000000,NULL)==-EINVAL);rejections++;
 for(unsigned int fault=0;fault<9;fault++) {
  struct lya_battery_fcc_lut temp=temperatures[0],age=aging[0];
  if(fault==0)temp.cols=12;
  if(fault==1)temp.cols=0;
  if(fault==2)temp.x[1]=temp.x[0];
  if(fault==3)temp.y[0]=0;
  if(fault==4)temp.y[0]=10001;
  if(fault==5)age.y[0]=101;
  if(fault==6)age.y[0]=0;
  if(fault==7)age.x[1]=-1;
  if(fault==8)age.cols=1;
  assert(lya_battery_full_uah(&temp,&age,250,52,&value)==-EINVAL&&value==123);rejections++;
 }
 assert(lya_battery_full_uah(NULL,&aging[0],250,52,&value)==-EINVAL&&value==123);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],NULL,250,52,&value)==-EINVAL&&value==123);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],&aging[0],250,52,NULL)==-EINVAL);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],&aging[0],250,-1,&value)==-ERANGE&&value==123);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],&aging[0],250,100000001,&value)==-ERANGE&&value==123);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],&aging[0],-401,52,&value)==-ERANGE&&value==123);rejections++;
 assert(lya_battery_full_uah(&temperatures[0],&aging[0],1251,52,&value)==-ERANGE&&value==123);rejections++;
 struct lya_battery_charge_estimate preserved={123,456,789},copy=preserved;
 assert(lya_battery_remaining_charge(&models[0],&temperatures[0],&aging[0],260,4331984,280,52,-2147483647-1,&preserved)==-ERANGE);
 assert(preserved.ocv_permille==copy.ocv_permille&&preserved.nominal_fcc_uah==copy.nominal_fcc_uah&&preserved.remaining_uah==copy.remaining_uah);rejections++;
 assert(lya_battery_remaining_charge(&models[0],&temperatures[0],&aging[0],260,4331984,280,52,0,NULL)==-EINVAL);rejections++;
 printf("OCV_CASES=%u FCC_CASES=%u REMAINING_CASES=%u INVALID_CASES=%u\n",ocv_cases,fcc_cases,remaining_cases,rejections);
 for(unsigned int p=0;p<4;p++) {
  int pc,fcc;assert(lya_battery_ocv_permille(&models[p],260,4331984,&pc)==0);
  assert(lya_battery_full_uah(&temperatures[p],&aging[p],280,52,&fcc)==0);
  printf("MODEL%u PC=%d FCC_UAH=%d RM_UAH=%d\n",p,pc,fcc,(fcc/1000)*pc);
 }
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    assert HEADER.read_text()==render(),'Maintained lookup differs from pinned, reproducible import'
    models=profiles()
    def array(values):return '{'+','.join(map(str,values))+'}'
    def lut(xs,ys):return '{.cols='+str(len(xs))+',.x='+array(xs)+',.y='+array(ys)+'}'
    data='static const struct lya_battery_ocv_lut models[]={'+','.join(c_initializer(p) for p in models)+'};\n'
    data+='static const struct lya_battery_fcc_lut temperatures[]={'+','.join(lut(p['temperature_c'],p['fcc_mah']) for p in models)+'};\n'
    data+='static const struct lya_battery_fcc_lut aging[]={'+','.join(lut(p['age_cycles'],p['age_percent']) for p in models)+'};\n'
    (WORK/'model-data.h').write_text(data)
    includes=WORK/'include/linux';includes.mkdir(parents=True,exist_ok=True)
    (includes/'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n')
    (includes/'minmax.h').write_text('#define clamp_val(x,lo,hi) ((x)<(lo)?(lo):(x)>(hi)?(hi):(x))\n')
    (includes/'stddef.h').write_text('#include <stddef.h>\n')
    (includes/'types.h').write_text('typedef long long s64;\n')
    preamble='''#include <assert.h>
#include <stdio.h>
#include "lya-battery-lookup.h"
#include "model-data.h"
#define pc_temp_ocv_lut lya_battery_ocv_lut
#define single_row_lut lya_battery_fcc_lut
#define sf_lut lya_battery_sf_lut
#define TENTH 10
#define PERCENT 100
#define PERMILLAGE 1000
#define SOC_FULL 100
#define DEFAULT_SCALING_FACTOR 100
#define PC_UPPER_LIMIT 1000
#define PC_LOWER_LIMIT 0
#define coul_core_info(...) ((void)0)
#define coul_core_err(...) ((void)0)
struct battery_data {const struct pc_temp_ocv_lut *pc_temp_ocv_lut;const struct sf_lut *pc_sf_lut;
 const struct single_row_lut *fcc_temp_lut,*fcc_sf_lut;};
struct smartstar_coul_device {struct battery_data *batt_data;int batt_ocv,batt_ocv_temp,batt_chargecycles,batt_temp;
 const struct single_row_lut *adjusted_fcc_temp_lut;};
/* All four actual DT models have a single 100% PC scaling factor. */
static const struct sf_lut pc_scale={.rows=1,.cols=1,.percent={100},.sf={{100}}};
'''
    reference='\n'.join(function(SOURCE.read_text(),name) for name in NAMES)
    reference+='\n'+'\n'.join(function(SOURCE.read_text(),name) for name in
                               ('calculate_pc',
                                'interpolate_fcc','interpolate_scalingfactor_fcc',
                                'interpolate_fcc_adjusted','calculate_fcc_uah'))
    core=SOURCE.with_name('coul_core.c')
    known=json.loads((BASE/'coul-selected-manifest.json').read_text())
    assert known[str(core.relative_to(BASE/'selected'))]['sha256']==sha(core)
    reference+='\n'+function(core.read_text(),'calc_rm_chg_uah')
    src=WORK/'lookup-test.c';src.write_text(preamble+reference+MAIN)
    command=['cc','-std=gnu11','-O1','-Wall','-Wextra','-Werror','-I'+str(includes.parent),
             '-I'+str(HEADER.parent),'-fsanitize=address,undefined','-fno-omit-frame-pointer',
             '-g',str(src),'-o',str(WORK/'lookup-test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'lookup-test')],capture_output=True,text=True,check=True)
    assert result.stdout.splitlines()[0]=='OCV_CASES=1260728 FCC_CASES=5040 REMAINING_CASES=1344 INVALID_CASES=42'
    # Compile the complete maintained header under the real ACK ARM64 headers.
    arm=WORK/'lookup-arm64.c'
    arm.write_text('#include "'+str(HEADER)+'"\n'
        'int lya_lookup_arm64_check(const struct lya_battery_ocv_lut *p,int t,int v,int *out);\n'
        'int lya_lookup_arm64_check(const struct lya_battery_ocv_lut *p,int t,int v,int *out) {return lya_battery_ocv_permille(p,t,v,out);}\n'
        'int lya_fcc_arm64_check(const struct lya_battery_fcc_lut *t,const struct lya_battery_fcc_lut *a,int temp,int cycles,int *out);\n'
        'int lya_fcc_arm64_check(const struct lya_battery_fcc_lut *t,const struct lya_battery_fcc_lut *a,int temp,int cycles,int *out) {return lya_battery_full_uah(t,a,temp,cycles,out);}\n'
        'int lya_remaining_arm64_check(const struct lya_battery_ocv_lut *p,const struct lya_battery_fcc_lut *t,const struct lya_battery_fcc_lut *a,int st,int sv,int lt,int cycles,int cc,struct lya_battery_charge_estimate *out);\n'
        'int lya_remaining_arm64_check(const struct lya_battery_ocv_lut *p,const struct lya_battery_fcc_lut *t,const struct lya_battery_fcc_lut *a,int st,int sv,int lt,int cycles,int cc,struct lya_battery_charge_estimate *out) {return lya_battery_remaining_charge(p,t,a,st,sv,lt,cycles,cc,out);}\n')
    compiled=compile_object(arm,WORK/'lookup-arm64.o','drivers/soc/hisilicon')
    inputs=[Path(__file__).resolve(),ROOT/'scripts/import_lya_battery_lookup.py',
            ROOT/'scripts/lya_battery_profiles.py',ROOT/'scripts/collect_lya_usb_reference.py',
            ROOT/'scripts/ack_compile_object.py',HEADER,SOURCE,core,BASE/'coul-selected-manifest.json',
            ROOT/'work/touch-battery-reference/live.dtb']
    report={'status':'ocv_and_nominal_fcc_match_pinned_modern_huawei_on_all_four_actual_lya_tables',
            'hardware_tested':False,'android_battery_capacity_supported':False,
            'ocv_cases':1260728,'fcc_cases':5040,'remaining_charge_cases':1344,'invalid_cases':42,
            'invalid_model_or_measurement_preserves_output_and_returns_error':True,
            'command':command,'stdout':result.stdout,'arm64_compile':compiled,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-battery-lookup-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout)


if __name__=='__main__':
    main()
