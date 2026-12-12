#!/usr/bin/env python3
"""Execute adversarial descriptor fixtures through the real GAS table helper."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT/'scripts/tests'
HEADERS = ROOT/'device/huawei/lya/boot-capture'
WORK = ROOT/'work/kernel-reference-capture/table-fixture-tests'
spec = importlib.util.spec_from_file_location('reference_runner', ROOT/'scripts/verify_reference_boot_capture.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def constants(path):
    return {n: int(v, 0) for n, v in re.findall(r'^#define\s+(LYA_BC\w+)\s+(0x[0-9a-fA-F]+|[0-9]+)\s*$', path.read_text(), re.M)}


def cases():
    low, high = 0x12345000, 0xffffff8008080000
    tcr39 = 25 | (25 << 16) | (2 << 30) | (2 << 32)
    tcr48 = 16 | (16 << 16) | (2 << 30) | (2 << 32)

    def make(name, bits=39, terminal=2):
        roots = [0xa0000, 0xb0000]
        entries = {}
        for root, va in zip(roots, [low, high]):
            table = root
            for level in range(1 if bits == 39 else 0, terminal+1):
                at = table+8*((va >> (39-9*level)) & 511)
                if level == terminal:
                    entries[at] = 0x40000003 if level == 3 else 0x40000001
                else:
                    entries[at] = table+4096+3
                    table += 4096
        return {'name': name, 'captured': {'CURRENTEL': 4, 'SCTLR': 0, 'TCR': tcr39 if bits == 39 else tcr48,
            'TTBR0': roots[0], 'TTBR1': roots[1], 'MSR_ADDRESS': low, 'VBAR': low, 'X23': 0},
            'memory': entries, 'unused': False}

    result = [make('39-bit-L1-block', terminal=1), make('39-bit-L2-block'),
              make('39-bit-L3-page', terminal=3), make('48-bit-L3-page', bits=48, terminal=3)]
    c = make('ASID-and-CnP-allowed'); c['captured']['TTBR0'] |= (0xabcd << 48) | 1; result.append(c)
    c = make('root-last-whole-page'); c['captured']['TTBR0'] = 0xbf000
    c['memory'][0xbf000+8*((low >> 30) & 511)] = 0x40000001; result.append(c)
    for label, pointer in [('below-image', 0x7f000), ('at-image-end', 0xc0000),
                           ('outside-QEMU-RAM', 0x100000000), ('misaligned', 0xa0008)]:
        c = make('root-'+label); c['captured']['TTBR0'] = pointer; result.append(c)
    for bits in [39, 48]:
        root_level = 1 if bits == 39 else 0
        for target_level in range(root_level, 3):
            c = make(f'{bits}-child-{target_level}-outside-RAM', bits=bits, terminal=3)
            address = 0xa0000+(target_level-root_level)*4096+8*((low >> (39-9*target_level)) & 511)
            c['memory'][address] = 0x100000003; result.append(c)
    c = make('48-bit-L0-block-invalid', bits=48, terminal=0); result.append(c)
    c = make('L3-block-type-invalid', terminal=3)
    c['memory'][0xa2000+8*((low >> 12) & 511)] = 1; result.append(c)
    c = make('invalid-descriptor'); c['memory'][0xa0000] = 0; result.append(c)
    for flag in [4, 1 << 48, 1 << 49]:
        c = make(f'reserved-table-bit-{flag:x}'); c['memory'][0xa0000] |= flag; result.append(c)
    c = make('cyclic-four-level-chain', bits=48, terminal=3)
    c['memory'] = {0xa0000+i*8: 0xa0003 for i in range(512)} | {a: d for a, d in c['memory'].items() if a >= 0xb0000}
    result.append(c)
    for label, mask, value in [('T0SZ', 63, 24), ('T1SZ', 63 << 16, 24 << 16),
                              ('TG0', 3 << 14, 1 << 14), ('TG1', 3 << 30, 1 << 30),
                              ('DS', 1 << 59, 1 << 59), ('IPS', 7 << 32, 6 << 32),
                              ('EPD0', 1 << 7, 1 << 7), ('EPD1', 1 << 23, 1 << 23)]:
        c = make('unsupported-or-disabled-'+label)
        c['captured']['TCR'] = (c['captured']['TCR'] & ~mask) | value
        result.append(c)
    c = make('noncanonical-low'); c['captured']['MSR_ADDRESS'] = high; result.append(c)
    c = make('noncanonical-high'); c['captured']['X23'] = (low-high) & ((1 << 64)-1); result.append(c)
    c = make('high-VBAR'); c['captured']['VBAR'] = high; result.append(c)
    for label, field, value in [('EL2', 'CURRENTEL', 8), ('MMU-on', 'SCTLR', 1), ('cache-on', 'SCTLR', 4)]:
        c = make('context-'+label); c['captured'][field] = value; result.append(c)
    c = make('non-enabled-slot'); c['unused'] = True; result.append(c)
    return result


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    clang = ROOT/'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    layout = constants(HEADERS/'lya-boot-capture-layout.h')
    table_layout = constants(HEADERS/'lya-boot-capture-tables.h')
    results = []
    for empty in [False, True]:
        build = WORK/('empty-span' if empty else 'normal-span')
        build.mkdir(exist_ok=True)
        command = [str(clang), '--target=aarch64-linux-gnu', '-nostdlib', '-fuse-ld=lld',
                   '-Wl,-Ttext=0x80000', '-I'+str(HEADERS),
                   '-Wl,--defsym=_end='+('0x80000' if empty else '0xc0000')]
        subprocess.run(command+[str(TESTS/'reference-boot-capture-table-fixture.S'), '-o', str(build/'fixture.elf')], check=True)
        subprocess.run([str(clang.with_name('llvm-objcopy')), '-O', 'binary', '--only-section=.text', str(build/'fixture.elf'), str(build/'fixture.bin')], check=True)
        with (build/'fixture.elf').open('rb') as stream:
            syms = {s.name: s['st_value'] for s in ELFFile(stream).get_section_by_name('.symtab').iter_symbols()}
        selected = cases()[:1] if empty else cases()
        config = {'case': 'adversarial_tables', 'cpu': 'cortex-a55', 'layout': layout,
                  'table_layout': table_layout, 'symbols': syms, 'fixtures': selected,
                  'virtual_entry': 0xffffff8008080000,
                  'gdb_script': 'reference-boot-capture-table-gdb.py'}
        results.append(runner.run_case(config, build/'run', build/'fixture.bin', clang, 60))
    report = {'status': 'passed_adversarial_table_capture', 'cases': results,
              'limitations': ['Privileged QEMU RAM fixtures only; no hardware or cache coherency validation.',
                  'Checks exact capture contents and live-state preservation; out-of-RAM pointers would fault if dereferenced.',
                  'No claim that arbitrary table descriptors are valid translations: raw terminal descriptors are deliberately retained.']}
    (WORK/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(WORK/'report.json')


if __name__ == '__main__':
    main()
