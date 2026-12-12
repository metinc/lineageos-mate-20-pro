#!/usr/bin/env python3
"""Add the stock-tested, conditional KASLR checkpoint to the rebuilt kernel."""
import datetime
import gzip
import hashlib
import json
import struct

from prepare_visual_kernel_control import ROOT, TOOL, run, sha
from prepare_visual_pre_mmu_control import branch

WORK = ROOT / 'work/kernel-visual-diag/kaslr'
OUT = ROOT / 'artifacts/kernel-visual-kaslr-candidate-20261108'
HOOK = 0x138f2ec
STAGE = 0xc00


def main():
    control = json.loads((ROOT / 'reports/kernel-visual-kaslr-control.json').read_text())
    evidence = json.loads((ROOT / 'reports/kernel-visual-kaslr-stock-device-test.json').read_text())
    assert evidence['status'] == 'stock_kaslr_control_passed_three_markers_observed'
    assert evidence['android_boot_completed']
    assert all(evidence['camera_observation'][key] for key in
               ('green_bar_seen', 'white_bar_seen', 'yellow_bar_seen'))
    assert evidence['candidate_sha256'] == control['files']['kernel.img']['sha256']
    assert any('LYA_VISUAL_S3 status=U' in record['text'] for record in evidence['entry_records'])
    obj = WORK / 'kaslr.o'
    assert sha(obj.read_bytes()) == control['stage3_object_sha256']
    stock_stub = (WORK / 'kaslr.bin').read_bytes()
    assert sha(stock_stub) == control['stage3_sha256']
    source = (WORK / 'kaslr.S').read_bytes()
    assert sha(source) == control['stage3_source_sha256']
    original = (ROOT / 'artifacts/kernel-visual-pre-mmu-candidate-20261108/kernel.img').read_bytes()
    assert sha(original) == 'a88c7105c879f3ef68e5588d9a96a261170b67ad24fbfc04147cf057dcfe5985'
    size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + size])
    assert struct.unpack_from('<III', raw, HOOK - 4) == (0xd508871f, 0xd503379f, 0xd5181013)
    assert raw[STAGE:4096] == bytes(4096 - STAGE)
    linked = WORK / 'candidate-kaslr.elf'
    blob_path = WORK / 'candidate-kaslr.bin'
    run(str(TOOL) + 'ld', '-Ttext=' + hex(STAGE),
        '--defsym=lya_stage3_resume=' + hex(HOOK + 4), '-e', 'lya_stage3', '-o', linked, obj)
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    relocation = int(control['resume_relocation'], 16)
    assert len(blob) == len(stock_stub) and STAGE + len(blob) <= 4096
    assert blob[:relocation] == stock_stub[:relocation]
    assert blob[relocation + 4:] == stock_stub[relocation + 4:]
    assert struct.unpack_from('<I', blob)[0] == 0xd503379f
    assert struct.unpack_from('<I', blob, relocation)[0] == branch(STAGE + relocation, HOOK + 4)
    (WORK / 'candidate-kaslr-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))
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
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'kernel.img').write_bytes(image)
    (OUT / 'Image.gz').write_bytes(gz)
    (OUT / 'kaslr.S').write_bytes(source)
    manifest = {
        'status': 'prepared_with_stock_validated_third_checkpoint',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'parent_sha256': sha(original),
        'stock_control_report': 'reports/kernel-visual-kaslr-stock-device-test.json',
        'hook_offset': hex(HOOK), 'original_instruction': '0xd503379f',
        'resume_offset': hex(HOOK + 4), 'stage3_offset': hex(STAGE),
        'stage3_size': len(blob), 'stage3_sha256': sha(blob),
        'stage3_object_sha256': sha(obj.read_bytes()),
        'same_stage3_except_resume_branch': True, 'original_barrier_replayed_first': True,
        'green_and_white_markers_unchanged': True,
        'additional_raw_changed_ranges': [[STAGE, STAGE + len(blob)], [HOOK, HOOK + 4]],
        'kernel_release': '4.9.148-lya-diag-20261108+', 'module_set_unchanged': True,
        'required_ramdisk_sha256': 'b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183',
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Conditional KASLR path: absence alone does not prove MMU failure.',
                        'Diagnostic checkpoint, not a boot fix.'],
    }
    data = json.dumps(manifest, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-kaslr-candidate-preparation.json').write_text(data)
    print('PREPARED_KASLR_CANDIDATE', sha(image))


if __name__ == '__main__':
    main()
