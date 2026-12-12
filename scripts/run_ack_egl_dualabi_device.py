#!/usr/bin/env python3
"""Run both pinned Android EGL loader probes on one identity-verified ACK boot.

This checks pbuffer rendering, not direct scanout or display buffer retirement.
The Android watchdog is deliberately left untouched.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', 'LYA-ACK-ANDROID17']
BUILD_REPORT = ROOT / 'reports/ack-egl-renderer-probe-build.json'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', args.label):
        parser.error('label must use lowercase letters, digits, and hyphens')
    device_report = args.device_report.resolve()
    if not device_report.is_relative_to(ROOT / 'reports'):
        parser.error('device report must be inside reports/')
    trial = json.loads(device_report.read_text())
    boot, expected_build = trial['boot_id'], trial['kernel_build_id']
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', boot):
        raise ValueError('invalid boot UUID')
    if not re.fullmatch(r'[0-9a-f]+', expected_build):
        raise ValueError('invalid kernel build ID')
    build = json.loads(BUILD_REPORT.read_text())
    probes = {}
    for abi in ('64', '32'):
        item = build['artifacts'][abi]
        path = (ROOT / item['path']).resolve()
        if not path.is_relative_to(ROOT / 'work') or sha(path) != item['sha256']:
            raise ValueError(f'{abi}-bit probe hash or path mismatch')
        probes[abi] = (path, item['sha256'])

    guard = ('set -eu\n[ "$(id -u)" = 0 ]\n'
             f'[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]\n'
             '[ "$(getprop ro.build.version.sdk)" = 37 ]\n')
    def shell(script, timeout=30):
        command = ['/system/bin/nsenter', '-t', '1', '-m', '--', '/system/bin/sh']
        return subprocess.run(ADB + ['shell', '-T'] + command,
                              input=guard + script, text=True, capture_output=True,
                              timeout=timeout)

    identity = shell('uname -r\ncat /proc/uptime\n')
    if identity.returncode != 0 or not identity.stdout.startswith('6.18.'):
        raise RuntimeError(f'boot identity check failed: {identity.stdout} {identity.stderr}')
    notes = subprocess.run(ADB + ['exec-out', '/system/bin/cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=15).stdout
    if build_id(notes) != expected_build:
        raise RuntimeError('kernel build ID mismatch')

    out = ROOT / 'work' / ('ack-egl-dualabi-' + args.label)
    out.mkdir(exist_ok=False)
    report = {'status': 'in_progress', 'boot_id': boot, 'kernel_build_id': expected_build,
              'device_report': str(device_report.relative_to(ROOT)),
              'device_report_sha256': sha(device_report),
              'probe_build_report_sha256': sha(BUILD_REPORT),
              'identity': identity.stdout, 'results': {},
              'limits': ['A pbuffer readback is not proof of direct scanout, physical frame rate, or DMA retirement.',
                         'Renderer selection here does not establish SurfaceFlinger renderer selection.']}
    report_path = out / 'result.json'
    def save():
        report_path.write_text(json.dumps(report, indent=2) + '\n')
    save()
    try:
        for abi, (binary, digest) in probes.items():
            remote = '/data/local/tmp/lya-egl-dualabi-' + args.label + '-' + abi
            writer = guard + f'umask 077\n[ ! -e {remote} ]\ncat > {remote}\n'
            command = '/system/bin/nsenter -t 1 -m -- /system/bin/sh -c ' + shlex.quote(writer)
            upload = subprocess.run(ADB + ['shell', '-T', command], input=binary.read_bytes(),
                                    capture_output=True, timeout=30)
            if upload.returncode:
                raise RuntimeError(f'{abi}-bit probe upload failed: {upload.stderr!r}')
            script = (f'trap "rm -f {remote}" EXIT\n'
                      f'[ "$(sha256sum {remote} | cut -d " " -f 1)" = {digest} ]\n'
                      f'chmod 0755 {remote}\n{remote}\n')
            p = shell(script, timeout=90)
            (out / ('egl-' + abi + '.stdout.txt')).write_text(p.stdout)
            (out / ('egl-' + abi + '.stderr.txt')).write_text(p.stderr)
            renderer = re.search(r'^EGL_RENDERER (.+)$', p.stdout, re.MULTILINE)
            vendor = re.search(r'^EGL_VENDOR (.+)$', p.stdout, re.MULTILINE)
            libdir = '/vendor/lib64/' if abi == '64' else '/vendor/lib/'
            mapping = any(line.startswith('EGL_MAP ') and libdir in line and 'gallium' in line
                          for line in p.stdout.splitlines())
            passed = (p.returncode == 0 and renderer is not None and
                      'Mali-G76' in renderer.group(1) and 'Panfrost' in renderer.group(1) and
                      vendor is not None and vendor.group(1) in ('Android', 'Mesa Project') and mapping and
                      'EGL_PBUFFER_CLEAR_READBACK_PASSED' in p.stdout.splitlines())
            report['results'][abi] = {'probe_sha256': digest, 'returncode': p.returncode,
                                      'renderer': renderer.group(1) if renderer else None,
                                      'vendor': vendor.group(1) if vendor else None,
                                      'vendor_gallium_mapped': mapping, 'passed': passed}
            save()
        report['status'] = ('both_abis_pbuffer_passed' if
                            all(x['passed'] for x in report['results'].values()) else 'failed')
    except Exception as error:
        report['status'] = 'interrupted_or_failed'
        report['error'] = repr(error)
        raise
    finally:
        save()
    print(json.dumps(report, indent=2))
    if report['status'] != 'both_abis_pbuffer_passed':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
