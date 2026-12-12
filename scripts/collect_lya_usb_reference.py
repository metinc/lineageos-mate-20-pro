#!/usr/bin/env python3
"""Collect read-only USB/Type-C/power facts from the pinned running 4.9 reference.

No connect/root/reboot/reset/bind/mount/property-write commands are issued.
Existing su is used only for the fixed read commands below. Raw FDT and dmesg
remain in the local work directory; they may contain identifiers/boot seeds.
"""
from lya_local import REFERENCE_SERIAL, USB_REFERENCE_ADB
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SERIAL = REFERENCE_SERIAL
KERNEL_SHA256 = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
BOOT_ID = '5f15b5bc-b668-422b-8602-ae6365a8ffdc'
RELEASE = '4.9.148-lya-diag-20261108+'

IDENTITY = (r'''serial=$(getprop ro.serialno)
[ "$serial" = @REFERENCE_SERIAL@ ] || exit 71
printf 'serial=%s\n' "$serial"
printf 'boot_id='; cat /proc/sys/kernel/random/boot_id
printf 'release='; uname -r
printf 'version='; cat /proc/version
printf 'boot_completed='; getprop sys.boot_completed
printf 'uid='; id -u
printf 'kernel_partition='; sha256sum /dev/block/sdd40
'''.replace('@REFERENCE_SERIAL@', REFERENCE_SERIAL))

# Only named, ordinary framework attributes are read. Never read raw I2C/SPMI
# registers, DWC3 regdump, devmem, clear-on-read IRQ/event registers or PD FIFOs.
READ_ATTRIBUTES = r'''
attrs() {
    path="$1"; shift
    [ -e "$path" ] || return 0
    printf '\nPATH %s\n' "$path"
    readlink -f "$path"
    for key in "$@"; do
        if [ -r "$path/$key" ]; then
            printf 'ATTR %s\n' "$key"
            cat "$path/$key"
            printf '\n'
        fi
    done
    for key in driver of_node subsystem; do
        if [ -L "$path/$key" ]; then
            printf 'LINK %s ' "$key"
            readlink -f "$path/$key"
        fi
    done
    return 0
}
'''

