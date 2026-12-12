#!/usr/bin/env python3
"""Build a separate early-startup archive without changing historical USB artifacts."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import stat
import struct

import prepare_ack_usb_initramfs as original
from prepare_ack_recovery_runtime import elf_info
from sync_ack_build import ROOT, WORK

RUNTIME = original.RUNTIME
WORKDIR = WORK / 'usb-startup-userspace'
BASELINE = ROOT / 'artifacts/ack-usb-initramfs-6892a94ab827'
BASELINE_SHA = '6892a94ab827127045643e0a93645e8c984b32a1b26044006d94a0805645c54a'
SUPERVISOR = 'sbin/lya-usb-init'
RUNNER = RUNTIME / 'test_startup_boot.py'
digest = original.digest


def read_archive(payload):
    """Validate canonical newc metadata and retain device nodes as data only."""
    entries = {}
    pos = 0
    while True:
        if payload[pos:pos+6] != b'070701':
            raise ValueError('Not a newc archive')
        fields = [int(payload[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
        pos += 110
        size = fields[11]
        if not size or pos+size > len(payload) or payload[pos+size-1] != 0:
            raise ValueError('Malformed CPIO pathname')
        name = payload[pos:pos+size-1].decode()
        pos = (pos+size+3) & ~3
        data = payload[pos:pos+fields[6]]
        if len(data) != fields[6]:
            raise ValueError('Truncated CPIO entry')
        pos = (pos+fields[6]+3) & ~3
        if name == 'TRAILER!!!':
            if any(payload[pos:]):
                raise ValueError('Nonzero trailing CPIO data')
            break
        if (name.startswith('/') or '..' in Path(name).parts or name in entries or
                fields[2:4] != [0, 0] or fields[5] or fields[12]):
            raise ValueError('Noncanonical CPIO entry: ' + name)
        entries[name] = (fields[1], data, fields[9], fields[10])
    return entries


def verify_entries(entries, declared):
    if set(entries) != set(declared):
        raise ValueError('Archive entry list differs from manifest')
    for name, (mode, data, major, minor) in entries.items():
        record = declared[name]
        if (record['mode'] != oct(mode) or record['sha256'] != digest(data) or
                record['bytes'] != len(data) or record['uid'] or record['gid'] or
                (record['rdev_major'], record['rdev_minor']) != (major, minor)):
            raise ValueError('Archive metadata/hash differs: ' + name)


def baseline():
    manifest_path = BASELINE / 'manifest.json'
    archive_path = BASELINE / 'lya-usb-initramfs.cpio'
    data = archive_path.read_bytes()
    manifest = json.loads(manifest_path.read_text())
    if digest(data) != BASELINE_SHA or manifest['cpio_sha256'] != BASELINE_SHA:
        raise ValueError('Historical archive changed')
    entries = read_archive(data)
    verify_entries(entries, manifest['entries'])
    if len(entries) != 54 or digest(entries['init'][1]) != manifest['init_sha256']:
        raise ValueError('Unexpected historical supervisor')
    return manifest, entries, {str(p.relative_to(ROOT)): digest(p.read_bytes())
                               for p in (manifest_path, archive_path)}


def compile_wrapper(directory):
    source = RUNTIME / 'early-init.c'
    binary = directory / 'early-init'
    clang = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    command = original.run([clang, '--target=aarch64-linux-gnu', '-march=armv8-a',
        '-mgeneral-regs-only', '-Os', '-g', '-Wall', '-Wextra', '-Werror',
        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
        '-static', '-fuse-ld=lld',
        '-Wl,-e,_start,--build-id=none,-z,noexecstack,-z,max-page-size=4096',
        source, '-o', binary])
    info = elf_info(binary)
    data = binary.read_bytes()
    phoff = struct.unpack_from('<Q', data, 32)[0]
    phsize, phnum = struct.unpack_from('<HH', data, 54)
    headers = [struct.unpack_from('<IIQQQQQQ', data, phoff+i*phsize)
               for i in range(phnum)]
    if (info['needed'] or info['interpreter'] or
            struct.unpack_from('<H', data, 16)[0] != 2 or
            any(p[0] in (2, 3) or (p[0] == 1 and p[1] & 3 == 3) for p in headers) or
            not any(p[0] == 0x6474e551 and p[1] == 6 for p in headers)):
        raise ValueError('Wrapper is not a static ELF with NX stack and no W+X load')
    if b'/sbin/lya-usb-init\0' not in data:
        raise ValueError('Wrapper does not contain fixed supervisor pathname')
    return binary, info, command


def wrapper_host_evidence(wrapper_hash):
    path = WORK/'usb-userspace/early-init-tests/report.json'
    result = json.loads(path.read_text())
    required = ('no_libc_interpreter_tls_undefined_symbols_or_fp_simd',
                'no_writable_executable_segment', 'nonexecutable_stack',
                'syscall_numbers_match_kernel_uapi',
                'static_entry_preserves_kernel_stack_alignment')
    if (result['status'] != 'passed_static_elf_and_sanitized_mock_and_qemu_user_refusal' or
            result['source_sha256'] != digest((RUNTIME/'early-init.c').read_bytes()) or
            result['test_script_sha256'] != digest((RUNTIME/'test_early_init.py').read_bytes()) or
            result['elf_sha256'] != wrapper_hash or
            digest((ROOT/result['elf']).read_bytes()) != wrapper_hash or
            not all(result[k] is True for k in required) or
            result['mock_cases'] < 32 or result['mock_assertions'] < 2379 or
            result['qemu_user_refusal']['exit_code'] != 77 or
            result['qemu_user_refusal']['syscalls'] != ['getpid', 'exit_group'] or
            result['mounts_storage_reboot_mmio_or_entropy_injection'] or
            result['device_contacted']):
        raise ValueError('Wrapper sanitized control-flow/static ELF/refusal evidence mismatch')
    for key in ('mock_evidence', 'qemu_user_refusal'):
        if digest((ROOT/result[key]['path']).read_bytes()) != result[key]['sha256']:
            raise ValueError('Wrapper host test log changed: '+key)
    return {'report': str(path.relative_to(ROOT)), 'sha256': digest(path.read_bytes()),
            'elf_sha256': wrapper_hash, 'mock_cases': result['mock_cases'],
            'mock_assertions': result['mock_assertions']}


def evidence(path, sources, wrapper_hash):
    if path is None:
        return None
    passed = json.loads(path.read_text())
    required = ['test_credentials_only', 'startup_runtime_test', 'dtb_randomness_disabled',
                'missing_console_confirmed', 'pid1_preserved', 'watchdog_observed',
                'watchdog_complete', 'watchdog_reaped',
                'watchdog_proc_diagnostics_verified',
                'authentication_proof_complete', 'no_proc_mount_before_exec']
    if (passed['status'] != 'passed' or passed.get('physical_device_used') or
            not all(passed.get(k) is True for k in required) or
            passed['runner_sha256'] != digest(RUNNER.read_bytes())):
        raise ValueError('Expected complete isolated startup+USB+authentication proof')
    argv = passed['argv']
    if argv[0] != 'qemu-system-aarch64' or argv[argv.index('-machine')+1] != 'virt,dtb-randomness=off':
        raise ValueError('Unexpected QEMU proof machine')
    cpio = Path(argv[argv.index('-initrd')+1])
    kernel = Path(argv[argv.index('-kernel')+1])
    log = Path(passed['log'])
    cpio = cpio if cpio.is_absolute() else ROOT/cpio
    kernel = kernel if kernel.is_absolute() else ROOT/kernel
    log = log if log.is_absolute() else ROOT/log
    test_manifest_path = cpio.with_name('manifest.json')
    test_manifest = json.loads(test_manifest_path.read_text())
    if (digest(cpio.read_bytes()) != passed['cpio_sha256'] or
            digest(kernel.read_bytes()) != passed['kernel_sha256'] or
            digest(log.read_bytes()) != passed['log_sha256'] or
            digest(test_manifest_path.read_bytes()) != passed['manifest_sha256'] or
            not test_manifest['dummy_test_only'] or test_manifest['physical_device_allowed'] or
            test_manifest['recovery_runtime_identity'] != original.RECOVERY_ID or
            test_manifest['startup_wrapper']['elf_sha256'] != wrapper_hash):
        raise ValueError('Startup dummy proof identity mismatch')
    for source, value in sources.items():
        if test_manifest['source_hashes'].get(source) != value:
            raise ValueError('Source/library differs from passed startup dummy: ' + source)
    return {'report': str(path), 'sha256': digest(path.read_bytes()),
            'kernel_sha256': passed['kernel_sha256'], 'test_cpio_sha256': passed['cpio_sha256'],
            'log': str(log.relative_to(ROOT)), 'log_sha256': passed['log_sha256'],
            'runner_sha256': passed['runner_sha256'], 'startup_checks': required,
            'scope': 'Same static wrapper and shared unchanged Bionic code; disposable dummy USB only.'}


def write_new(path, data, mode=None):
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise ValueError('Refusing to change existing artifact: ' + str(path))
        if mode is not None and stat.S_IMODE(path.stat().st_mode) != mode:
            raise ValueError('Existing artifact permissions changed: ' + str(path))
    else:
        path.write_bytes(data)
        if mode is not None:
            path.chmod(mode)


def stage_files(stage, entries):
    stage.mkdir(parents=True, exist_ok=True)
    for name, mode, data, _, _ in entries:
        path = stage/name
        if stat.S_ISDIR(mode):
            path.mkdir(parents=True, exist_ok=True)
        elif stat.S_ISREG(mode):
            write_new(path, data, stat.S_IMODE(mode))
        elif stat.S_ISLNK(mode):
            if path.is_symlink():
                if os.readlink(path) != data.decode():
                    raise ValueError('Changed symlink: ' + name)
            elif path.exists():
                raise ValueError('Unexpected non-symlink: ' + name)
            else:
                path.symlink_to(data.decode())
        elif not stat.S_ISCHR(mode):
            raise ValueError('Unsupported archive file type: ' + name)
        # Character devices exist only in CPIO, never created on the host.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public-key', type=Path)
    parser.add_argument('--udc', default='ff100000.dwc3')
    parser.add_argument('--dummy-test', action='store_true')
    parser.add_argument('--verified-dummy-report', type=Path)
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.dummy_test and (args.public_key or args.verified_dummy_report or
                           args.udc not in ('ff100000.dwc3', 'dummy_udc.0')):
        parser.error('Dummy archives use only disposable keys and dummy_udc.0')
    if not args.dummy_test and not args.public_key:
        parser.error('An explicit --public-key .pub path is required for production')
    if not args.dummy_test and not args.verified_dummy_report:
        parser.error('Production requires --verified-dummy-report before creating an artifact')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', args.udc) or args.udc in ('.', '..'):
        parser.error('Invalid exact UDC name')
    directory = WORKDIR / ('dummy' if args.dummy_test else 'production')
    directory.mkdir(parents=True, exist_ok=True)
    # In-process output redirection only; original source/artifacts stay unchanged.
    original.WORKDIR = directory
    historical, files, historical_hashes = baseline()
    if args.dummy_test:
        args.udc = 'dummy_udc.0'
        args.public_key, test_keys = original.disposable_keys()
    key, key_info = original.public_key(args.public_key)
    supervisor, property_test, commands, sources = original.compile_runtime(args.dummy_test)
    for source, value in sources.items():
        if historical['source_hashes'].get(source) != value:
            raise ValueError('Historical Bionic/libc/property/test source changed: ' + source)
    supervisor_hash = digest(supervisor.read_bytes())
    if not args.dummy_test and supervisor_hash != historical['init_sha256']:
        raise ValueError('Production supervisor is not byte-identical to historical /init')
    supervisor_info = elf_info(supervisor)
    if (supervisor_info['interpreter'] != '/system/bin/linker64' or
            set(supervisor_info['needed']) != {'libc.so', 'libselinux.so'}):
        raise ValueError('Supervisor recovery ELF closure changed')
    wrapper, wrapper_info, wrapper_command = compile_wrapper(directory)
    commands.append(wrapper_command)
    for source in (RUNTIME/'early-init.c', RUNTIME/'test_early_init.py', RUNNER,
                   RUNTIME/'test_startup_preparation.py', Path(__file__)):
        sources[str(source.relative_to(ROOT))] = digest(source.read_bytes())
    wrapper_hash = digest(wrapper.read_bytes())
    host_proof = wrapper_host_evidence(wrapper_hash)
    proof = evidence(args.verified_dummy_report, sources, wrapper_hash)
    files['init'] = (stat.S_IFREG | 0o755, wrapper.read_bytes(), 0, 0)
    files[SUPERVISOR] = (stat.S_IFREG | 0o755, supervisor.read_bytes(), 0, 0)
    files['adb_keys'] = (stat.S_IFREG | 0o444, key, 0, 0)
    files['etc/lya-udc'] = (stat.S_IFREG | 0o444, (args.udc+'\n').encode(), 0, 0)
    files['dev/null'] = (stat.S_IFCHR | 0o666, b'', 1, 3)
    if args.dummy_test:
        files.update({
            'test/trusted.pem': (stat.S_IFREG | 0o400, (test_keys/'trusted.pem').read_bytes(), 0, 0),
            'test/untrusted.pem': (stat.S_IFREG | 0o400, (test_keys/'untrusted.pem').read_bytes(), 0, 0),
            'system/bin/lya-usb-test': (stat.S_IFREG | 0o755, (directory/'test_usbfs').read_bytes(), 0, 0),
            'system/bin/lya-property-test': (stat.S_IFREG | 0o755, property_test.read_bytes(), 0, 0),
            'system/bin/lya-socket-probe': (stat.S_IFREG | 0o755, (directory/'socket-probe').read_bytes(), 0, 0),
        })
    for name in list(files):
        for parent in Path(name).parents:
            if str(parent) != '.' and str(parent) not in files:
                files[str(parent)] = (stat.S_IFDIR | 0o755, b'', 0, 0)
    names = sorted(files, key=lambda n: (not stat.S_ISDIR(files[n][0]), n.count('/'), n))
    entries = [(name, *files[name]) for name in names]
    if len(entries) != (63 if args.dummy_test else 57):
        raise ValueError('Unexpected startup archive entry count')
    recovery = json.loads((ROOT/'reports/kernel-ack-usb-recovery-runtime.json').read_text())
    if recovery['identity_sha256'] != original.RECOVERY_ID or len(recovery['files']) != 19:
        raise ValueError('Pinned 19-file recovery identity changed')
    for name, record in recovery['files'].items():
        if digest(files[name][1]) != record['sha256']:
            raise ValueError('Recovery closure file differs: ' + name)
    cpio = original.archive(entries)
    prefix = 'ack-usb-startup-dummy-test-' if args.dummy_test else 'ack-usb-startup-initramfs-'
    source_bundle_hash = digest(json.dumps(sources, sort_keys=True).encode())
    artifact = ROOT/'artifacts'/(prefix+digest(cpio)[:12]+'-'+source_bundle_hash[:12])
    stage = artifact/'root'
    stage_files(stage, entries)
    checks = original.smoke(stage, property_test)
    archive_path = artifact/'lya-usb-startup-initramfs.cpio'
    write_new(archive_path, cpio)
    report = copy.deepcopy(historical)
    report.update({
        'status': 'built_startup_qemu_auth_verified_phone_not_tested' if proof else 'built_startup_smoke_passed_not_system_tested',
        'artifact': str(artifact.relative_to(ROOT)), 'cpio': str(archive_path.relative_to(ROOT)),
        'cpio_sha256': digest(cpio), 'cpio_bytes': len(cpio), 'init_elf': wrapper_info,
        'init_sha256': wrapper_hash, 'source_hashes': sources,
        'source_bundle_sha256': source_bundle_hash, 'public_key': key_info,
        'dummy_test_only': args.dummy_test, 'contains_disposable_test_private_keys': args.dummy_test,
        'physical_device_allowed': not args.dummy_test, 'ready_for_kernel_integration': bool(proof) and not args.dummy_test,
        'associated_qemu_usb_evidence': proof, 'exact_udc': args.udc,
        'historical_artifact': {'cpio_sha256': BASELINE_SHA, 'files': historical_hashes, 'unchanged': True},
        'startup_wrapper': {'source': str((RUNTIME/'early-init.c').relative_to(ROOT)),
            'source_sha256': digest((RUNTIME/'early-init.c').read_bytes()), 'elf_sha256': wrapper_hash,
            'elf_info': wrapper_info, 'watchdog_seconds': [5, 15, 30, 60],
            'watchdog_automatic_reboot': False, 'fixed_exec_path': '/'+SUPERVISOR,
            'host_evidence': host_proof},
        'supervisor': {'path': SUPERVISOR, 'sha256': supervisor_hash,
            'original_production_sha256': historical['init_sha256'], 'elf_info': supervisor_info,
            'byte_identical_to_original': supervisor_hash == historical['init_sha256'],
            'dummy_test_launcher_enabled': args.dummy_test},
        'entries': {n: {'mode': oct(m), 'bytes': len(p), 'sha256': digest(p),
                       'uid': 0, 'gid': 0, 'rdev_major': ma, 'rdev_minor': mi}
                    for n, m, p, ma, mi in entries},
        'compile_commands': commands, 'checks': checks,
        'limits': ['Separate startup experiment, not Android or physical USB proof.',
                   'Original dynamic supervisor and 19 recovery binaries remain unchanged.',
                   'Only static pre-libc diagnostics and descriptor repair precede supervisor exec.',
                   'Bounded diagnostic watchdog observes; it neither reboots nor weakens authentication.',
                   'QEMU proof uses disposable credentials; production contains only supplied public key.']})
    verify_entries(read_archive(cpio), report['entries'])
    for path, expected in historical_hashes.items():
        if digest((ROOT/path).read_bytes()) != expected:
            raise ValueError('Historical artifact mutated during preparation')
    manifest_path = artifact/'manifest.json'
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text())
        for field in ('cpio_sha256', 'source_hashes', 'supervisor', 'startup_wrapper',
                      'dummy_test_only', 'ready_for_kernel_integration', 'associated_qemu_usb_evidence'):
            if old[field] != report[field]:
                raise ValueError('Refusing existing manifest mutation: ' + field)
        report = old
    else:
        manifest_path.write_text(json.dumps(report, indent=2)+'\n')
    (directory/'preparation.json').write_text(json.dumps(report, indent=2)+'\n')
    print('ACK_USB_STARTUP_INITRAMFS_BUILT', archive_path, len(cpio), digest(cpio))


if __name__ == '__main__':
    main()
