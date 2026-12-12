#!/usr/bin/env python3
"""Query programs attached only to exclusively created empty test cgroups.

No flash, task migration, packet transmission or attachment outside the owned subtree.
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
    work = ROOT/'work/kernel-bpf-query'
    lock = (work/'device-tests.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    adb = ['adb', '-s', args.serial]
    device = json.loads(args.device_report.read_text())
    built_path = ROOT/'reports/kernel-bpf-query-probe.json'
    built = json.loads(built_path.read_text())
    assert built['status'] == 'cross_compiled_not_executed'
    for key in ['source']:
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
              'runner_sha256': sha(__file__), 'tests': {}, 'task_migrations': 0, 'network_traffic_sent': False,
              'limitations': ['Only owned empty cgroups; no task migration, no traffic, no attachment to the root cgroup.',
                              'Only existing ingress/egress single attachments; bounded replacement churn is not proof of all races.']}

    def save():
        payload = json.dumps(report, indent=2)+'\n'
        (work/('runtime-'+stamp+'.json')).write_text(payload)
        (ROOT/'reports/kernel-bpf-query-runtime.json').write_text(payload)

    owned_group = False
    base = '/dev/cg2_bpf/lya-query-test'
    def remove_groups():
        nonlocal owned_group
        if not owned_group:
            return
        for suffix in ['/late', '/child/grandchild', '/child', '']:
            path = base+suffix
            shell('if [ -d '+path+' ]; then test -z "$(cat '+path+'/cgroup.procs)"; rmdir '+path+'; fi\n')
        shell('test ! -d '+base+'\n')
        owned_group = False
    restore = ''.join(f'echo {value} > {prefix}{key}\n' for key, value in initial.items())
    save()
    try:
        for mode, enable, harden in [('interpreter', 0, 0), ('jit', 1, 0), ('hardened', 1, 2)]:
            variant = built['variants'][mode]
            assert (variant['expect_jit'], variant['expect_harden']) == (enable, harden)
            local = ROOT/variant['path']
            assert sha(local) == variant['binary_sha256']
            remote = '/data/local/tmp/lya-kernel-test/cgroup-query-'+mode+'-arm64'
            subprocess.run(adb+['push', str(local), remote], check=True, capture_output=True, timeout=30)
            assert shell('chmod 0755 '+remote+'\nsha256sum '+remote+'\n').split()[0] == sha(local)
            shell('mkdir '+base+'\n')
            owned_group = True
            shell('mkdir '+base+'/child '+base+'/child/grandchild\n'
                  'test -z "$(cat '+base+'/cgroup.procs)"\n'
                  'test -z "$(cat '+base+'/child/cgroup.procs)"\n'
                  'test -z "$(cat '+base+'/child/grandchild/cgroup.procs)"\n')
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
            programs = re.findall(r'^QUERY_PROGRAM index=(\d+) id=(\d+) jit_bytes=(\d+)$', p.stdout, re.M)
            assert len(programs) == 2 and [int(x[0]) for x in programs] == [0, 1]
            assert all(int(pid)>0 and (int(length)>0)==bool(enable) for _,pid,length in programs)
            assert programs[0][1] != programs[1][1]
            marker = re.findall(r'^CGROUP_QUERY_PROBE_PASSED checks=(\d+) queries=(\d+) replacement_iterations=256 children_reaped=1 no_task_migration=1 no_traffic=1$',p.stdout,re.M)
            assert len(marker)==1 and int(marker[0][0])>1000 and int(marker[0][1])==307
            entry.update(passed=True, checked_queries=307, checks=int(marker[0][0]),
                         program_ids=[int(v[1]) for v in programs], actual_jit_lengths=[int(v[2]) for v in programs],
                         children_reaped=True, restored_sysctls=settings(), finished_utc=now())
            assert entry['restored_sysctls'] == initial
            remove_groups()
            entry['owned_cgroups_removed'] = True
            save()
            print('CGROUP_QUERY_MODE_PASSED', mode, '307 checked queries', flush=True)
        report['status'] = 'all_cgroup_query_modes_passed'
    except BaseException as exc:
        report.update(status='cgroup_query_failed', error=repr(exc))
        raise
    finally:
        errors = []
        try:
            remove_groups()
        except BaseException as exc:
            errors.append('cgroup cleanup: '+repr(exc))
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
            (work/('query-'+stamp+'-dmesg.txt')).write_text(log)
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
