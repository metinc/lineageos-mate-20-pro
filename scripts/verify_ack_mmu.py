#!/usr/bin/env python3
"""Execute the actual linked Image's MMU handoff and injected EL1 faults.

QEMU 'none' provides flat RAM at the phone's addresses. Display registers are
RAM fixtures, not a Kirin display model; Huawei firmware/HHEE is absent.
Uses QEMU's documented generic loader and local GDB hardware breakpoints.
https://www.qemu.org/docs/master/system/generic-loader.html
"""
import gzip
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time
from sync_ack_build import ROOT, WORK
from ack_geometry import add_target_argument, read_geometry, target_build, target_report, target_work, target_source


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def render_expected_frame(font, rows, *, clear_viewport=False, background_byte=0):
    """Independent complete framebuffer oracle, including untouched margins."""
    glyphs = {chr(c): [b''.join((b'\xff\xff\xff\xff' if font[(c-32)*16+y] & (128 >> x)
                               else b'\0\0\0\xff')*3 for x in range(8)) for y in range(16)]
              for c in range(32, 128)}
    frame = bytearray([background_byte])*(1440*3120*4)
    if clear_viewport:
        black = b'\0\0\0\xff'*(48*8*3)
        for y in range(96, 3088):
            offset = (y*1440+96)*4
            frame[offset:offset+len(black)] = black
    for row, text in rows.items():
        text = text[:48].ljust(48)
        for y in range(16):
            line = b''.join(glyphs[c][y] for c in text)
            for repeat in range(3):
                offset = ((96+64*row+3*y+repeat)*1440+96)*4
                frame[offset:offset+len(line)] = line
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_target_argument(parser)
    parser.add_argument('--case', action='append', help='Run selected case(s); report is marked partial')
    args = parser.parse_args()
    build = target_build(args.target)
    source = target_source(args.target)
    geometry = read_geometry(build, args.target)
    image = (build / 'Image').read_bytes()
    config_lines = gzip.decompress(image[image.index(b'IKCFG_ST')+8:image.index(b'IKCFG_ED')]).decode().splitlines()
    hw_afdbm_enabled = 'CONFIG_ARM64_HW_AFDBM=y' in config_lines
    legacy_cpu_state_enabled = 'CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE=y' in config_lines
    work = target_work('mmu-system-tests', args.target)
    work.mkdir(parents=True, exist_ok=True)
    tests = ROOT / 'scripts/tests'
    capture_oracles = runpy.run_path(str(tests/'ack-capture-layout.py'))
    sys.path.insert(0, str(tests))
    from ack_firmware_fixtures import CASES, fixture
    clang = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    huawei_header = ROOT / 'work/kernel-screen-log/kernel/source/security/hkip_atkinfo/hkip_atkinfo.h'
    subprocess.run([str(clang/'clang'), '--target=aarch64-linux-gnu', '-ffreestanding',
                    '-Wall', '-Werror', '-I'+str(huawei_header.parent), '-c',
                    str(tests/'ack-firmware-layout.c'), '-o', str(work/'firmware-layout.o')], check=True)
    syms = {p[2]: int(p[0], 16) for line in (build / 'System.map').read_text().splitlines()
            if len(p := line.split()) == 3}
    physical = lambda name: syms[name] - syms['_text'] + 0x80000
    capture = capture_oracles['metadata'](ROOT, build, syms, image)
    if capture:
        capture['clear_viewport'] = 'lya_boot_capture_clear_viewport' in syms
    legacy_guard_bits = []
    if capture:
        init_guard_asm = subprocess.check_output([str(clang/'llvm-objdump'), '-d', '--no-show-raw-insn',
            '--start-address='+hex(syms['init_kernel_el']),
            '--stop-address='+hex(syms['lya_ack_initial_sctlr_write']), str(build/'vmlinux')], text=True)
        legacy_guard_bits = [bit for bit in [0, 2] if re.search(r'tbnz\s+[wx]0, #(?:0x)?'+str(bit)+r',', init_guard_asm)]
        assert legacy_guard_bits == ([0, 2] if legacy_cpu_state_enabled else []), 'Initial M/C fallback guards differ from config'
    # This restore site must mask debug before restoring a saved MDSCR when
    # the diagnostic setup path has deliberately unmasked debug exceptions.
    resume_asm = subprocess.check_output([str(clang/'llvm-objdump'), '-d', '--no-show-raw-insn',
        '--disassemble-symbols=cpu_do_resume', str(build/'vmlinux')], text=True)
    resume_lines = [m[1].strip() for line in resume_asm.splitlines()
                    if (m := re.match(r'\s*[0-9a-f]+:\s+(.*)', line))]
    mdscr_restore = [i for i, line in enumerate(resume_lines) if re.search(r'msr\s+MDSCR_EL1,', line)]
    assert len(mdscr_restore) == 1
    resume_debug_masked = bool(re.fullmatch(r'msr\s+DAIFSet, #(?:0x)?8', resume_lines[mdscr_restore[0]-1]))
    assert resume_debug_masked == legacy_cpu_state_enabled, ('Resume debug-mask/config mismatch', resume_lines)
    report_path = target_report('mmu-system-tests', args.target)
    report_path.unlink(missing_ok=True)
    assert syms['_text'] == geometry['kimage_vaddr']
    if capture:
        # Global capture-site labels split llvm-objdump's symbol selection;
        # use complete ELF function sizes to include every original caller.
        asm = '\n'.join(subprocess.check_output([str(clang/'llvm-objdump'), '-d', '--no-show-raw-insn',
            '--start-address='+hex(lo), '--stop-address='+hex(hi), str(build/'vmlinux')], text=True)
            for lo, hi in capture['disassembly_ranges'])
    else:
        asm = subprocess.check_output([str(clang / 'llvm-objdump'), '-d', '--no-show-raw-insn',
                                       '--disassemble-symbols=__primary_switch,__enable_mmu',
                                       str(build / 'vmlinux')], text=True)
    instructions = [(int(m[1], 16) - syms['_text'] + 0x80000, m[2].strip())
                    for line in asm.splitlines()
                    if (m := re.match(r'\s*([0-9a-f]+):\s+(.*)', line))]
    def one(pattern):
        found = [addr for addr, text in instructions if re.search(pattern, text)]
        assert len(found) == 1, (pattern, found)
        return found[0]
    mapped = [addr + 4 for addr, text in instructions if '<lya_entry_text_mapped>' in text]
    assert len(mapped) == 2
    logger_calls = [a for a,t in instructions if re.search(r'bl\s+.*<lya_diag_mmu_registers>',t)]
    assert len(logger_calls) == 2
    addresses = {'logger_call': logger_calls[0],
                 'sctlr_write': one(r'msr\s+SCTLR_EL1, x0'),
                 'mmu_return': one(r'bl\s+.*<__enable_mmu>') + 4,
                 'mapped_returns': mapped, 'virtual_branch': one(r'br\s+x8$'),
                 'virtual_entry': syms['__primary_switched'] + 0x80000,
                 'vectors': physical('lya_diag_vectors'),
                 'ready': physical('__pi_lya_diag_idmap_ready'),
                 'halt': physical('lya_diag_exception_halt'),
                 'mmu_rejected_halt': physical('lya_diag_mmu_rejected_halt'),
                 'firmware_hvc': physical('lya_diag_firmware_hvc'),
                 'boot_root': physical('__pi_lya_boot_pg_dir'),
                 'reserved_root': physical('reserved_pg_dir'),
                 'swapper_root': physical('swapper_pg_dir'),
                 'cache_invalidate': physical('dcache_inval_poc')}
    if capture:
        addresses['init_kernel_el'] = physical('init_kernel_el')
    addresses.update(idmap_root=physical('__pi_init_idmap_pg_dir'),
                     idmap_end=physical('__pi_init_idmap_pg_end'))
    boundaries = ['_text','_stext','_etext','__inittext_begin','__inittext_end','_data','_end']
    boot_segments = [[physical(a),physical(b),i in [1,3]]
                     for i,(a,b) in enumerate(zip(boundaries,boundaries[1:]))]
    assert addresses['vectors'] % 2048 == 0
    control_probe = 'lya_diag_probe_halt' in syms
    if control_probe:
        work = target_work('control-probe-system-tests', args.target)
        work.mkdir(parents=True, exist_ok=True)
        addresses.update(probe_halt=physical('lya_diag_probe_halt'), pair=physical('lya_diag_pair'),
                         tcr_requested=physical('lya_diag_tcr_requested'))
        probe_asm = subprocess.check_output([str(clang / 'llvm-objdump'), '-d', '--no-show-raw-insn',
                                           '--disassemble-symbols=lya_diag_control_probe',
                                           str(build / 'vmlinux')], text=True)
        addresses['probe_writes'] = [dict(address=int(a,16)-syms['_text']+0x80000,
                                          register=r, operand=o)
                                    for a,r,o in re.findall(r'([0-9a-f]+):\s+msr\s+(TCR_EL1|SCTLR_EL1), (x\d+)', probe_asm)]
        assert len(addresses['probe_writes']) == 14
    raw = (build / 'Image').read_bytes()
    font = raw[syms['lya_entry_font'] - syms['_text']:][:96 * 16]
    head = (source / 'arch/arm64/kernel/head.S').read_text()
    messages = {int(n): text for n, text in re.findall(r'lya_entry_checkpoint (\d+), "([^"]+)"', head)}
    assert set(messages) == set(range(12)) | {30,31}
    results = []
    cases = [('cortex-a55', 1, 'normal'), ('cortex-a76', 1, 'normal'),
             ('cortex-a76', 1, 'gate_rejected'),
             ('cortex-a76', 1, 'data_abort'), ('cortex-a55', 1, 'instruction_abort'),
             ('cortex-a55', 1, 'enable_rejected')]
    cases += [('cortex-a55', 1, 'firmware_'+case) for case in CASES]
    if capture:
        cases += [('cortex-a55', 1, 'warm_resume'), ('cortex-a76', 1, 'warm_resume')]
    if control_probe:
        cases = [('cortex-a55',1,'control_probe'), ('cortex-a76',1,'control_probe')]
    if args.case:
        cases = [row for row in cases if row[2] in args.case]
        assert cases, ('No cases match', args.case)
    for cpu, boot_el, case in cases:
        name = f'{cpu}-el{boot_el}-{case}'
        dest = work / name
        dest.mkdir(exist_ok=True)
        result_path = dest / 'result.json'
        result_path.unlink(missing_ok=True)
        bootstrap = dest / 'bootstrap.bin'
        subprocess.run([str(clang / 'clang'), '--target=aarch64-linux-gnu', '-nostdlib', '-fuse-ld=lld',
                        '-Wl,-Ttext=0x1000', '-Wl,--oformat=binary',
                        f'-DBOOT_PSTATE={0x3c5 if boot_el == 1 else 0x3c9}',
                        str(tests / 'ack-mmu-bootstrap.S'), '-o', str(bootstrap)], check=True)
        if capture:
            subprocess.run([str(clang/'clang'), '--target=aarch64-linux-gnu', '-nostdlib', '-fuse-ld=lld',
                            '-Wl,-Ttext=0x4000', '-Wl,--oformat=binary', str(tests/'ack-capture-ident.S'),
                            '-o', str(dest/'capture-ident.bin')], check=True)
        config = {'case': case, 'cpu': cpu, 'boot_el': boot_el, 'addresses': addresses, 'output': str(dest), 'control_probe': control_probe}
        config['capture'] = capture
        config.update(boot_segments=boot_segments, kernel_virtual_start=syms['_text']+0x80000,
                      hw_afdbm_enabled=hw_afdbm_enabled, geometry=geometry,
                      legacy_cpu_state_enabled=legacy_cpu_state_enabled,
                      initial_state_probes=bool(capture and cpu == 'cortex-a55' and case == 'normal'),
                      renderer_guard_probes=bool(capture and capture['clear_viewport'] and case == 'enable_rejected'),
                      incoming_sctlr=0x30d50838 if capture and cpu == 'cortex-a55' and case == 'normal' else None)
        config['identity_segments'] = [[physical('_stext'), physical('__initdata_begin'), 'code'],
                                       [physical('__initdata_begin'), physical('_end'), 'data'],
                                       [0x36500000,0x3a400000,'device'],
                                       [0xe8650000,0xe8651000,'device'],
                                       [0xe867d000,0xe867e000,'device']]
        rejection_case = case == 'enable_rejected' or case.startswith('firmware_')
        firmware_rows = {}
        if rejection_case:
            data, response, firmware_rows = fixture(case)
            (dest/'firmware-buffer.bin').write_bytes(data)
            config['firmware_response'] = response
        (dest / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
        with tempfile.TemporaryDirectory(prefix='lya-mmu-') as tmp:
            sock = Path(tmp) / 'gdb.sock'
            command = ['qemu-system-aarch64', '-M', 'none', '-cpu', cpu, '-m', '4G',
                       '-display', 'none', '-serial', 'none', '-monitor', 'none', '-S',
                       '-gdb', f'unix:{sock},server=on,wait=off', '-device',
                       f'loader,file={build}/Image,addr=0x80000,force-raw=on', '-device',
                       f'loader,file={bootstrap},addr=0x1000,force-raw=on,cpu-num=0']
            if capture:
                command += ['-device', f'loader,file={dest}/capture-ident.bin,addr=0x4000,force-raw=on']
            fixtures = {0xe865001c: 0x28, 0xe8650064: 360, 0xe8650008: 359,
                        0xe865000c: 3119, 0xe86500d4: 0xf001, 0xe8650060: 0x36500000}
            for address, value in fixtures.items():
                command += ['-device', f'loader,addr={address},data={value},data-len=4']
            with (dest / 'qemu.log').open('w') as log:
                qemu = subprocess.Popen(command, stdout=log, stderr=log)
                try:
                    for _ in range(100):
                        if sock.exists():
                            break
                        if qemu.poll() is not None:
                            raise RuntimeError('QEMU failed: ' + (dest / 'qemu.log').read_text())
                        time.sleep(.02)
                    gdb_script = ('set pagination off\nset confirm off\nset architecture aarch64\n'
                                  f'target remote {sock}\n'
                                  f'python CONFIG_PATH = {str(dest / "config.json")!r}\n'
                                  f'source {tests / "ack-mmu-gdb.py"}\ndetach\nquit\n')
                    (dest / 'run.gdb').write_text(gdb_script)
                    try:
                        run = subprocess.run(['gdb', '-nx', '-batch', '-x', str(dest / 'run.gdb')],
                                             capture_output=True, text=True, timeout=120 if config['renderer_guard_probes'] else 60)
                    except subprocess.TimeoutExpired as exc:
                        (dest / 'gdb.log').write_bytes((exc.stdout or b'') + (exc.stderr or b''))
                        raise RuntimeError('Timed out in MMU case: ' + name) from exc
                    (dest / 'gdb.log').write_text(run.stdout + run.stderr)
                    if run.returncode or not result_path.exists():
                        raise RuntimeError(name + ': ' + run.stdout + run.stderr)
                finally:
                    qemu.terminate()
                    qemu.wait(timeout=5)
        result = json.loads(result_path.read_text())
        before = result['stages']['before_enable']
        expected = {n: text for n, text in messages.items() if n < 10 or (case in ['normal', 'warm_resume'] and n < 12)}
        pre = [('PRE SCTLR NEXT=', result['requested_sctlr']),
               ('PRE SCTLR NOW =', before['SCTLR_EL1']), ('PRE TCR      =', before['TCR_EL1']),
               ('PRE TTBR0    =', before['TTBR0_EL1']), ('PRE TTBR1    =', before['TTBR1_EL1']),
               ('PRE MAIR     =', before['MAIR_EL1']), ('PRE VBAR     =', before['VBAR_EL1']),
               ('PRE MMFR0    =', before['ID_AA64MMFR0_EL1'])]
        expected.update({12 + i: label + f'{value:016x}' for i, (label, value) in enumerate(pre)})
        if control_probe:
            expected[31] = 'CONTROL PROBE: WRITE>READ; MMU STAYS OFF'
            expected[46] = 'CONTROL PROBE DONE - MANUAL RETURN'
            for row in result['control_probe_rows']:
                expected[row['row']] = row['label'] + f"{row['requested']:016x}>{row['readback']:016x}"
        if rejection_case:
            expected[31] = messages[31]
            expected.update(firmware_rows)
        if case.endswith('_abort'):
            fault = result['stages']['saved_fault']
            expected[20] = 'ACK EARLY EXCEPTION - HALTED'
            for i, key in enumerate(['VECTOR', 'ESR', 'ELR', 'FAR', 'SCTLR', 'TCR', 'TTBR0', 'TTBR1', 'MAIR', 'VBAR']):
                value = fault[key if key == 'VECTOR' else key + '_EL1']
                expected[21 + i] = f'FAULT {key:<7}=' + f'{value:016x}'
        # Verify the whole frame: every glyph pixel, blank cell and untouched margin.
        frame = render_expected_frame(font, expected)
        actual = (dest / 'framebuffer.bin').read_bytes()
        assert actual == frame, 'Framebuffer mismatch: ' + name
        result.update({'name': name, 'cpu': cpu, 'boot_el': boot_el,
                       'framebuffer_sha256': hashlib.sha256(actual).hexdigest(),
                       'verified_text_rows': expected, 'pixel_match': True})
        if capture:
            captured_bytes = (dest/'capture.bin').read_bytes()
            checked = result['capture']
            expected_slots = {0, 1, 5}
            if not control_probe:
                expected_slots.add(2)
                expected_slots.add(6 if rejection_case else 3) if not case.endswith('_abort') else None
            assert {int(slot) for slot in checked['records']} == expected_slots, (name, checked['records'].keys())
            if rejection_case:
                assert [page['index'] for page in checked['pages']] == list(range(7))
                assert len(checked['renderer_checks']) == 8
                for page in checked['pages']:
                    rows = capture_oracles['page_rows'](page['index'], captured_bytes, capture['layout'])
                    pixels = gzip.decompress((dest/page['frame_file']).read_bytes())
                    assert pixels == render_expected_frame(font, rows, clear_viewport=capture['clear_viewport']), ('Paged framebuffer mismatch', name, page['index'])
                    page.update(pixel_match=True, sha256=hashlib.sha256(pixels).hexdigest(), expected_rows=rows)
                if config['renderer_guard_probes']:
                    probe = checked['renderer_guard_probes']
                    pixels = gzip.decompress((dest/probe['sentinel_frame_file']).read_bytes())
                    rows = capture_oracles['page_rows'](0, captured_bytes, capture['layout'])
                    assert pixels == render_expected_frame(font, rows, clear_viewport=True, background_byte=0xa5)
                    probe['sentinel_complete_pixel_match'] = True
            else:
                assert not checked['pages']
            if case == 'warm_resume':
                assert result['warm_resume']['init_memory_zeroed'] and result['warm_resume']['committed_capture_unchanged']
        results.append(result)
        print('PASS', name, 'control-register probe' if control_probe else 'MMU execution',
              'and complete framebuffer', flush=True)
    report = {'status': 'passed_terminal_control_probe_emulation' if control_probe else 'passed_privileged_mmu_and_fault_emulation',
              'target': args.target,
              'control_probe': control_probe,
              'shared_capture_enabled': bool(capture),
              'case_filter': args.case,
              'hw_afdbm_enabled': hw_afdbm_enabled,
              'legacy_cpu_state_enabled': legacy_cpu_state_enabled,
              'resume_debug_mask_before_mdscr_restore': resume_debug_masked,
              'initial_sctlr_fallback_guard_bits': legacy_guard_bits,
              'geometry': geometry,
              'image_sha256': sha(build / 'Image'), 'vmlinux_sha256': sha(build / 'vmlinux'),
              'source_hashes': {str(p.relative_to(ROOT)): sha(p) for p in
                                [Path(__file__), ROOT/'scripts/ack_geometry.py', tests / 'ack-mmu-gdb.py', tests / 'ack-mmu-bootstrap.S',
                                 tests / 'ack_firmware_fixtures.py', tests / 'ack-firmware-layout.c', huawei_header,
                                 ROOT / 'device/huawei/lya/ack/lya-mmu-diag.S',
                                 ROOT / 'device/huawei/lya/ack/lya-firmware-events.S',
                                 ROOT / 'device/huawei/lya/ack/lya-boot-map.c',
                                 ROOT / 'device/huawei/lya/ack/lya-boot-map.h',
                                 source / 'arch/arm64/include/asm/kernel-pgtable.h',
                                 source / 'arch/arm64/include/asm/memory.h']},
              'qemu_version': subprocess.check_output(['qemu-system-aarch64', '--version'], text=True).splitlines()[0],
              'cases': results, 'limitations': ['EL1 kernel entry only; a separate EL2 experiment timed out and is not validated.',
                                               'Flat RAM and RAM-backed display registers, no Kirin/HHEE model.',
                                               'Firmware cases skip HVC in GDB and provide explicit API fixtures; they do not execute Huawei firmware.',
                                               'The separate MMU-off experiment did not reproduce the device DC-ZVA fault; see kernel-ack-mmu-off-emulation-limit.json.',
                                               'Control-probe mode keeps MMU/cache off and halts; normal mode stops at virtual entry or fatal handler. No C/Android boot.',
                                               'Capture CPU-ID fixture reads MIDR/MPIDR before kernel entry because QEMU omits them from GDB XML.',
                                               'Initial SCTLR probes execute real MSR/ISB and init_kernel_el, then restore the CPU before cold boot; M-on input is not injected because it requires a separate valid translation context.',
                                               'Paged terminal tests skip the three-second dwell by changing only its loop threshold; all rendering and carousel branches execute.',
                                               'Warm tests zero the exact init range and execute cpu_resume using an explicitly cloned retained identity-map fixture; normal C init, real suspend and SMP are not exercised.',
                                               'An inaccessible EL1 vector or EL2/EL3 trap cannot be reported.']}
    if args.case:
        report['status'] = 'passed_partial_mmu_emulation'
    if capture:
        report['capture_lifetime_metadata'] = {'permanent_dependencies': capture['permanent_dependencies'],
                                              'storage_outside_init': True, 'shared_helpers_outside_init': True}
        for path in [tests/'ack-capture-layout.py', tests/'ack-capture-gdb.py', tests/'ack-capture-ident.S',
                     source/'arch/arm64/kernel/head.S', source/'arch/arm64/mm/proc.S',
                     tests/'reference-boot-capture-tables.py', ROOT/'device/huawei/lya/ack/lya-boot-capture-pages.S',
                     ROOT/'device/huawei/lya/ack/lya-entry-text.S', ROOT/'device/huawei/lya/ack/lya-entry-text.h',
                     ROOT/'device/huawei/lya/boot-capture/lya-boot-capture-layout.h',
                     ROOT/'device/huawei/lya/boot-capture/lya-boot-capture-asm.h',
                     ROOT/'device/huawei/lya/boot-capture/lya-boot-capture-tables.h']:
            report['source_hashes'][str(path.relative_to(ROOT))] = sha(path)
    report_path.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
