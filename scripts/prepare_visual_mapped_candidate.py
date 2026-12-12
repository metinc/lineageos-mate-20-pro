#!/usr/bin/env python3
"""Link the stock-validated MMU-on marker into the unchanged diagnostic kernel."""
import datetime
import gzip
import hashlib
import json
import re
import struct
from prepare_visual_kernel_control import ROOT, TOOL, run, sha
from prepare_visual_pre_mmu_control import branch

WORK = ROOT / 'work/kernel-visual-diag/mapped'
OUT = ROOT / 'artifacts/kernel-visual-mapped-candidate-20261108'
STAGE = 0x440
HOOK = 0x1e13f90


def main():
    control = json.loads((ROOT / 'reports/kernel-visual-mapped-control.json').read_text())
    evidence = json.loads((ROOT / 'reports/kernel-visual-mapped-stock-device-test.json').read_text())
    assert evidence['status'] == 'stock_mapped_control_passed_four_markers_observed'
    assert evidence['android_boot_completed'] and evidence['camera_observation']['cyan_bar_seen']
    assert any('LYA_VISUAL_S4 status=U' in record['text'] for record in evidence['entry_records'])
    assert evidence['candidate_sha256'] == control['files']['kernel.img']['sha256']
    obj = WORK / 'mapped.o'
    assert sha(obj.read_bytes()) == control['object_sha256']
    stock_blob = (WORK / 'mapped-stock.bin').read_bytes()
    assert sha(stock_blob) == control['blob_sha256']
    vmlinux = ROOT / 'work/kernel-early-diag/out/vmlinux'
    assert sha(vmlinux.read_bytes()) == '802660c4118b8b3fb9f08f726a67c16ef3a025a0d72dbf7a1cf2f9b0c421bcd1'
    wanted = {'_text', 'setup_arch', 'early_fixmap_init', 'early_ioremap_init',
              'early_ioremap', 'early_iounmap'}
    symbols = {}
    for line in run(str(TOOL) + 'nm', '-n', vmlinux).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[2] in wanted:
            symbols[fields[2]] = int(fields[0], 16)
    assert set(symbols) == wanted
    base = symbols['_text']
    symbols = {name: address - base for name, address in symbols.items()}
    assert symbols['setup_arch'] + 0x9c == HOOK
    externals = ('early_ioremap_init', 'early_ioremap', 'early_iounmap')
    linked = WORK / 'mapped-candidate.elf'
    run(str(TOOL) + 'ld', '-T', WORK / 'mapped.ld', '-e', 'lya_mapped_checkpoint',
        *['--defsym=' + name + '=' + hex(symbols[name]) for name in externals],
        '-o', linked, obj)
    assert 'There are no relocations' in run(str(TOOL) + 'readelf', '-r', linked)
    blob_path = WORK / 'mapped-candidate.bin'
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    calls = {}
    for match in re.finditer(r'^([0-9a-f]+)\s+\S+\s+R_AARCH64_(CALL26|JUMP26)\s+\S+\s+(\w+)\s+\+',
                             run(str(TOOL) + 'readelf', '-rW', obj), re.M):
        offset, kind, name = int(match[1], 16), match[2], match[3]
        assert name in externals
        calls[offset] = name
        assert struct.unpack_from('<I', blob, offset)[0] == (
            branch(STAGE + offset, symbols[name]) | (0x80000000 if kind == 'CALL26' else 0))
    assert len(calls) == 9
    assert len(blob) == len(stock_blob) and STAGE + len(blob) <= 0x800
    for offset in range(0, len(blob), 4):
        if offset not in calls:
            assert blob[offset:offset + 4] == stock_blob[offset:offset + 4]
    entry = int(control['entry_offset'], 16)
    assert any(line.split() == [f'{entry:016x}', 'T', 'lya_mapped_checkpoint']
               for line in run(str(TOOL) + 'nm', linked).splitlines())
    original = (ROOT / 'artifacts/kernel-visual-kaslr-candidate-20261108/kernel.img').read_bytes()
    assert sha(original) == '18298aa919424b6ffbdb4e023f0f1fe117d43a521522c143f8a20b92308b45b4'
    size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + size])
    displaced = branch(HOOK, symbols['early_ioremap_init']) | 0x80000000
    assert struct.unpack_from('<I', raw, HOOK)[0] == displaced == 0x94000d08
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
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'kernel.img').write_bytes(image)
    (OUT / 'Image.gz').write_bytes(gz)
    report = {
        'status': 'prepared_with_stock_validated_mapped_checkpoint',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'parent_sha256': sha(original), 'object_sha256': sha(obj.read_bytes()),
        'blob_sha256': sha(blob), 'stage_offset': hex(STAGE), 'entry_offset': hex(entry),
        'blob_size': len(blob), 'hook_offset': hex(HOOK),
        'external_function_offsets': {name: hex(symbols[name]) for name in externals},
        'only_external_calls_relocated_from_stock_blob': {hex(off): name for off, name in calls.items()},
        'previous_three_markers_unchanged': True, 'module_set_unchanged': True,
        'kernel_release': '4.9.148-lya-diag-20261108+',
        'required_ramdisk_sha256': 'b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183',
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Diagnostic marker in early setup_arch, not a boot fix.'],
    }
    data = json.dumps(report, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-mapped-candidate-preparation.json').write_text(data)
    print('PREPARED_MAPPED_CANDIDATE', sha(image))


if __name__ == '__main__':
    main()
