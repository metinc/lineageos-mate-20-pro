#!/usr/bin/env python3
"""Cross-compile helper50 execution and verifier probes; never deploy or execute."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / 'work/kernel-screen-log/kernel/source'
WORK = ROOT / 'work/kernel-bpf-adjust-room'
OUT = ROOT / 'artifacts/kernel-bpf-adjust-room-probe'
CLANG = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang'
UAPI = ROOT / 'work/android/bionic/libc/kernel/uapi'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    include = WORK / 'probe-include/linux'
    include.mkdir(parents=True, exist_ok=True)
    (include / 'bpf.h').write_bytes((KERNEL / 'include/uapi/linux/bpf.h').read_bytes())
    generated = WORK / 'probe-generated'
    generated.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    original = ROOT / 'tests/kernel/bpf_test_run_probe.c'
    library = original.read_text()
    old = '__attribute__((noreturn)) void _start(void)'
    assert library.count(old) == 1
    library = library.replace(old, '__attribute__((noreturn)) void previous_test_run_start(void)')
    (generated / 'bpf_test_run_library.c').write_text(library)
    old_probe = (ROOT / 'tests/kernel/bpf_change_head_probe.c').read_text()
    start = old_probe.index('static long verifier(')
    end = old_probe.index('__attribute__((noreturn)) void _start', start)
    vectors = old_probe[start:end].replace('call_head(14,0)', 'call_room(8,0,0,0)').replace('call_head(14,flags)', 'call_room(8,0,flags,0)').replace('helper43','helper50').replace('unknown func 43','unknown func 50')
    (generated / 'adjust_room_verifier_vectors.c').write_text(vectors)
    variants = {}
    for name, expected in [('interpreter', 0), ('jit', 1), ('module-loader', 0), ('chain-loader', 0)]:
        module_loader = name in ['module-loader', 'chain-loader']
        source = ROOT / 'tests/kernel' / ('bpf_adjust_room_module_probe.c' if module_loader else 'bpf_adjust_room_probe.c')
        binary = OUT / ('bpf-adjust-room-' + name + '-arm64')
        cmd = [str(CLANG), '--target=aarch64-linux-android', '-fuse-ld=lld',
               '-std=gnu11', '-Oz', '-Wall', '-Wextra', '-Werror', '-static',
               '-nostdlib', '-nostdinc', '-ffreestanding', '-fno-builtin',
               '-fno-stack-protector', '-fno-pie', '-Wl,-no-pie,-e,_start,--build-id=none',
               '-I'+str(include.parent), '-I'+str(UAPI / 'asm-arm64'), '-I'+str(UAPI),
               '-I'+str(ROOT / 'tests/kernel'), '-I'+str(generated), f'-DEXPECT_JIT={expected}', str(source), '-o', str(binary)]
        if name == 'chain-loader':
            cmd.insert(1, '-DCHAIN_ONLY=1')
        subprocess.run(cmd, check=True)
        binary.chmod(0o755)
        data = binary.read_bytes()
        assert data[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<HH', data, 16) == (2, 183)
        offset = struct.unpack_from('<Q', data, 32)[0]
        stride, count = struct.unpack_from('<HH', data, 54)
        assert not {2, 3} & {struct.unpack_from('<I', data, offset+i*stride)[0] for i in range(count)}
        symbols = subprocess.check_output([str(CLANG.with_name('llvm-readelf')), '--symbols', str(binary)], text=True)
        assert not any('UND' in line and line.split()[-1] != 'UND' for line in symbols.splitlines())
        variants[name] = {'path':str(binary.relative_to(ROOT)), 'binary_sha256':sha(binary),
                          'source':str(source.relative_to(ROOT)), 'source_sha256':sha(source),
                          'expect_jit':expected, 'kind':name if module_loader else 'helper50', 'argv':cmd, 'bytes':len(data)}
    report = {'status':'cross_compiled_not_executed', 'variants':variants,
              'compiler_sha256':sha(CLANG), 'kernel_uapi_sha256':sha(include / 'bpf.h'),
              'common_source_sha256':sha(ROOT / 'tests/kernel/bpf_runtime_probe.c'),
              'test_run_source_sha256':sha(original),
              'verifier_vectors_sha256':sha(generated / 'adjust_room_verifier_vectors.c'),
              'verifier_vectors_origin_sha256':sha(ROOT / 'tests/kernel/bpf_change_head_probe.c'),
              'generated_library_sha256':sha(generated / 'bpf_test_run_library.c'),
              'generation':'Only rename original TEST_RUN entry point; original file unchanged.',
              'scope':'IPv4/IPv6 NET even growth/shrink with byte oracle, zero-extended CLAT -8, error boundaries, real verifier stale register/spill and wrong-context rejections.',
              'limitations':['Linear Ethernet TEST_RUN; actual cloned/fragmented/GSO/RAWIP tests require separate signed kernel harness.',
                             'No interface attachment, redirect helper, persistent map or live traffic.'],
              'phone_operations':0}
    (ROOT / 'reports/kernel-bpf-adjust-room-probe.json').write_text(json.dumps(report, indent=2)+'\n')
    for name, value in variants.items():
        print(name, value['binary_sha256'], value['bytes'])


if __name__ == '__main__':
    main()
