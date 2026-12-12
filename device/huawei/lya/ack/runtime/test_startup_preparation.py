#!/usr/bin/env python3
"""Check startup CPIO deltas, historical immutability and credential separation."""
import argparse
import json
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT/'scripts'))
import prepare_ack_usb_startup_initramfs as preparation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.manifest.read_text())
    old, before, hashes = preparation.baseline()
    payload = (ROOT/report['cpio']).read_bytes()
    entries = preparation.read_archive(payload)
    preparation.verify_entries(entries, report['entries'])
    assert preparation.digest(payload) == report['cpio_sha256']
    assert len(payload) == report['cpio_bytes']
    assert report['historical_artifact']['files'] == hashes
    assert report['historical_artifact']['unchanged']
    assert len(entries) == (63 if report['dummy_test_only'] else 57)
    added = {'sbin', 'sbin/lya-usb-init', 'dev/null'}
    if report['dummy_test_only']:
        added |= {'test', 'test/trusted.pem', 'test/untrusted.pem', 'system/bin/lya-usb-test',
                  'system/bin/lya-property-test', 'system/bin/lya-socket-probe'}
    assert set(entries)-set(before) == added
    assert not set(before)-set(entries)
    changed = {name for name in before if entries[name] != before[name]}
    assert changed <= {'init', 'adb_keys', 'etc/lya-udc'}
    assert entries['dev/null'] == (stat.S_IFCHR | 0o666, b'', 1, 3)
    assert entries['sbin/lya-usb-init'][0] == stat.S_IFREG | 0o755
    assert preparation.digest(entries['init'][1]) == report['startup_wrapper']['elf_sha256']
    assert preparation.digest(entries['sbin/lya-usb-init'][1]) == report['supervisor']['sha256']
    assert report['startup_wrapper']['elf_info']['interpreter'] is None
    assert report['startup_wrapper']['elf_info']['needed'] == []
    assert report['startup_wrapper']['watchdog_automatic_reboot'] is False
    assert report['startup_wrapper']['watchdog_seconds'] == [5, 15, 30, 60]
    assert report['authentication_disabled'] is False and report['tcp_fallback_allowed'] is False
    assert entries['adb_keys'][0] == stat.S_IFREG | 0o444
    if report['dummy_test_only']:
        assert not report['physical_device_allowed'] and not report['ready_for_kernel_integration']
        assert report['contains_disposable_test_private_keys']
        assert entries['etc/lya-udc'][1] == b'dummy_udc.0\n'
        assert b'disposable-qemu-only' in entries['adb_keys'][1]
    else:
        assert report['physical_device_allowed'] and report['ready_for_kernel_integration']
        assert report['associated_qemu_usb_evidence']
        assert report['supervisor']['byte_identical_to_original']
        assert entries['sbin/lya-usb-init'][1] == before['init'][1]
        assert not report['contains_disposable_test_private_keys']
        for name, (mode, data, _, _) in entries.items():
            assert not name.startswith('test/') and not name.endswith('.pem')
            assert 'lya-usb-test' not in name and 'lya-socket-probe' not in name
            if stat.S_ISREG(mode):
                assert b'-----BEGIN PRIVATE KEY-----' not in data
        assert b'lya-usb-test' not in entries['sbin/lya-usb-init'][1]
    for source, expected in report['source_hashes'].items():
        assert preparation.digest((ROOT/source).read_bytes()) == expected, source
    recovery = json.loads((ROOT/'reports/kernel-ack-usb-recovery-runtime.json').read_text())
    for name, record in recovery['files'].items():
        assert preparation.digest(entries[name][1]) == record['sha256']
    result = {'status': 'passed', 'cpio_sha256': report['cpio_sha256'],
              'entries_checked': len(entries), 'dummy_test_only': report['dummy_test_only'],
              'historical_archive_and_manifest_unchanged': True,
              'only_expected_archive_deltas': True, 'credentials_separated': True,
              'original_recovery_files_identical': len(recovery['files']),
              'production_supervisor_identical': report['supervisor']['byte_identical_to_original'],
              'source_hashes_current': True,
              'verifier_sha256': preparation.digest(Path(__file__).read_bytes())}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
