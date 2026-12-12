#!/usr/bin/env python3
"""Check shared I2C6 clocks/reset, live-LYA pin geometry and full DT delta."""
import hashlib
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess

from ack_charger_hardware import prepare
from ack_compile_object import compile_object
from collect_lya_usb_reference import fdt_nodes
from test_ack_rmi_hwlock import function
from test_ack_touch_hardware import HARDWARE_STUBS, HARDWARE_CASES, canonical_touch

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
WORK=ROOT/'work/touch-battery-port/charger-hardware'
ADDED=('/pinctrl@fff110bc','/pinctrl@fff110bc/i2c6-pins',
       '/pinctrl@fff118f0','/pinctrl@fff118f0/i2c6-pads',
       '/i2c@fdf0a000','/i2c@fdf0a000/charger@6b')

EXTRA=r'''
 c.id=3;health=0;no_ack=false;crg[0xac/4]=BIT(13);crg[0x100/4]=1;
 for(unsigned int divisor=1;divisor<=16;divisor++) {
  crg[0xe8/4]=(divisor-1)<<4;
  assert(lya_touch_rate(&c.hw,pll.rate)==pll.rate/5/divisor);cases++;
 }
 for(int fault=0;fault<3;fault++) {
  crg[0xac/4]=fault==0?0:BIT(13);crg[0x100/4]=fault==1?0:1;
  health=fault==2?-EIO:0;writes=0;
  assert(lya_touch_prepare(&c.hw)==(fault==2?-EIO:-ERANGE)&&writes==0);cases++;
 }
 health=0;crg[0xac/4]=BIT(13);crg[0x100/4]=1;crg[0xf8/4]=0xa5;
 assert(lya_touch_prepare(&c.hw)==0&&crg[0xf8/4]==(0xa5|BIT(10)));cases++;
 for(int failed=0;failed<2;failed++) {
  no_ack=failed;crg[0x1c/4]=BIT(31);
  assert(lya_touch_enable(&c.hw)==(failed?-ETIMEDOUT:0));
  assert(crg[0x10/4]==BIT(30)&&lya_touch_enabled(&c.hw)==!failed);
  assert(crg[0x1c/4]==(BIT(31)|(failed?0:BIT(30))));cases++;
 }
 no_ack=false;crg[0x68/4]=BIT(14)|0x88;
 assert(lya_touch_reset_assert(&r.reset,1)==0&&crg[0x68/4]==(BIT(19)|BIT(14)|0x88));cases++;
 assert(lya_touch_reset_deassert(&r.reset,1)==0&&crg[0x68/4]==(BIT(14)|0x88));cases++;
 no_ack=true;assert(lya_touch_reset_assert(&r.reset,1)==-ETIMEDOUT);cases++;
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_tree(nodes):
    report=json.loads((ROOT/'reports/kernel-ack-charger-hardware-host.json').read_text())
    for name,digest in report['inputs'].items():assert sha(ROOT/name)==digest,name
    dtb=ROOT/report['dtb']['path'];assert sha(dtb)==report['dtb']['sha256']
    expected=canonical_touch(fdt_nodes(dtb.read_bytes()));actual=canonical_touch(nodes)
    for name in ADDED:assert actual[name]==expected[name],name
    return {name:props for name,props in nodes.items() if name not in ADDED}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path)
    args=parser.parse_args()
    WORK.mkdir(parents=True,exist_ok=True)
    manifest_path=BASE/'keymint-test-v37/kernel-inputs.json'
    snapshot_path=BASE/'keymint-test-v37-device/snapshot-index.json'
    manifest=json.loads(manifest_path.read_text());snapshot=json.loads(snapshot_path.read_text())
    overlays={}
    for name,digest in manifest['prepared_files'].items():
        if not (name.endswith(('.dts','.dtsi')) or name in
                ('drivers/soc/hisilicon/Kconfig','drivers/soc/hisilicon/Makefile',
                 'drivers/soc/hisilicon/lya-touch-resources.c')):continue
        item=snapshot[str(Path('work/kernel-ack-6.18/keymint-kernel')/name)]
        path=ROOT/item['path'];assert sha(path)==digest==item['sha256']
        overlays[name]=path.read_bytes()
    original=dict(overlays);fragment,inputs=prepare(overlays)
    assert fragment=='CONFIG_HUAWEI_LYA_HI6523_OBSERVE=y\n'
    resources=overlays['drivers/soc/hisilicon/lya-touch-resources.c'].decode()
    power=(ROOT/'device/huawei/lya/ack/touch/lya-touch-power.c').read_text()
    helpers='\n'.join(function(resources,name) for name in
        ('lya_touch_rate','lya_touch_prepare','lya_touch_gate','lya_touch_enable',
         'lya_touch_enabled','lya_touch_reset_set','lya_touch_reset_assert','lya_touch_reset_deassert'))
    helpers+='\n'+'\n'.join(function(power,name) for name in
                           ('lya_touch_power_register','lya_touch_power_read','lya_touch_power_write'))
    cases=HARDWARE_CASES.replace('reset_assert(&r.reset,1)==-EINVAL','reset_assert(&r.reset,2)==-EINVAL')
    marker=' printf("TOUCH_RESOURCE_CASES_PASSED=%u\\n",cases);'
    assert cases.count(marker)==1;cases=cases.replace(marker,EXTRA+marker)
    src=WORK/'resources-test.c';src.write_text(HARDWARE_STUBS+helpers+cases)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
             '-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(src),'-o',str(WORK/'resources-test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'resources-test')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='TOUCH_RESOURCE_CASES_PASSED=59'
    dt=WORK/'dt';dt.mkdir(exist_ok=True)
    for name,data in overlays.items():
        if name.endswith(('.dts','.dtsi')):(dt/Path(name).name).write_bytes(data)
    dtb=WORK/'charger.dtb'
    p=subprocess.run([shutil.which('dtc'),'-I','dts','-O','dtb','-i',str(dt),'-o',str(dtb),
                      str(dt/'kirin980-lya-ufs-native.dts')],capture_output=True,text=True)
    (WORK/'dtc.log').write_text(p.stdout+p.stderr);assert p.returncode==0,p.stderr
    nodes=fdt_nodes(dtb.read_bytes());after=canonical_touch(nodes)
    baseline=ROOT/'artifacts/kernel-ack-keymint-test-a049fc0b30ec/embedded.dtb'
    before=canonical_touch(fdt_nodes(baseline.read_bytes()))
    assert set(after)-set(before)==set(ADDED)
    assert {name:props for name,props in after.items() if name not in ADDED}==before
    reference=ROOT/'work/touch-battery-reference/live.dtb';ref=fdt_nodes(reference.read_bytes())
    actual=ref['/amba/i2c@FDF0A000'];new=after['/i2c@fdf0a000']
    assert new['reg']==actual['reg'] and new['interrupts']==actual['interrupts']
    assert new['clocks']==[('/touch-resources',(3,)),('/touch-apb-clock',())]
    assert new['resets']==[('/touch-resources',(1,))]
    gate=ref['/clocks@0/crgctrl@0xfff35000/clk_i2c6_acpu']
    assert struct.unpack('>2I',gate['hisilicon,hi3xxx-clkgate'])==(0x10,1<<30)
    i2c7=[p for p in ref.values() if p.get('clock-output-names')==b'clk_i2c7\0']
    assert len(i2c7)==1 and gate['clocks']==i2c7[0]['clocks']
    assert struct.unpack('>4I',actual['reset-controller-reg'])==(0x60,0x64,0x68,19)
    for pin,offset in ((246,0xbc),(247,0xc0)):
        assert ref[f'/pinmux@fff11000/gpio{pin}_pmx_func']['pinctrl-single,pins']==struct.pack('>2I',offset,1)
        pad=ref[f'/pinmux@fff11800/gpio{pin}_cfg_func']
        assert pad['pinctrl-single,pins']==struct.pack('>2I',0xf0+(pin-246)*4,0)
        assert pad['pinctrl-single,drive-strength']==struct.pack('>2I',0x10,0x70)
        assert pad['pinctrl-single,slew-rate']==struct.pack('>2I',0,0x80)
        assert pad['pinctrl-single,bias-pullup']==struct.pack('>4I',0,1,0,1)
        assert pad['pinctrl-single,bias-pulldown']==struct.pack('>4I',0,2,0,2)
    assert after['/pinctrl@fff110bc/i2c6-pins']['pinctrl-single,pins']==struct.pack('>4I',0,1,4,1)
    assert after['/pinctrl@fff118f0/i2c6-pads']['pinctrl-single,drive-strength']==struct.pack('>2I',0x10,0x70)
    assert after['/i2c@fdf0a000/charger@6b']['reg']==ref['/amba/i2c@FDF0A000/hi6523_charger_i2c6@6B']['reg']
    objects=WORK/'objects';objects.mkdir(exist_ok=True)
    compiles=[]
    for name in ('lya-touch-resources.c','lya-hi6523-observe.c','lya-hi6523.h'):
        (objects/name).write_bytes(overlays['drivers/soc/hisilicon/'+name])
    for name in ('lya-touch-resources.c','lya-hi6523-observe.c'):
        source=objects/name;compiles.append(compile_object(source,source.with_suffix('.o'),'drivers/soc/hisilicon',
                                                         configuration=args.configuration))
    if args.configuration:
        inputs.append(args.configuration.resolve())
    inputs.extend((Path(__file__).resolve(),ROOT/'scripts/test_ack_touch_hardware.py',
                   ROOT/'scripts/test_ack_rmi_hwlock.py',ROOT/'scripts/collect_lya_usb_reference.py',
                   ROOT/'scripts/ack_compile_object.py',ROOT/'scripts/prepare_ack_ufs_native_test.py',
                   ROOT/'device/huawei/lya/ack/touch/lya-touch-power.c',manifest_path,snapshot_path,baseline,reference))
    report={'status':'shared_i2c6_resources_and_fixed_charger_observer_host_verified',
            'hardware_tested':False,'resource_cases':59,'prior_resource_cases_preserved':34,
            'new_i2c6_cases':25,'baseline_full_dt_unchanged':True,'added_nodes':list(ADDED),
            'dtb':{'path':str(dtb.relative_to(ROOT)),'sha256':sha(dtb)},
            'command':command,'stdout':result.stdout,'arm64_compiles':compiles,
            'patched_resource_sha256':hashlib.sha256(overlays['drivers/soc/hisilicon/lya-touch-resources.c']).hexdigest(),
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/kernel-ack-charger-hardware-host.json').write_text(json.dumps(report,indent=2)+'\n')
    assert canonical_touch(verify_tree(nodes))==before
    rejected=0
    for node,key in ((ADDED[0],'reg'),(ADDED[1],'pinctrl-single,pins'),
                     (ADDED[2],'reg'),(ADDED[3],'pinctrl-single,drive-strength'),
                     (ADDED[4],'clocks'),(ADDED[4],'resets'),
                     (ADDED[4],'interrupts'),(ADDED[5],'huawei,observe-charger')):
        corrupt={name:dict(props) for name,props in nodes.items()};del corrupt[node][key]
        try:verify_tree(corrupt)
        except (AssertionError,KeyError):rejected+=1
        else:raise AssertionError('Missing charger resource accepted: '+node+':'+key)
    report['invalid_dt_variants_rejected']=rejected
    (ROOT/'reports/kernel-ack-charger-hardware-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip());print('I2C6_DT_GEOMETRY_AND_TWO_ARM64_OBJECTS_VERIFIED')


if __name__=='__main__':
    main()
