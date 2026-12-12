"""Opt-in read-only V700 Coul observer with this phone's verified calibration.

Does not publish capacity or register an Android-facing power_supply. The
factory gains must agree in the captured NV records and independent sysfs.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/battery'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def calibration():
    report_path = ROOT / 'reports/lya-battery-nv-reference.json'
    report = json.loads(report_path.read_text())
    assert report['calibration_matches_independent_reference_sysfs']
    assert not report['nv_writes_requested']
    raw_path = ROOT / report['raw_path']
    assert sha(raw_path) == report['raw_sha256']
    raw = raw_path.read_bytes(); assert len(raw) == 384
    inputs = [report_path, raw_path]
    for name, digest in report['interpretation_inputs'].items():
        path = ROOT / name; assert sha(path) == digest, name
        inputs.append(path)
    keys = ('v_offset_a', 'v_offset_b', 'c_offset_a', 'c_offset_b')
    first, second = report['records'][:2]
    assert (first['number'], second['number']) == (316, 317)
    for index, record in enumerate((first, second)):
        offset = index * 128
        assert struct.unpack_from('<iII', raw, offset) == (0, 1, record['number'])
        values = struct.unpack_from('<4i', raw, offset + (28 if index == 0 else 24))
        assert values == tuple(record['fields'][key] for key in keys)
    sysfs = (ROOT / 'work/touch-battery-reference/coul-calibration.txt').read_text()
    values = [first['fields'][key] for key in keys]
    for key, value in zip(keys, values):
        assert second['fields'][key] == value
        assert int(re.search(r'ATTR:pl_' + key + r'\s+(-?\d+)', sysfs).group(1)) == value
    # Sense resistance comes from the live reference DT, not a calibration default.
    from collect_lya_usb_reference import fdt_nodes
    dt_path = ROOT / 'work/touch-battery-reference/live.dtb'; inputs.append(dt_path)
    sense, = struct.unpack('>I', fdt_nodes(dt_path.read_bytes())['/coul_core']['r_coul_mohm'])
    assert 1 <= sense <= 10
    assert 500000 <= values[0] <= 2000000 and 500000 <= values[2] <= 2000000
    assert abs(values[1]) <= 1000000 and abs(values[3]) <= 1000000
    return dict(zip(('v-gain', 'v-offset', 'c-gain', 'c-offset', 'sense-milliohm'), values + [sense])), inputs


def prepare(overlays):
    values, inputs = calibration()
    inputs.append(Path(__file__).resolve())
    for name in ('lya-coul-observe.c', 'lya-coul-v700.h'):
        path = FILES / name; inputs.append(path)
        overlays['drivers/soc/hisilicon/' + name] = path.read_bytes()
    overlays['drivers/soc/hisilicon/Makefile'] += b'\nobj-$(CONFIG_HUAWEI_LYA_COUL_OBSERVE) += lya-coul-observe.o\n'
    name = 'drivers/soc/hisilicon/Kconfig'
    overlays[name] = replace_once(overlays[name].decode(), 'endmenu', '''config HUAWEI_LYA_COUL_OBSERVE
\tbool "Mate20Pro read-only V700 Coul diagnostic samples"
\tdepends on ARM64 && OF && HUAWEI_LYA_DIAG && SPMI
\thelp
\t  Read calibrated ADC and charge counters through the existing secure
\t  SPMI provider. No charging control or Android battery percentage.

endmenu''').encode()
    tree = '/ {\n\tcoul-observer {\n\t\tcompatible = "huawei,lya-coul-observe";\n'
    tree += '\t\thisilicon,pmic = <&{/spmi/pmic@9}>;\n\t\thuawei,observe-coul;\n'
    for key, value in values.items():
        tree += f'\t\thuawei,{key} = <({value})>;\n'
    tree += '\t};\n};\n'
    overlays['arch/arm64/boot/dts/hisilicon/kirin980-lya-coul.dtsi'] = tree.encode()
    name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
    assert b'kirin980-lya-coul' not in overlays[name]
    overlays[name] += b'\n/include/ "kirin980-lya-coul.dtsi"\n'
    return 'CONFIG_HUAWEI_LYA_COUL_OBSERVE=y\n', inputs


def verify_tree(nodes):
    """Validate the actual linked observer, returning the untouched base tree."""
    from prepare_ack_ufs_native_test import canonical
    values, _ = calibration()
    expected = {'compatible': b'huawei,lya-coul-observe\0',
                'hisilicon,pmic': '/spmi/pmic@9', 'huawei,observe-coul': b''}
    expected.update({'huawei,' + key: struct.pack('>I', value & 0xffffffff)
                     for key, value in values.items()})
    assert canonical(nodes)['/coul-observer'] == expected
    return {name: props for name, props in nodes.items() if name != '/coul-observer'}
