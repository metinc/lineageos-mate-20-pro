"""Prepare the opt-in Linux power_supply consumer of existing LYA providers."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct

from ack_rmi_hwlock import replace_once
from collect_lya_usb_reference import fdt_nodes
from lya_battery_profiles import profiles, c_initializer, c_resistance_initializer

ROOT=Path(__file__).resolve().parents[1]
FILES=ROOT/'device/huawei/lya/ack/battery'
PROPERTIES=(('learned-full-microamp-hours','learned_full_uah'),
            ('charge-cycles-hundredths','cycle_hundredths'),
            ('design-capacity-microamp-hours','design_uah'),
            ('termination-percent','termination_percent'))
USB_NODE='/usb2-dwc3/dwc3@ff100000'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_tree(nodes, settings):
    """Validate the complete consumer node and resolve its provider handles."""
    power=nodes['/battery-power']
    expected={'compatible':b'huawei,lya-battery-power\0'}
    if settings.get('conservative_charge_control'):
        expected['huawei,conservative-charge-control']=b''
    handles={int.from_bytes(props['phandle'],'big'):name
             for name,props in nodes.items() if 'phandle' in props}
    for key,target in (('hisilicon,coul','/coul-observer'),
                       ('hisilicon,charger','/i2c@fdf0a000/charger@6b')):
        value=power[key]
        assert len(value)==4 and handles.get(int.from_bytes(value,'big'))==target,key
        expected[key]=value
    for name,key in PROPERTIES:
        expected['huawei,'+name]=struct.pack('>I',settings[key])
    assert power==expected, '/battery-power has unexpected or incorrect properties'
    assert not any(name.startswith('/battery-power/') for name in nodes)
    base={name:props for name,props in nodes.items() if name!='/battery-power'}
    if settings.get('conservative_charge_control'):
        props=dict(base[USB_NODE])
        assert props.pop('usb-psy-name')==b'lya-usb\0'
        base[USB_NODE]=props
    return base


def parameters(state_path):
    reference_path=ROOT/'reports/lya-battery-model-reference.json'
    reference=json.loads(reference_path.read_text())
    if state_path is None:
        return reference['selected_model'], {
            'model': 'YA', 'design_uah': 4200000,
            'termination_percent': reference['actual_core_options']['soc_at_term'],
            'termination_current_ua': 160000, 'calibration_source': 'nvme',
        }, [reference_path]
    for name,digest in reference['inputs'].items():assert sha(ROOT/name)==digest,name
    model=[m for m in profiles() if m['type']=='YA'][0]
    assert model==reference['selected_model']
    assert reference['actual_core_options']['current_full_enable']==0
    assert reference['actual_core_options']['low_temp_opt_enable']==0
    state=json.loads(state_path.read_text());raw_path=ROOT/state['raw_path'];raw=raw_path.read_bytes()
    assert len(raw)==384 and sha(raw_path)==state['raw_sha256'] and not state['nv_writes_requested']
    for i,item in enumerate((316,317,392)):
        assert struct.unpack_from('<iII',raw,i*128)==(0,1,item)
    values=dict(zip(('cycles_hundredths','v_gain','v_offset','c_gain','c_offset','limit_fcc_uah'),struct.unpack_from('<6i',raw,24)))
    assert values==state['fields']
    assert [values[k] for k in ('v_gain','v_offset','c_gain','c_offset')]==[1001609,-16798,980200,0]
    assert struct.unpack_from('<4i',raw,152)==(1001609,-16798,980200,0)
    assert not any(struct.unpack_from('<10h',raw,48)) and not any(struct.unpack_from('<10h',raw,68))
    assert 100000<=values['limit_fcc_uah']<=10000000 and 0<=values['cycles_hundredths']<=100000000
    power=ROOT/'work/touch-battery-reference/power.txt'
    design_mah=int(re.search(r'^POWER_SUPPLY_CHARGE_FULL_DESIGN=(\d+)$',power.read_text(),re.M).group(1))
    assert design_mah==4200
    live_dt=ROOT/'work/touch-battery-reference/live.dtb'
    iterm=int.from_bytes(fdt_nodes(live_dt.read_bytes())['/charging_core']['iterm'],'big')
    assert iterm==160, 'Unqualified battery termination current'
    result={'model':'YA','learned_full_uah':values['limit_fcc_uah'],
            'cycle_hundredths':values['cycles_hundredths'],'design_uah':design_mah*1000,
            'termination_percent':reference['actual_core_options']['soc_at_term'],
            'termination_current_ua':iterm*1000,
            'state_boot_id':state['boot_id'],'state_report':str(state_path.relative_to(ROOT)),
            'state_report_sha256':sha(state_path)}
    return model,result,[reference_path,state_path,raw_path,power,live_dt,ROOT/'scripts/lya_battery_profiles.py']


def model_header(model,termination_current_ua):
    def array(values):return '{'+','.join(map(str,values))+'}'
    def lut(xs,ys):return '{.cols='+str(len(xs))+',.x='+array(xs)+',.y='+array(ys)+'}'
    text='/* SPDX-License-Identifier: GPL-2.0-only */\n/* Generated from the actual reference DT; see battery model audit. */\n'
    text+='#define LYA_MODEL_NAME "YA"\n'
    text+='#define LYA_TERMINATION_CURRENT_UA '+str(termination_current_ua)+'\n'
    text+='static const struct lya_battery_ocv_lut lya_model_ocv='+c_initializer(model)+';\n'
    text+='static const struct lya_battery_fcc_lut lya_model_temperature='+lut(model['temperature_c'],model['fcc_mah'])+';\n'
    text+='static const struct lya_battery_fcc_lut lya_model_age='+lut(model['age_cycles'],model['age_percent'])+';\n'
    text+='static const struct lya_battery_sf_lut lya_model_resistance='+c_resistance_initializer(model)+';\n'
    text+='static const struct lya_battery_load_model lya_model_load={&lya_model_ocv,&lya_model_resistance,'+str(model['default_rbatt_milliohm'])+','+str(model['delta_rbatt_milliohm'])+',3200};\n'
    return text.encode()


def prepare(overlays,state_path):
    model,settings,inputs=parameters(state_path)
    control=os.environ.get('LYA_CHARGE_CONTROL','0')
    if control not in ('0','1'):
        raise ValueError('LYA_CHARGE_CONTROL must be 0 or 1')
    if control=='1':
        settings['conservative_charge_control']=True
    inputs.extend((Path(__file__).resolve(),ROOT/'scripts/ack_rmi_hwlock.py'))
    for name in ('lya-battery-power.c','lya-battery-providers.h','lya-battery-coul-provider.inc',
                 'lya-battery-charger-provider.inc','lya-battery-load.h','lya-battery-lookup.h',
                 'lya-charge-policy.h','lya-charge-termination.h','lya-hi6523.h',
                 'lya-hi6523-control.h','lya-hi6523-fcp.inc'):
        path=FILES/name;inputs.append(path);overlays['drivers/soc/hisilicon/'+name]=path.read_bytes()
    vbus_header=ROOT/'device/huawei/lya/ack/input/lya-pmic-vbus.h'
    inputs.append(vbus_header)
    overlays['include/linux/lya-pmic-vbus.h']=vbus_header.read_bytes()
    overlays['include/linux/lya-battery-providers.h'] = (FILES/'lya-battery-providers.h').read_bytes()
    # The retained observer already carries its ADC extension. Extend only its
    # fixed read allowlist, preserving that transport and the original owner.
    inputs.append(FILES/'lya-coul-observe.c')
    name='drivers/soc/hisilicon/lya-coul-observe.c'
    if state_path is None:
        nvme = FILES.parent / 'ufs'
        for source, target in (
                (nvme / 'lya-nvme.c', 'drivers/soc/hisilicon/lya-nvme.c'),
                (nvme / 'lya-nvme.h', 'include/linux/lya-nvme.h')):
            inputs.append(source)
            overlays[target] = source.read_bytes()
        overlays['drivers/soc/hisilicon/Makefile'] += (
            b'\nobj-$(CONFIG_HUAWEI_LYA_NVME_CALIBRATION) += lya-nvme.o\n')
        kconfig = 'drivers/soc/hisilicon/Kconfig'
        overlays[kconfig] = replace_once(overlays[kconfig].decode(), 'endmenu', '''config HUAWEI_LYA_NVME_CALIBRATION
	bool "Huawei LYA on-device factory records"
	depends on ARM64 && OF && BLOCK
	select CRC32
	help
	  Read factory records from the installed Huawei NVME partition.

endmenu''').encode()
        observer = overlays[name].decode()
        observer = replace_once(observer, '#include "lya-coul-v700.h"',
                                '#include "lya-coul-v700.h"\n#include <linux/lya-nvme.h>')
        observer = replace_once(observer, '\tstruct lya_coul_calibration *c;\n',
                                '\tstruct lya_coul_calibration *c;\n\tstruct lya_nvme_battery nv;\n')
        begin = '\tif (of_property_read_s32(dev->of_node, "huawei,v-gain"'
        end = '\tnp = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);'
        start = observer.index(begin)
        stop = observer.index(end, start)
        observer = observer[:start] + '''	ret = lya_nvme_read_battery(&nv);
	if (ret)
		return dev_err_probe(dev, ret, "Coul NV calibration unavailable\\n");
	c->v_gain = nv.v_gain;
	c->v_offset = nv.v_offset;
	c->c_gain = nv.c_gain;
	c->c_offset = nv.c_offset;
	if (of_property_read_u32(dev->of_node, "huawei,sense-milliohm", &c->sense_milliohm) ||
	    !lya_coul_calibration_valid(c))
		return -EINVAL;
''' + observer[stop:]
        overlays[name] = observer.encode()
        dts = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-coul.dtsi'
        overlays[dts], count = re.subn(rb'(?m)^\s*huawei,[vc]-(?:gain|offset)\s*=.*;\n',
                                      b'', overlays[dts])
        if count != 4:
            raise ValueError('Expected four legacy Coul calibration properties')
    overlays[name]=replace_once(overlays[name].decode(),
        '(address == 0x2fc && length == 1);',
        '((address == 0x2fc || address == 0x006) && length == 1);').encode()
    overlays['drivers/soc/hisilicon/lya-battery-model.h']=model_header(model,settings['termination_current_ua'])
    for driver,provider in (('lya-coul-observe.c','lya-battery-coul-provider.inc'),
                            ('lya-hi6523-observe.c','lya-battery-charger-provider.inc')):
        name='drivers/soc/hisilicon/'+driver
        overlays[name]=replace_once(overlays[name].decode(),'MODULE_LICENSE("GPL");',
                                    '#include "'+provider+'"\nMODULE_LICENSE("GPL");').encode()
    name='drivers/soc/hisilicon/lya-hi6523-observe.c'
    overlays[name]=replace_once(overlays[name].decode(),
        'static struct attribute *lya_hi6523_attrs[] = { &dev_attr_sample.attr, NULL };',
        'static ssize_t configuration_show(struct device *dev, struct device_attribute *attr, char *buf);\n'
        'static ssize_t vbus_voltage_mv_show(struct device *dev, struct device_attribute *attr, char *buf);\n'
        'static DEVICE_ATTR_RO(configuration);\n'
        'static DEVICE_ATTR_ADMIN_RO(vbus_voltage_mv);\n'
        'static struct attribute *lya_hi6523_attrs[] = {\n'
        '\t&dev_attr_sample.attr, &dev_attr_configuration.attr, &dev_attr_vbus_voltage_mv.attr, NULL,\n'
        '};').encode()
    overlays['drivers/soc/hisilicon/Makefile']+=b'\nobj-$(CONFIG_HUAWEI_LYA_BATTERY_POWER) += lya-battery-power.o\n'
    name='drivers/soc/hisilicon/Kconfig'
    overlays[name]=replace_once(overlays[name].decode(),'endmenu','''config HUAWEI_LYA_BATTERY_POWER
\tbool "Mate20Pro measured battery/USB power supplies"
\tdepends on POWER_SUPPLY && HUAWEI_LYA_COUL_OBSERVE && HUAWEI_LYA_HI6523_OBSERVE
\thelp
\t  Publish calibrated Coul/NTC and charger observations with the selected
\t  battery model. Optional DT-selected conservative Hi6523 control;
\t  no calibration/NV writes.

endmenu''').encode()
    tree='''/ {
 battery-power {
  compatible = "huawei,lya-battery-power";
  hisilicon,coul = <&{/coul-observer}>;
  hisilicon,charger = <&{/i2c@fdf0a000/charger@6b}>;
'''
    for name,key in PROPERTIES:
        if key in settings:
            tree+='  huawei,'+name+' = <'+str(settings[key])+'>;\n'
    if control=='1':
        tree+='  huawei,conservative-charge-control;\n'
    tree+=' };\n};\n'
    if control=='1':
        tree+='&{'+USB_NODE+'} { usb-psy-name = "lya-usb"; };\n'
    overlays['arch/arm64/boot/dts/hisilicon/kirin980-lya-battery-power.dtsi']=tree.encode()
    overlays['arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts']+=b'\n/include/ "kirin980-lya-battery-power.dtsi"\n'
    return 'CONFIG_POWER_SUPPLY=y\nCONFIG_HUAWEI_LYA_BATTERY_POWER=y\n',inputs,settings
