#!/usr/bin/env python3
"""Verify the linked Huawei 4.9 reference capture in privileged QEMU execution.

No phone access. Only kaslr_early_init's return value is supplied by the
debugger: page tables, MMU transitions, relocations and BSS clearing execute.
The independent oracle reads CPU registers and loaded instruction bytes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / 'scripts/tests'
LAYOUT = ROOT / 'device/huawei/lya/boot-capture/lya-boot-capture-layout.h'
LOAD = 0x80000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_path(build):
    direct = build/'Image'
    return direct if direct.exists() else build/'arch/arm64/boot/Image'


def metadata(build, tables=False, expected_freed_fault=False):
    """Reject missing hooks, uninitialized storage and Image/ELF disagreement."""
    raw = image_path(build).read_bytes()
    layout = {name: int(value, 0) for name, value in re.findall(
        r'^#define\s+(LYA_BC_\w+)\s+(0x[0-9a-fA-F]+|[0-9]+)\s*$',
        LAYOUT.read_text(), re.M)}
    table_layout = {name: int(value, 0) for name, value in re.findall(
        r'^#define\s+(LYA_BCT_\w+)\s+(0x[0-9a-fA-F]+|[0-9]+)\s*$',
        LAYOUT.with_name('lya-boot-capture-tables.h').read_text(), re.M)} if tables else {}
    with (build / 'vmlinux').open('rb') as stream:
        elf = ELFFile(stream)
        symtab = elf.get_section_by_name('.symtab')
        syms = {s.name: s['st_value'] for s in symtab.iter_symbols()}
        required = ['_text', '_end', '__bss_start', '__bss_stop',
                    'lya_boot_capture_slots', 'lya_boot_capture_slots_end',
                    'lya_ref_sctlr_write', 'lya_ref_kaslr_sctlr_write',
                    'kaslr_early_init', 'start_kernel', 'idmap_pg_dir', 'swapper_pg_dir',
                    '__primary_switched', '__init_begin', '__init_end',
                    '__enable_mmu', 'cpu_resume', '__primary_switch']
        sites = ['lya_ref_entry', 'lya_ref_post_el', 'lya_ref_pre',
                 'lya_ref_virtual', 'lya_ref_kaslr']
        required += [site + suffix for site in sites for suffix in ['_begin', '_end']]
        missing = [name for name in required if name not in syms]
        assert not missing, 'Capture build is not ready; missing symbols: ' + repr(missing)
        physical = lambda name: syms[name] - syms['_text'] + LOAD
        start, end = syms['lya_boot_capture_slots'], syms['lya_boot_capture_slots_end']
        assert end - start == layout['LYA_BC_SLOTS'] * layout['LYA_BC_SLOT_BYTES']
        assert start % layout['LYA_BC_SLOT_BYTES'] == 0
        assert end <= syms['__bss_start'] or start >= syms['__bss_stop']
        init_start, init_end = syms['__init_begin'], syms['__init_end']
        outside_init = lambda lo, hi: hi <= init_start or lo >= init_end
        resident_storage = outside_init(start, end)
        resident_helpers = all(outside_init(syms[site+'_begin'], syms[site+'_end']+4)
                               for site in ['lya_ref_pre', 'lya_ref_kaslr'])
        assert resident_storage, 'Capture storage is freed with init memory'
        if expected_freed_fault:
            assert not resident_helpers, 'Negative fixture must contain the old freed helper'
        else:
            assert resident_helpers, 'Shared __enable_mmu capture helper is freed with init memory'
        section = next(s for s in elf.iter_sections()
                       if s['sh_addr'] <= start and end <= s['sh_addr'] + s['sh_size'])
        assert section['sh_type'] == 'SHT_PROGBITS', 'Capture storage must be initialized'

        def same_bytes(address, size):
            section = next(s for s in elf.iter_sections()
                           if s['sh_addr'] <= address and address + size <= s['sh_addr'] + s['sh_size'])
            expected = section.data()[address-section['sh_addr']:][:size]
            actual = raw[address-syms['_text']:][:size]
            assert actual == expected, ('Image/ELF mismatch', hex(address), size)
            return actual

        initial = same_bytes(start, end-start)
        for slot in range(layout['LYA_BC_SLOTS']):
            offset = slot * layout['LYA_BC_SLOT_BYTES']
            block = initial[offset:offset+layout['LYA_BC_SLOT_BYTES']]
            assert int.from_bytes(block[:8], 'little') == layout['LYA_BC_GUARD_BEFORE']
            assert int.from_bytes(block[-8:], 'little') == layout['LYA_BC_GUARD_AFTER']
            assert block[8:-8] == bytes(len(block)-16)
        for site in sites:
            same_bytes(syms[site+'_begin'], syms[site+'_end']-syms[site+'_begin'])
        windows = {}
        for label, opcode in [('lya_ref_sctlr_write', 0xd5181000),
                              ('lya_ref_kaslr_sctlr_write', 0xd5181013)]:
            data = same_bytes(syms[label]-8, 20)
            assert int.from_bytes(data[8:12], 'little') == opcode, (label, data.hex())
            windows[label] = [int.from_bytes(data[i:i+4], 'little') for i in range(0, 20, 4)]
        resume_symbol = next(s for s in symtab.iter_symbols() if s.name == 'cpu_resume')
        resume_code = same_bytes(syms['cpu_resume'], resume_symbol['st_size'])
        resume_returns = []
        for offset in range(0, len(resume_code), 4):
            opcode = int.from_bytes(resume_code[offset:offset+4], 'little')
            if opcode >> 26 != 0x25:  # BL imm26
                continue
            displacement = opcode & 0x3ffffff
            if displacement & 0x2000000:
                displacement -= 0x4000000
            if syms['cpu_resume']+offset+4*displacement == syms['__enable_mmu']:
                resume_returns.append(physical('cpu_resume')+offset+4)
        assert len(resume_returns) == 1, 'Expected one real cpu_resume call to __enable_mmu'
        switch_symbol = next(s for s in symtab.iter_symbols() if s.name == '__primary_switch')
        switch_code = same_bytes(syms['__primary_switch'], switch_symbol['st_size'])
        disable_offsets = [offset for offset in range(0, len(switch_code), 4)
                           if int.from_bytes(switch_code[offset:offset+4], 'little') == 0xd5181014]
        assert len(disable_offsets) == 1, 'Expected original MSR SCTLR_EL1,x20'
        disable_offset = disable_offsets[0]
        assert int.from_bytes(switch_code[disable_offset+4:disable_offset+8], 'little') == 0xd5033fdf
    return {'layout': layout, 'symbols': {name: syms[name] for name in required},
            'table_layout': table_layout, 'tables_enabled': tables,
            'expected_freed_init_fault': expected_freed_fault,
            'resident_helpers_and_storage': resident_helpers and resident_storage,
            'cpu_resume_return': resume_returns[0],
            'disable_mmu_pc': physical('__primary_switch')+disable_offset,
            'physical': {name: physical(name) for name in required},
            'msr_words': windows, 'storage_section': section.name,
            'initial_capture_hex': initial.hex(), 'load_address': LOAD}


def run_case(config, dest, image, clang, timeout):
    dest.mkdir(parents=True, exist_ok=True)
    result_path = dest / 'result.json'
    result_path.unlink(missing_ok=True)
    bootstrap = dest / 'bootstrap.bin'
    subprocess.run([str(clang), '--target=aarch64-linux-gnu', '-nostdlib', '-fuse-ld=lld',
                    '-Wl,-Ttext=0x1000', '-Wl,--oformat=binary', '-DBOOT_PSTATE=0x3c5',
                    str(TESTS/'ack-mmu-bootstrap.S'), '-o', str(bootstrap)], check=True)
    ident = dest/'ident.bin'
    subprocess.run([str(clang), '--target=aarch64-linux-gnu', '-nostdlib', '-fuse-ld=lld',
                    '-Wl,-Ttext=0x4000', '-Wl,--oformat=binary',
                    str(TESTS/'reference-boot-capture-ident.S'), '-o', str(ident)], check=True)
    config = dict(config, output=str(dest))
    (dest/'config.json').write_text(json.dumps(config, indent=2)+'\n')
    with tempfile.TemporaryDirectory(prefix='lya-reference-capture-') as tmp:
        sock = Path(tmp)/'gdb.sock'
        command = ['qemu-system-aarch64', '-M', 'none', '-cpu', config['cpu'], '-m', '4G',
                   '-display', 'none', '-serial', 'none', '-monitor', 'none', '-S',
                   '-gdb', f'unix:{sock},server=on,wait=off',
                   '-device', f'loader,file={image},addr={LOAD},force-raw=on',
                   '-device', f'loader,file={ident},addr=0x4000,force-raw=on',
                   '-device', f'loader,file={bootstrap},addr=0x1000,force-raw=on,cpu-num=0']
        with (dest/'qemu.log').open('w') as log:
            qemu = subprocess.Popen(command, stdout=log, stderr=log)
            try:
                for _ in range(100):
                    if sock.exists():
                        break
                    if qemu.poll() is not None:
                        raise RuntimeError((dest/'qemu.log').read_text())
                    time.sleep(.02)
                script = ('set pagination off\nset confirm off\nset architecture aarch64\n'
                          f'target remote {sock}\n'
                          f'python CONFIG_PATH = {str(dest/"config.json")!r}\n'
                          f'source {TESTS/config.get("gdb_script", "reference-boot-capture-gdb.py")}\ndetach\nquit\n')
                (dest/'run.gdb').write_text(script)
                try:
                    run = subprocess.run(['gdb', '-nx', '-batch', '-x', str(dest/'run.gdb')],
                                         capture_output=True, text=True, timeout=timeout)
                except subprocess.TimeoutExpired as exc:
                    (dest/'gdb.log').write_bytes((exc.stdout or b'')+(exc.stderr or b''))
                    raise RuntimeError('Timed out: '+str(dest)) from exc
                (dest/'gdb.log').write_text(run.stdout+run.stderr)
                if run.returncode or not result_path.exists():
                    raise RuntimeError(str(dest)+': '+run.stdout+run.stderr)
            finally:
                qemu.terminate()
                qemu.wait(timeout=5)
    result = json.loads(result_path.read_text())
    assert result['status'] == 'passed', result
    print('PASS', dest.name, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, default=ROOT/'work/kernel-reference-capture/out')
    parser.add_argument('--output', type=Path, default=ROOT/'work/kernel-reference-capture/system-tests')
    parser.add_argument('--timeout', type=int, default=60)
    parser.add_argument('--metadata-only', action='store_true')
    parser.add_argument('--tables', action='store_true', help='Require the optional bounded table-capture extension')
    parser.add_argument('--negative-freed-hook', action='store_true',
                        help='Run ONLY the old-artifact regression; require an actual fault from a freed helper')
    args = parser.parse_args()
    build, output = args.build.resolve(), args.output.resolve()
    base = metadata(build, args.tables, args.negative_freed_hook)
    output.mkdir(parents=True, exist_ok=True)
    if args.metadata_only:
        (output/'metadata.json').write_text(json.dumps(base, indent=2)+'\n')
        print('Linked Image metadata verified:', output/'metadata.json')
        return
    (output/'report.json').unlink(missing_ok=True)
    clang = ROOT/'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    results = []
    cpus = ['cortex-a55'] if args.negative_freed_hook else ['cortex-a55', 'cortex-a76']
    for cpu in cpus:
        if args.negative_freed_hook:
            config = dict(base, cpu=cpu, case='post_init_resume', kaslr_delta=0)
            results.append(run_case(config, output/(cpu+'-freed-init-negative'), image_path(build), clang, args.timeout))
            continue
        for delta in [0, 0x2000000]:
            name = f'{cpu}-kaslr-{delta:x}'
            config = dict(base, cpu=cpu, case='real_boot', kaslr_delta=delta)
            results.append(run_case(config, output/name, image_path(build), clang, args.timeout))
        config = dict(base, cpu=cpu, case='sentinel_replays', kaslr_delta=0)
        results.append(run_case(config, output/(cpu+'-sentinel-replays'),
                                image_path(build), clang, args.timeout))
        config = dict(base, cpu=cpu, case='post_init_resume', kaslr_delta=0)
        results.append(run_case(config, output/(cpu+'-post-init-resume'), image_path(build), clang, args.timeout))
    report = {'status': 'observed_expected_freed_init_fault' if args.negative_freed_hook else 'passed_reference_capture_emulation',
              'tables_enabled': args.tables,
              'image_sha256': sha(image_path(build)),
              'vmlinux_sha256': sha(build/'vmlinux'), 'cases': results,
              'storage_section': base['storage_section'],
              'source_hashes': {str(p.relative_to(ROOT)): sha(p) for p in
                  [Path(__file__).resolve(), TESTS/'reference-boot-capture-gdb.py',
                   TESTS/'ack-mmu-bootstrap.S', TESTS/'reference-boot-capture-ident.S',
                   TESTS/'reference-boot-capture-tables.py', LAYOUT,
                   LAYOUT.with_name('lya-boot-capture-asm.h'),
                   LAYOUT.with_name('lya-boot-capture-dump.h')]},
              'qemu_version': subprocess.check_output(['qemu-system-aarch64', '--version'], text=True).splitlines()[0],
              'limitations': ['Flat RAM QEMU A55/A76; no Kirin devices, secure monitor, HHEE, caches or power behavior modeled.',
                  'EL1 entry only. The bootstrap supplies no DTB; kaslr_early_init alone is skipped and its result injected.',
                  'Before kernel execution a separate MRS fixture reads immutable MIDR/MPIDR, which QEMU omits from its GDB register export.',
                  'A separate MMU-off RAM MSR fixture sets test SCTLR/VBAR, because QEMU ignores GDB writes to these registers; lifecycle MMU disable executes the original kernel MSR/ISB.',
                  'Actual page-table rebuild, both MMU transitions, relocations and BSS clearing execute; stop before start_kernel.',
                  'Lifecycle cases simulate free_initmem by zeroing its exact physical range, then execute real cpu_resume through the __enable_mmu return; no saved sleep context or real suspend is exercised.',
                  'Sentinel cases replay capture macros in MMU-off EL1 RAM; they do not model hardware cache coherency.',
                  'No hardware boot, Android startup or firmware compatibility is established by these tests.']}
    if args.tables:
        report['source_hashes'][str(LAYOUT.with_name('lya-boot-capture-tables.h').relative_to(ROOT))] = sha(LAYOUT.with_name('lya-boot-capture-tables.h'))
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Report:', output/'report.json')


if __name__ == '__main__':
    main()
