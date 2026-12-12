#!/usr/bin/env python3
"""Execute the corrected Huawei ARM64 BPF tail-call emitter under QEMU.

No old implementation or fault-inducing mutation is executed. All expectation
values below are explicit; Python neither emits nor emulates ARM64 instructions.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shlex
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source'
BUILD = ROOT / 'work/kernel-screen-log/out'
WORK = ROOT / 'work/kernel-bpf-jit/tailcall-execution'
REPORT = ROOT / 'reports/kernel-bpf-jit-tailcall-tests.json'

# name, u64 index, u64 counter, expected returned sentinel, resulting counter
CASES = [
    ('first_entry', 0, 0, 0x2222, 1),
    ('last_entry', 2, 0, 0x3333, 1),
    ('empty_entry', 1, 0, 0x1111, 1),
    ('index_equal_max_entries', 3, 0, 0x1111, 0),
    ('index_high_signed_bit', 0x80000000, 0, 0x1111, 0),
    ('index_u32_max', 0xffffffff, 0, 0x1111, 0),
    ('truncate_high32_first', 0x100000000, 0, 0x2222, 1),
    ('truncate_high32_last', 0x100000002, 0, 0x3333, 1),
    ('truncate_high32_reject', 0x100000003, 0, 0x1111, 0),
    ('truncate_all_high32_last', 0xffffffff00000002, 0, 0x3333, 1),
    ('counter_31', 2, 31, 0x3333, 32),
    ('counter_32', 0, 32, 0x2222, 33),
    ('counter_33_reject', 0, 33, 0x1111, 33),
    ('counter_u64_high_bit_reject', 0, 1 << 63, 0x1111, 1 << 63),
    ('counter_u64_max_reject', 0, (1 << 64) - 1, 0x1111, (1 << 64) - 1),
    ('empty_entry_counter_32', 1, 32, 0x1111, 33),
    ('index_reject_keeps_counter_32', 3, 32, 0x1111, 32),
]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_logged(argv, name, cwd=None):
    result = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=90)
    (WORK / (name + '.log')).write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f'{name} failed ({result.returncode}); see {WORK / (name + ".log")}')
    return result


def main():
    global WORK, REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, default=WORK)
    parser.add_argument('--report', type=Path, default=REPORT)
    parser.add_argument('--compiler-command-file', type=Path,
                        default=BUILD / 'arch/arm64/kernel/.insn.o.cmd')
    args = parser.parse_args()
    WORK, REPORT = args.work.resolve(), args.report.resolve()
    WORK.mkdir(parents=True, exist_ok=True)
    relative_sources = [
        'arch/arm64/net/bpf_jit_comp.c', 'arch/arm64/net/bpf_jit.h',
        'arch/arm64/kernel/insn.c', 'arch/arm64/include/asm/insn.h',
        'include/linux/bpf.h', 'include/linux/filter.h',
    ]
    hashes = {p: sha256(SOURCE / p) for p in relative_sources}
    text = (SOURCE / relative_sources[0]).read_text()
    # Restrict this test to the fixed implementation authorized for execution.
    required = ['emit(A64_MOV(0, r3, r3), ctx);',
                'emit(A64_B_(A64_COND_CS, jmp_offset), ctx);',
                'emit(A64_B_(A64_COND_HI, jmp_offset), ctx);']
    tail_start = text.index('static int out_offset = -1;')
    tail_end = text.index('\nstatic void build_epilogue(', tail_start)
    tail = text[tail_start:tail_end]
    if not all(token in tail for token in required):
        raise RuntimeError('Refusing execution: corrected tail-call guards are absent')
    prefix = text[:text.index('static inline void emit_a64_mov_i(')]
    prologue = next(line for line in text.splitlines()
                    if line.startswith('#define PROLOGUE_OFFSET '))
    table = ['struct tailcall_case { unsigned long index, count, expected_return, expected_count; };',
             'static const struct tailcall_case tailcall_cases[] = {']
    for _, index, count, expected_return, expected_count in CASES:
        table.append('    { ' + ', '.join(hex(value) + 'UL' for value in
                     [index, count, expected_return, expected_count]) + ' },')
    table.append('};\n')
    excerpt = WORK / 'emitter-excerpt.c'
    excerpt.write_text(prefix + prologue + '\n' + tail)
    probe = WORK / 'probe.c'
    probe.write_text(excerpt.read_text() + '\n' + '\n'.join(table) +
                     (ROOT / 'tests/tailcall_harness.c').read_text())

    # Preserve the real headers, structure-layout plugin and compiler flags.
    cmd_file = args.compiler_command_file.resolve()
    original = shlex.split(cmd_file.read_text().splitlines()[0].split(':=', 1)[1])
    if not original[-1].endswith('/arch/arm64/kernel/insn.c'):
        raise RuntimeError('Unexpected saved insn.c compiler command')
    compiler = original[0]
    commands = []
    for name, source in [('probe', probe), ('insn-generators', SOURCE / relative_sources[2])]:
        command = [arg for arg in original if not arg.startswith('-Wp,-MD,')]
        command[-1] = str(source)
        command[command.index('-o') + 1] = str(WORK / (name + '.o'))
        command += ['-ffunction-sections', '-fdata-sections', '-fno-builtin',
                    '-I' + str(SOURCE / 'arch/arm64/net')]
        commands.append(command)
        run_logged(command, name + '-compile', cwd=BUILD)
    asm = ROOT / 'tests/tailcall_invoke.S'
    asm_cmd = [compiler, '-c', str(asm), '-o', str(WORK / 'invoke.o')]
    commands.append(asm_cmd)
    run_logged(asm_cmd, 'invoke-compile')
    binary = WORK / 'tailcall-qemu'
    link = [compiler, '-nostdlib', '-static', '-Wl,--gc-sections',
            '-Wl,-e,_start', '-Wl,--build-id=none', str(WORK / 'probe.o'),
            str(WORK / 'insn-generators.o'), str(WORK / 'invoke.o'), '-o', str(binary)]
    commands.append(link)
    run_logged(link, 'link')

    results, generated_images = [], set()
    abi = None
    for number, (name, index, count, expected_return, expected_count) in enumerate(CASES):
        result = subprocess.run(['qemu-aarch64', str(binary), str(number)],
                                capture_output=True, timeout=10)
        (WORK / (name + '.stdout.bin')).write_bytes(result.stdout)
        (WORK / (name + '.stderr.log')).write_bytes(result.stderr)
        observation = {}
        if len(result.stdout) >= 104:
            fields = struct.unpack('<13Q', result.stdout[:104])
            if fields[0] != 0x5441494c43414c4c or fields[1] != number:
                raise RuntimeError('Unexpected observation header')
            observation = {'return_value': fields[2], 'counter': fields[3],
                           'emitted_instructions': fields[6]}
            abi = dict(zip(['array.map.max_entries', 'array.ptrs', 'prog.bpf_func',
                            'sizeof.bpf_array', 'sizeof.bpf_prog', 'prologue_instructions'], fields[7:]))
            image = result.stdout[104:]
            if len(image) != (fields[6] + 2) * 4:
                raise RuntimeError('Truncated emitted-code observation')
            generated_images.add(image)
        passed = (result.returncode == 0 and
                  observation.get('return_value') == expected_return and
                  observation.get('counter') == expected_count)
        results.append({'name': name, 'index': hex(index), 'initial_counter': count,
                        'expected_return': expected_return, 'expected_counter': expected_count,
                        'observed': observation, 'qemu_returncode': result.returncode,
                        'stderr': result.stderr.decode(errors='replace'), 'passed': passed})
    if len(generated_images) != 1:
        raise RuntimeError('Cases did not execute the same emitted fragment')
    code = next(iter(generated_images))
    (WORK / 'emitted-tailcall-and-fallback.bin').write_bytes(code)
    all_passed = all(row['passed'] for row in results)
    unchanged = all(sha256(SOURCE / p) == digest for p, digest in hashes.items())
    report = {
        'status': 'tailcall_execution_passed' if all_passed and unchanged else 'failed',
        'tested_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'method': 'Actual unmodified emit_bpf_tail_call excerpt and complete insn.c, compiled with kernel headers/compiler flags/RANDSTRUCT; generated ARM64 code executed under qemu-aarch64.',
        'source_sha256': hashes, 'sources_unchanged': unchanged,
        'compiler_command_file': str(cmd_file.relative_to(ROOT)),
        'compiler_command_file_sha256': sha256(cmd_file),
        'compiler_argv': commands,
        'config_sha256': sha256(BUILD / '.config'),
        'autoconf_sha256': sha256(BUILD / 'include/generated/autoconf.h'),
        'test_source_sha256': {str(p.relative_to(ROOT)): sha256(p) for p in
                               [Path(__file__).resolve(), asm, ROOT / 'tests/tailcall_harness.c']},
        'extracted_emitter_sha256': sha256(excerpt),
        'binary_sha256': sha256(binary), 'emitted_code_sha256': hashlib.sha256(code).hexdigest(),
        'emitted_code_bytes': len(code), 'abi': abi,
        'qemu_version': subprocess.check_output(['qemu-aarch64', '--version'], text=True).splitlines()[0],
        'cases': results, 'passed': sum(row['passed'] for row in results), 'total': len(results),
        'limitations': [
            'Only the corrected emitter is executed; no old implementation or fault-inducing mutation.',
            'Freestanding userspace QEMU test: not physical Kirin hardware, no kernel verifier/map lifecycle/RCU or cache-maintenance validation.',
            'Tests the isolated real tail-call fragment; synthetic callee bodies return sentinels at the real PROLOGUE_OFFSET.',
            'Expected results are explicit fixtures; Python performs neither instruction emission nor emulation.',
        ],
    }
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ['status', 'passed', 'total', 'abi', 'emitted_code_sha256']}, indent=2))
    if not all_passed or not unchanged:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
