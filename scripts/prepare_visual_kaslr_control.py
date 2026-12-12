#!/usr/bin/env python3
"""Local stock control: add yellow checkpoint in the existing KASLR remap path.

The original DSB is replayed before touching memory. No extra MMU switch,
page-table modification or security-setting change is introduced.
"""
import datetime
import gzip
import hashlib
import json
import re
import struct
from prepare_visual_kernel_control import ROOT, TOOL, run, sha
from prepare_visual_pre_mmu_control import branch, replace_once

WORK = ROOT / 'work/kernel-visual-diag/kaslr'
OUT = ROOT / 'artifacts/kernel-visual-kaslr-stock-20261108'
PARENT = ROOT / 'artifacts/kernel-visual-pre-mmu-stock-20261108'
HOOK = 0x146f2f0
STAGE = 0xc00


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    parent = json.loads((PARENT / 'manifest.json').read_text())
    evidence = json.loads((ROOT / 'reports/kernel-visual-pre-mmu-stock-device-test.json').read_text())
    assert evidence['status'] == 'stock_pre_mmu_control_passed_both_markers_observed'
    original = (PARENT / 'kernel.img').read_bytes()
    assert sha(original) == parent['files']['kernel.img']['sha256']
    size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + size])
    # Exact existing sequence: TLBI VMALLE1; DSB NSH; MSR SCTLR_EL1,x19.
    assert struct.unpack_from('<III', raw, HOOK - 4) == (0xd508871f, 0xd503379f, 0xd5181013)
    assert raw[STAGE:4096] == bytes(4096 - STAGE)
    source_bytes = (PARENT / 'pre-mmu.S').read_bytes()
    assert sha(source_bytes) == parent['stage2_source_sha256']
    source = source_bytes.decode().replace('lya_stage2', 'lya_stage3')
    for old, new in [
        ('lya_stage3:\n', 'lya_stage3:\n    dsb nsh                     // displaced original barrier, before memory access\n'),
        ('movz x13, #0x0280', 'movz x13, #0x8280'),
        ('movk x13, #0x2d, lsl #16', 'movk x13, #0x43, lsl #16'),
        ('movz w14, #0xffff', 'movz w14, #0xff00'),
        ('// 0xffffffff', '// 0xffffff00'),
        ('LYA_VISUAL_S2 status=', 'LYA_VISUAL_S3 status='),
        ('White rectangle: x=160..1279, y=512..639.',
         'Yellow rectangle: x=160..1279, y=768..895.'),
        ('(512 * 1440 + 160) * 4', '(768 * 1440 + 160) * 4'),
        ('MMU/D-cache off, x21=FDT, x0=SCTLR value;',
         'MMU/D-cache off in original KASLR remap path, x21=FDT;'),
    ]:
        source = replace_once(source, old, new)
    source_path = WORK / 'kaslr.S'
    source_path.write_text(source)
    obj = WORK / 'kaslr.o'
    run(str(TOOL) + 'as', '-o', obj, source_path)
    relocs = run(str(TOOL) + 'readelf', '-r', obj)
    assert 'contains 1 entries' in relocs
    reloc = int(re.search(r'^([0-9a-f]+)\s+\S+\s+R_AARCH64_JUMP26.*lya_stage3_resume',
                          relocs, re.M)[1], 16)

    # Same assembler object for host execution and the final image.
    # Preserve all prior register checks, including x19/x20 (SCTLR values),
    # x21 (FDT), x23 (KASLR offset), x28/LR, SP and NZCV.
    c = (ROOT / 'work/kernel-visual-diag/pre-mmu/pre-mmu-test.c').read_text()
    c = replace_once(c, 'y >= 512 && y < 640', 'y >= 768 && y < 896')
    c = replace_once(c, 'expected = 0xffffffff', 'expected = 0xffffff00')
    c = replace_once(c, 'PASS: 29 pre-MMU cases;', 'PASS: 29 KASLR checkpoint cases;')
    test_c = WORK / 'kaslr-test.c'
    test_c.write_text(c)
    wrapper = (ROOT / 'work/kernel-visual-diag/pre-mmu/pre-mmu-test-wrapper.S').read_text()
    wrapper = wrapper.replace('lya_stage2', 'lya_stage3')
    test_wrapper = WORK / 'kaslr-test-wrapper.S'
    test_wrapper.write_text(wrapper)
    tests = WORK / 'kaslr-tests'
    run(str(TOOL) + 'gcc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror',
        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
        '-static', '-no-pie', '-Wl,-e,_start', '-o', tests, test_c, test_wrapper, obj)
    result = run('qemu-aarch64', tests)
    assert result.startswith('PASS: 29 KASLR checkpoint cases;')
    (WORK / 'tests.log').write_text(result)
    print(result, end='')

    linked = WORK / 'kaslr.elf'
    blob_path = WORK / 'kaslr.bin'
    run(str(TOOL) + 'ld', '-Ttext=' + hex(STAGE),
        '--defsym=lya_stage3_resume=' + hex(HOOK + 4), '-e', 'lya_stage3', '-o', linked, obj)
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    assert STAGE + len(blob) <= 4096
    assert struct.unpack_from('<I', blob)[0] == 0xd503379f  # DSB before all loads/stores
    assert struct.unpack_from('<I', blob, reloc)[0] == branch(STAGE + reloc, HOOK + 4)
    (WORK / 'kaslr-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))
    changed = bytearray(raw)
    changed[STAGE:STAGE + len(blob)] = blob
    struct.pack_into('<I', changed, HOOK, branch(HOOK, STAGE))
    assert changed[:STAGE] == raw[:STAGE]
    assert changed[STAGE + len(blob):HOOK] == raw[STAGE + len(blob):HOOK]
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
    (OUT / 'kaslr.S').write_text(source)
    manifest = {
        'status': 'host_verified_kaslr_stock_control_not_device_tested',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'parent_image_sha256': sha(original), 'parent_source_sha256': sha(source_bytes),
        'kernel_release': '4.9.148', 'green_and_white_markers_unchanged': True,
        'hook_offset': hex(HOOK), 'original_instruction': '0xd503379f',
        'resume_offset': hex(HOOK + 4), 'stage3_offset': hex(STAGE),
        'stage3_size': len(blob), 'stage3_sha256': sha(blob),
        'stage3_object_sha256': sha(obj.read_bytes()), 'stage3_source_sha256': sha(source.encode()),
        'resume_relocation': hex(reloc), 'original_barrier_replayed_first': True,
        'additional_raw_changed_ranges': [[STAGE, STAGE + len(blob)], [HOOK, HOOK + 4]],
        'marker': {'color_argb': '0xffffff00', 'rectangle_xywh': [160, 768, 1120, 128],
                   'record_prefix': 'LYA_VISUAL_S3'},
        'meaning': 'First MMU activation, relocation and kaslr_early_init returned; KASLR remap reached',
        'host_tests': {'cases': 29, 'output': result.strip(), 'same_object_as_image': True},
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Conditional KASLR path: absence alone does not prove MMU failure.',
                        'Stock hardware control still required; not a boot fix.'],
    }
    data = json.dumps(manifest, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-kaslr-control.json').write_text(data)
    print('PREPARED', OUT / 'kernel.img', sha(image))


if __name__ == '__main__':
    main()
