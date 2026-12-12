#!/usr/bin/env python3
"""Check the exact running resource image and live DT; optional RAM-only pressure."""
from lya_local import NATIVE_SERIAL
import argparse
import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import tarfile

from elftools.elf.elffile import ELFFile
from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
SERIAL = NATIVE_SERIAL
TRIAL = ROOT / 'reports/kernel-ack-ufs-resources-dt-fix-device.json'
PREP = ROOT / 'reports/kernel-ack-ufs-resources-preparation.json'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_id(notes):
    offset, ids = 0, []
    while offset < len(notes):
        namesz, descsz, kind = struct.unpack_from('<III', notes, offset)
        offset += 12
        name = notes[offset:offset + namesz]
        offset = (offset + namesz + 3) & ~3
        desc = notes[offset:offset + descsz]
        assert len(desc) == descsz
        offset = (offset + descsz + 3) & ~3
        if name.rstrip(b'\0') == b'GNU' and kind == 3:
            ids.append(desc.hex())
    assert len(ids) == 1, 'Missing or ambiguous GNU build ID'
    return ids[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    parser.add_argument('--memory-pressure-mib', type=int, default=0, choices=[0, 128, 256])
    args = parser.parse_args()
    assert re.fullmatch(r'[a-z0-9-]+', args.label)
    out = ROOT / 'work/kernel-ack-6.18/ufs-resources-dt-fix-device' / args.label
    assert not out.exists(), 'Preserve prior evidence; use a new label'
    trial = json.loads(TRIAL.read_text())
    prep = json.loads(PREP.read_text())
    assert sha(PREP) == trial['preparation_report_sha256']
    assert trial['full_partition_readback_verified'] and trial['ramdisk_partition_unchanged_verified']
    assert trial['kernel_sha256'] == prep['kernel']['sha256']
    assert sha(ROOT / prep['kernel']['path']) == trial['kernel_sha256']
    out.mkdir(parents=True)

    def remote(command, timeout=30):
        result = subprocess.run(['adb', '-s', SERIAL, 'exec-out', *command],
                                capture_output=True, timeout=timeout)
        assert result.returncode == 0, (command, result.returncode, result.stderr)
        return result.stdout

    def capture(name, command):
        data = remote(command)
        (out / name).write_bytes(data)
        return data

    identity = capture('identity.txt', ['sh', '-c',
        'id -u; uname -r; cat /proc/sys/kernel/random/boot_id; cat /proc/uptime'])
    lines = identity.decode().splitlines()
    assert lines[0] == '0' and lines[1].startswith('6.18.')
    assert lines[2] != trial['before_boot_id']
    assert float(lines[3].split()[0]) >= 30, 'Check after init-memory release'
    notes = capture('notes.bin', ['cat', '/sys/kernel/notes'])
    with (ROOT / prep['artifacts']['vmlinux']['path']).open('rb') as f:
        expected_id = build_id(ELFFile(f).get_section_by_name('.notes').data())
    assert build_id(notes) == expected_id, 'Running kernel build ID differs'

    pressure = '/tmp/lya-dt-lifetime-pressure'
    if args.memory_pressure_mib:
        result = remote(['/system/bin/toybox', 'dd', 'if=/dev/zero', 'of=' + pressure,
                         'bs=1048576', 'count=' + str(args.memory_pressure_mib)])
        (out / 'ram-pressure.txt').write_bytes(result)
        size = remote(['/system/bin/toybox', 'stat', '-c', '%s', pressure])
        assert int(size) == args.memory_pressure_mib * 1048576

    try:
        dt = capture('live.dtb', ['cat', '/sys/firmware/fdt'])
        assert dt == (ROOT / prep['artifacts']['embedded.dtb']['path']).read_bytes()
        tree = capture('live-of.tar', ['/system/bin/toybox', 'tar', '-C',
                                       '/sys/firmware/devicetree/base', '-cf', '-', '.'])
        files = {}
        with tarfile.open(fileobj=io.BytesIO(tree)) as archive:
            for member in archive:
                if member.isfile():
                    files['/' + member.name.removeprefix('./')] = archive.extractfile(member).read()
        count = 0
        for node, properties in fdt_nodes(dt).items():
            for name, value in properties.items():
                key = node.rstrip('/') + '/' + name
                assert files.get(key) == value, 'Live OF property differs: ' + key
                count += 1
        rails = []
        for index, name, voltage in [(1, 'ldo15', 2950000), (2, 'ldo23', 3200000)]:
            base = '/sys/class/regulator/regulator.' + str(index)
            values = {key: remote(['cat', base + '/' + key]).decode().strip()
                      for key in ['name', 'state', 'microvolts']}
            (out / (name + '.json')).write_text(json.dumps(values, indent=2) + '\n')
            assert values == dict(name=name, state='enabled', microvolts=str(voltage))
            rails.append(values)
        udc = capture('udc.txt', ['cat', '/sys/class/udc/ff100000.dwc3/state'])
        assert udc.strip() == b'configured'
        dmesg = capture('dmesg.txt', ['dmesg']).decode(errors='replace')
        assert 'Freeing unused kernel memory' in dmesg
        for bad in ['Internal error:', 'Oops:', 'Kernel panic', 'BUG:', 'WARNING:']:
            assert bad not in dmesg, 'Kernel diagnostic found: ' + bad
        taint = capture('tainted.txt', ['cat', '/proc/sys/kernel/tainted'])
        assert taint.strip() == b'0'
    finally:
        if args.memory_pressure_mib:
            remote(['/system/bin/toybox', 'rm', '-f', pressure])

    evidence = {str(p.relative_to(ROOT)): sha(p) for p in out.iterdir() if p.is_file()}
    result = dict(observed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  boot_id=lines[2], uptime_seconds=float(lines[3].split()[0]),
                  kernel_build_id=expected_id, live_dt_exact=True,
                  live_of_properties_verified=count, rails=rails, usb_udc='configured',
                  memory_pressure_mib=args.memory_pressure_mib, kernel_tainted=0,
                  verifier_sha256=sha(Path(__file__)), evidence=evidence)
    trial.setdefault('runtime_verifications', []).append(result)
    trial.update(status='corrected_ack_live_dt_and_usb_verified',
                 dt_lifetime_hardware_verified=True, ufs_access_verified=False,
                 android_graphics_verified=False)
    TRIAL.write_text(json.dumps(trial, indent=2) + '\n')
    print('ACK_LIVE_DT_AND_USB_VERIFIED', count, 'properties;',
          args.memory_pressure_mib, 'MiB RAM pressure;', 'build', expected_id)


if __name__ == '__main__':
    main()
