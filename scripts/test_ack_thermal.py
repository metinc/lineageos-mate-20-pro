#!/usr/bin/env python3
"""Validate shared thermal sensor routing, units/errors, DT and ARM64 APIs."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

from ack_compile_object import compile_object
from ack_unified_thermal_overlay import FILES, KERNEL, PATHS, ROOT, prepare
from collect_lya_usb_reference import fdt_nodes
from test_ack_touch_hardware import canonical_touch

WORK=ROOT/'work/ack-thermal-control'
TEST=r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef int64_t s64;
typedef uint64_t u64;
#include "lya-board-budget.h"
#include "lya-shell-frame.h"
#include "lya-system-h-ntc.h"
#define NSEC_PER_MSEC 1000000ULL
#define max(a,b) ((a) > (b) ? (a) : (b))
struct device {int unused;};struct power_supply {int unused;};
struct lya_usb_voltage {int unused;};
struct thermal_zone_device {void *data;};
union power_supply_propval {int intval;};
#define POWER_SUPPLY_PROP_TEMP 1
static void *thermal_zone_device_priv(struct thermal_zone_device *z){return z->data;}
static int sensor_error,battery_error,battery_temp=253,adc_error,adc_code=1020,gpu_temp=42000;
static unsigned int cpu_calls,gpu_calls,battery_calls,last_cpu,adc_calls,last_adc,fail_after;
static u64 time_ns;
static u64 ktime_get_boottime_ns(void) {return time_ns;}
static int lya_cpu_temperature_read(struct device *d,unsigned int id,int *t) {
 assert(d);cpu_calls++;last_cpu=id;if(sensor_error)return sensor_error;*t=40000+id*1000;return 0;
}
static int lya_gpu_temperature_read(struct device *d,int *t) {
 assert(d);gpu_calls++;if(sensor_error)return sensor_error;*t=gpu_temp;return 0;
}
static int lya_board_ntc_adc_read(struct lya_usb_voltage *v,unsigned int channel,int *adc) {
 assert(v);adc_calls++;last_adc=channel;
 if(adc_error&&(!fail_after||adc_calls>=fail_after))return adc_error;
 *adc=adc_code;return 0;
}
static int power_supply_get_property(struct power_supply *p,int prop,union power_supply_propval *v) {
 assert(p&&prop==POWER_SUPPLY_PROP_TEMP);battery_calls++;if(battery_error)return battery_error;v->intval=battery_temp;return 0;
}
'''
MAIN=r'''
int main(void) {
 struct device d={0};struct power_supply p={0};struct lya_usb_voltage v={0};
 struct lya_thermal_channel c={.sensor=&d,.battery=&p,.adc=&v};
 struct thermal_zone_device z={&c};int t,cases=0;
 for(c.id=0;c.id<3;c.id++) {
  t=999;assert(lya_thermal_get_temp(&z,&t)==0&&t==40000+(int)c.id*1000);cases++;
  sensor_error=-EIO;t=999;assert(lya_thermal_get_temp(&z,&t)==-EIO&&t==999);cases++;sensor_error=0;
 }
 assert(cpu_calls==4&&gpu_calls==2&&battery_calls==0&&last_cpu==1);
 c.id=3;
 const int values[]={-400,-1,0,253,1250};
 for(unsigned int i=0;i<sizeof(values)/sizeof(values[0]);i++) {
  battery_temp=values[i];assert(lya_thermal_get_temp(&z,&t)==0&&t==values[i]*100);cases++;
 }
 battery_temp=-401;t=999;assert(lya_thermal_get_temp(&z,&t)==-ERANGE&&t==999);cases++;
 battery_temp=1251;assert(lya_thermal_get_temp(&z,&t)==-ERANGE&&t==999);cases++;
 battery_error=-EAGAIN;assert(lya_thermal_get_temp(&z,&t)==-EAGAIN&&t==999);cases++;
 c.id=4;assert(lya_thermal_get_temp(&z,&t)==0&&t==50000);cases++;
 adc_error=-ETIMEDOUT;t=999;assert(lya_thermal_get_temp(&z,&t)==-ETIMEDOUT&&t==999);cases++;
 adc_error=0;adc_code=0;assert(lya_thermal_get_temp(&z,&t)==-ERANGE&&t==999);cases++;
 c.id=12;assert(lya_thermal_get_temp(&z,&t)==-EINVAL&&t==999);cases++;
 c.id=5;assert(lya_thermal_get_temp(&z,&t)==0&&t==41999);cases++;
 gpu_temp=39000;assert(lya_thermal_get_temp(&z,&t)==0&&t==41904);cases++;
 t=999;sensor_error=-EIO;assert(lya_thermal_get_temp(&z,&t)==-EIO&&t==999&&c.filtered_temperature==41904);cases++;
 c.id=6;c.filtered_temperature=0;adc_code=1020;
 assert(lya_thermal_get_temp(&z,&t)==0&&t==49999);cases++;
 t=999;adc_error=-EBUSY;assert(lya_thermal_get_temp(&z,&t)==-EBUSY&&t==999&&c.filtered_temperature==49999);cases++;
 adc_error=0;adc_code=0;assert(lya_thermal_get_temp(&z,&t)==-ERANGE&&t==999&&c.filtered_temperature==49999);cases++;
 for(adc_code=0;adc_code<=4095;adc_code++) {
  int mv=adc_code*1800/4095, index=0, expected;
  const int count=sizeof(lya_system_h_mv)/sizeof(lya_system_h_mv[0]);
  t=999;
  if(mv<lya_system_h_mv[0]||mv>lya_system_h_mv[count-1])
   assert(lya_system_h_millic(adc_code,&t)==-ERANGE&&t==999);
  else {
   while(index<count-2&&mv>lya_system_h_mv[index+1])index++;
   expected=(124-index)*1000+(lya_system_h_mv[index+1]-mv)*1000/
    (lya_system_h_mv[index+1]-lya_system_h_mv[index]);
   assert(lya_system_h_millic(adc_code,&t)==0&&t==expected);
  }
  cases++;
 }
 const unsigned int extra_channels[]={3,4,8,12};
 adc_code=1020;
 for(c.id=7;c.id<=10;c.id++){
  assert(lya_thermal_get_temp(&z,&t)==0&&t==50000&&last_adc==extra_channels[c.id-7]);cases++;
 }
 struct lya_thermal_shell shell={0};
 c.id=11;c.shell=&shell;battery_error=0;battery_temp=253;
 unsigned int before=adc_calls;
 for(unsigned int i=0;i<5;i++){
  time_ns=5000*NSEC_PER_MSEC*i;
  int want=i==4?51992:25000;
  assert(lya_thermal_get_temp(&z,&t)==0&&t==want&&shell.history.count==i+1);cases++;
  time_ns+=4999*NSEC_PER_MSEC;
  assert(lya_thermal_get_temp(&z,&t)==0&&t==want&&adc_calls==before+(i+1)*5);cases++;
 }
 time_ns=shell.sampled_at+5000*NSEC_PER_MSEC;
 adc_error=-ETIMEDOUT;fail_after=adc_calls+3;t=999;
 assert(lya_thermal_get_temp(&z,&t)==-ETIMEDOUT&&t==999&&!shell.history.count);cases++;
 adc_error=0;
 assert(lya_thermal_get_temp(&z,&t)==0&&t==25000&&shell.history.count==1);cases++;
 time_ns+=5000*NSEC_PER_MSEC;
 assert(lya_thermal_get_temp(&z,&t)==0&&shell.history.count==2);cases++;
 time_ns+=10000*NSEC_PER_MSEC;
 assert(lya_thermal_get_temp(&z,&t)==0&&t==25000&&shell.history.count==1);cases++;

 struct lya_shell_history history={0};int temperatures[LYA_SHELL_SENSOR_COUNT];
 const int expected[]={30000,30000,30000,30000,30843,30744,32638,33785,34673,
                       35673,36673,37673,38673};
 for(unsigned int i=0;i<sizeof(expected)/sizeof(expected[0]);i++){
  for(unsigned int j=0;j<LYA_SHELL_SENSOR_COUNT;j++)temperatures[j]=i<5?30000:i<10?44000:29000;
  assert(lya_shell_frame_sample(&history,temperatures)==0&&history.temperature==expected[i]);cases++;
 }
 temperatures[LYA_SHELL_IR]=80001;
 assert(lya_shell_frame_sample(&history,temperatures)==-ERANGE&&history.temperature==38673);cases++;

 const struct {int frame; bool screen_on; unsigned int power;} budget_cases[]={
  {36999,false,4500},{37000,false,250},{37000,true,4500},{39999,true,4500},
  {40000,true,1000},{42999,true,1000},{43000,true,850},{46000,true,700},
  {50000,false,200},{44001,true,700},{44000,true,850},{41001,true,850},
  {41000,true,1000},{38001,true,1000},{38000,true,4500},{35001,false,250},
  {35000,false,4500},{48000,true,700},{34000,false,4500},
 };
 unsigned int level=0;
 for(unsigned int i=0;i<sizeof(budget_cases)/sizeof(budget_cases[0]);i++) {
  assert(lya_board_budget(&level,budget_cases[i].frame,budget_cases[i].screen_on)==budget_cases[i].power);
 }
 printf("THERMAL_SENSOR_CASES=%d BOARD_BUDGET_CASES=%zu\n",cases,
        sizeof(budget_cases)/sizeof(budget_cases[0]));return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_shell_reference(path):
    stock = fdt_nodes(path.read_bytes())
    shell = stock['/shell_frame@0']
    assert struct.unpack('>I', shell['interval'])[0] == 5000
    assert struct.unpack('>I', shell['count'])[0] == 5
    assert struct.unpack('>I', shell['bias'])[0] == 50000
    assert struct.unpack('>I', shell['shell_temp_step_range'])[0] == 400
    assert struct.unpack('>I', shell['shell_temp_step'])[0] == 200
    source = (FILES/'lya-shell-frame.h').read_text()
    for index, (name, symbol, channel) in enumerate((
            ('usb_port', 'USB_PORT', ('usb', 3)), ('Battery', 'BATTERY', None),
            ('system_h', 'SYSTEM_H', ('system_h', 7)), ('charger', 'CHARGER', ('charger', 4)),
            ('rfboard', 'RFBOARD', ('rfboard', 8)), ('ir', 'IR', ('ir', 12)))):
        sensor = stock[f'/shell_frame@0/sensors/sensor{index}']
        assert sensor['type'] == name.encode()+b'\0'
        coefficients = [int(value) for value in sensor['coef'].rstrip(b'\0').split(b'\0')]
        entry = re.search(rf'\[LYA_SHELL_{symbol}\] = \{{ ([^}}]+) \}}', source)
        assert [int(value) for value in entry[1].split(',')] == coefficients
        if channel is not None:
            key, number = channel
            properties = stock['/hisi_tm@1']
            assert properties[f'hisi,detect_{key}_tm_chanel'] == struct.pack('>I', number)
            assert properties[f'hisi,detect_{key}_tm_ntc'] == b'austin_hkadc_soc_temp_table\0'
            assert f'[LYA_SHELL_{symbol}] = {number},' in source


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    overlays={name:(KERNEL/name).read_bytes() for name in PATHS}
    fragment,inputs=prepare(overlays)
    assert '# CONFIG_THERMAL_EMULATION is not set' in fragment
    diagnostic,unused=prepare({name:(KERNEL/name).read_bytes() for name in PATHS},True)
    assert diagnostic.replace('CONFIG_THERMAL_EMULATION=y','# CONFIG_THERMAL_EMULATION is not set')==fragment
    source=FILES/'lya-thermal.c'
    shell_reference = ROOT/'work/touch-battery-reference/live.dtb'
    check_shell_reference(shell_reference)
    text=source.read_text()
    assert 'device_link_add(dev, battery->dev.parent,' in text
    assert 'device_link_add(dev, &battery->dev,' not in text
    callbacks = text[text.index('#define LYA_THERMAL_SYSTEM_H '):
                     text.index('static const struct thermal_zone_device_ops')]
    test=WORK/'sensors.c'
    test.write_text(TEST+callbacks+MAIN)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
             '-fno-sanitize-recover=undefined','-I'+str(FILES),str(test),'-o',str(WORK/'sensors')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'sensors')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='THERMAL_SENSOR_CASES=4152 BOARD_BUDGET_CASES=19'
    config=ROOT/'work/lya-wifi-private-build/.config'
    header='include/linux/soc/hisilicon/lya-usb-voltage.h'
    staged=WORK/'overlay'
    (staged/header).parent.mkdir(parents=True,exist_ok=True)
    (staged/header).write_bytes(overlays[header])
    compiled=compile_object(source,WORK/'lya-thermal.o','drivers/soc/hisilicon',configuration=config,
                            include_overrides=(staged/'include',))
    # Compile real thermal API declarations even when the retained baseline has
    # CONFIG_THERMAL disabled. A full enabled kernel link is a separate check.
    flags=['-DCONFIG_THERMAL=1','-DCONFIG_THERMAL_OF=1','-DCONFIG_CPU_THERMAL=1']
    compiled['command']+=flags
    subprocess.run(compiled['command'],cwd=compiled['cwd'],check=True,capture_output=True)
    compiled['object_sha256']=sha(WORK/'lya-thermal.o')
    compiled['isolated_macro_overrides']=flags
    clock=ROOT/'device/huawei/lya/ack/cpufreq/lya-cpu-vote-clock.c'
    clock_compile=compile_object(clock,WORK/'lya-cpu-vote-clock.o','drivers/soc/hisilicon',configuration=config)
    before=WORK/'before.dts';after=WORK/'after.dts'
    include='/include/ "'+str(KERNEL/'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts')+'"\n'
    before.write_text(include)
    after.write_text(include+'/include/ "'+str(FILES/'kirin980-lya-thermal.dtsi')+'"\n')
    for path in (before,after):
        dt=subprocess.run(['dtc','-I','dts','-O','dtb','-i',str(KERNEL/'arch/arm64/boot/dts/hisilicon'),
                           '-o',str(path.with_suffix('.dtb')),str(path)],capture_output=True,text=True)
        path.with_suffix('.log').write_text(dt.stdout+dt.stderr)
        assert dt.returncode==0,dt.stderr
    old=fdt_nodes(before.with_suffix('.dtb').read_bytes())
    new=fdt_nodes(after.with_suffix('.dtb').read_bytes())
    for name in ('cpu@0','cpu@400','cpu@600'):
        assert new['/cpus/'+name]['#cooling-cells']==struct.pack('>I',2)
    handles={int.from_bytes(p['phandle'],'big'):n for n,p in new.items() if 'phandle' in p}
    for name,id in (('cluster0',0),('cluster1',1),('gpu',2),('battery',3)):
        zone='/thermal-zones/'+name
        handle,sensor_id=struct.unpack('>II',new[zone]['thermal-sensors'])
        assert handles[handle]=='/lya-thermal' and sensor_id==id
        if name=='gpu':
            assert new[zone+'/trips/critical']['temperature']==struct.pack('>I',85000)
            continue
        cooling=new[zone+'/cooling-maps/all-cpu-domains']['cooling-device']
        values=struct.unpack('>9I',cooling)
        assert [handles[values[i]] for i in (0,3,6)]==['/cpus/cpu@0','/cpus/cpu@400','/cpus/cpu@600']
        assert all(values[i]==0xffffffff for i in (1,2,4,5,7,8))
    board=new['/thermal-zones/system_h']
    handle,sensor_id=struct.unpack('>II',board['thermal-sensors'])
    assert handles[handle]=='/lya-thermal' and sensor_id==4
    assert board['polling-delay']==board['polling-delay-passive']==bytes(4)
    owner=handles[struct.unpack('>I',new['/lya-thermal']['hisilicon,usb-voltage'])[0]]
    assert new[owner]['compatible']==b'hisilicon,kirin980-usb-voltage\0'
    plain=canonical_touch(new)
    for name in list(plain):
        if name=='/lya-thermal' or name.startswith('/thermal-zones'):
            del plain[name]
    for name in ('cpu@0','cpu@400','cpu@600'):
        plain['/cpus/'+name].pop('#cooling-cells')
    assert plain==canonical_touch(old),'Thermal overlay changed unrelated DT resources'
    inputs.extend((Path(__file__).resolve(),ROOT/'scripts/ack_compile_object.py',
                   ROOT/'scripts/collect_lya_usb_reference.py',ROOT/'scripts/test_ack_touch_hardware.py',
                   FILES/'lya-board-budget.h',shell_reference,config))
    report={'status':'shared_sensor_routes_units_errors_dt_and_arm64_apis_host_verified',
            'hardware_tested':False,'enabled_kernel_link_tested':False,'sensor_cases':4152,
            'board_budget_cases':19,
            'unrelated_dt_resources_unchanged':True,'diagnostic_emulation_opt_in_only':True,
            'gpu_frequency_cooling_implemented':False,'stdout':result.stdout,'command':command,
            'thermal_arm64_compile':compiled,'cpu_guard_arm64_compile':clock_compile,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/ack-thermal-control-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip());print('THERMAL_DT_AND_ARM64_API_CHECKS_PASS')


if __name__=='__main__':
    main()
