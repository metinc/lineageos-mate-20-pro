#!/usr/bin/env python3
"""Compare the GPU diagnostic DT with the device-tested V48 DT and exact additions."""
import hashlib
import argparse
import json
import struct
from pathlib import Path

from ack_geometry import target_build
from collect_lya_usb_reference import fdt_nodes
from test_ack_touch_hardware import canonical_touch

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/kernel-ack-keymint-test-5f831082ca48'


def sha(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()


def normalize(nodes):
    result = canonical_touch(nodes)
    handles = {int.from_bytes(v['phandle'], 'big'): k for k, v in nodes.items() if 'phandle' in v}
    for node, key in [('/battery-power', 'hisilicon,charger'),
                      ('/battery-power', 'hisilicon,coul'),
                      ('/lya-cpu-vote-clock', 'huawei,cpu-temperature')]:
        if node in nodes:
            result[node][key] = handles[int.from_bytes(nodes[node][key], 'big')]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('v76', 'v77', 'v78', 'v79', 'v80', 'v81', 'v82', 'v83', 'v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v149'), default='v76')
    args = parser.parse_args()
    assert sha(BASE / 'kernel.img') == '5f831082ca4894a7d87c1544028c2ecb1b092803bcc01d43567c083da729d50c'
    assert sha(BASE / 'embedded.dtb') == 'da057ff0f43f6259437cb13ce34186bfe1248e6b0c00740bd7921504cb8d2ff3'
    device = json.loads((ROOT / 'reports/kernel-ack-keymint-test-v48-device.json').read_text())
    assert device['kernel_sha256'] == sha(BASE / 'kernel.img')
    assert device['android_boot_completed'] and device['reference_partitions_readback_verified']
    out = target_build('lya_keymint_test')
    raw = (out / 'Image').read_bytes()
    symbols = {w[2]: int(w[0], 16) for line in (out / 'System.map').read_text().splitlines()
               if len(w := line.split()) == 3}
    off = symbols['__dtb_start'] - symbols['_text']
    magic, size = struct.unpack_from('>II', raw, off)
    assert magic == 0xd00dfeed
    nodes = fdt_nodes(raw[off:off + size])
    handles = {int.from_bytes(v['phandle'], 'big'): k for k, v in nodes.items() if 'phandle' in v}
    def ref(props, name, expected):
        assert handles[int.from_bytes(props.pop(name), 'big')] == expected
    def words(*v):
        return struct.pack('>' + 'I' * len(v), *v)
    def take(path):
        return dict(nodes[path])
    gpu = take('/gpu@e82c0000')
    ref(gpu, 'interrupt-parent', '/interrupt-controller@ea000000')
    ref(gpu, 'clocks', '/lya-gpu-power')
    ref(gpu, 'mali-supply', '/lya-gpu-power')
    assert gpu == {'compatible': b'hisilicon,kirin980-mali\0arm,mali-bifrost\0',
                   'reg': words(0, 0xe82c0000, 0, 0x4000),
                   'interrupts': words(0, 258, 4, 0, 259, 4, 0, 260, 4),
                   'interrupt-names': b'job\0mmu\0gpu\0', 'status': b'okay\0',
                   'huawei,diagnostic-defer-until-armed': b''}
    power = take('/lya-gpu-power')
    ref(power, 'hisilicon,gpu-power-owner', '/usb-voltage@fff31000')
    ref(power, 'hisilicon,gpu-pctrl', '/syscon@e8a09000')
    ref(power, 'huawei,cpu-temperature', '/lya-cpu-temperature')
    power.pop('phandle')
    assert power == {'compatible': b'huawei,kirin980-lya-gpu-resources\0',
                     'huawei,experimental-gpu-resources': b'', '#clock-cells': words(0),
                     'regulator-name': b'lya-gpu-power\0', 'status': b'okay\0',
                     'huawei,diagnostic-defer-until-armed': b''}
    irq = take('/dss-irq@e8612000')
    ref(irq, 'interrupt-parent', '/interrupt-controller@ea000000')
    irq.pop('phandle')
    if args.version in ('v83', 'v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v149'):
        assert irq.pop('huawei,diagnostic-irq-trace') == b''
    manifest_path = ROOT / f'work/kernel-ack-6.18/keymint-test-{args.version}/kernel-inputs.json'
    if manifest_path.exists() and json.loads(manifest_path.read_text()).get('experimental_dss_underflow'):
        assert irq.pop('huawei,diagnostic-dss-underflow') == b''
    assert irq == {'compatible': b'huawei,kirin980-lya-dss-irq\0',
                   'reg': words(0, 0xe8612000, 0, 0x1000, 0, 0xe867d000, 0, 0x1000),
                   'interrupts': words(0, 245, 4), 'huawei,experimental-dss-irq': b'',
                   'status': b'okay\0', 'huawei,diagnostic-defer-until-armed': b''}
    display = take('/boot-display@e8650000')
    ref(display, 'huawei,dss-irq', '/dss-irq@e8612000')
    adjusted = {k: dict(v) for k, v in nodes.items()}
    adjusted['/boot-display@e8650000'].pop('huawei,dss-irq')
    assert adjusted['/boot-display@e8650000'].pop('huawei,diagnostic-rdma-debug') == b''
    if args.version in ('v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v149'):
        disp = adjusted['/boot-display@e8650000']
        assert disp.pop('huawei,experimental-ldi-clock') == b''
        ref(disp, 'hisilicon,ldi-voltage', '/usb-voltage@fff31000')
        clocks = struct.unpack('>IIII', disp.pop('clocks'))
        assert handles[clocks[0]] == handles[clocks[2]] == '/usb-clocks'
        assert clocks[1::2] == (5, 9)
        assert disp.pop('clock-names') == b'ldi-ppll0\0ldi-ppll2\0'
        usb = adjusted['/usb-clocks']
        assert usb.pop('hisilicon,enable-ldi-ppll2') == b''
        ref(usb, 'hisilicon,ldi-pmctrl-syscon', '/usb-voltage@fff31000')
    if args.version in ('v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v149'):
        assert adjusted['/boot-display@e8650000'].pop('huawei,experimental-dss-recycle') == b''
    for prop in ('huawei,experimental-cma-buffers', 'huawei,experimental-dss-vblank',
                 'huawei,experimental-dss-hold', 'huawei,experimental-dss-kms-direct'):
        assert adjusted['/boot-display@e8650000'].pop(prop) == b''
    assert adjusted['/usb-voltage@fff31000'].pop('huawei,enable-gpu-power') == b''
    for path in ('/gpu@e82c0000', '/lya-gpu-power', '/dss-irq@e8612000'):
        del adjusted[path]
    baseline = fdt_nodes((BASE / 'embedded.dtb').read_bytes())
    if args.version in ('v80', 'v81', 'v82', 'v83', 'v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v149'):
        manifest = json.loads((ROOT / f'work/kernel-ack-6.18/keymint-test-{args.version}/kernel-inputs.json').read_text())
        assert not manifest['battery_power_supply_enabled'] and '/battery-power' not in adjusted
        assert baseline['/battery-power']['huawei,learned-full-microamp-hours'] == words(4013409)
        del baseline['/battery-power']
    if args.version in ('v77', 'v78', 'v79'):
        manifest = json.loads((ROOT / f'work/kernel-ack-6.18/keymint-test-{args.version}/kernel-inputs.json').read_text())
        from ack_battery_power import parameters
        _, pinned, _ = parameters(ROOT / manifest['battery_power_parameters']['state_report'])
        assert pinned == manifest['battery_power_parameters']
        full = manifest['battery_power_parameters']['learned_full_uah']
        assert adjusted['/battery-power']['huawei,learned-full-microamp-hours'] == words(full)
        assert baseline['/battery-power']['huawei,learned-full-microamp-hours'] == words(4013409)
        adjusted['/battery-power']['huawei,learned-full-microamp-hours'] = words(4013409)
    assert normalize(adjusted) == normalize(baseline)
    report = {'status': f'{args.version}_exact_gpu_display_and_pinned_battery_delta_against_device_tested_v48_verified',
              'image_sha256': sha(out / 'Image'), 'reference_dtb_sha256': sha(BASE / 'embedded.dtb'),
              'reference_device_report_sha256': sha(ROOT / 'reports/kernel-ack-keymint-test-v48-device.json'),
              'hardware_tested': False,
              'limitations': ['Device-tree equivalence and node values do not prove firmware, interrupts, DMA or GPU operation.']}
    (ROOT / f'reports/ack-gpu-diag-tree-{args.version}-host.json').write_text(json.dumps(report, indent=2) + '\n')
    print('GPU_DIAGNOSTIC_TREE_DELTA_VERIFIED')


if __name__ == '__main__':
    main()
