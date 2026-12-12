#!/usr/bin/env python3
"""Build and emulate a stock control for the early C / MMU-on checkpoint."""
import datetime
import gzip
import hashlib
import json
import struct

from analyze_stock_boot_symbols import analyze
from prepare_visual_kernel_control import ROOT, TOOL, run, sha
from prepare_visual_pre_mmu_control import branch

WORK = ROOT / 'work/kernel-visual-diag/mapped'
OUT = ROOT / 'artifacts/kernel-visual-mapped-stock-20261108'
STAGE = 0x440
HOOK = 0x1ea4318


def main():
    evidence = json.loads((ROOT / 'reports/kernel-visual-kaslr-stock-device-test.json').read_text())
    assert evidence['status'] == 'stock_kaslr_control_passed_three_markers_observed'
    symbols = {k: int(v, 16) for k, v in analyze()['selected_image_offsets'].items()}
    source = ROOT / 'scripts/device/lya-visual-mapped.c'
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    obj = WORK / 'mapped.o'
    flags = ['-Os', '-std=c11', '-Wall', '-Wextra', '-Werror', '-ffreestanding',
             '-fno-builtin', '-fno-stack-protector', '-fno-asynchronous-unwind-tables',
             '-fno-unwind-tables', '-mgeneral-regs-only', '-ffixed-x18']
    run(str(TOOL) + 'gcc', *flags, '-c', source, '-o', obj)
    tests = WORK / 'mapped-tests'
    run(str(TOOL) + 'gcc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror',
        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
        '-static', '-no-pie', '-Wl,-e,_start', '-o', tests,
        ROOT / 'scripts/tests/lya_visual_mapped_test.c',
        ROOT / 'scripts/tests/lya_visual_mapped_wrapper.S', obj)
    result = run('qemu-aarch64', tests)
    assert result.startswith('PASS: 33 mapped checkpoint cases;')
    (WORK / 'tests.log').write_text(result)
    print(result, end='')
    linker = WORK / 'mapped.ld'
    linker.write_text('SECTIONS { . = 0x440; .text : { *(.text) *(.rodata*) }\n'
                      '/DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }\n')
    external = ('early_ioremap_init', 'early_ioremap', 'early_iounmap')
    linked = WORK / 'mapped-stock.elf'
    run(str(TOOL) + 'ld', '-T', linker, '-e', 'lya_mapped_checkpoint',
        *['--defsym=' + name + '=' + hex(symbols[name]) for name in external],
        '-o', linked, obj)
    assert 'There are no relocations' in run(str(TOOL) + 'readelf', '-r', linked)
    nm = run(str(TOOL) + 'nm', '-n', linked)
    entry = next(int(line.split()[0], 16) for line in nm.splitlines()
                 if line.split()[-1] == 'lya_mapped_checkpoint')
    blob_path = WORK / 'mapped-stock.bin'
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    assert STAGE <= entry < STAGE + len(blob) <= 0x800
    (WORK / 'mapped-stock-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))
    original = (ROOT / 'artifacts/kernel-visual-kaslr-stock-20261108/kernel.img').read_bytes()
    assert sha(original) == 'b842e06ab5ba72f4374b0aa40093826c23ffeb57762c327a0137794bee65d9f0'
    size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + size])
    displaced = branch(HOOK, symbols['early_ioremap_init']) | 0x80000000
    assert struct.unpack_from('<I', raw, HOOK)[0] == displaced == 0x94000cb8
    assert struct.unpack_from('<I', raw, HOOK - 4)[0] == (
        branch(HOOK - 4, symbols['early_fixmap_init']) | 0x80000000)
    assert raw[STAGE:STAGE + len(blob)] == bytes(len(blob))
    changed = bytearray(raw)
    changed[STAGE:STAGE + len(blob)] = blob
    struct.pack_into('<I', changed, HOOK, branch(HOOK, entry) | 0x80000000)
    assert changed[:STAGE] == raw[:STAGE]
    assert changed[STAGE + len(blob):HOOK] == raw[STAGE + len(blob):HOOK]
    assert changed[HOOK + 4:] == raw[HOOK + 4:]
    gz = gzip.compress(changed, compresslevel=9, mtime=0)
    metadata = 0xf27000
    assert original[metadata:metadata + 4] == b'AVB0' and 2048 + len(gz) < metadata
    image = bytearray(original)
    image[2048:metadata] = gz + bytes(metadata - 2048 - len(gz))
    struct.pack_into('<I', image, 8, len(gz))
    image[576:608] = hashlib.sha1(gz + struct.pack('<I', len(gz)) + bytes(12)).digest() + bytes(12)
    header = bytearray(image[:2048])
    header[8:12] = original[8:12]
    header[576:608] = original[576:608]
    assert header == original[:2048] and image[metadata:] == original[metadata:]
    assert gzip.decompress(image[2048:2048 + len(gz)]) == changed
    (OUT / 'kernel.img').write_bytes(image)
    (OUT / 'Image.gz').write_bytes(gz)
    (OUT / source.name).write_bytes(source.read_bytes())
    report = {
        'status': 'host_verified_mapped_stock_control_not_device_tested',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'parent_sha256': sha(original), 'source_sha256': sha(source.read_bytes()),
        'object_sha256': sha(obj.read_bytes()), 'blob_sha256': sha(blob),
        'stage_offset': hex(STAGE), 'entry_offset': hex(entry), 'blob_size': len(blob),
        'hook_offset': hex(HOOK), 'displaced_instruction': hex(displaced),
        'displaced_call_replayed_first': True,
        'external_function_offsets': {name: hex(symbols[name]) for name in external},
        'previous_three_markers_unchanged': True,
        'additional_raw_changed_ranges': [[STAGE, STAGE + len(blob)], [HOOK, HOOK + 4]],
        'marker': {'color_argb': '0xff00ffff', 'rectangle_xywh': [160, 1024, 1120, 128],
                   'record_prefix': 'LYA_VISUAL_S4'},
        'host_tests': {'cases': 33, 'output': result.strip(), 'same_object_as_image': True},
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['MMU/page-table and panel behavior still require stock hardware control.',
                        'Use only at the pinned early setup_arch call site before logo RAM is freed.'],
    }
    data = json.dumps(report, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-mapped-control.json').write_text(data)
    print('PREPARED_MAPPED_STOCK', sha(image))


if __name__ == '__main__':
    main()
