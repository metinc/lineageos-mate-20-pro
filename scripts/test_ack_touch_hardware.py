#!/usr/bin/env python3
"""Check real touch resource functions, pinned firmware geometry and ARM64 ABI."""
import hashlib
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

from ack_touch_hardware import prepare, FILES
from collect_lya_usb_reference import fdt_nodes
from test_ack_rmi_hwlock import function, HARNESS
from ack_compile_object import compile_object

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
WORK = ROOT / 'work/touch-battery-port/hardware'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path)}


def canonical_touch(nodes):
    # Resolve all references used by this extension independently of dtc's
    # allocated phandle numbers. #pinctrl-cells describes pin arrays, NOT extra
    # arguments in a consumer's pinctrl-N phandle list.
    from prepare_ack_ufs_native_test import canonical
    result = canonical(nodes)
    handles = {int.from_bytes(props['phandle'], 'big'): name
               for name, props in nodes.items() if 'phandle' in props}
    for path, props in nodes.items():
        for key, data in props.items():
            if key in ('vdd-supply', 'vio-supply'):
                result[path][key] = handles[int.from_bytes(data, 'big')]
            elif key in ('reset-gpios', 'resets'):
                cells = list(struct.unpack('>' + 'I' * (len(data) // 4), data))
                provider = handles[cells[0]]
                count_key = '#gpio-cells' if key == 'reset-gpios' else '#reset-cells'
                count = int.from_bytes(nodes[provider][count_key], 'big')
                assert len(cells) == 1 + count
                result[path][key] = [(provider, tuple(cells[1:]))]
            elif key.startswith('pinctrl-') and key[8:].isdigit():
                result[path][key] = [handles[value] for value in struct.unpack('>' + 'I' * (len(data) // 4), data)]
    return result


def verify_touch_tree(nodes, packed_widths=False):
    report = json.loads((ROOT / 'reports/kernel-ack-touch-hardware-host.json').read_text())
    for name, digest in report['inputs'].items():
        assert sha(ROOT / name) == digest, name
    item = report['packed_widths_dtb'] if packed_widths else report['dtb']
    path = ROOT / item['path']
    assert sha(path) == item['sha256']
    assert canonical_touch(nodes) == canonical_touch(fdt_nodes(path.read_bytes()))


HARDWARE_STUBS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define __iomem
#define BIT(n) (UINT32_C(1) << (n))
#define container_of(ptr,type,field) ((type *)((char *)(ptr)-offsetof(type,field)))
struct clk_hw { int unused; };
struct clk { unsigned long rate; };
struct reset_controller_dev { int unused; };
struct lya_touch_resources { void *crg,*sctrl; struct clk *pll; struct reset_controller_dev reset; };
struct lya_touch_clock { struct clk_hw hw; struct lya_touch_resources *resources; unsigned int id; };
static u32 crg[1024],sctrl[1024];
static bool no_ack;
static unsigned int writes;
static int health;
static u32 readl(const void *p) { return *(const u32 *)p; }
static void writel(u32 value,void *p) {
 writes++;
 if (p==&crg[0x10/4] || p==&sctrl[0x160/4]) {
  *(u32 *)p=value;
  if(!no_ack) *(u32 *)((char *)p+12)|=value;
 } else if(p==&crg[0xf8/4]) {
  u32 mask=value>>16; *(u32 *)p=(*(u32 *)p&~mask)|(value&mask);
 } else if(p==&crg[0x60/4] || p==&crg[0x64/4]) {
  *(u32 *)p=value;
  if(!no_ack) {
   if(p==&crg[0x60/4]) crg[0x68/4]|=value;
   else crg[0x68/4]&=~value;
  }
 } else assert(!"unexpected MMIO write");
}
#define readl_poll_timeout_atomic(addr,value,condition,delay,limit) \
 ((void)(delay),(void)(limit),(value)=readl(addr),(condition)?0:-ETIMEDOUT)
#define readl_poll_timeout readl_poll_timeout_atomic
static int lya_usb_clocks_health(struct clk *clk) { assert(clk);return health; }
static unsigned long clk_get_rate(struct clk *clk) {return clk->rate;}
struct device {int unused;};
struct spmi_device {u8 regs[128];};
static int spmi_error;
static int spmi_ext_register_readl(struct spmi_device *p,unsigned int r,u8 *b,size_t n)
{assert(n==1&&r<128);if(spmi_error)return spmi_error;*b=p->regs[r];return 0;}
static int spmi_ext_register_writel(struct spmi_device *p,unsigned int r,const u8 *b,size_t n)
{assert(n==1&&r<128);if(spmi_error)return spmi_error;p->regs[r]=*b;return 0;}
'''

HARDWARE_CASES = r'''
int main(void) {
 unsigned int cases=0;
 struct clk pll={.rate=1660000000UL};
 struct lya_touch_resources r={.crg=crg,.sctrl=sctrl,.pll=&pll};
 struct lya_touch_clock c={.resources=&r};
 crg[0xac/4]=BIT(13);crg[0x100/4]=1;
 for(unsigned int divisor=1;divisor<=16;divisor++) {
  crg[0xe8/4]=(divisor-1)<<4;
  assert(lya_touch_rate(&c.hw,pll.rate)==pll.rate/5/divisor);cases++;
 }
 for(int fault=0;fault<3;fault++) {
  crg[0xac/4]=fault==0?0:BIT(13);crg[0x100/4]=fault==1?0:1;
  health=fault==2?-EIO:0;writes=0;
  assert(lya_touch_prepare(&c.hw)==(fault==2?-EIO:-ERANGE));assert(writes==0);cases++;
 }
 health=0;crg[0xac/4]=BIT(13);crg[0x100/4]=1;crg[0xf8/4]=0xa5;
 assert(lya_touch_prepare(&c.hw)==0);assert(crg[0xf8/4]==(0xa5|BIT(10)));cases++;
 for(unsigned int id=0;id<3;id++) {
  c.id=id;
  for(int failed=0;failed<2;failed++) {
   no_ack=failed;crg[0x1c/4]=0;sctrl[0x16c/4]=0;
   assert(lya_touch_enable(&c.hw)==(failed?-ETIMEDOUT:0));
   assert(lya_touch_enabled(&c.hw)==!failed);
   if(id<2)assert(crg[0x10/4]==(id?BIT(1):BIT(31)));
   else assert(sctrl[0x160/4]==BIT(21));
   if(id) assert(lya_touch_rate(&c.hw,20000000)==20000000);
   cases++;
  }
 }
 no_ack=false;crg[0x68/4]=0x88;
 assert(lya_touch_reset_assert(&r.reset,0)==0);assert(crg[0x68/4]==(0x88|BIT(14)));
 assert(lya_touch_reset_deassert(&r.reset,0)==0);assert(crg[0x68/4]==0x88);cases+=2;
 writes=0;assert(lya_touch_reset_assert(&r.reset,1)==-EINVAL);assert(writes==0);cases++;
 no_ack=true;assert(lya_touch_reset_assert(&r.reset,0)==-ETIMEDOUT);cases++;
 struct spmi_device pmic={0};
 for(unsigned int reg=0;reg<128;reg++) {
  assert(lya_touch_power_register(NULL,reg)==(reg==0x26||reg==0x30||reg==0x69||reg==0x73));
 }
 for(unsigned int reg=0;reg<128;reg++)if(lya_touch_power_register(NULL,reg)) {
  unsigned int value=0xdead;
  spmi_error=-EIO;assert(lya_touch_power_read(&pmic,reg,&value)==-EIO&&value==0xdead);
  assert(lya_touch_power_write(&pmic,reg,0xff)==-EIO&&pmic.regs[reg]==0);
  spmi_error=0;assert(lya_touch_power_write(&pmic,reg,0xa1)==0);
  assert(lya_touch_power_read(&pmic,reg,&value)==0&&value==0xa1);cases++;
 }
 printf("TOUCH_RESOURCE_CASES_PASSED=%u\n",cases);return 0;
}
'''

RESET_CASES = r'''
struct gpio_desc { int unused; };
static bool gpio_failure;
static unsigned int gpio_calls, delay_calls;
static int gpiod_direction_output(struct gpio_desc *g,int value)
{assert(g&&value==0);assert(!guarded||hw.owned);gpio_calls++;return gpio_failure?-EIO:0;}
static void gpiod_set_value_cansleep(struct gpio_desc *g,int value)
{assert(g);assert(!guarded||hw.owned);assert(value==(gpio_calls==1?1:0));gpio_calls++;}
static void usleep_range(unsigned int low,unsigned int high)
{assert(!guarded||hw.owned);assert(low==(delay_calls==0?1000:300));assert(high>=low);delay_calls++;}
static void msleep(unsigned int ms)
{assert(!guarded||hw.owned);assert(ms==100&&delay_calls==2);delay_calls++;}
'''

RESET_MAIN = r'''
int main(void) {
 unsigned int count=0;struct gpio_desc gpio;
 for(int present=0;present<2;present++)
 for(int locked=0;locked<2;locked++)
 for(int fault=0;fault<3;fault++) {
  struct rmi_i2c_xport r={.hwlock=locked?&hw:NULL,.reset_gpio=present?&gpio:NULL,.page=7};
  fail_lock=fault==1;gpio_failure=fault==2;guarded=locked;
  tries=releases=gpio_calls=delay_calls=0;
  int ret=rmi_i2c_gpio_reset(&r);
  assert(!hw.owned&&!r.page_mutex.owned);
  if(!present)assert(ret==0&&tries==0&&gpio_calls==0&&delay_calls==0&&r.page==7);
  else if(locked&&fail_lock)assert(ret==-ETIMEDOUT&&releases==0&&gpio_calls==0&&r.page==7);
  else {
   assert(tries==(unsigned int)locked&&releases==(unsigned int)locked);
   if(gpio_failure)assert(ret==-EIO&&gpio_calls==1&&delay_calls==0&&r.page==7);
   else assert(ret==0&&gpio_calls==3&&delay_calls==3&&r.page==-1);
  }
  count++;
 }
 printf("TOUCH_RESET_CASES_PASSED=%u\n",count);return 0;
}
'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path,
                        help='Explicit pinned config when Bazel has recycled the previous retained build')
    args=parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((BASE / 'display-port/kernel-inputs.json').read_text())
    overlays = {name: (BASE / 'display-kernel' / name).read_bytes() for name in manifest['prepared_files']}
    original_dt_names = [name for name in overlays if name.endswith('.dts')]
    fragment, inputs = prepare(overlays, BASE / 'common', manifest['ack_commit'])
    inputs.extend((Path(__file__).resolve(), ROOT / 'scripts/test_ack_rmi_hwlock.py',
                   ROOT / 'scripts/collect_lya_usb_reference.py', ROOT / 'scripts/prepare_ack_ufs_native_test.py',
                   ROOT / 'scripts/ack_compile_object.py', ROOT / 'scripts/ack_rmi_f12_widths.py'))
    resources = (FILES / 'lya-touch-resources.c').read_text()
    power = (FILES / 'lya-touch-power.c').read_text()
    helpers = '\n'.join(function(resources, name) for name in (
        'lya_touch_rate', 'lya_touch_prepare', 'lya_touch_gate', 'lya_touch_enable',
        'lya_touch_enabled', 'lya_touch_reset_set', 'lya_touch_reset_assert', 'lya_touch_reset_deassert'))
    helpers += '\n' + '\n'.join(function(power, name) for name in (
        'lya_touch_power_register', 'lya_touch_power_read', 'lya_touch_power_write'))
    test = WORK / 'resources-test.c'
    test.write_text(HARDWARE_STUBS + helpers + HARDWARE_CASES)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
               '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g', str(test), '-o', str(WORK / 'resources-test')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK / 'resources-test')], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == 'TOUCH_RESOURCE_CASES_PASSED=34', result.stdout
    reset_source = overlays['drivers/input/rmi4/rmi_i2c.c'].decode()
    reset_functions = '\n'.join(function(reset_source, name) for name in
                                ('rmi_i2c_hwlock', 'rmi_i2c_hwunlock', 'rmi_i2c_gpio_reset'))
    harness = HARNESS.replace('struct hwspinlock *hwlock;',
                              'struct hwspinlock *hwlock; struct gpio_desc *reset_gpio;')
    reset_test = WORK / 'reset-test.c'
    reset_test.write_text(harness + RESET_CASES + reset_functions + RESET_MAIN)
    reset_command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                     '-Wno-unused-variable', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                     '-g', str(reset_test), '-o', str(WORK / 'reset-test')]
    subprocess.run(reset_command, check=True)
    reset_result = subprocess.run([str(WORK / 'reset-test')], capture_output=True, text=True, check=True)
    assert reset_result.stdout.strip() == 'TOUCH_RESET_CASES_PASSED=12'
    # Compare all voltage selectors against the actual device's DT, not values
    # repeated in the test. This catches V600/V700 table/address mix-ups.
    reference = fdt_nodes((ROOT / 'work/touch-battery-reference/live.dtb').read_bytes())
    for array, ldo, ctrl, vsel in (('lya_touch_vcc', 17, 0x26, 0x69), ('lya_touch_iovdd', 29, 0x30, 0x73)):
        table = [int(v) for v in re.findall(r'\d+', re.search(r'\b' + array + r'\[\]\s*=\s*{([^}]+)}', power).group(1))]
        props = reference[f'/spmi@FFF24000/pmic@0/ldo{ldo}@{ctrl:x}']
        assert table == list(struct.unpack('>' + 'I' * len(table), props['hisilicon,hisi-vset-table']))
        assert struct.unpack('>3I', props['hisilicon,hisi-ctrl'])[:2] == (ctrl, 1)
        assert struct.unpack('>2I', props['hisilicon,hisi-vset'])[0] == vsel
    # Build a frozen host DT for exact structural comparison with the linked
    # kernel later. Device-tree correctness is also checked against facts above.
    dt = WORK / 'dt'; dt.mkdir(exist_ok=True)
    for name, data in overlays.items():
        if name.endswith(('.dts', '.dtsi')):
            (dt / Path(name).name).write_bytes(data)
    dtb = WORK / 'touch.dtb'
    dtc = Path(shutil.which('dtc')).resolve()
    run = subprocess.run([str(dtc), '-I', 'dts', '-O', 'dtb', '-i', str(dt),
                          '-o', str(dtb), str(dt / 'kirin980-lya-ufs-native.dts')], capture_output=True, text=True)
    (WORK / 'dtc.log').write_text(run.stdout + run.stderr)
    assert run.returncode == 0, run.stderr
    nodes = fdt_nodes(dtb.read_bytes()); values = canonical_touch(nodes)
    touch = values['/i2c@fdf0b000/touchscreen@70']
    assert touch['hwlocks'] == [('/syscon@e8a09000', (28,))]
    assert touch['reset-gpios'] == [('/gpio@e8a0c000', (7, 1))]
    assert touch['interrupt-parent'] == '/gpio@fff0f000'
    assert touch['interrupts'] == struct.pack('>2I', 4, 8)
    assert touch['pinctrl-0'] == ['/pinctrl@fff11f00/touch-irq-pad']
    assert values['/i2c@fdf0b000']['reg'] == struct.pack('>4I', 0, 0xfdf0b000, 0, 0x1000)
    assert values['/i2c@fdf0b000']['interrupts'] == struct.pack('>3I', 0, 314, 4)
    for name in original_dt_names:
        inputs.append(BASE / 'display-kernel' / name)
    inputs.append(ROOT / 'work/touch-battery-reference/live.dtb')
    # Compile complete translation units against the retained real ARM64 headers.
    compiles = []
    for name in ('drivers/input/rmi4/rmi_i2c.c', 'drivers/soc/hisilicon/lya-touch-resources.c', 'drivers/soc/hisilicon/lya-touch-power.c'):
        src = WORK / Path(name).name; src.write_bytes(overlays[name])
        compiles.append({'source': name, **compile_object(src, src.with_suffix('.o'), str(Path(name).parent),
                                                        configuration=args.configuration)})
    if args.configuration:
        inputs.append(args.configuration.resolve())
    # Compile a second independently generated DT for the explicit format flag.
    # The only permitted tree difference is the F12 opt-in property.
    packed = {name: (BASE / 'display-kernel' / name).read_bytes() for name in manifest['prepared_files']}
    prepare(packed, BASE / 'common', manifest['ack_commit'], packed_widths=True)
    for name, data in packed.items():
        if name.endswith(('.dts', '.dtsi')):
            (dt / Path(name).name).write_bytes(data)
    packed_dtb = WORK / 'touch-packed-widths.dtb'
    subprocess.run([str(dtc), '-I', 'dts', '-O', 'dtb', '-i', str(dt), '-o', str(packed_dtb),
                    str(dt / 'kirin980-lya-ufs-native.dts')], capture_output=True, text=True, check=True)
    packed_values = canonical_touch(fdt_nodes(packed_dtb.read_bytes()))
    function_path = '/i2c@fdf0b000/touchscreen@70/rmi4-f12@12'
    assert packed_values[function_path].pop('syna,packed-widths') == b''
    assert packed_values == values
    src = WORK / 'rmi_f12.c'; src.write_bytes(packed['drivers/input/rmi4/rmi_f12.c'])
    compiles.append({'source': 'drivers/input/rmi4/rmi_f12.c',
                     **compile_object(src, src.with_suffix('.o'), 'drivers/input/rmi4',
                                      configuration=args.configuration)})
    report = {'status': 'touch_resource_functions_sanitized_and_dt_arm64_compiles_verified',
              'resource_cases': 34, 'reset_cases': 12,
              'reset_command': reset_command, 'reset_stdout': reset_result.stdout,
              'voltage_tables_match_live_reference_dt': True,
              'hardware_tested': False, 'kernel_link_tested': False,
              'ack_commit': manifest['ack_commit'], 'dtb': identity(dtb), 'dtc': identity(dtc) if dtc.is_relative_to(ROOT) else {'path': str(dtc), 'sha256': sha(dtc)},
              'packed_widths_dtb': identity(packed_dtb), 'packed_widths_only_f12_property_differs': True,
              'host_command': command, 'stdout': result.stdout, 'arm64_compiles': compiles,
              'inputs': {str(path.relative_to(ROOT)): sha(path) for path in inputs}}
    (ROOT / 'reports/kernel-ack-touch-hardware-host.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout.strip()); print('TOUCH_TWO_DTBS_AND_FOUR_ARM64_OBJECTS_VERIFIED')


if __name__ == '__main__':
    main()
