#!/usr/bin/env python3
"""Cross-compile bounded packet execution probes; never deploy or execute."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / 'work/kernel-screen-log/kernel/source'
WORK = ROOT / 'work/kernel-bpf-test-run'
OUT = ROOT / 'artifacts/kernel-bpf-test-run-probe'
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
    metadata_original = ROOT / 'tests/kernel/bpf_object_probe.c'
    original = metadata_original.read_text()
    obsolete = '    require("unimplemented command 10",object_call(10,&a),-22);'
    assert original.count(obsolete) == 1
    metadata = original.replace(obsolete, '    /* Command10 now has separate packet execution and rejection tests. */')
    old_jit = 'require("JIT disabled in retained config",p.jited_prog_len,0);'
    assert metadata.count(old_jit) == 1
    variants = {}
    for name, expected, kind in [('interpreter', 0, 'packet'), ('jit', 1, 'packet'),
                                  ('object', 0, 'metadata'), ('object-jit', 1, 'metadata')]:
        source = ROOT / 'tests/kernel/bpf_test_run_probe.c'
        if kind == 'metadata':
            source = generated / (name + '.c')
            text = metadata.replace(old_jit,
                f'require("actual JIT metadata mode",p.jited_prog_len>0,{expected});')
            source.write_text(text)
        binary = OUT / ('bpf-test-run-' + name + '-arm64')
        cmd = [str(CLANG), '--target=aarch64-linux-android', '-fuse-ld=lld',
               '-std=gnu11', '-Oz', '-Wall', '-Wextra', '-Werror', '-static',
               '-nostdlib', '-nostdinc', '-ffreestanding', '-fno-builtin',
               '-fno-stack-protector', '-fno-pie', '-Wl,-no-pie,-e,_start,--build-id=none',
               '-I'+str(include.parent), '-I'+str(UAPI / 'asm-arm64'), '-I'+str(UAPI),
               '-I'+str(ROOT / 'tests/kernel'), f'-DEXPECT_JIT={expected}', str(source), '-o', str(binary)]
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
                          'expect_jit':expected, 'kind':kind, 'argv':cmd, 'bytes':len(data)}
    report = {'status':'cross_compiled_not_executed', 'variants':variants,
              'compiler_sha256':sha(CLANG), 'kernel_uapi_sha256':sha(include / 'bpf.h'),
              'common_source_sha256':sha(ROOT / 'tests/kernel/bpf_runtime_probe.c'),
              'original_object_probe_sha256':sha(metadata_original),
              'metadata_changes':'Replace obsolete command10-unsupported assertion with dedicated real packet test coverage; select actual JIT mode. Original sources and previous artifacts preserved.',
              'scope':'Owned linear Ethernet packets and ARRAY map; no attach/pin, no redirect helpers, no live traffic.',
              'limitations':['This probe does not test nonlinear, cloned or GSO packets.',
                             'Kernel TEST_RUN itself permits privileged helper side effects, like upstream; these particular programs do not request them.',
                             'Privilege child retains the parent SELinux domain.'],
              'phone_operations':0}
    (ROOT / 'reports/kernel-bpf-test-run-probe.json').write_text(json.dumps(report, indent=2)+'\n')
    for name, value in variants.items():
        print(name, value['binary_sha256'], value['bytes'])


if __name__ == '__main__':
    main()
