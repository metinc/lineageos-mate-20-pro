#!/usr/bin/env python3
"""Host-check actual BPF ID/INFO/tag and lifetime functions with explicit stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

FUNCTIONS = [
    'bpf_object_alloc_id', 'bpf_object_free_id', 'bpf_object_calc_tag',
    'bpf_map_free_deferred', 'bpf_map_put_uref', 'bpf_map_put',
    'bpf_map_put_with_uref', 'bpf_get_file_flag', 'map_create',
    'free_used_maps', '__bpf_prog_put_rcu', 'bpf_prog_put',
    'bpf_object_inc_not_zero', 'bpf_obj_get_next_id', 'bpf_prog_get_fd_by_id',
    'bpf_map_get_fd_by_id', 'bpf_object_check_info_tail',
    'bpf_map_get_info_by_fd', 'bpf_prog_get_info_by_fd', 'bpf_obj_get_info_by_fd',
]


def extract_function(source, name):
    match = re.search(r'(?m)^[A-Za-z_][^;{}]*\b' + re.escape(name) + r'\([^;{}]*\)\s*\{', source)
    assert match, name
    start = source.index('{', match.start())
    depth = 1
    pos = start + 1
    while depth:
        depth += (source[pos] == '{') - (source[pos] == '}')
        pos += 1
    return source[match.start():pos] + '\n'


def tag_vectors():
    vectors = []
    # Independent wire-byte construction and hashlib oracle; no kernel SHA code.
    for count in [0, 1, 2, 3, 6, 7, 8, 9, 15, 16, 17, 63, 64, 65, 127, 4095]:
        insns = [struct.pack('<BBhi', 0xb7, 0, 0, (i * 12347 + 64) & 0x7fffffff) for i in range(count)]
        if count:
            insns[-1] = struct.pack('<BBhi', 0x95, 0, 0, 0)
        vectors.append(b''.join(insns))
    for fd in [1, 1234, 0x7fffffff]:
        vectors.append(struct.pack('<BBhiBBhiBBhi', 0x18, 0x11, 0, fd, 0, 0, 0, 123, 0x95, 0, 0, 0))
    # A malformed second half is not normalized, while the first half still is.
    vectors.append(struct.pack('<BBhiBBhiBBhi', 0x18, 0x11, 0, 1, 0, 1, 0, 123, 0x95, 0, 0, 0))
    # Non-map 64-bit constants remain part of the tag.
    vectors.append(struct.pack('<BBhiBBhi', 0x18, 0x01, 0, 123, 0, 0, 0, 456))
    lines = ['struct tag_vector {const unsigned char *code; unsigned bytes; unsigned char tag[8];};']
    rows = []
    for index, raw in enumerate(vectors):
        words = [list(struct.unpack_from('<BBhi', raw, p)) for p in range(0, len(raw), 8)]
        normalize_second = False
        for instruction in words:
            code, regs, offset, immediate = instruction
            if normalize_second and code == regs == offset == 0:
                instruction[3] = 0
                normalize_second = False
            else:
                normalize_second = code == 0x18 and regs >> 4 == 1
                if normalize_second:
                    instruction[3] = 0
        normalized = b''.join(struct.pack('<BBhi', *instruction) for instruction in words)
        digest = hashlib.sha1(normalized).digest()[:8]
        lines.append(f'static const unsigned char vector_{index}[]={{' + ','.join(str(b) for b in raw or b'\0') + '};')
        rows.append('{' + f'vector_{index},{len(raw)},' + '{' + ','.join(str(b) for b in digest) + '}}')
    lines.append('static const struct tag_vector tag_vectors[]={' + ','.join(rows) + '};')
    lines.append('#define TAG_VECTOR_COUNT (sizeof(tag_vectors)/sizeof(tag_vectors[0]))')
    return '\n'.join(lines) + '\n', len(vectors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    base_tests = Path(__file__).resolve().parent / 'tests'
    syscall = (args.source / 'kernel/bpf/syscall.c').read_text()
    uapi = (args.source / 'include/uapi/linux/bpf.h').read_text()
    # These are source integration checks, separately identified from runtime tests.
    load = extract_function(syscall, 'bpf_prog_load')
    create = extract_function(syscall, 'map_create')
    assert load.index('bpf_object_calc_tag(prog)') < load.index('bpf_check(&prog, attr)')
    assert load.index('bpf_prog_select_runtime') < load.index('bpf_object_alloc_id') < load.index('bpf_prog_new_fd(prog)')
    assert re.search(r'bpf_prog_new_fd\(prog\);\s*if \(err < 0\)\s*bpf_prog_put\(prog\);', load)
    assert create.index('bpf_map_charge_memlock') < create.index('bpf_object_alloc_id') < create.index('bpf_map_new_fd')
    assert re.search(r'bpf_map_new_fd\(map, f_flags\);\s*if \(err < 0\)\s*bpf_map_put_with_uref\(map\);', create)
    assert 'bpf_object_free_id' in extract_function(syscall, 'bpf_map_put')
    assert extract_function(syscall, 'bpf_prog_put').index('bpf_object_free_id') < extract_function(syscall, 'bpf_prog_put').index('call_rcu')
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-function', '-Wno-unused-parameter', '-Wno-sign-compare',
             '-Wno-misleading-indentation', '-fno-strict-aliasing', '-fno-pie', '-no-pie',
             '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-pthread']
    environment = os.environ.copy()
    environment['ASAN_OPTIONS'] = 'detect_leaks=0:abort_on_error=1'
    environment['UBSAN_OPTIONS'] = 'halt_on_error=1:print_stacktrace=1'
    functions = re.search(r'#define CHECK_ATTR\(CMD\).*?(?=\n\n)', syscall, re.S)[0] + '\n'
    functions += '\n'.join(re.findall(r'^#define BPF_(?:MAP_CREATE|OBJ_GET_NEXT_ID|PROG_GET_FD_BY_ID|MAP_GET_FD_BY_ID|OBJ_GET_INFO_BY_FD)_LAST_FIELD[^\n]*', syscall, re.M)) + '\n'
    functions += 'static DEFINE_IDR(prog_idr);\nstatic DEFINE_SPINLOCK(prog_idr_lock);\nstatic DEFINE_IDR(map_idr);\nstatic DEFINE_SPINLOCK(map_idr_lock);\n'
    functions += '\n'.join(extract_function(syscall, name) for name in FUNCTIONS)
    vectors, vector_count = tag_vectors()
    negative = []
    with tempfile.TemporaryDirectory(prefix='lya-object-') as tmp:
        root = Path(tmp)
        common = (args.source / 'include/uapi/linux/bpf_common.h').read_text()
        (root / 'object_uapi.h').write_text(re.sub(r'^#include[^\n]*\n', '', common + '\n' + uapi, flags=re.M))
        sha = (args.source / 'lib/sha1.c').read_text()
        (root / 'object_sha.c').write_text(re.sub(r'^#include[^\n]*\n', '', sha, flags=re.M))
        (root / 'object_functions.c').write_text(functions)
        (root / 'object_tag_vectors.h').write_text(vectors)
        command = ['cc', *flags, '-I' + str(root), '-I' + str(base_tests), str(base_tests / 'object_host.c'), '-o', str(root / 'test')]
        subprocess.run(command, check=True)
        result = subprocess.run([str(root / 'test')], text=True, capture_output=True, timeout=120, env=environment)
        print(result.stdout, end='')
        if result.returncode:
            print(result.stderr)
        result.check_returncode()
        assert 'OBJECT_HOST_PASSED' in result.stdout
        for name, old, new in [
            ('zero_reference_resurrection', 'if (!old)\n\t\t\treturn -ENOENT;', 'if (false && !old)\n\t\t\treturn -ENOENT;'),
            ('unknown_nonzero_info_tail_accepted', 'if (value)\n\t\t\treturn -E2BIG;', 'if (false && value)\n\t\t\treturn -E2BIG;'),
        ]:
            assert functions.count(old) == 1, name
            (root / 'object_functions.c').write_text(functions.replace(old, new, 1))
            subprocess.run(command, check=True)
            trial = subprocess.run([str(root / 'test')], text=True, capture_output=True, timeout=120, env=environment)
            assert trial.returncode != 0 and 'FAIL ' in trial.stderr, (name, trial.returncode, trial.stderr)
            negative.append({'mutation': name, 'detected': True, 'returncode': trial.returncode, 'failure': trial.stderr.splitlines()[0]})
        print('PASS two deliberately broken ID/INFO variants rejected')
    names = ['kernel/bpf/syscall.c', 'include/uapi/linux/bpf.h', 'include/uapi/linux/bpf_common.h', 'lib/sha1.c']
    sha256 = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    report = {
        'status': 'host_object_checks_passed', 'output': result.stdout,
        'source_sha256': {name: sha256(args.source / name) for name in names},
        'test_sha256': {p.name: sha256(p) for p in [Path(__file__), base_tests / 'object_host.c', base_tests / 'object_host_shim.h']},
        'extracted_functions': FUNCTIONS,
        'compiler_flags': flags,
        'sanitizers': {'ASAN_OPTIONS': environment['ASAN_OPTIONS'], 'UBSAN_OPTIONS': environment['UBSAN_OPTIONS']},
        'sha1_vectors_checked_against_hashlib': vector_count,
        'negative_tests': negative,
        'source_integration_checks': ['tag precedes verifier', 'map ID follows security and memlock initialization', 'program ID follows runtime selection', 'published map/program FD failure uses reference release', 'final put removes ID before deferred destruction'],
        'limitations': ['IDR, locking, user access, FD table, allocator, security and work/RCU facilities are controlled host stubs.', 'Actual map_create publication-failure path is executed; program-load integration ordering is source-inspected, not a host verifier/runtime execution.', 'SHA-1 implementation is actual kernel lib/sha1.c with host byte-order/rotation primitives; independent expected hashes use Python hashlib.', 'The bounded pthread stress is not a Linux RCU or memory-order proof. JIT metadata branch is stubbed; no actual JIT is executed.', 'No device or Android loader operations. LeakSanitizer is disabled for sandbox compatibility; tracked object allocations must return to zero.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
