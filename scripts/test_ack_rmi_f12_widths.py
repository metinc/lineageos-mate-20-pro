#!/usr/bin/env python3
"""Exercise the actual F12 object decoder for every pair of width bytes."""
import hashlib
import json
from pathlib import Path
import subprocess

from ack_rmi_f12_widths import prepare
from test_ack_rmi_hwlock import function
from ack_compile_object import compile_object

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
WORK = ROOT / 'work/touch-battery-port/f12-widths'

STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;
#define F12_DATA1_BYTES_PER_OBJ 8
enum { RMI_F12_OBJECT_NONE=0,RMI_F12_OBJECT_FINGER=1,RMI_F12_OBJECT_STYLUS=2,
 RMI_F12_OBJECT_PALM=3,RMI_F12_OBJECT_UNCLASSIFIED=4 };
enum { RMI_2D_OBJECT_NONE,RMI_2D_OBJECT_FINGER,RMI_2D_OBJECT_STYLUS,
 RMI_2D_OBJECT_PALM,RMI_2D_OBJECT_UNCLASSIFIED };
enum {MT_TOOL_FINGER,MT_TOOL_PEN,MT_TOOL_PALM};
struct rmi_2d_sensor_abs_object {int type,mt_tool,x,y,z,wx,wy;};
struct rmi_register_desc_item {int num_subpackets;};
struct rmi_2d_sensor {struct rmi_2d_sensor_abs_object objs[2]; bool kernel_tracking;
 void *input,*tracking_slots,*tracking_pos; int nbr_fingers,dmax;};
struct f12_data {struct rmi_2d_sensor sensor;const struct rmi_register_desc_item *data1;bool packed_widths;};
static unsigned int processed,reported;
static void rmi_2d_sensor_abs_process(struct rmi_2d_sensor *s,struct rmi_2d_sensor_abs_object *o,int i)
{assert(o==&s->objs[i]);processed++;}
static void rmi_2d_sensor_abs_report(struct rmi_2d_sensor *s,struct rmi_2d_sensor_abs_object *o,int i)
{assert(o==&s->objs[i]);reported++;}
static void input_mt_assign_slots(void *input,void *slots,void *pos,int n,int dmax)
{(void)input;(void)slots;(void)pos;(void)n;(void)dmax;assert(!"unexpected tracking in this test");}
'''
MAIN = r'''
int main(void) {
 unsigned int count=0;
 struct rmi_register_desc_item item={.num_subpackets=1};
 struct f12_data f={.data1=&item};
 for(unsigned int packed=0;packed<2;packed++)
 for(unsigned int edge=0;edge<256;edge++)
 for(unsigned int width=0;width<256;width++) {
  u8 packet[8]={1,0x34,0x12,0x78,0x56,0x9a,edge,width};
  f.packed_widths=packed;processed=reported=0;
  rmi_f12_process_objects(&f,packet,sizeof(packet));
  struct rmi_2d_sensor_abs_object *o=&f.sensor.objs[0];
  assert(o->x==0x1234&&o->y==0x5678&&o->z==0x9a);
  assert(o->type==RMI_2D_OBJECT_FINGER&&o->mt_tool==MT_TOOL_FINGER);
  assert(o->wx==(packed?(int)(width%16):(int)edge));
  assert(o->wy==(packed?(int)(width/16):(int)width));
  assert(processed==1&&reported==1);count++;
 }
 for(int length=0;length<8;length++) {
  u8 packet[8]={0}; processed=reported=0;
  rmi_f12_process_objects(&f,packet,length);assert(processed==0&&reported==0);count++;
 }
 printf("F12_WIDTH_CASES_PASSED=%u\n",count);return 0;
}
'''


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    original = subprocess.check_output(['git', '-C', str(BASE / 'common'), 'show',
                                       pin + ':drivers/input/rmi4/rmi_f12.c'])
    data = prepare(original)
    source = WORK / 'rmi_f12.c'; source.write_bytes(data)
    test = WORK / 'test.c'
    test.write_text(STUBS + function(data.decode(), 'rmi_f12_process_objects') + MAIN)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
               '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g',
               str(test), '-o', str(WORK / 'test')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK / 'test')], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == 'F12_WIDTH_CASES_PASSED=131080'
    compiled = compile_object(source, WORK / 'rmi_f12.o', 'drivers/input/rmi4')
    inputs = [Path(__file__).resolve(), ROOT / 'scripts/ack_rmi_f12_widths.py',
              ROOT / 'scripts/ack_rmi_hwlock.py', ROOT / 'scripts/test_ack_rmi_hwlock.py',
              ROOT / 'scripts/ack_compile_object.py']
    vendor = ROOT / 'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/devkit/tpkit/3_0/panel/synaptics/synaptics.c'
    vendor_text = vendor.read_text()
    assert 'wx = ((finger_data->new_w) & MASK_4BIT);' in vendor_text
    assert 'wy = ((finger_data->new_w >> 4) & MASK_4BIT);' in vendor_text
    inputs.append(vendor)
    report = {'status': 'actual_f12_decoder_packed_and_standard_width_cases_sanitized_passed',
              'cases': 131080, 'hardware_tested': False, 'included_in_v33': False,
              'packed_xy_pressure_type_unchanged': True, 'standard_width_behavior_preserved': True,
              'command': command, 'stdout': result.stdout, 'arm64_compile': compiled,
              'ack_commit': pin, 'patched_source_sha256': hashlib.sha256(data).hexdigest(),
              'inputs': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}}
    (ROOT / 'reports/kernel-ack-rmi-f12-widths-host.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout.strip())


if __name__ == '__main__':
    main()
