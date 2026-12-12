#!/usr/bin/env python3
"""Stage the recovery ADB ELF closure and smoke-test it; no daemon/device start."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from elftools.elf.elffile import ELFFile
from sync_ack_build import ROOT, WORK


def sha(data):
    return hashlib.sha256(data).hexdigest()


def elf_info(path):
    with path.open('rb') as handle:
        elf = ELFFile(handle)
        if elf.elfclass != 64 or elf['e_machine'] != 'EM_AARCH64':
            raise ValueError('Expected AArch64 ELF64: '+str(path))
        needed, interp = [], None
        for segment in elf.iter_segments():
            if segment['p_type'] == 'PT_INTERP':
                interp = segment.get_interp_name()
            if segment['p_type'] == 'PT_DYNAMIC':
                needed += [t.needed for t in segment.iter_tags() if t.entry.d_tag == 'DT_NEEDED']
        return {'architecture': 'AArch64', 'needed': needed, 'interpreter': interp}


def main():
    source = (ROOT/'work/out-vanilla/target/product/lya/recovery/root').resolve()
    build_log = WORK/'usb-runtime/recovery-runtime-build.log'
    if 'build completed successfully' not in build_log.read_text():
        raise ValueError('No successful recovery runtime build')
    files = {}

    def add(name):
        if name in files:
            return
        path = source/name
        # Resolve Android absolute symlinks inside the recovery tree, never
        # against the host /system. Copy content at the required runtime path.
        for _ in range(16):
            if not path.is_symlink():
                break
            target = os.readlink(path)
            path = source/target.lstrip('/') if target.startswith('/') else path.parent/target
            path = Path(os.path.normpath(path))
            path.relative_to(source)
        else:
            raise ValueError('Recovery symlink cycle: '+name)
        path.relative_to(source)
        info = elf_info(path)
        info.update(source=str(path.relative_to(ROOT)), bytes=path.stat().st_size,
                    sha256=sha(path.read_bytes()))
        files[name] = info
        if info['interpreter']:
            add(info['interpreter'].lstrip('/'))
        for needed in info['needed']:
            if '/' in needed or needed in ['', '.', '..']:
                raise ValueError('Unexpected DT_NEEDED path: '+needed)
            candidates = [prefix+'/'+needed for prefix in ['system/lib64', 'lib64']
                          if (source/prefix/needed).exists() or (source/prefix/needed).is_symlink()]
            if len(candidates) != 1:
                raise ValueError('Missing or ambiguous recovery dependency: '+needed)
            add(candidates[0])

    for name in ['system/bin/adbd', 'system/bin/sh', 'system/bin/toybox']:
        add(name)
    identity = sha(json.dumps(files, sort_keys=True).encode())
    artifact = ROOT/'artifacts'/('ack-usb-recovery-runtime-'+identity[:12])
    runtime = artifact/'root'
    runtime.mkdir(parents=True, exist_ok=True)
    for name, info in files.items():
        target = runtime/name
        target.parent.mkdir(parents=True, exist_ok=True)
        content = (ROOT/info['source']).read_bytes()
        if sha(content) != info['sha256']:
            raise ValueError('Recovery output changed during collection: '+name)
        if target.exists() and sha(target.read_bytes()) != info['sha256']:
            raise ValueError('Refusing runtime replacement: '+name)
        target.write_bytes(content)
        target.chmod(0o755)
    emulator = shutil.which('qemu-aarch64')
    if not emulator:
        raise ValueError('qemu-aarch64 is required for the loader checks')
    commands = [(['system/bin/adbd', '--version'], 'Android Debug Bridge Daemon version'),
                (['system/bin/sh', '-c', 'printf ACK_RECOVERY_SHELL_OK'], 'ACK_RECOVERY_SHELL_OK'),
                (['system/bin/toybox', 'echo', 'ACK_RECOVERY_TOYBOX_OK'], 'ACK_RECOVERY_TOYBOX_OK')]
    checks = []
    for argv, expected in commands:
        command = [emulator, '-L', str(runtime), '-E', 'LD_LIBRARY_PATH=/system/lib64',
                   str(runtime/argv[0]), *argv[1:]]
        process = subprocess.run(command, capture_output=True, text=True, timeout=30)
        check = {'argv': argv, 'exit_code': process.returncode,
                 'stdout': process.stdout, 'stderr': process.stderr}
        checks.append(check)
        if process.returncode or not process.stdout.startswith(expected):
            (artifact/'failed-smoke.json').write_text(json.dumps(check, indent=2)+'\n')
            raise ValueError('Recovery runtime smoke failed: '+argv[0])
    report = {'status': 'recovery_runtime_staged_qemu_user_loader_smoke_passed',
              'source_root': str(source.relative_to(ROOT)), 'runtime_root': str(runtime.relative_to(ROOT)),
              'identity_sha256': identity, 'files': files, 'file_count': len(files),
              'uncompressed_bytes': sum(i['bytes'] for i in files.values()),
              'build_script_sha256': sha((ROOT/'scripts/build_ack_recovery_adbd.sh').read_bytes()),
              'preparation_script_sha256': sha(Path(__file__).read_bytes()),
              'build_log_sha256': sha(build_log.read_bytes()), 'checks': checks,
              'qemu_version': subprocess.check_output([emulator, '--version'], text=True).splitlines()[0],
              'adbd_daemon_started': False, 'kernel_initramfs_changed': False,
              'device_contacted': False,
              'limits': ['Loader/version, shell builtin and Toybox echo checks under QEMU user mode only.',
                         'No PID1, property service, ADB authentication, FunctionFS or USB transport test.',
                         'The staged files are not an initramfs; kernel payload size has not been validated.',
                         'No platform-variant libraries are silently substituted for missing recovery files.']}
    text = json.dumps(report, indent=2)+'\n'
    (ROOT/'reports/kernel-ack-usb-recovery-runtime.json').write_text(text)
    (artifact/'manifest.json').write_text(text)
    print('ACK_RECOVERY_RUNTIME_LOADER_SMOKE_PASSED', len(files), 'files', artifact)


if __name__ == '__main__':
    main()
