#!/usr/bin/env python3
"""Full isolated startup-wrapper + dummy USB RSA test, without firmware DT seeds."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[5]
AUTH_MARKERS = [
    'LYA_USB_TEST USB enumerated and interface claimed',
    'LYA_USB_TEST invalid RSA signature rejected',
    'LYA_USB_TEST valid signature from untrusted disposable key rejected',
    'LYA_USB_TEST trusted disposable key authenticated by unchanged adbd',
    'uid=0(root)', 'LYA_PROPERTIES_ACTUAL_RECOVERY_LIBC_OK auth=1 recovery_auth=1 explicit_root=1',
    'LYA_SOCKET_FILTER_EXEC_INHERITANCE_OK', 'ACK_USB_SHELL_OK',
    'LYA_USB_TEST PASS USBFS/FunctionFS descriptors+enumeration RSA-invalid/unknown-rejected '
    'trusted-auth root-shell getcon properties inherited-socket-filter',
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(text):
    markers = {s: s in text for s in AUTH_MARKERS}
    entry = 'LYA_EARLY_INIT entered pid rc=1'
    execute = 'LYA_EARLY_INIT exec /sbin/lya-usb-init rc=0'
    dynamic = 'LYA_USB_INIT PID1 started; authenticated root USB shell only'
    pid1 = all(s in text for s in (entry, execute, dynamic))
    if pid1:
        pid1 = text.index(entry) < text.index(execute) < text.index(dynamic)
    watchdog = re.search(r'LYA_EARLY_INIT watchdog clone rc=(\d+)', text)
    watchdog_pid = int(watchdog.group(1)) if watchdog else None
    watchdog_observed = all(f'LYA_EARLY_INIT watch seconds rc={n}' in text
                            for n in (5, 15, 30, 60))
    watchdog_complete = 'LYA_EARLY_INIT watchdog complete rc=0' in text
    watchdog_reaped = bool(watchdog_pid and
        f'LYA_USB_INIT reaped pid={watchdog_pid} status=0' in text)
    samples = {name: bool(re.search(
        r'LYA_EARLY_INIT watch /proc/1/'+name+r' rc=[0-9]+ data=', text))
        for name in ('wchan', 'syscall', 'stack')}
    # /proc/1/stack may be intentionally unavailable to the kernel's policy;
    # wchan/syscall success still identifies PID1 as the unchanged supervisor.
    failed = any(s in text for s in ('LYA_USB_TEST FAIL ', 'LYA_USB_INIT STOPPED:',
        'Kernel panic', 'LYA_EARLY_INIT execve returned', 'LYA_EARLY_INIT dynamic PID1 exec failed'))
    return {'authentication_markers': markers,
            'authentication_proof_complete': all(markers.values()),
            'pid1_preserved': bool(pid1), 'watchdog_observed': watchdog_observed,
            'watchdog_complete': watchdog_complete, 'watchdog_reaped': watchdog_reaped,
            'watchdog_pid': watchdog_pid, 'watchdog_proc_samples': samples,
            'watchdog_proc_diagnostics_verified': samples['wchan'] and samples['syscall'],
            'missing_console_confirmed': 'Warning: unable to open an initial console.' in text,
            'readiness_diagnostics': re.findall(
                r'LYA_EARLY_INIT getrandom zero-byte nonblocking rc=(-?\d+)', text),
            'explicit_failure': failed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--cpio', type=Path, required=True)
    parser.add_argument('--log', type=Path, required=True)
    args = parser.parse_args()
    manifest_path = args.cpio.with_name('manifest.json')
    manifest = json.loads(manifest_path.read_text())
    if (not manifest['dummy_test_only'] or manifest['physical_device_allowed'] or
            manifest['exact_udc'] != 'dummy_udc.0' or
            manifest['startup_wrapper']['fixed_exec_path'] != '/sbin/lya-usb-init' or
            sha(args.cpio) != manifest['cpio_sha256']):
        raise ValueError('Only explicitly marked startup dummy archives are accepted')
    for name, expected in manifest['source_hashes'].items():
        if sha(ROOT/name) != expected:
            raise ValueError('Source changed since archive build: '+name)
    source = ROOT/manifest['startup_wrapper']['source']
    # The wrapper has no mount syscall or libc dependency; /proc is created
    # by the unchanged supervisor only after exec. Bind source to proof too.
    no_mount = not re.search(r'\b(?:mount|umount|umount2)\s*\(|LYA_NR_(?:MOUNT|UMOUNT)', source.read_text())
    if not no_mount or manifest['startup_wrapper']['elf_info']['interpreter']:
        raise ValueError('Unexpected pre-exec mount or dynamic wrapper')
    argv = ['qemu-system-aarch64', '-machine', 'virt,dtb-randomness=off',
            '-cpu', 'cortex-a76', '-m', '2048', '-nographic', '-monitor', 'none',
            '-net', 'none', '-kernel', str(args.kernel.resolve()),
            '-initrd', str(args.cpio.resolve()), '-append',
            'earlycon=pl011,0x09000000 keep_bootcon console=ttyS0 rdinit=/init panic=-1']
    args.log.parent.mkdir(parents=True, exist_ok=True)
    result = 'timeout'
    with args.log.open('wb') as log:
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL)
        try:
            end = time.monotonic()+100
            while process.poll() is None and time.monotonic() < end:
                time.sleep(.25)
                checks = inspect(args.log.read_text(errors='replace'))
                if checks['explicit_failure']:
                    result = 'failed'
                    break
                if all(checks[k] for k in ('authentication_proof_complete', 'pid1_preserved',
                        'watchdog_observed', 'watchdog_complete', 'watchdog_reaped',
                        'watchdog_proc_diagnostics_verified',
                        'missing_console_confirmed')) and checks['readiness_diagnostics']:
                    result = 'passed'
                    break
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    checks = inspect(args.log.read_text(errors='replace'))
    report = {'status': result, 'kernel_sha256': sha(args.kernel),
              'cpio_sha256': sha(args.cpio), 'manifest_sha256': sha(manifest_path),
              'argv': argv, 'log': str(args.log), 'log_sha256': sha(args.log),
              'startup_runtime_test': True, 'dtb_randomness_disabled': True,
              'no_proc_mount_before_exec': no_mount, 'physical_device_used': False,
              'host_nic_present': False, 'test_credentials_only': True,
              'runner_sha256': sha(Path(__file__)), **checks,
              'limits': ['QEMU dummy USB does not prove LYA physical enumeration.',
                         'The wrapper source and its separate syscall-mock tests establish no mounts; '
                         'this run observes exec/PID1 ordering and existing procfs afterward.',
                         'No firmware DT seed or virtual RNG device was supplied; '
                         'kernel timing entropy is deliberately left intact.']}
    args.log.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    if result != 'passed':
        print(args.log.read_text(errors='replace')[-9000:])
        raise SystemExit(1)


if __name__ == '__main__':
    main()
