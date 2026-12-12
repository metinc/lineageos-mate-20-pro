#!/usr/bin/env python3
"""Record exact LYA touch/power resources from captured reference evidence."""
import hashlib
import json
from pathlib import Path
import re
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / 'work/touch-battery-reference'
MODERN = ROOT / 'work/reference/huawei-lya-harmony4'


def identity(path):
    data = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest()}


def main():
    nodes = fdt_nodes((CAPTURE / 'live.dtb').read_bytes())
    handles = {int.from_bytes(p['phandle'], 'big'): name
               for name, p in nodes.items() if 'phandle' in p}

    def cell(path, key):
        return struct.unpack('>I', nodes[path][key])[0]

    def ref(path, key):
        return handles[cell(path, key)]

    # Locate the exact project instead of silently choosing another panel.
    projects = [name for name in nodes if name.rsplit('/', 1)[-1] == 'LAYA171300']
    assert len(projects) == 1, projects
    project = projects[0]
    assert cell(project, 'ic_type') == 6
    controller = '/ts_kit/touchscreen@70'
    assert cell(controller, 'ic_type') == 6
    assert cell(controller, 'is_multi_protocal') == 2
    chip = (CAPTURE / 'touch-chip-attributes.txt').read_text()
    assert 'synaptics-LAYA171300-BOE-02 18 00 81' in chip
    source = MODERN / 'selected/Code_Opensource/kernel'
    header = source / 'drivers/devkit/tpkit/3_0/panel/synaptics/synaptics.h'
    enum = re.search(r'enum synaptics_ic_type\s*{([^}]+)}', header.read_text()).group(1)
    names = [item.strip().split('=')[0].strip() for item in enum.split(',') if item.strip()]
    assert names[6] == 'SYNAPTICS_S3706'
    selected = {
        '/ts_kit', project, '/ts_kit/touchscreen@70',
        '/amba/i2c@FDF0B000', '/hwspinlock', '/pctrl@e8a09000',
        '/battery', '/coul_core', '/spmi@FFF24000/pmic@0/hi6421v700_coul@1',
        '/amba/gpio@e8a0c000', '/amba/gpio@fff0f000',
    }
    for key in ('ts-kit-vcc-supply', 'ts-kit-iovdd-supply'):
        selected.add(ref(controller, key))
    # Include clock/pinctrl/GPIO providers recursively. Keep raw property bytes
    # authoritative; phandle integers must not be guessed to be ASCII strings.
    queue = ['/amba/i2c@FDF0B000', '/ts_kit', project]
    while queue:
        path = queue.pop()
        for key, data in nodes[path].items():
            if key not in ('clocks', 'pinctrl-0', 'pinctrl-1', 'irq_gpio', 'reset_gpio'):
                continue
            cells = struct.unpack('>' + 'I' * (len(data) // 4), data)
            i = 0
            while i < len(cells):
                provider = handles[cells[i]]
                if provider not in selected:
                    selected.add(provider)
                    queue.append(provider)
                count_key = '#clock-cells' if key == 'clocks' else '#gpio-cells'
                count = cell(provider, count_key) if key in ('clocks', 'irq_gpio', 'reset_gpio') else 0
                i += count + 1
    relevant = {'compatible', 'reg', 'interrupt-parent', 'interrupts',
                'bus_type', 'bus_id', 'product', 'irq_gpio', 'reset_gpio',
                'need_i2c_hwlock', 'slave_address', 'ic_type', 'is_multi_protocal',
                'clocks', 'clock-names', '#clock-cells', '#gpio-cells',
                'clock-frequency', 'clock-mult', 'clock-div', 'clock-rate',
                'clock-output-names', 'hisilicon,hi3xxx-clkgate',
                'hisilicon,hi3xxx-clkdiv', 'hisilicon,hi3xxx-clkmux',
                'reset-reg-base', 'reset-controller-reg', 'pinctrl-names',
                'pinctrl-0', 'pinctrl-1', 'pinctrl-single,pins',
                'pinctrl-single,bits', 'function-mask', 'gpio-controller',
                'interrupt-controller', '#interrupt-cells', 'r_pcb', 'r_coul_mohm',
                'adc_batt_id', 'adc_batt_temp', 'current_offset_a',
                'regulator-name', 'regulator-min-microvolt', 'regulator-max-microvolt',
                'hisilicon,hisi-ctrl', 'hisilicon,hisi-vset',
                'hisilicon,hisi-vset-table', 'hisilicon,hisi-n-voltages',
                'hwlock,register-width', 'hwlock,bits-per-single',
                'hwlock,groups', 'hwlock,offset',
                'ts-kit-iovdd-supply', 'ts-kit-iovdd-value',
                'ts-kit-vcc-supply', 'ts-kit-vcc-value'}
    properties = {name: {key: {'hex': value.hex(), **({'u32': list(struct.unpack('>' + 'I' * (len(value) // 4), value))}
                                  if value and len(value) % 4 == 0 else {})}
                         for key, value in nodes[name].items() if key in relevant}
                  for name in sorted(selected)}
    calibration = (CAPTURE / 'coul-calibration.txt').read_text()
    values = {name: int(re.search(r'ATTR:' + name + r'\s+(-?\d+)', calibration).group(1))
              for name in ('ate_v_offset_a', 'ate_v_offset_b', 'pl_v_offset_a',
                           'pl_v_offset_b', 'pl_c_offset_a', 'pl_c_offset_b', 'real_soc')}
    files = [header, source / 'drivers/devkit/tpkit/3_0/panel/synaptics/synaptics.c',
             source / 'drivers/devkit/tpkit/3_0/huawei_ts_kit_core.c',
             source / 'drivers/hwspinlock/vendor_hwspinlock.c',
             source / 'drivers/i2c/busses/i2c_v300_designware.c',
             source / 'drivers/power/hisi/coul/pmic6xxx/pmic6xxx_coul.c',
             source / 'drivers/power/hisi/coul/pmic6xxx/pmic6421v700_coul.h',
             source / 'drivers/power/hisi/coul/coul_core.c']
    checked = set()
    for manifest_name in ('touch-battery-selected-manifest.json', 'coul-selected-manifest.json',
                          'touch-bus-selected-manifest.json'):
        manifest = json.loads((MODERN / manifest_name).read_text())
        for path in files:
            key = str(path.relative_to(MODERN / 'selected'))
            if key in manifest:
                assert identity(path)['sha256'] == manifest[key]['sha256'], key
                checked.add(path)
    assert checked == set(files), set(files) - checked
    report = {
        'status': 'reference_hardware_resources_and_newer_huawei_paths_identified',
        'touch_verified_under_ack': False, 'live_battery_verified_under_ack': False,
        'touch': {'project': project, 'vendor': 'Synaptics', 'source_enum': names[6],
                  'controller_identity_query_pending': True, 'protocol_variant': 2,
                  'i2c_bus': 7, 'i2c_address': 112, 'reset_gpio': 15, 'irq_gpio': 212,
                  'hardware_lock': 28, 'reuse_existing_ack_hwspinlock_provider': True,
                  'vcc_microvolt': cell(controller, 'ts-kit-vcc-value'),
                  'iovdd_microvolt': cell(controller, 'ts-kit-iovdd-value')},
        'battery': {'pmic': 'Hi6421V700', 'reference_calibration': values,
                    'capacity_semantics': 'Internal real_soc differs from Android reported capacity; do not expose last saved SOC as live telemetry.',
                    'units': 'Translate vendor mAh/mV properties to standard power_supply micro-units where required.'},
        'dt_properties': properties,
        'capture_inputs': [identity(CAPTURE / name) for name in
                           ('live.dtb', 'config.gz', 'identity.txt', 'touch-chip-attributes.txt',
                            'input.txt', 'power.txt', 'coul-calibration.txt')],
        'modern_source_inputs': [identity(path) for path in files],
        'inspector': identity(Path(__file__).resolve()),
    }
    path = ROOT / 'reports/lya-touch-battery-reference.json'
    path.write_text(json.dumps(report, indent=2) + '\n')
    print('LYA_TOUCH_BATTERY_REFERENCE: project enum S3706, lock28, LDO17/29; live ACK integration pending')


if __name__ == '__main__':
    main()