COMMANDS = {
    'live.dtb': 'cat /sys/firmware/fdt',
    'clock-summary.txt': 'cat /sys/kernel/debug/clk/clk_summary',
    'regulator-summary.txt': 'cat /sys/kernel/debug/regulator/regulator_summary',
    'interrupts.txt': 'cat /proc/interrupts',
    'dmesg.txt': 'dmesg',
    'udc.txt': READ_ATTRIBUTES + r'''
for path in /sys/class/udc/*; do
    attrs "$path" state function current_speed maximum_speed is_otg is_selfpowered a_hnp_support a_alt_hnp_support b_hnp_enable
done
''',
    'typec-role.txt': READ_ATTRIBUTES + r'''
for path in /sys/class/typec/* /sys/class/dual_role_usb/* /sys/class/tcpc/* /sys/class/usb_role/*; do
    attrs "$path" name mode supported_modes data_role power_role preferred_role port_type power_operation_mode vconn_source accessory_mode orientation usb_power_delivery_revision role
done
''',
    'bus-bindings.txt': READ_ATTRIBUTES + r'''
for path in /sys/bus/i2c/devices/* /sys/bus/spmi/devices/*; do
    attrs "$path" name modalias uevent
done
for path in /sys/bus/platform/devices/*usb* /sys/bus/platform/devices/*dwc* /sys/bus/platform/devices/*type* /sys/bus/platform/devices/*tcpc* /sys/bus/platform/devices/*pd_dpm* /sys/bus/platform/devices/*spmi* /sys/bus/platform/devices/*pmic*; do
    attrs "$path" modalias uevent resource
done
''',
    'power-supply.txt': READ_ATTRIBUTES + r'''
for path in /sys/class/power_supply/*; do
    attrs "$path" type status online present health capacity voltage_now current_now temp charge_type usb_type input_current_limit voltage_max current_max
done
''',
    'gadget-configuration.txt': READ_ATTRIBUTES + r'''
for path in /config/usb_gadget/* /sys/kernel/config/usb_gadget/*; do
    attrs "$path" UDC idVendor idProduct bcdUSB bcdDevice bDeviceClass bDeviceSubClass bDeviceProtocol
    for cfg in "$path"/configs/*; do
        attrs "$cfg" MaxPower bmAttributes
        for function in "$cfg"/*; do
            if [ -L "$function" ]; then printf 'FUNCTION %s ' "$function"; readlink "$function"; fi
        done
    done
done
for prop in sys.usb.config sys.usb.state sys.usb.controller sys.usb.configfs sys.usb.ffs.ready persist.sys.usb.config ro.adb.secure service.adb.root; do
    printf 'PROP %s=' "$prop"; getprop "$prop"
done
''',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity_fields(data):
    result = {}
    for line in data.decode('utf-8', errors='strict').splitlines():
        key, separator, value = line.partition('=')
        if separator and key in {'serial', 'boot_id', 'release', 'version', 'boot_completed', 'uid', 'kernel_partition'}:
            if key in result:
                raise ValueError('Duplicate identity field: '+key)
            result[key] = value.strip()
    return result


def validate_identity(fields, expected_boot):
    expected = {'serial': SERIAL, 'boot_id': expected_boot, 'release': RELEASE,
                'boot_completed': '1', 'uid': '0'}
    for key, value in expected.items():
        if fields.get(key) != value:
            raise ValueError(f'Reference identity mismatch for {key}: {fields.get(key)!r}')
    if not fields.get('kernel_partition', '').startswith(KERNEL_SHA256+' '):
        raise ValueError('Full reference kernel partition hash differs')
    if '#25 SMP PREEMPT' not in fields.get('version', ''):
        raise ValueError('Reference kernel build is not #25')


def clock_tree(data):
    """Parse CCF indentation; equal rates are never treated as parent edges."""
    stack, clocks = [], []
    for number, line in enumerate(data.decode(errors='replace').splitlines(), 1):
        match = re.fullmatch(r'(\s*)(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(-?\d+)\s*', line)
        if not match:
            continue
        indent, name, enable, prepare, rate, accuracy, phase = match.groups()
        depth = len(indent.expandtabs(8))
        while stack and stack[-1][0] >= depth:
            stack.pop()
        ancestors = [item[1] for item in reversed(stack)]
        clocks.append({'name': name, 'parent': ancestors[0] if ancestors else None,
                       'ancestors': ancestors, 'enable_count': int(enable), 'prepare_count': int(prepare),
                       'rate_hz': int(rate), 'accuracy': int(accuracy), 'phase': int(phase), 'source_line': number})
        stack.append((depth, name))
    selected = [row for row in clocks if re.search(r'usb|tcxo|abb_192', row['name'], re.I)]
    needed = {name for row in selected for name in [row['name']]+row['ancestors']}
    return {'source': 'clock-summary.txt', 'clocks': [row for row in clocks if row['name'] in needed],
            'limitation': 'CCF framework state and indentation only; not an independent electrical or register measurement.'}


def fdt_nodes(blob):
    """Strict FDT token reader; keeps property bytes exact, no guessed bindings."""
    if len(blob) < 40:
        raise ValueError('Truncated FDT header')
    magic, total, off_struct, off_strings, _, version, _, _, strings_size, struct_size = struct.unpack_from('>10I', blob)
    if magic != 0xd00dfeed or version < 17 or total > len(blob):
        raise ValueError('Invalid FDT header/version/size')
    if off_struct+struct_size > total or off_strings+strings_size > total:
        raise ValueError('FDT block outside total size')
    strings, end = blob[off_strings:off_strings+strings_size], off_struct+struct_size
    cursor, stack, nodes = off_struct, [], {}
    while cursor < end:
        token = struct.unpack_from('>I', blob, cursor)[0]; cursor += 4
        if token == 1:
            nul = blob.index(0, cursor, end)
            name = blob[cursor:nul].decode('ascii')
            stack.append(name)
            path = '/'+('/'.join(stack[1:]))
            nodes[path] = {}
            cursor = (nul+4) & ~3
        elif token == 2:
            if not stack:
                raise ValueError('FDT END_NODE underflow')
            stack.pop()
        elif token == 3:
            if not stack or cursor+8 > end:
                raise ValueError('FDT property outside node')
            length, name_offset = struct.unpack_from('>2I', blob, cursor); cursor += 8
            if name_offset >= len(strings) or cursor+length > end:
                raise ValueError('FDT property outside bounds')
            name = strings[name_offset:strings.index(0, name_offset)].decode('ascii')
            nodes['/'+('/'.join(stack[1:]))][name] = blob[cursor:cursor+length]
            cursor = (cursor+length+3) & ~3
        elif token == 4:
            continue
        elif token == 9:
            if stack:
                raise ValueError('FDT END with unclosed nodes')
            return nodes
        else:
            raise ValueError('Invalid FDT token '+str(token))
    raise ValueError('No FDT END token')


def focused_fdt(blob):
    nodes = fdt_nodes(blob)
    phandles = {int.from_bytes(props[key], 'big'): path for path, props in nodes.items()
                for key in ['phandle', 'linux,phandle'] if len(props.get(key, b'')) == 4}
    selected = {path for path, props in nodes.items() if re.search(
        r'usb|dwc3|type.?c|tcpc|pd_dpm|pmic|spmi|ldo23|fusb|rt171|tusb',
        path+' '+props.get('compatible', b'').decode(errors='replace'), re.I)}
    # Add referenced provider nodes. Cell matches are marked as candidates:
    # binding-specific clock/reset argument counts are intentionally not guessed.
    candidates = {}
    for path in sorted(selected):
        for key, raw in nodes[path].items():
            if key in ['clocks', 'resets', 'phys', 'interrupt-parent', 'pinctrl-0'] or key.endswith('-supply'):
                if len(raw) % 4 == 0:
                    refs = [phandles[n] for n in struct.unpack('>'+str(len(raw)//4)+'I', raw) if n in phandles]
                    candidates[path+'#'+key] = refs
    selected.update(target for refs in candidates.values() for target in refs)
    def describe(raw):
        result = {'hex': raw.hex()}
        if len(raw) % 4 == 0:
            result['be32_cells'] = list(struct.unpack('>'+str(len(raw)//4)+'I', raw))
        if raw.endswith(b'\0') and all(c in [0, 9, 10, 13] or 32 <= c < 127 for c in raw):
            result['strings'] = raw[:-1].decode('ascii').split('\0')
        return result
    return {'source': 'live.dtb', 'phandle_to_node': {str(k): v for k, v in sorted(phandles.items())},
            'nodes': {path: {key: describe(value) for key, value in sorted(nodes[path].items())}
                      for path in sorted(selected)},
            'candidate_provider_references': candidates,
            'limitation': 'Raw live properties; PMIC SID/clock args/quirks need binding-specific interpretation. No /chosen seeds copied to this summary.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', default=USB_REFERENCE_ADB, help='ADB transport; hardware serial remains pinned')
    parser.add_argument('--expected-boot-id', default=BOOT_ID)
    parser.add_argument('--output', type=Path, required=True, help='New local directory; never overwrite a collection')
    parser.add_argument('--plan', action='store_true', help='Print fixed commands without contacting ADB or writing files')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_.:-]+', args.target) or not re.fullmatch(r'[0-9a-f-]{36}', args.expected_boot_id):
        parser.error('Invalid target or boot ID')
    if args.plan:
        print(json.dumps({'identity': IDENTITY, 'commands': COMMANDS}, indent=2, sort_keys=True))
        return
    if args.output.exists():
        parser.error('Output directory already exists')
    def read(command, timeout=30):
        return subprocess.run(['adb', '-s', args.target, 'shell', '-T', 'su -c '+shlex.quote(command)],
                              capture_output=True, timeout=timeout)
    initial = read(IDENTITY)
    if initial.returncode:
        raise SystemExit('Read-only identity preflight failed: '+initial.stderr.decode(errors='replace'))
    identity = identity_fields(initial.stdout)
    validate_identity(identity, args.expected_boot_id)
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = {'schema_version': 1, 'status': 'collecting', 'target': args.target,
                'collector_source_sha256': digest(Path(__file__).read_bytes()),
                'identity_before': identity, 'expected_kernel_sha256': KERNEL_SHA256,
                'device_mutations_requested': False, 'raw_files_local_only': True, 'files': {}, 'errors': []}
    def save(name, data, command=None):
        (args.output/name).write_bytes(data)
        manifest['files'][name] = {'bytes': len(data), 'sha256': digest(data)}
        if command is not None:
            manifest['files'][name]['read_command_sha256'] = digest(command.encode())
    try:
        save('identity-before.txt', initial.stdout, IDENTITY)
        for name, command in sorted(COMMANDS.items()):
            try:
                result = read(command)
                save(name, result.stdout, command)
                manifest['files'][name]['exit_code'] = result.returncode
                if result.stderr:
                    save(name+'.stderr', result.stderr)
                if result.returncode:
                    manifest['errors'].append({'file': name, 'exit_code': result.returncode})
            except subprocess.TimeoutExpired:
                manifest['errors'].append({'file': name, 'error': 'read timeout'})
        for name, source, parse in [('clock-tree.json', 'clock-summary.txt', clock_tree),
                                    ('live-usb-fdt.json', 'live.dtb', focused_fdt)]:
            if source in manifest['files'] and manifest['files'][source].get('exit_code') == 0:
                save(name, (json.dumps(parse((args.output/source).read_bytes()), indent=2, sort_keys=True)+'\n').encode())
        final = read(IDENTITY)
        if final.returncode:
            raise ValueError('Final identity command failed')
        save('identity-after.txt', final.stdout, IDENTITY)
        manifest['identity_after'] = identity_fields(final.stdout)
        validate_identity(manifest['identity_after'], args.expected_boot_id)
        if manifest['identity_after'] != identity:
            raise ValueError('Reference identity changed during collection')
        manifest['status'] = 'complete_with_optional_read_errors' if manifest['errors'] else 'complete'
    except Exception as exc:
        manifest['status'] = 'failed'
        manifest['errors'].append({'fatal': str(exc)})
        raise
    finally:
        (args.output/'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True)+'\n')
    print(args.output/'manifest.json')


if __name__ == '__main__':
    main()
