#!/usr/bin/env python3
"""Check load reserve and its state machine against the actual Huawei source."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from ack_compile_object import compile_object
from import_lya_battery_lookup import ROOT, BASE, SOURCE, NAMES, function, render
from lya_battery_profiles import profiles, c_initializer, c_resistance_initializer

WORK=ROOT/'work/touch-battery-port/load'
FILES=ROOT/'device/huawei/lya/ack/battery'

PREAMBLE=r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lya-battery-load.h"
#include "model-data.h"
#define pc_temp_ocv_lut lya_battery_ocv_lut
#define single_row_lut lya_battery_fcc_lut
#define sf_lut lya_battery_sf_lut
#define PC_UPPER_LIMIT 1000
#define PC_LOWER_LIMIT 0
#define DEFAULT_SCALING_FACTOR 100
#define SOC_ZERO 0
#define SOC_TENTH 10
#define SOC_TWENTY 20
#define STATUS_RUNNING 1
#define DIV_ROUND_CLOSEST(x,d) (((x)+(d)/2)/(d))
#define coul_core_info(...) ((void)0)
#define coul_core_err(...) ((void)0)
struct battery_data {
 const struct pc_temp_ocv_lut *pc_temp_ocv_lut;
 const struct sf_lut *pc_sf_lut,*rbatt_sf_lut;
 int default_rbatt_mohm,delta_rbatt_mohm;
};
struct smartstar_coul_device {
 struct battery_data *batt_data;
 int batt_temp,batt_chargecycles,batt_soc,batt_uuc;
 int rbatt_ratio,last_fifo_iavg_ma,low_temp_opt_flag,soc_limit_flag,prev_pc_unusable,uuc_zero_vol;
 int ntc_compensation_is;
 struct {int ntc_compensation_ichg,ntc_compensation_value;} ntc_temp_compensation_para[8];
 struct temp_ops *coul_dev_ops;
};
enum battery_temp_user {USER_COUL};
static int raw_temperature,current_ua_for_temperature;
struct temp_ops {int (*get_battery_current_ua)(void);};
static int reference_temperature_current(void){return current_ua_for_temperature;}
static int coul_battery_temperature_tenth_degree(enum battery_temp_user user){(void)user;return raw_temperature/100;}
static const struct sf_lut pc_scale={.rows=1,.cols=1,.percent={100},.sf={{100}}};
'''

MAIN=r'''
int main(int argc,char **argv) {
 assert(argc==2);int p=atoi(argv[1]);assert(p>=0&&p<4);
 unsigned int rbatt_cases=0,cutoff_cases=0,timeline_cases=0,rejected=0,capacity_cases=0,extreme_cases=0,temperature_cases=0;
 struct battery_data data={&ocvs[p],&pc_scale,&resistances[p],defaults[p],0};
 struct smartstar_coul_device device={.batt_data=&data,.uuc_zero_vol=3200,.soc_limit_flag=STATUS_RUNNING,.prev_pc_unusable=-EINVAL};
 struct lya_battery_load_model model={&ocvs[p],&resistances[p],defaults[p],0,3200};
 assert(lya_battery_load_model_valid(&model));
 const int currents[]={0,250,500,1000,2000,4000};
 for(int t=-200;t<=600;t+=10) {
  device.batt_temp=t;
  for(int percent=0;percent<=100;percent++) {
   assert(lya_battery_load_rbatt(&model,t,percent)==get_rbatt(&device,percent,t));rbatt_cases++;
  }
  for(unsigned int j=0;j<6;j++) {
   int expected=calc_uuc(&device,get_zero_cap_vol(&device),100,currents[j]),actual=-123;
   assert(lya_battery_load_pc(&model,t,currents[j],100,&actual)==0);
   if(actual!=expected)fprintf(stderr,"MISMATCH profile=%d temp=%d current=%d actual=%d vendor=%d\n",p,t,currents[j],actual,expected);
   assert(actual==expected);cutoff_cases++;
  }
 }
 struct lya_battery_load_state state={0};
 const int temperatures[]={-200,-150,-100,-50,0,50,250,450,600};
 const int current_ua[]={-1500000,-500,-1,0,5000,250000,1000000,3500000};
 for(unsigned int i=0;i<180;i++) {
  int t=temperatures[(i/4)%9],ua=current_ua[(i*7)%8],soc=(i%3)*40,fcc=4073000-i*1000;
  device.batt_temp=t;device.batt_soc=soc;
  int expected=calculate_unusable_charge_uah(&device,fcc,ua);
  struct lya_battery_load_result actual;
  assert(lya_battery_load_update(&model,&state,t,ua,fcc,100,soc,&actual)==0);
  assert(actual.unusable_uah==expected&&state.previous_pc==device.prev_pc_unusable);
  timeline_cases++;
 }
 struct lya_battery_load_state original=state;
 struct temp_ops ops={reference_temperature_current};device.coul_dev_ops=&ops;device.ntc_compensation_is=1;
 device.ntc_temp_compensation_para[0].ntc_compensation_ichg=6000;device.ntc_temp_compensation_para[0].ntc_compensation_value=50;
 device.ntc_temp_compensation_para[1].ntc_compensation_ichg=4000;device.ntc_temp_compensation_para[1].ntc_compensation_value=30;
 device.ntc_temp_compensation_para[2].ntc_compensation_ichg=2000;device.ntc_temp_compensation_para[2].ntc_compensation_value=10;
 const int temp_currents[]={-30000000,-6000001,-6000000,-5999999,-4000000,-2000000,-1999999,-999,0,999,1999999,2000000,4000000,6000000,30000000};
 for(raw_temperature=-40000;raw_temperature<=125000;raw_temperature+=100)
 for(unsigned int c=0;c<15;c++) {
  current_ua_for_temperature=temp_currents[c];int actual=123;
  assert(lya_battery_temperature_decic(raw_temperature,current_ua_for_temperature,&actual)==0);
  assert(actual==coul_ntc_temperature_compensation(&device,USER_COUL));temperature_cases++;
 }
 const int extra_temperatures[]={19999,20000,20001,25985,-99};
 for(unsigned int t=0;t<5;t++)for(unsigned int c=0;c<15;c++) {
  raw_temperature=extra_temperatures[t];current_ua_for_temperature=temp_currents[c];int actual=123;
  assert(lya_battery_temperature_decic(raw_temperature,current_ua_for_temperature,&actual)==0);
  assert(actual==coul_ntc_temperature_compensation(&device,USER_COUL));temperature_cases++;
 }
 const int nominals[]={1000000,3858962,4073000,10000000};
 for(unsigned int n=0;n<4;n++) {
  int nominal=nominals[n];
  const int limits[]={0,nominal,3892410,nominal*97/100,nominal/2,20000000};
  const int unusables[]={0,nominal/100,nominal/10,nominal,nominal+nominal/100};
  const int remaining[]={-1000000,0,nominal/2,nominal,nominal+500000};
  for(unsigned int l=0;l<6;l++)for(unsigned int u=0;u<5;u++)for(unsigned int r=0;r<5;r++)
  for(unsigned int t=0;t<2;t++)for(int delta=-10000;delta<=10000;delta+=10000) {
   struct lya_battery_charge_estimate charge={500,nominal,remaining[r]};
   struct lya_battery_capacity_result result;
   device.batt_fcc=nominal;device.batt_limit_fcc=limits[l];device.soc_at_term=t?100:97;
   struct soc_param_data params={.fcc_uah=nominal,.remaining_charge_uah=remaining[r],
       .unusable_charge_uah=unusables[u],.delta_rc_uah=delta};
   assert(lya_battery_capacity(&charge,unusables[u],limits[l],device.soc_at_term,delta,&result)==0);
   int expected=reference_capacity_fraction(&device,params);
   if(result.percent!=expected)fprintf(stderr,"CAPACITY MISMATCH nominal=%d limit=%d uuc=%d remaining=%d term=%d delta=%d actual=%d expected=%d\n",nominal,limits[l],unusables[u],remaining[r],device.soc_at_term,delta,result.percent,expected);
   assert(result.percent==expected);capacity_cases++;
  }
 }
 for(int t=-400;t<=1250;t+=50)for(int ratio=1;ratio<=1000;ratio+=111) {
  int pc=-123;assert(lya_battery_load_pc(&model,t,30000,ratio,&pc)==0);
  assert(pc>=0&&pc<=1000);extreme_cases++;
 }
 /* Exercise a crossing with a denominator wider than32 bits. */
 struct lya_battery_sf_lut steep=resistances[p];
 for(int row=0;row<steep.rows;row++)for(int col=0;col<steep.cols;col++)steep.sf[row][col]=row?100000:1;
 struct lya_battery_load_model wide=model;wide.resistance=&steep;wide.default_rbatt_milliohm=1000;
 int pc=-123;assert(lya_battery_load_pc(&wide,250,5000,1000,&pc)==0&&pc>=0&&pc<=1000);extreme_cases++;
 for(int sign=0;sign<2;sign++) {
  struct lya_battery_charge_estimate charge={500,4073000,sign?2147483647:-2147483647-1};
  struct lya_battery_capacity_result result;
  assert(lya_battery_capacity(&charge,40730,3892410,97,sign?10000000:-10000000,&result)==0);
  assert(result.percent==(sign?100:0));extreme_cases++;
 }
 for(unsigned int fault=0;fault<17;fault++) {
  struct lya_battery_load_model bad=model;
  struct lya_battery_sf_lut r=resistances[p];bad.resistance=&r;
  if(fault==0)bad.ocv=NULL;
  if(fault==1)bad.resistance=NULL;
  if(fault==2)bad.default_rbatt_milliohm=0;
  if(fault==3)bad.default_rbatt_milliohm=1001;
  if(fault==4)bad.delta_rbatt_milliohm=-1;
  if(fault==5)bad.zero_voltage_mv=2799;
  if(fault==6)r.rows=30;
  if(fault==7)r.cols=1;
  if(fault==8)r.cols=7;
  if(fault==9)r.row_entries[0]=-41;
  if(fault==10)r.row_entries[1]=r.row_entries[0];
  if(fault==11)r.sf[0][0]=0;
  if(fault==12)r.sf[0][0]=100001;
  if(fault==13)r.percent[0]=101;
  if(fault==14)r.percent[2]=r.percent[1];
  if(fault==15)r.percent[27]=-1;
  if(fault==16)r.rows=0;
  struct lya_battery_load_result result,untouched;memset(&result,0x6d,sizeof(result));untouched=result;
  assert(lya_battery_load_update(&bad,&state,250,250000,4073000,100,50,&result)==-EINVAL);
  assert(!memcmp(&state,&original,sizeof(state))&&!memcmp(&result,&untouched,sizeof(result)));rejected++;
 }
 for(unsigned int fault=0;fault<12;fault++) {
  struct lya_battery_load_state bad=state,copy;struct lya_battery_load_result result,untouched;
  int t=250,ua=0,fcc=4073000,ratio=100,soc=50;
  if(fault==0)bad.index=10;
  if(fault==1)bad.count=11;
  if(fault==2)bad.previous_pc=-1;
  if(fault==3){bad.count=0;bad.index=1;}
  if(fault==4)t=-401;
  if(fault==5)t=1251;
  if(fault==6)ua=30000001;
  if(fault==7)ua=-30000001;
  if(fault==8)fcc=99999;
  if(fault==9)ratio=0;
  if(fault==10)ratio=1001;
  if(fault==11)soc=101;
  copy=bad;memset(&result,0x6d,sizeof(result));untouched=result;
  assert(lya_battery_load_update(&model,&bad,t,ua,fcc,ratio,soc,&result)<0);
  assert(!memcmp(&bad,&copy,sizeof(bad))&&!memcmp(&result,&untouched,sizeof(result)));rejected++;
 }
 for(unsigned int fault=0;fault<8;fault++) {
  struct lya_battery_charge_estimate charge={500,4073000,3000000};
  int uuc=40730,limit=3892410,term=97,delta=0;
  if(fault==0)charge.nominal_fcc_uah=0;
  if(fault==1)uuc=-1;
  if(fault==2)uuc=5000000;
  if(fault==3)limit=1;
  if(fault==4)limit=-1;
  if(fault==5)term=0;
  if(fault==6)term=101;
  if(fault==7)delta=10000001;
  struct lya_battery_capacity_result result={123,456};
  assert(lya_battery_capacity(&charge,uuc,limit,term,delta,&result)==-ERANGE);
  assert(result.percent==123&&result.full_uah==456);rejected++;
 }
 int temperature=123;
 assert(lya_battery_temperature_decic(-40001,0,&temperature)==-ERANGE&&temperature==123);rejected++;
 assert(lya_battery_temperature_decic(25000,30000001,&temperature)==-ERANGE&&temperature==123);rejected++;
 assert(lya_battery_temperature_decic(25000,0,NULL)==-EINVAL);rejected++;
 printf("PROFILE=%d RBATT=%u CUTOFF=%u TIMELINE=%u CAPACITY=%u TEMPERATURE=%u EXTREME=%u INVALID=%u\n",p,rbatt_cases,cutoff_cases,timeline_cases,capacity_cases,temperature_cases,extreme_cases,rejected);
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    assert (FILES/'lya-battery-lookup.h').read_text()==render()
    models=profiles()
    data='static const struct lya_battery_ocv_lut ocvs[]={'+','.join(c_initializer(p) for p in models)+'};\n'
    data+='static const struct lya_battery_sf_lut resistances[]={'+','.join(c_resistance_initializer(p) for p in models)+'};\n'
    data+='static const int defaults[]={'+','.join(str(p['default_rbatt_milliohm']) for p in models)+'};\n'
    (WORK/'model-data.h').write_text(data)
    include=WORK/'include/linux';include.mkdir(parents=True,exist_ok=True)
    (include/'types.h').write_text('#pragma once\n#include <stdbool.h>\ntypedef long long s64;\n')
    (include/'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n')
    (include/'stddef.h').write_text('#include <stddef.h>\n')
    (include/'minmax.h').write_text('#define clamp_val(x,lo,hi) ((x)<(lo)?(lo):(x)>(hi)?(hi):(x))\n')
    (include/'math64.h').write_text('#include <linux/types.h>\nstatic inline s64 div_s64(s64 a,int b){return a/b;}\nstatic inline s64 div64_s64(s64 a,s64 b){return a/b;}\n')
    core=SOURCE.with_name('coul_core.c');core_header=core.with_suffix('.h')
    known=json.loads((BASE/'coul-selected-manifest.json').read_text())
    for path in (SOURCE,core,core_header):assert known[str(path.relative_to(BASE/'selected'))]['sha256']==sha(path)
    temperature_source=SOURCE.with_name('coul_temp.c')
    assert known[str(temperature_source.relative_to(BASE/'selected'))]['sha256']==sha(temperature_source)
    interface=BASE/'selected/Code_Opensource/kernel/include/linux/power/hisi/coul/coul_drv.h'
    interface_manifest=BASE/'battery-model-selected-manifest.json'
    assert json.loads(interface_manifest.read_text())[str(interface.relative_to(BASE/'selected'))]['sha256']==sha(interface)
    for name,value in (('COMPENSATION_PARA_LEVEL',8),('COMPENSATION_THRESHOLD',200)):
        assert re.search(r'#define '+name+r'\s+'+str(value)+r'\b',interface.read_text())
    from collect_lya_usb_reference import fdt_nodes
    properties=fdt_nodes((ROOT/'work/touch-battery-reference/live.dtb').read_bytes())['/coul_core']
    assert properties['ntc_compensation_is']==bytes.fromhex('00000001')
    assert properties['ntc_temp_compensation_para'].rstrip(b'\0').split(b'\0')==[b'6000',b'50',b'4000',b'30',b'2000',b'10']
    defines_temp='#define COMPENSATION_PARA_LEVEL 8\n#define COMPENSATION_THRESHOLD 200\n'
    constants=('TENTH','PERCENT','PERMILLAGE','SOC_FULL','RBATT_ADJ','RARIO_MIN','IAVG_SAMPLES','CHARGING_IAVG_MA',
               'UUC_MIN_CURRENT_MA','LOW_TEMP_UPPER','LOW_TEMP_MINUS_TWENTY_DEG','TEMP_UUC_STEP',
               'LOW_TEMP_OPT_OPEN','UUC_PC_STEP_ADD','UUC_PC_STEP_SUB','UUC_PC_MAX_DIFF',
               'LOW_TEMP_UUC_PC_MAX_DIFF','LOW_TEMP_UUC_PC_STEP_ADD','LOW_TEMP_UUC_PC_STEP_SUB',
               'NORMAL_SOC_LIMIT','ZERO_V_ADJ_END_T','ZERO_V_ADJ_START_T','ZERO_V_MIN','HALF','INVALID_FCC_UAH')
    defines=''
    for name in constants:
        match=re.search(r'^#define '+name+r'\s+([^\n]+)',core_header.read_text(),re.M);assert match,name
        defines+='#define '+name+' '+match.group(1)+'\n'
    reference='\n'.join(function(SOURCE.read_text(),name) for name in NAMES)
    reference+='\n'+'\n'.join(function(SOURCE.read_text(),name) for name in ('calculate_pc','get_rbatt','get_zero_cap_vol'))
    reference+='\n'+'\n'.join(function(core.read_text(),name) for name in
        ('calc_uuc','modify_ratio','modify_curent','calculate_termination_uuc_pc','adjust_uuc','calculate_unusable_charge_uah'))
    reference+='\n'+function(temperature_source.read_text(),'coul_ntc_temperature_compensation')
    params_header=core.with_name('coul_private_interface.h')
    params=re.search(r'struct soc_param_data\s*{.*?};',params_header.read_text(),re.S).group(0)
    extra='''\nstatic int current_full_adjust_limit_fcc(struct smartstar_coul_device *di) {(void)di;assert(!"unsupported current_full_enable");return 0;}\n'''
    extra+=function(core.read_text(),'adjust_fcc_uah')+'\n'
    body=function(core.read_text(),'calculate_state_of_charge')
    body=body[body.index('soc_at_term_flag = adjust_fcc_uah'):body.index('soc_before_adjust = soc;')]
    extra+='static int reference_capacity_fraction(struct smartstar_coul_device *di,struct soc_param_data soc_params) {int soc,soc_no_uuc,rm_usable_chg_uah;bool soc_at_term_flag;\n'+body+'\n(void)soc_no_uuc;return soc<0?0:soc>100?100:soc;}\n'
    preamble=PREAMBLE.replace('int batt_temp,batt_chargecycles,batt_soc,batt_uuc;',
        'int batt_temp,batt_chargecycles,batt_soc,batt_uuc,batt_fcc,batt_limit_fcc,soc_at_term,enable_current_full;')
    preamble=preamble.replace('#define DIV_ROUND_CLOSEST', '#define min(a,b) ((a)<(b)?(a):(b))\n#define DIV_ROUND_CLOSEST')
    src=WORK/'test.c';src.write_text(preamble+defines+defines_temp+params+reference+extra+MAIN)
    command=['cc','-std=gnu11','-O1','-Wall','-Wextra','-Werror','-I'+str(include.parent),
             '-I'+str(FILES),'-fsanitize=address,undefined','-fno-sanitize-recover=undefined',
             '-fno-omit-frame-pointer','-g',str(src),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    outputs=[]
    for p in range(4):
        result=subprocess.run([str(WORK/'test'),str(p)],capture_output=True,text=True)
        (WORK/f'profile-{p}.log').write_text(result.stdout+result.stderr)
        assert result.returncode==0,result.stdout+result.stderr
        assert not result.stderr,result.stderr
        assert result.stdout.strip()==f'PROFILE={p} RBATT=8181 CUTOFF=486 TIMELINE=180 CAPACITY=3600 TEMPERATURE=24840 EXTREME=343 INVALID=40'
        outputs.append(result.stdout)
    arm=WORK/'load-arm64.c'
    declaration='int lya_load_arm64(const struct lya_battery_load_model *m,struct lya_battery_load_state *s,int t,int i,int f,int r,int c,struct lya_battery_load_result *out)'
    capacity='int lya_capacity_arm64(const struct lya_battery_charge_estimate *q,int u,int f,int t,int d,struct lya_battery_capacity_result *out)'
    arm.write_text('#include "'+str(FILES/'lya-battery-load.h')+'"\n'+declaration+';\n'+declaration+' {return lya_battery_load_update(m,s,t,i,f,r,c,out);}\n'+capacity+';\n'+capacity+' {return lya_battery_capacity(q,u,f,t,d,out);}\nint lya_temp_arm64(int t,int i,int *out);\nint lya_temp_arm64(int t,int i,int *out){return lya_battery_temperature_decic(t,i,out);}\n')
    compiled=compile_object(arm,WORK/'load-arm64.o','drivers/soc/hisilicon')
    inputs=[Path(__file__).resolve(),ROOT/'scripts/import_lya_battery_lookup.py',ROOT/'scripts/lya_battery_profiles.py',
            ROOT/'scripts/collect_lya_usb_reference.py',ROOT/'scripts/ack_compile_object.py',
            FILES/'lya-battery-load.h',FILES/'lya-battery-lookup.h',SOURCE,core,core_header,params_header,
            temperature_source,interface,interface_manifest,
            BASE/'coul-selected-manifest.json',ROOT/'work/touch-battery-reference/live.dtb']
    report={'status':'load_model_and_state_machine_match_actual_modern_huawei_functions',
            'hardware_tested':False,'android_soc_verified':False,'rbatt_cases':32724,'cutoff_cases':1944,
            'timeline_cases':720,'capacity_cases':14400,'temperature_cases':99360,'extreme_cases':1372,'invalid_cases':160,'low_temp_opt_enable':0,
            'command':command,'stdout':outputs,'arm64_compile':compiled,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-battery-load-host.json').write_text(json.dumps(report,indent=2)+'\n');print(''.join(outputs))


if __name__=='__main__':
    main()
