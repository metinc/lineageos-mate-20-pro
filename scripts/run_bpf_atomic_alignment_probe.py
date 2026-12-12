#!/usr/bin/env python3
"""Load, inspect and close alignment fixtures on an already validated kernel.

No BPF test program is executed. No flash, attachment or persistent BPF pin.
"""
from lya_local import BPF_ADB, REFERENCE_SERIAL
import argparse
import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', default=BPF_ADB)
    parser.add_argument('--device-report', type=Path, required=True)
    args = parser.parse_args()
    work = ROOT/'work/kernel-bpf-atomic-align'
    lock = (work/'device-tests.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    adb = ['adb', '-s', args.serial]
    device = json.loads(args.device_report.read_text())
    built_path = ROOT/'reports/kernel-bpf-atomic-align-admission-probe.json'
    built = json.loads(built_path.read_text())
    assert built['status'] == 'cross_compiled_not_executed'
    for key in ['source', 'library_source', 'generated_library']:
        assert sha(ROOT/built[key]) == built[key+'_sha256']

    def shell(script, timeout=30):
        p = subprocess.run(adb+['shell', 'su', '-c', 'sh'], input='set -eu\n'+script,
                           text=True, capture_output=True, timeout=timeout)
        if p.returncode:
            raise RuntimeError(f'ADB failed: {p.returncode} {p.stdout} {p.stderr}')
        return p.stdout

    def state():
        lines = shell('getprop ro.serialno\ncat /proc/sys/kernel/random/boot_id\n'
                      'getprop sys.boot_completed\ngetenforce\n').splitlines()
        assert lines == [REFERENCE_SERIAL, device['candidate_boot_id'], '1', 'Enforcing']
        return lines

    def partitions():
        output = shell('sha256sum /dev/block/by-name/kernel /dev/block/by-name/recovery_ramdisk '
                       '/dev/block/by-name/modem_driver\n')
        found = {line.split()[1]: line.split()[0] for line in output.splitlines()}
        assert found == device['candidate_partition_hashes']
        assert found['/dev/block/by-name/kernel'] == device['candidate_sha256']
        return found

    prefix = '/proc/sys/net/core/'
    keys = ['bpf_jit_enable', 'bpf_jit_harden', 'bpf_jit_kallsyms', 'bpf_jit_limit']
    settings = lambda: {key: int(shell('cat '+prefix+key+'\n')) for key in keys}
    initial = settings()
    assert initial['bpf_jit_enable'] == initial['bpf_jit_harden'] == 0
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    report = {'status': 'running', 'created_utc': now(), 'boot_id': device['candidate_boot_id'],
              'candidate_sha256': device['candidate_sha256'], 'initial_state': state(),
              'initial_partitions': partitions(), 'initial_sysctls': initial,
              'initial_taint': int(shell('cat /proc/sys/kernel/tainted\n')),
              'device_report_sha256': sha(args.device_report), 'probe_report_sha256': sha(built_path),
              'runner_sha256': sha(__file__), 'tests': {}, 'bpf_programs_executed': 0,
              'limitations': ['Load/metadata/close fixtures on private maps only; no execution, attachment or Android17 loader proof.',
                              'Conservative interval proof rejects variable adjusted map offsets even if aligned by masking.']}

    def save():
        payload = json.dumps(report, indent=2)+'\n'
        (work/('admission-runtime-'+stamp+'.json')).write_text(payload)
        (ROOT/'reports/kernel-bpf-atomic-align-admission-runtime.json').write_text(payload)

    restore = ''.join(f'echo {value} > {prefix}{key}\n' for key, value in initial.items())
    save()
    try:
        for mode, enable, harden in [('interpreter', 0, 0), ('jit', 1, 0), ('hardened', 1, 2)]:
            variant = built['variants'][mode]
            assert (variant['expect_jit'], variant['expect_harden']) == (enable, harden)
            local = ROOT/variant['path']
            assert sha(local) == variant['binary_sha256']
            remote = '/data/local/tmp/lya-kernel-test/atomic-align-'+mode+'-arm64'
            subprocess.run(adb+['push', str(local), remote], check=True, capture_output=True, timeout=30)
            assert shell('chmod 0755 '+remote+'\nsha256sum '+remote+'\n').split()[0] == sha(local)
            entry = {'started_utc': now(), 'binary_sha256': sha(local), 'expected_jit': bool(enable)}
            report['tests'][mode] = entry
            save()
            command = ('set -eu\nrestore() {\n'+restore+'}\ntrap restore EXIT HUP INT TERM\n'
                       f'echo {harden} > {prefix}bpf_jit_harden\necho {enable} > {prefix}bpf_jit_enable\n'
                       'timeout 90 '+remote+'\n')
            p = subprocess.run(adb+['shell', 'su', '-c', 'sh'], input=command,
                               text=True, capture_output=True, timeout=110)
            entry.update(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
            save()
            assert p.returncode == 0 and not p.stderr
            cases = re.findall(r'^ALIGNMENT_CASE name=(\S+) accepted=([01]) expected=([01]) executed=0$', p.stdout, re.M)
            assert len(cases) == built['total'] == 207
            assert all(a == e for _, a, e in cases)
            assert [[name, a == '1'] for name, a, _ in cases] == built['expected_cases']
            assert 'ATOMIC_ALIGNMENT_ADMISSION_PASSED total=207 accepted=78 rejected=129 executed=0 owned_fds_closed=1' in p.stdout
            entry.update(passed=True, total=len(cases), accepted=78, rejected=129,
                         owned_fds_closed=True, restored_sysctls=settings(), finished_utc=now())
            assert entry['restored_sysctls'] == initial
            save()
            print('ATOMIC_ALIGNMENT_ADMISSION_PASSED', mode, '207 cases', flush=True)
        report['status'] = 'all_admission_modes_passed'
    except BaseException as exc:
        report.update(status='admission_failed', error=repr(exc))
        raise
    finally:
        errors = []
        for key, value in initial.items():
            try:
                shell(f'echo {value} > {prefix}{key}\n')
            except BaseException as exc:
                errors.append(key+': '+repr(exc))
        try:
            report.update(cleanup_errors=errors, final_sysctls=settings(), final_state=state(),
                          final_partitions=partitions(), final_taint=int(shell('cat /proc/sys/kernel/tainted\n')))
            report['sysctls_restored'] = not errors and report['final_sysctls'] == initial
            log = shell('dmesg\n')
            (work/('admission-'+stamp+'-dmesg.txt')).write_text(log)
            fatal = re.compile(r'(?<![A-Za-z0-9_])(?:BUG:|Oops:|Kernel panic - not syncing|0xffffff15|0x82000006)', re.I)
            report['fatal_markers'] = [line for line in log.splitlines() if fatal.search(line)]
            assert report['sysctls_restored'] and report['final_taint'] == report['initial_taint']
            assert not report['fatal_markers']
        except BaseException as exc:
            report.update(status='final_check_failed', final_check_error=repr(exc))
            raise
        finally:
            report['finished_utc'] = now()
            save()


if __name__ == '__main__':
    main()
