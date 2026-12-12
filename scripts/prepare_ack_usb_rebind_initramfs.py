#!/usr/bin/env python3
"""Package the verified rebind supervisor; preserve every other physical CPIO entry.

No compilation, personal-private-key access, kernel-source mutation, or device action occurs.
--runtime-source accepts a byte-identical relocated source directory after integration.
Historical proof paths retain their original scope rather than claiming a phone test.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p/'scripts/prepare_ack_usb_initramfs.py').exists())
sys.path.insert(0, str(ROOT/'scripts'))
from prepare_ack_usb_startup_initramfs import read_archive, verify_entries, write_new
from prepare_ack_recovery_runtime import elf_info

WORK = ROOT/'work/kernel-ack-6.18/usb-rebind-prototype'
BASE = ROOT/'artifacts/ack-usb-startup-initramfs-517b78e82b78-388036bd0856'
BASE_SHA = '517b78e82b788a69c11ce2fb08a76569d45f9226f106844b41f4e5d0ae58f52a'
BINARY_SHA = '84dd545f6438b724ee374c3b350ebbe4b06e1a20bd3c09c563916a38a2f9694f'
PROOFS = {
    'host': ('host-tests/report.json', '905acd7574580855b4bb6a1663937aa824bdbe677e7f4128ddca7e4d1e5248f9'),
    'system': ('system-report.json', 'f0f747868e5f882816a249f3c7a460bd793cc7eeb6a40f3e57adc49817e5cb9d'),
    'production': ('production-build.json', '8896fb7f0dd57289d4f7622a4e6c8714e68c8acec37c9dc12463283aa3b6ed43'),
}
SUPERVISOR = 'sbin/lya-usb-init'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def need(condition, message):
    if not condition:
        raise ValueError(message)


def path_for(path):
    p = Path(path)
    return p if p.is_absolute() else ROOT/p


def identity(path):
    path = Path(path).resolve()
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path.read_bytes())}


def verify_identity(record):
    need(sha(path_for(record['path']).read_bytes()) == record['sha256'],
         'Evidence identity changed: '+record['path'])


def verify_hashes(records):
    for path, digest in records.items():
        verify_identity({'path': path, 'sha256': digest})


def records(payload):
    """Keep all 13 raw newc metadata fields, pathname padding, and archive order."""
    read_archive(payload)  # Includes canonical names, root IDs, truncation checks.
    result = []
    pos = 0
    while True:
        start = pos
        fields = [int(payload[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        name_start = pos+110
        name_end = name_start+fields[11]
        name = payload[name_start:name_end-1].decode()
        data_start = (name_end+3) & ~3
        data_end = data_start+fields[6]
        end = (data_end+3) & ~3
        need(not any(payload[name_end:data_start]) and not any(payload[data_end:end]),
             'Nonzero CPIO alignment padding')
        result.append({'name': name, 'fields': fields, 'start': start,
                       'data_start': data_start, 'data_end': data_end, 'end': end,
                       'raw': payload[start:end]})
        pos = end
        if name == 'TRAILER!!!':
            need(fields[6] == 0 and not any(payload[pos:]), 'Unexpected CPIO trailer')
            return result


def replace_supervisor(payload, binary):
    old = records(payload)
    targets = [r for r in old if r['name'] == SUPERVISOR]
    need(len(targets) == 1 and len(old) == 58, 'Expected exactly 57 entries')
    target = targets[0]
    header = bytearray(payload[target['start']:target['data_start']])
    header[6+6*8:14+6*8] = f'{len(binary):08x}'.encode()
    result = (payload[:target['start']] + header + binary +
              b'\0'*((-len(binary)) % 4) + payload[target['end']:])
    verify_delta(payload, result, binary)
    return bytes(result)


def verify_delta(baseline, candidate, binary):
    old, new = records(baseline), records(candidate)
    need(len(old) == len(new) == 58, 'Archive entry count changed')
    need([r['name'] for r in old] == [r['name'] for r in new], 'Archive order changed')
    for before, after in zip(old, new):
        name = before['name']
        if name != SUPERVISOR:
            need(before['raw'] == after['raw'], 'Non-supervisor entry changed: '+name)
            continue
        expected = before['fields'].copy()
        expected[6] = len(binary)
        need(after['fields'] == expected, 'Supervisor metadata changed')
        need(candidate[after['data_start']:after['data_end']] == binary,
             'Unexpected supervisor payload')
    # Even the pre-existing final zero padding is retained, not normalized.
    need(baseline[old[-1]['end']:] == candidate[new[-1]['end']:], 'Trailing padding changed')


def verify_host(host):
    need(host['status'] == 'passed_actual_rebind_helper_sanitized_and_integration_stripback'
         and host['case_count'] == len(host['cases']) == 32
         and host['assertion_count'] == 8138
         and host['sanitizers'] == ['address', 'undefined']
         and host['supervisor_body_exact_after_removing_three_additions'] is True
         and host['auth_key_property_filter_launch_and_cleanup_body_unchanged'] is True
         and host['no_device_actions'] is True,
         'Incomplete actual-helper guard/stripback proof')
    for key in ('source', 'helper', 'compile_log', 'run_log', 'binary'):
        verify_identity(host[key])
    verify_hashes(host['test_sources'])
    verify_hashes(host['safety_related_sources'])


def verify_system(system, production):
    need(system['status'] == 'passed' and system['physical_device_used'] is False
         and system['test_credentials_only'] is True and system['same_prior_kernel'] is True
         and system['recovery_elf_and_static_wrapper_unchanged'] is True,
         'Missing genuine dummy-system evidence')
    checks = system['checks']
    required = ('authentication_proof_complete', 'pid1_preserved', 'watchdog_observed',
                'watchdog_complete', 'watchdog_reaped', 'watchdog_proc_diagnostics_verified',
                'missing_console_confirmed', 'reconnect_and_bus_reset', 'all_rebind_checks')
    need(all(checks[k] is True for k in required) and checks['explicit_failure'] is False
         and checks['rebind_rounds'] == checks['authenticated_rounds'] == list(range(1, 7))
         and checks['verified_rebind_count'] == 5
         and len(checks['initial_daemons']) == 1 and checks['initial_daemons'][0][1] == '1'
         and all(checks['authentication_markers'].values()), 'Incomplete repeated USB/RSA proof')
    need(system['qemu_returncode'] == 0 and system['termination'] == 'host_stopped_after_check_result',
         'Unexpected QEMU completion')
    argv = system['argv']
    need(argv[0] == 'qemu-system-aarch64'
         and argv[argv.index('-machine')+1] == 'virt,dtb-randomness=off'
         and argv[argv.index('-net')+1] == 'none', 'Unexpected guest scope')
    for path, digest in ((argv[argv.index('-kernel')+1], system['kernel_sha256']),
                         (system['cpio'], system['cpio_sha256']),
                         (system['log'], system['log_sha256'])):
        verify_identity({'path': path, 'sha256': digest})
    need(path_for(system['cpio']) == path_for(argv[argv.index('-initrd')+1]), 'Guest archive path differs')
    dummy_path = path_for(system['cpio']).with_name('manifest.json')
    need(sha(dummy_path.read_bytes()) == system['manifest_sha256'], 'Dummy manifest changed')
    dummy = json.loads(dummy_path.read_text())
    need(dummy['dummy_test_only'] is True and dummy['physical_device_allowed'] is False
         and dummy['contains_disposable_test_private_keys'] is True, 'Dummy evidence scope changed')
    verify_hashes(system['source_hashes'])
    for path, digest in production['source_hashes'].items():
        need(system['source_hashes'].get(path) == digest, 'Production/dummy source difference: '+path)
    verify_identity(system['historical_runner'])
    verify_identity(system['baseline_runtime_test'])
    verify_identity({'path': str(WORK/'run_test.py'), 'sha256': system['runner_sha256']})


def prepare(runtime):
    archive_path = BASE/'lya-usb-startup-initramfs.cpio'
    payload = archive_path.read_bytes()
    old = json.loads((BASE/'manifest.json').read_text())
    need(sha(payload) == old['cpio_sha256'] == BASE_SHA, 'Frozen physical archive changed')
    oldfiles = read_archive(payload)
    verify_entries(oldfiles, old['entries'])
    need(len(oldfiles) == 57 and old['physical_device_allowed'] is True
         and old['dummy_test_only'] is False and not old['contains_disposable_test_private_keys']
         and old['exact_udc'] == 'ff100000.dwc3', 'Unexpected physical baseline')
    proofs = {}
    proof_ids = {}
    for key, (name, digest) in PROOFS.items():
        path = WORK/name
        need(sha(path.read_bytes()) == digest, 'Required verified proof changed: '+key)
        proof_ids[key] = identity(path)
        proofs[key] = json.loads(path.read_text())
    host, system, production = (proofs[k] for k in ('host', 'system', 'production'))
    verify_host(host)
    verify_system(system, production)
    verify_hashes(production['source_hashes'])
    need(production['status'] == 'production_mode_prototype_ELF_built_no_archive_created'
         and production['same_sources_as_dummy'] is True and production['test_launcher_absent'] is True
         and not production['private_keys_read_or_copied'] and not production['device_actions'],
         'Unexpected production build scope')
    need(sha((WORK/'build_production.py').read_bytes()) == production['build_script_sha256'],
         'Production builder changed')
    need(all(c['returncode'] == 0 and '-DLYA_DUMMY_USB_TEST' not in c['argv']
             for c in production['compile_commands']), 'Invalid production compile commands')
    binary_path = path_for(production['binary'])
    binary = binary_path.read_bytes()
    need(sha(binary) == production['binary_sha256'] == BINARY_SHA, 'Unverified supervisor ELF')
    need(elf_info(binary_path) == old['supervisor']['elf_info'] == production['elf_info']
         and b'/system/bin/lya-usb-test\0' not in binary, 'Unexpected production ELF')
    sources = {}
    for name in ('init.cpp', 'rebind.h', 'properties.cpp', 'socket_filter.h'):
        path = runtime/name
        expected = production['source_hashes'][str((WORK/'runtime'/name).relative_to(ROOT))]
        need(sha(path.read_bytes()) == expected, 'Runtime differs from tested source: '+name)
        sources[str(path.resolve().relative_to(ROOT))] = expected
    need(host['baseline']['sha256'] == old['source_hashes']['device/huawei/lya/ack/runtime/init.cpp'],
         'Host stripback did not use the frozen original supervisor source')
    candidate = replace_supervisor(payload, binary)
    files = read_archive(candidate)
    need(files['init'] == oldfiles['init'] and files['adb_keys'] == oldfiles['adb_keys'],
         'Wrapper/public key changed')
    need(not any(n.startswith('test/') or n.endswith('.pem') or n == 'system/bin/lya-usb-test'
                 for n in files), 'Disposable test material present')
    report = copy.deepcopy(old)
    # Old build/tests remain historical; do not carry their success claims as new evidence.
    for key in ('checks', 'compile_commands', 'associated_qemu_usb_evidence', 'historical_artifact'):
        report.pop(key, None)
    sources[str(Path(__file__).resolve().relative_to(ROOT))] = sha(Path(__file__).read_bytes())
    sources['scripts/prepare_ack_usb_startup_initramfs.py'] = sha((ROOT/'scripts/prepare_ack_usb_startup_initramfs.py').read_bytes())
    sources['scripts/prepare_ack_recovery_runtime.py'] = sha((ROOT/'scripts/prepare_ack_recovery_runtime.py').read_bytes())
    bundle = sha(json.dumps({'sources': sources, 'proofs': proof_ids}, sort_keys=True).encode())
    report.update({
        'status': 'verified_rebind_runtime_ready_for_kernel_integration',
        'cpio_sha256': sha(candidate), 'cpio_bytes': len(candidate),
        'source_hashes': sources, 'source_bundle_sha256': bundle,
        'generated_source': 'usr/lya-usb-rebind-initramfs.cpio',
        'host_evidence': proof_ids['host'], 'system_evidence': proof_ids['system'],
        'production_build': proof_ids['production'],
        'historical_artifact': {'manifest': identity(BASE/'manifest.json'),
                                'cpio': identity(archive_path), 'unchanged': True,
                                'scope': 'Prior supervisor/build/runtime evidence remains historical.'},
        'supervisor': {**old['supervisor'], 'sha256': sha(binary),
                       'byte_identical_to_original': False,
                       'source': identity(runtime/'init.cpp'), 'helper': identity(runtime/'rebind.h'),
                       'production_elf': identity(binary_path)},
        'only_changed_entry': SUPERVISOR, 'entry_count': 57,
        'all_other_entries_and_all_metadata_unchanged': True,
        'metadata_policy': 'All 13 newc fields retained; only supervisor c_filesize changes with payload length. Alignment padding is adjusted for that payload only.',
        'dummy_test_only': False, 'contains_disposable_test_private_keys': False,
        'physical_device_allowed': True, 'ready_for_kernel_integration': True,
        'device_contacted': False, 'phone_reconnect_verified': False,
        'personal_private_keys_read_or_copied': False,
        'disposable_dummy_archive_hashed': True,
        'test_private_keys_copied_to_physical_archive': False,
        'entries': {name: {**old['entries'][name], 'bytes': len(item[1]), 'sha256': sha(item[1])}
                    for name, item in files.items()},
        'limits': ['Genuine dummy-HCD proof: six RSA sessions and five USB resets/rebinds, one daemon; no phone reconnect claim.',
                   'QEMU uses the frozen runtime-test kernel, not the physical no-LSE Image.',
                   'Only the dynamic supervisor changes; static wrapper, public key, 19 recovery ELFs and metadata other than its required filesize are preserved.',
                   'New helper retry bounds count supervision iterations, not hard wall-clock syscall deadlines.',
                   'No kernel input is installed by this builder; generated_source names the parent integration destination.'],
    })
    verify_entries(files, report['entries'])
    return candidate, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-source', type=Path, default=ROOT/'device/huawei/lya/ack/runtime')
    parser.add_argument('--output-root', type=Path, default=WORK/'physical-artifacts')
    args = parser.parse_args()
    payload, report = prepare(args.runtime_source.resolve())
    artifact = args.output_root.resolve()/('ack-usb-rebind-initramfs-'+report['cpio_sha256'][:12]+'-'+report['source_bundle_sha256'][:12])
    artifact.relative_to(ROOT)  # Refuse artifacts outside the shared project.
    artifact.mkdir(parents=True, exist_ok=True)
    cpio = artifact/'lya-usb-rebind-initramfs.cpio'
    report.update({'artifact': str(artifact.relative_to(ROOT)), 'cpio': str(cpio.relative_to(ROOT))})
    write_new(cpio, payload)
    write_new(artifact/'manifest.json', (json.dumps(report, indent=2)+'\n').encode())
    print(json.dumps({'status': report['status'], 'cpio': identity(cpio),
                      'manifest': identity(artifact/'manifest.json')}, indent=2))


if __name__ == '__main__':
    main()
