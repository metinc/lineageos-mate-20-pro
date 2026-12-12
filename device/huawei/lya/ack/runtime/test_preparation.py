#!/usr/bin/env python3
"""Audit the produced phone archive and exercise public-key refusal cases."""
import argparse
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_ack_usb_initramfs as preparation


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    report = json.loads(args.manifest.read_text())
    assert not report['dummy_test_only'] and not report['contains_disposable_test_private_keys']
    assert report['ready_for_kernel_integration'] and report['associated_qemu_usb_evidence']
    payload = (ROOT / report['cpio']).read_bytes()
    assert len(payload) == report['cpio_bytes'] and digest(payload) == report['cpio_sha256']
    entries = {}
    offset = 0
    while True:
        assert payload[offset:offset+6] == b'070701'
        fields = [int(payload[offset+6+i*8:offset+14+i*8], 16) for i in range(13)]
        offset += 110
        name = payload[offset:offset+fields[11]-1].decode()
        assert payload[offset+fields[11]-1] == 0
        offset = (offset + fields[11] + 3) & ~3
        data = payload[offset:offset+fields[6]]
        offset = (offset + fields[6] + 3) & ~3
        if name == 'TRAILER!!!':
            break
        assert not name.startswith('/') and '..' not in Path(name).parts and name not in entries
        assert fields[2:4] == [0, 0] and fields[5] == 0
        entries[name] = (fields[1], data)
    assert not any(payload[offset:]) and set(entries) == set(report['entries'])
    for name, (mode, data) in entries.items():
        declared = report['entries'][name]
        assert oct(mode) == declared['mode'] and len(data) == declared['bytes']
        assert digest(data) == declared['sha256']
        assert not name.startswith('test/') and not name.endswith('.pem')
        assert 'lya-usb-test' not in name and 'lya-socket-probe' not in name
    mode, public = entries['adb_keys']
    assert mode == stat.S_IFREG | 0o444 and digest(public) == report['public_key']['sha256']
    assert b'lya-usb-test' not in entries['init'][1]
    original = json.loads((ROOT / 'reports/kernel-ack-usb-recovery-runtime.json').read_text())
    for name, expected in original['files'].items():
        assert digest(entries[name][1]) == expected['sha256']
    for path, expected in report['source_hashes'].items():
        assert digest((ROOT / path).read_bytes()) == expected, path
    negative = []
    with tempfile.TemporaryDirectory(prefix='key-negative-', dir=ROOT / 'work/kernel-ack-6.18/usb-userspace') as tmp:
        tmp = Path(tmp)
        cases = {'wrong-extension': (tmp / 'fake-private', public),
                 'two-keys': (tmp / 'two.pub', public.strip() + b'\n' + public),
                 'invalid-base64': (tmp / 'bad.pub', b'!' * 720)}
        raw = bytearray(base64.b64decode(public.split()[0]))
        raw[264] ^= 1
        cases['invalid-montgomery'] = (tmp / 'rr.pub', base64.b64encode(raw) + b' test@qemu\n')
        for name, (path, content) in cases.items():
            path.write_bytes(content)
            try:
                preparation.public_key(path)
            except ValueError:
                negative.append(name)
            else:
                raise AssertionError('Key incorrectly accepted: ' + name)
        (tmp / 'link.pub').symlink_to(tmp / 'two.pub')
        try:
            preparation.public_key(tmp / 'link.pub')
        except ValueError:
            negative.append('symlink')
        else:
            raise AssertionError('Symlink incorrectly accepted')
    output = {'status': 'passed', 'cpio_sha256': digest(payload), 'entries_checked': len(entries),
              'original_recovery_files_identical': len(original['files']),
              'no_test_client_or_private_key_entries': True, 'compiled_source_hashes_current': True,
              'public_key_negative_cases': negative, 'script_sha256': digest(Path(__file__).read_bytes())}
    path = ROOT / 'work/kernel-ack-6.18/usb-userspace/archive-review.json'
    path.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
