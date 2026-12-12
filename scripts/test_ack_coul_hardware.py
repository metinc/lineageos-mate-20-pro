#!/usr/bin/env python3
"""Compile the calibrated observer extension and compare its complete DT delta."""
import hashlib
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess

from ack_coul_hardware import prepare, calibration, verify_tree
from ack_compile_object import compile_object
from collect_lya_usb_reference import fdt_nodes
from test_ack_touch_hardware import canonical_touch

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
WORK = ROOT / 'work/touch-battery-port/coul-hardware'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path)
    args=parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    manifest_path = BASE / 'keymint-test-v34/kernel-inputs.json'
    manifest = json.loads(manifest_path.read_text())
    # V34 supplies the frozen USB/display/touch inputs. Preparing a
    # later candidate changes keymint-kernel; do not silently test that new tree.
    snapshot_path = BASE/'keymint-test-v34-device/snapshot-index.json'
    snapshot = json.loads(snapshot_path.read_text())
    overlays = {}
    for name, digest in manifest['prepared_files'].items():
        if not (name.endswith(('.dts','.dtsi')) or name in
                ('drivers/soc/hisilicon/Kconfig','drivers/soc/hisilicon/Makefile')):
            continue
        key = str(Path('work/kernel-ack-6.18/keymint-kernel')/name)
        item = snapshot[key];assert item['sha256'] == digest
        path = ROOT/item['path']
        assert sha(path) == digest, name
        overlays[name] = path.read_bytes()
    before = dict(overlays)
    fragment, inputs = prepare(overlays)
    assert fragment == 'CONFIG_HUAWEI_LYA_COUL_OBSERVE=y\n'
    dt = WORK / 'dt'; dt.mkdir(exist_ok=True)
    dtc = shutil.which('dtc'); assert dtc
    trees = {}
    for label, files in (('before', before), ('after', overlays)):
        for name, data in files.items():
            if name.endswith(('.dts', '.dtsi')):
                (dt / Path(name).name).write_bytes(data)
        dest = WORK / (label + '.dtb')
        p = subprocess.run([dtc, '-I', 'dts', '-O', 'dtb', '-i', str(dt), '-o', str(dest),
                            str(dt / 'kirin980-lya-ufs-native.dts')], text=True, capture_output=True)
        (WORK / (label + '.dtc.log')).write_text(p.stdout + p.stderr)
        assert p.returncode == 0, p.stderr
        trees[label] = canonical_touch(fdt_nodes(dest.read_bytes()))
    values, _ = calibration()
    expected = {'compatible': b'huawei,lya-coul-observe\0',
                'hisilicon,pmic': '/spmi/pmic@9', 'huawei,observe-coul': b''}
    expected.update({'huawei,' + key: struct.pack('>I', value & 0xffffffff)
                     for key, value in values.items()})
    assert trees['after'].pop('/coul-observer') == expected
    assert trees['after'] == trees['before'], 'Observer changed baseline USB/UFS/display/touch DT'
    linked=fdt_nodes((WORK/'after.dtb').read_bytes())
    assert canonical_touch(verify_tree(linked)) == trees['before']
    rejected=0
    for key in expected:
        corrupt={name:dict(props) for name,props in linked.items()}
        del corrupt['/coul-observer'][key]
        try:
            verify_tree(corrupt)
        except AssertionError:
            rejected+=1
        else:
            raise AssertionError('Missing Coul property accepted: '+key)
    src = ROOT / 'device/huawei/lya/ack/battery/lya-coul-observe.c'
    compiled = compile_object(src, WORK / 'lya-coul-observe.o', 'drivers/soc/hisilicon',
                              configuration=args.configuration)
    if args.configuration:
        inputs.append(args.configuration.resolve())
    inputs.extend((Path(__file__).resolve(), ROOT/'scripts/ack_compile_object.py', ROOT/'scripts/ack_rmi_hwlock.py',
                   ROOT/'scripts/collect_lya_usb_reference.py', ROOT/'scripts/test_ack_touch_hardware.py',
                   manifest_path, snapshot_path))
    report = {'status': 'calibrated_coul_observer_dt_extension_and_arm64_object_verified',
              'hardware_tested': False, 'kernel_link_tested': False,
              'soc_temperature_charging_status_implemented': False,
              'calibration': values, 'baseline_dt_unchanged': True,
              'missing_property_variants_rejected': rejected,
              'baseline_manifest': str(manifest_path.relative_to(ROOT)),
              'dtb': {'path': str((WORK/'after.dtb').relative_to(ROOT)), 'sha256': sha(WORK/'after.dtb')},
              'arm64_compile': compiled,
              'inputs': {str(path.relative_to(ROOT)): sha(path) for path in inputs}}
    (ROOT/'reports/kernel-ack-coul-hardware-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print('COUL_CALIBRATION_NV_SYSFS_AND_DT_MATCH; ONLY_OBSERVER_DT_ADDED; ARM64_OBJECT_COMPILED')


if __name__ == '__main__':
    main()
