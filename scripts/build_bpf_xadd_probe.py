#!/usr/bin/env python3
"""Build separate strict-mode XADD probes; no kernel build or device operations."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT/'work/kernel-screen-log/kernel/source'
CLANG = ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang'
UAPI = ROOT/'work/android/bionic/libc/kernel/uapi'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', type=Path, default=ROOT/'work/kernel-bpf-xadd/probe')
    parser.add_argument('--report', type=Path, default=ROOT/'reports/xadd-probe-build.json')
    args = parser.parse_args()
    work = args.work_dir.resolve()
    assert ROOT/'work' in work.parents
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    run = work/'runs'/stamp
    include = run/'include/linux'
    include.mkdir(parents=True)
    source = ROOT/'tests/kernel/bpf_xadd_probe.c'
    frozen = run/source.name
    frozen.write_bytes(source.read_bytes())
    (include/'bpf.h').write_bytes((KERNEL/'include/uapi/linux/bpf.h').read_bytes())
    variants = {}
    for name, jit, harden in [('interpreter', 0, 0), ('jit', 1, 0), ('hardened', 1, 2)]:
        binary = run/('bpf-xadd-'+name+'-arm64')
        argv = [str(CLANG), '--target=aarch64-linux-android', '-fuse-ld=lld', '-std=gnu11',
                '-Oz', '-Wall', '-Wextra', '-Werror', '-static', '-nostdlib', '-nostdinc',
                '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-fno-pie',
                '-Wl,-no-pie,-e,_start,--build-id=none', '-I'+str(include.parent),
                '-I'+str(UAPI/'asm-arm64'), '-I'+str(UAPI), f'-DEXPECT_JIT={jit}',
                f'-DEXPECT_HARDEN={harden}', str(frozen), '-o', str(binary)]
        subprocess.run(argv, check=True)
        binary.chmod(0o755)
        data = binary.read_bytes()
        assert data[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<HH', data, 16) == (2, 183)
        offset = struct.unpack_from('<Q', data, 32)[0]
        stride, count = struct.unpack_from('<HH', data, 54)
        assert not {2, 3} & {struct.unpack_from('<I', data, offset+i*stride)[0] for i in range(count)}
        symbols = subprocess.check_output([str(CLANG.with_name('llvm-readelf')), '--symbols', str(binary)], text=True)
        assert not any('UND' in line and line.split()[-1] != 'UND' for line in symbols.splitlines())
        variants[name] = {'path': str(binary.relative_to(ROOT)), 'binary_sha256': sha(binary),
                          'bytes': len(data), 'expect_jit': jit, 'expect_harden': harden,
                          'expected_loaded_programs': 271, 'serial_cases': 270,
                          'concurrent_cases': 1, 'argv': argv}
    assert sha(source) == sha(frozen), 'Source changed during probe build'
    report = {'status': 'cross_compiled_not_executed', 'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'run': str(run), 'source': str(source.relative_to(ROOT)), 'source_sha256': sha(source),
              'frozen_source_sha256': sha(frozen), 'builder_sha256': sha(Path(__file__)),
              'compiler_sha256': sha(CLANG), 'kernel_uapi_sha256': sha(include/'bpf.h'),
              'variants': variants, 'phone_operations': 0,
              'serial_matrix': {'widths': [32,64], 'offsets': [-32768,-24,0,24,32760],
                                'source_registers': [0,1,2,3,4,5,7,8,9], 'base_register': 6,
                                'vectors_per_combination': 3, 'immediate': 0,
                                'effective_target_offset': 32768, 'map_bytes': 65536,
                                'checks': ['width wrap', 'high source bits for XADD32', 'source and other scalar register preservation',
                                           'frame-relative stack-key preservation', 'full map protection bytes', 'synthetic packet and output canaries']},
              'concurrency': {'worker_limit': 4, 'minimum_distinct_cpus': 2, 'loops_per_worker': 64,
                              'test_run_repeat': 128, 'maximum_invocations': 32768,
                              'start_barrier': 'All CPU-pinned children signal ready before shared pipe release.',
                              'worker_timeout_seconds': 20, 'parent_deadline_seconds': 30,
                              'parent_death_signal': 'SIGKILL with getppid race check',
                              'cleanup': 'Wait every owned child on normal completion and failure; explicitly close owned descriptors before success marker.',
                              'increments': {'xadd32': 3, 'xadd64': 7},
                              'initial': {'xadd32': 'ffff0000', 'xadd64': 'fffffffffffe0000'},
                              'four_worker_expected': {'counter32': 32768, 'counter64': 98304, 'total_bpf_invocations_including_serial': 33038}},
              'scope': 'Private ARRAY map, owned SCHED_CLS descriptors, synthetic TEST_RUN. No attachment, pins, redirect helpers, sysctl writes or network traffic.',
              'limitations': ['Hardware execution pending.', 'Concurrency verifies exact counters under these bounded workloads, not every memory-ordering schedule.',
                              'All effective atomic addresses are aligned; no unaligned atomic instruction is executed.']}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2)+'\n'
    args.report.write_text(payload)
    (run/'report.json').write_text(payload)
    print(json.dumps({'status': report['status'], 'report': str(args.report),
                      'variants': {k: {'path':v['path'], 'sha256':v['binary_sha256']} for k,v in variants.items()}}, indent=2))


if __name__ == '__main__':
    main()
