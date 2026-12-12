#!/usr/bin/env python3
"""Exercise real archive/proof gates without building kernels or touching a device."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT/'work/kernel-ack-6.18/usb-rebind-prototype'
BUILDER = ROOT/'scripts/prepare_ack_usb_rebind_initramfs.py'
spec = importlib.util.spec_from_file_location('builder', BUILDER)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
cases = []


def accept(name, callback):
    callback()
    cases.append({'name': name, 'expected': 'accept', 'passed': True})


def reject(name, callback):
    try:
        callback()
    except (ValueError, KeyError, FileNotFoundError):
        cases.append({'name': name, 'expected': 'reject', 'passed': True})
    else:
        raise AssertionError('Accepted invalid case: '+name)


base = (b.BASE/'lya-usb-startup-initramfs.cpio').read_bytes()
binary = (HERE/'build/production/init').read_bytes()
candidate, manifest = b.prepare(HERE/'runtime')
accept('complete_frozen_source_proofs_and_physical_payload',
       lambda: b.verify_delta(base, candidate, binary))
assert manifest['entry_count'] == 57 and manifest['cpio_sha256'] == b.sha(candidate)
assert manifest['supervisor']['helper']['sha256'] == b.sha((HERE/'runtime/rebind.h').read_bytes())
assert not manifest['phone_reconnect_verified'] and not manifest['contains_disposable_test_private_keys']
accept('default_integrated_production_sources_equal_tested_sources',
       lambda: b.prepare(b.ROOT/'device/huawei/lya/ack/runtime'))
parsed = {r['name']: r for r in b.records(candidate)}


def changed_field(name, field, value):
    data = bytearray(candidate)
    start = parsed[name]['start']+6+field*8
    data[start:start+8] = f'{value:08x}'.encode()
    return data


for name in ('init', 'adb_keys', 'system/bin/adbd', 'etc/lya-udc'):
    damaged = bytearray(candidate)
    damaged[parsed[name]['data_start']] ^= 1
    reject('changed_data_'+name, lambda d=damaged: b.verify_delta(base, d, binary))
for field, label in ((0, 'inode'), (1, 'mode'), (2, 'uid'), (3, 'gid'),
                     (4, 'nlink'), (5, 'mtime'), (7, 'devmajor'), (8, 'devminor'),
                     (9, 'rdevmajor'), (10, 'rdevminor'), (12, 'checksum')):
    for name in ('init', b.SUPERVISOR):
        damaged = changed_field(name, field, parsed[name]['fields'][field]+1)
        reject('changed_'+label+'_'+name, lambda d=damaged: b.verify_delta(base, d, binary))
damaged = bytearray(candidate)
damaged[parsed[b.SUPERVISOR]['data_start']+100] ^= 1
reject('different_supervisor_bytes_same_size', lambda: b.verify_delta(base, damaged, binary))
reject('truncated_archive', lambda: b.verify_delta(base, candidate[:-128], binary))
reject('nonzero_trailer', lambda: b.verify_delta(base, candidate+b'PRIVATE KEY', binary))
reject('extra_zero_trailer_padding', lambda: b.verify_delta(base, candidate+b'\0\0\0\0', binary))
order = b.records(candidate)
swapped = order[1]['raw']+order[0]['raw']+candidate[order[1]['end']:]
reject('changed_archive_order', lambda: b.verify_delta(base, swapped, binary))

host = json.loads((HERE/'host-tests/report.json').read_text())
system = json.loads((HERE/'system-report.json').read_text())
production = json.loads((HERE/'production-build.json').read_text())
for key, value in (('status', 'failed'), ('case_count', 31), ('assertion_count', 1),
                   ('sanitizers', []), ('supervisor_body_exact_after_removing_three_additions', False),
                   ('auth_key_property_filter_launch_and_cleanup_body_unchanged', False)):
    damaged = copy.deepcopy(host)
    damaged[key] = value
    reject('missing_host_'+key, lambda d=damaged: b.verify_host(d))
for key, value in (('authenticated_rounds', [1]), ('verified_rebind_count', 4),
                   ('initial_daemons', [['30', '1'], ['50', '2']]), ('watchdog_reaped', False),
                   ('reconnect_and_bus_reset', False), ('authentication_proof_complete', False),
                   ('explicit_failure', True)):
    damaged = copy.deepcopy(system)
    damaged['checks'][key] = value
    reject('missing_system_'+key, lambda d=damaged: b.verify_system(d, production))
damaged = copy.deepcopy(system)
damaged['physical_device_used'] = True
reject('false_physical_scope', lambda: b.verify_system(damaged, production))
damaged = copy.deepcopy(system)
damaged['log_sha256'] = '0'*64
reject('changed_raw_guest_log', lambda: b.verify_system(damaged, production))
with tempfile.TemporaryDirectory(dir=HERE) as directory:
    runtime = Path(directory)
    for name in ('init.cpp', 'rebind.h', 'properties.cpp', 'socket_filter.h'):
        shutil.copyfile(HERE/'runtime'/name, runtime/name)
    accept('relocated_identical_runtime_sources', lambda: b.prepare(runtime))
    for name in ('init.cpp', 'rebind.h', 'properties.cpp', 'socket_filter.h'):
        path = runtime/name
        original = path.read_bytes()
        path.write_bytes(original+b'\n')
        reject('changed_runtime_'+name, lambda: b.prepare(runtime))
        path.write_bytes(original)
    immutable = runtime/'artifact'
    b.write_new(immutable, b'old')
    reject('existing_artifact_overwrite', lambda: b.write_new(immutable, b'new'))
report = {
    'status': 'passed_actual_physical_rebind_builder_gates',
    'builder': b.identity(BUILDER),
    'historical_work_test': b.identity(HERE/'test_physical_builder.py'),
    'test_script': b.identity(Path(__file__)), 'case_count': len(cases), 'cases': cases,
    'cpio_sha256': b.sha(candidate), 'baseline_sha256': b.sha(base),
    'production_supervisor_sha256': b.sha(binary), 'entry_count': 57,
    'production_sources_validated': True, 'all_non_supervisor_raw_records_unchanged': True,
    'new_archive_no_private_keys_or_test_client': True,
    'device_actions': False, 'kernel_actions': False,
}
output = ROOT/'reports/kernel-ack-usb2-rebind-builder-tests.json'
assert not output.exists(), 'Refusing to overwrite proof'
output.write_text(json.dumps(report, indent=2)+'\n')
print('PHYSICAL_REBIND_BUILDER_GATES_PASSED', len(cases), b.sha(candidate))
