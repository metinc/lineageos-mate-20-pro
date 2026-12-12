#!/usr/bin/env python3
"""Build a stock control with green entry and white pre-MMU checkpoints.

Derives the second trampoline from the pinned, hardware-tested first one.
No device access. No kernel security, page-table or CPU setup changes.
"""
import datetime
import gzip
import hashlib
import json
import re
import struct
from pathlib import Path
from prepare_visual_kernel_control import ROOT, TOOL, run, sha

WORK = ROOT / 'work/kernel-visual-diag/pre-mmu'
OUT = ROOT / 'artifacts/kernel-visual-pre-mmu-stock-20261108'
CONTROL_DIR = ROOT / 'artifacts/kernel-visual-stock-control-20261108-v2'
HOOK = 0x1ea001c
STAGE2 = 0x800
RESUME = 0x146f2c4


def replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


def branch(pc, target):
    delta = target - pc
    assert delta % 4 == 0 and -(1 << 27) <= delta < (1 << 27)
    return 0x14000000 | ((delta // 4) & 0x3ffffff)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    control = json.loads((CONTROL_DIR / 'manifest.json').read_text())
    evidence = json.loads((ROOT / 'reports/kernel-visual-stock-control-v2-device-test.json').read_text())
    assert evidence['status'] == 'stock_visual_control_passed_green_marker_observed'
    original = (CONTROL_DIR / 'kernel.img').read_bytes()
    assert sha(original) == control['files']['kernel.img']['sha256']
    gz_size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + gz_size])
    assert struct.unpack_from('<I', raw, HOOK)[0] == branch(HOOK, RESUME) == 0x17d73caa
    assert control['stub_size'] + 64 < STAGE2
    assert raw[STAGE2:4096] == bytes(4096 - STAGE2)
    source_bytes = (CONTROL_DIR / 'entry.S').read_bytes()
    assert sha(source_bytes) == control['assembly_source_sha256']
    source = source_bytes.decode()
    # No CPU setup or MMU writes are added. At this hook x21 holds FDT;
    # x0 must retain the SCTLR value returned by __cpu_setup.
    for old, new in [
        ('cbz x0, lya_done', 'cbz x21, lya_done'),
        ('tst x0, #7', 'tst x21, #7'),
        ('ldr w9, [x0]', 'ldr w9, [x21]'),
        ('movz x13, #0x8280', 'movz x13, #0x0280'),
        ('movk x13, #0x16, lsl #16', 'movk x13, #0x2d, lsl #16'),
        ('movz w14, #0xff00', 'movz w14, #0xffff'),
        ('movk w14, #0xff00, lsl #16', 'movk w14, #0xffff, lsl #16'),
        ('LYA_VISUAL_V2 status=', 'LYA_VISUAL_S2 status='),
        ('MMU/D-cache off, x0=FDT;', 'MMU/D-cache off, x21=FDT, x0=SCTLR value;'),
        ('Bright green rectangle: x=160..1279, y=256..383.',
         'White rectangle: x=160..1279, y=512..639.'),
        ('(256 * 1440 + 160) * 4', '(512 * 1440 + 160) * 4'),
        ('// 0xff00ff00', '// 0xffffffff'),
    ]:
        source = replace_once(source, old, new)
    source = source.replace('lya_marker', 'lya_stage2').replace('lya_resume', 'lya_stage2_resume')
    source_path = WORK / 'pre-mmu.S'
    source_path.write_text(source)
    obj = WORK / 'pre-mmu.o'
    run(str(TOOL) + 'as', '-o', obj, source_path)
    relocs = run(str(TOOL) + 'readelf', '-r', obj)
    assert 'contains 1 entries' in relocs
    resume_offset = int(re.search(r'^([0-9a-f]+)\s+\S+\s+R_AARCH64_JUMP26.*lya_stage2_resume',
                                 relocs, re.M)[1], 16)

    # Reuse the independent pixel/MMIO tests with the second rectangle.
    # Register wrapper now supplies FDT in x21 and an unrelated SCTLR sentinel
    # in x0, checking both survive every success and guard-failure path.
    c = (ROOT / 'scripts/tests/lya-visual-entry-test.c').read_text()
    c = replace_once(c, 'y >= 256 && y < 384', 'y >= 512 && y < 640')
    c = replace_once(c, 'expected = 0xff00ff00', 'expected = 0xffffffff')
    c = replace_once(c, 'PASS: 29 cases;', 'PASS: 29 pre-MMU cases;')
    test_c = WORK / 'pre-mmu-test.c'
    test_c.write_text(c)
    wrapper = (ROOT / 'scripts/tests/lya-visual-entry-wrapper.S').read_text()
    assert wrapper.count('8,19,20,21,22,23') == 2
    wrapper = wrapper.replace('8,19,20,21,22,23', '8,19,20,22,23')
    wrapper = replace_once(wrapper, '    mov x9, #0xa0000000',
                           '    mov x21, x0\n    movz x0, #0x0800\n    movk x0, #0x30d0, lsl #16\n    mov x9, #0xa0000000')
    wrapper = replace_once(wrapper, '    cmp x0, x9\n    b.ne failed',
                           '    cmp x21, x9\n    b.ne failed\n    movz x9, #0x0800\n    movk x9, #0x30d0, lsl #16\n    cmp x0, x9\n    b.ne failed')
    wrapper = wrapper.replace('lya_marker', 'lya_stage2').replace('lya_resume', 'lya_stage2_resume')
    test_wrapper = WORK / 'pre-mmu-test-wrapper.S'
    test_wrapper.write_text(wrapper)
    tests = WORK / 'pre-mmu-tests'
    run(str(TOOL) + 'gcc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror',
        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
        '-static', '-no-pie', '-Wl,-e,_start', '-o', tests, test_c, test_wrapper, obj)
    test_output = run('qemu-aarch64', tests)
    assert test_output.startswith('PASS: 29 pre-MMU cases;')
    (WORK / 'tests.log').write_text(test_output)
    print(test_output, end='')

    linked = WORK / 'pre-mmu.elf'
    blob_path = WORK / 'pre-mmu.bin'
    run(str(TOOL) + 'ld', '-Ttext=' + hex(STAGE2),
        '--defsym=lya_stage2_resume=' + hex(RESUME), '-e', 'lya_stage2', '-o', linked, obj)
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    assert STAGE2 + len(blob) <= 4096
    assert struct.unpack_from('<I', blob, resume_offset)[0] == branch(STAGE2 + resume_offset, RESUME)
    (WORK / 'pre-mmu-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))
    changed = bytearray(raw)
    changed[STAGE2:STAGE2 + len(blob)] = blob
    struct.pack_into('<I', changed, HOOK, branch(HOOK, STAGE2))
    assert changed[:STAGE2] == raw[:STAGE2]
    assert changed[STAGE2 + len(blob):HOOK] == raw[STAGE2 + len(blob):HOOK]
    assert changed[HOOK + 4:] == raw[HOOK + 4:] and len(changed) == len(raw)

    gz = gzip.compress(changed, compresslevel=9, mtime=0)
    metadata = 0xf27000
    assert original[metadata:metadata + 4] == b'AVB0' and 2048 + len(gz) < metadata
    image = bytearray(original)
    image[2048:metadata] = gz + bytes(metadata - 2048 - len(gz))
    struct.pack_into('<I', image, 8, len(gz))
    image[576:608] = hashlib.sha1(gz + struct.pack('<I', len(gz)) + bytes(12)).digest() + bytes(12)
    assert image[metadata:] == original[metadata:]
    header = bytearray(image[:2048])
    header[8:12] = original[8:12]
    header[576:608] = original[576:608]
    assert header == original[:2048]
    assert gzip.decompress(image[2048:2048 + len(gz)]) == changed
    (OUT / 'kernel.img').write_bytes(image)
    (OUT / 'Image.gz').write_bytes(gz)
    (OUT / 'pre-mmu.S').write_text(source)
    manifest = {
        'status': 'host_verified_pre_mmu_stock_control_not_device_tested',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'parent_control_sha256': sha(original), 'parent_source_sha256': sha(source_bytes),
        'kernel_release': '4.9.148', 'original_entry_marker_unchanged': True,
        'hook_offset': hex(HOOK), 'hook_original_instruction': '0x17d73caa',
        'original_resume_offset': hex(RESUME), 'stage2_offset': hex(STAGE2),
        'stage2_size': len(blob), 'stage2_sha256': sha(blob),
        'stage2_object_sha256': sha(obj.read_bytes()), 'stage2_source_sha256': sha(source.encode()),
        'stage2_resume_relocation': hex(resume_offset),
        'additional_raw_changed_ranges': [[STAGE2, STAGE2 + len(blob)], [HOOK, HOOK + 4]],
        'stage2_marker': {'color_argb': '0xffffffff', 'rectangle_xywh': [160, 512, 1120, 128],
                          'record_prefix': 'LYA_VISUAL_S2', 'fdt_register': 'x21',
                          'preserved_sctlr_value_register': 'x0'},
        'meaning': 'Reached __primary_switch after CPU/page-table preparation, before MMU enable',
        'host_tests': {'cases': 29, 'output': test_output.strip(), 'same_object_as_image': True,
                       'checks_x0_sctlr_and_x21_fdt_preservation': True},
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Requires a visible stock control before using on the rebuilt kernel.',
                        'Does not establish successful MMU activation or identify the hang.'],
    }
    data = json.dumps(manifest, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-pre-mmu-control.json').write_text(data)
    print('PREPARED', OUT / 'kernel.img', sha(image))


if __name__ == '__main__':
    main()
