#!/usr/bin/env python3
"""Reject bad startup inputs/proofs/archives using production validation code."""
import argparse
import copy
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT/'scripts'))
import prepare_ack_usb_startup_initramfs as preparation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--proof', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    proof = json.loads(args.proof.read_text())
    assert manifest['ready_for_kernel_integration'] and not manifest['dummy_test_only']
    archive = ROOT/manifest['cpio']
    payload = archive.read_bytes()
    entries = preparation.read_archive(payload)
    preparation.verify_entries(entries, manifest['entries'])
    protected = {str(p): preparation.digest(p.read_bytes()) for p in
                 (args.manifest, args.proof, archive)}
    protected.update(preparation.baseline()[2])
    artifact_names = sorted(p.name for p in (ROOT/'artifacts').iterdir())
    results = []

    def rejects(name, action):
        try:
            action()
        except ValueError as error:
            results.append({'case': name, 'status': 'passed', 'rejection': str(error)})
        else:
            raise AssertionError('Unexpected acceptance: '+name)

    def cli_reject(name, options):
        command = [sys.executable, str(ROOT/'scripts/prepare_ack_usb_startup_initramfs.py'), *options]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=20)
        assert result.returncode == 2 and 'error:' in result.stderr, (name, result.stderr)
        results.append({'case': name, 'status': 'passed', 'exit_code': result.returncode,
                        'rejection': result.stderr.splitlines()[-1]})

    key = '/tmp/startup-negative-unused.pub'  # CLI rejects before reading it.
    cli_reject('production_without_public_key', [])
    cli_reject('production_without_system_proof', ['--public-key', key])
    cli_reject('dummy_with_external_public_key', ['--dummy-test', '--public-key', key])
    cli_reject('dummy_with_production_proof', ['--dummy-test', '--verified-dummy-report', str(args.proof)])
    cli_reject('dummy_with_physical_udc', ['--dummy-test', '--udc', 'other.dwc3'])
    cli_reject('invalid_udc_path', ['--public-key', key, '--verified-dummy-report', str(args.proof),
                                   '--udc', '../device'])
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='negative-fixtures-', dir=args.report.parent) as temporary:
        directory = Path(temporary)
        candidate = directory/'proof.json'
        assert preparation.evidence(args.proof, manifest['source_hashes'], manifest['init_sha256'])
        required = ['test_credentials_only', 'startup_runtime_test', 'dtb_randomness_disabled',
                    'missing_console_confirmed', 'pid1_preserved', 'watchdog_observed',
                    'watchdog_complete', 'watchdog_reaped', 'watchdog_proc_diagnostics_verified',
                    'authentication_proof_complete', 'no_proc_mount_before_exec']
        variants = [('status', 'failed'), ('physical_device_used', True),
                    *[(field, False) for field in required],
                    *[(field, '0'*64) for field in ('runner_sha256', 'cpio_sha256',
                      'kernel_sha256', 'log_sha256', 'manifest_sha256')]]
        for field, value in variants:
            changed = copy.deepcopy(proof)
            changed[field] = value
            candidate.write_text(json.dumps(changed))
            rejects('proof_'+field, lambda: preparation.evidence(
                candidate, manifest['source_hashes'], manifest['init_sha256']))
        changed = copy.deepcopy(proof)
        changed['argv'][changed['argv'].index('-machine')+1] = 'virt'
        candidate.write_text(json.dumps(changed))
        rejects('proof_rng_seed_machine', lambda: preparation.evidence(
            candidate, manifest['source_hashes'], manifest['init_sha256']))
        rejects('proof_wrapper_mismatch', lambda: preparation.evidence(
            args.proof, manifest['source_hashes'], '0'*64))
        changed_sources = dict(manifest['source_hashes'])
        changed_sources['device/huawei/lya/ack/runtime/early-init.c'] = '0'*64
        rejects('proof_source_mismatch', lambda: preparation.evidence(
            args.proof, changed_sources, manifest['init_sha256']))

        small = preparation.original.archive([('a', stat.S_IFREG|0o644, b'abc', 0, 0)])
        assert preparation.read_archive(small)['a'][1] == b'abc'
        rejects('cpio_bad_magic', lambda: preparation.read_archive(b'000000'+small[6:]))
        rejects('cpio_truncated', lambda: preparation.read_archive(small[:120]))
        rejects('cpio_trailing_nonzero', lambda: preparation.read_archive(small[:-1]+b'!'))
        for field, value in ((2, 1), (3, 1), (5, 1), (11, 0), (12, 1)):
            changed = bytearray(small)
            changed[6+field*8:14+field*8] = f'{value:08x}'.encode()
            rejects('cpio_header_field_'+str(field), lambda: preparation.read_archive(bytes(changed)))
        for name in ('/absolute', '../escape'):
            changed = preparation.original.archive([(name, stat.S_IFREG|0o644, b'x', 0, 0)])
            rejects('cpio_path_'+name, lambda: preparation.read_archive(changed))
        duplicate = preparation.original.archive([('a', stat.S_IFREG|0o644, b'a', 0, 0)]*2)
        rejects('cpio_duplicate', lambda: preparation.read_archive(duplicate))
        for field, value in [('mode', '0o100600'), ('sha256', '0'*64), ('uid', 1),
                             ('bytes', 999), ('rdev_major', 99)]:
            declared = copy.deepcopy(manifest['entries'])
            declared['init'][field] = value
            rejects('manifest_'+field, lambda: preparation.verify_entries(entries, declared))

        # Invoke the exact archive verifier with internally coherent manifests,
        # ensuring rejection checks the allowed baseline delta, not just a hash.
        mutations = {
            'private_key_entry': lambda data: data.update({'test/leak.pem': (stat.S_IFREG|0o400, b'fixture', 0, 0)}),
            'recovery_adbd_changed': lambda data: data.update({'system/bin/adbd': (stat.S_IFREG|0o755, b'bad', 0, 0)}),
            'public_key_writable': lambda data: data.update({'adb_keys': (stat.S_IFREG|0o600, data['adb_keys'][1], 0, 0)}),
            'null_device_wrong_major': lambda data: data.update({'dev/null': (stat.S_IFCHR|0o666, b'', 2, 3)}),
            'missing_recovery_file': lambda data: data.pop('system/bin/adbd'),
            'supervisor_changed': lambda data: data.update({'sbin/lya-usb-init': (stat.S_IFREG|0o755, b'bad', 0, 0)}),
        }
        for name, mutate in mutations.items():
            changed = dict(entries)
            mutate(changed)
            bad_archive = directory/'candidate.cpio'
            bad_archive.write_bytes(preparation.original.archive([(name, *value) for name, value in changed.items()]))
            declared = copy.deepcopy(manifest)
            declared.update({'cpio': str(bad_archive), 'cpio_bytes': bad_archive.stat().st_size,
                             'cpio_sha256': preparation.digest(bad_archive.read_bytes())})
            declared['entries'] = {n: {'mode': oct(mode), 'bytes': len(data),
                'sha256': preparation.digest(data), 'uid': 0, 'gid': 0,
                'rdev_major': major, 'rdev_minor': minor}
                for n, (mode, data, major, minor) in changed.items()}
            path = directory/'candidate.json'
            path.write_text(json.dumps(declared))
            result = subprocess.run([sys.executable, str(ROOT/'device/huawei/lya/ack/runtime/test_startup_preparation.py'),
                str(path), '--report', str(directory/'should-not-exist.json')], cwd=ROOT,
                capture_output=True, text=True, timeout=20)
            assert result.returncode == 1 and 'AssertionError' in result.stderr, (name, result.stderr)
            assert not (directory/'should-not-exist.json').exists()
            results.append({'case': 'archive_delta_'+name, 'status': 'passed', 'exit_code': result.returncode})

    for path, expected in protected.items():
        assert preparation.digest(Path(path).read_bytes()) == expected, path
    assert artifact_names == sorted(p.name for p in (ROOT/'artifacts').iterdir())
    report = {'status': 'passed', 'case_count': len(results), 'cases': results,
              'script_sha256': preparation.digest(Path(__file__).read_bytes()),
              'production_cpio_sha256': manifest['cpio_sha256'],
              'system_proof_sha256': preparation.digest(args.proof.read_bytes()),
              'protected_files_unchanged': protected, 'new_artifacts_created': False,
              'device_contacted': False, 'virtual_machine_started': False,
              'limits': ['Calls actual validators with isolated fixture data; does not repeat system emulation.',
                         'No device nodes, mount operations, or real credentials are created by these checks.']}
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'case_count': len(results), 'report': str(args.report)}))


if __name__ == '__main__':
    main()
