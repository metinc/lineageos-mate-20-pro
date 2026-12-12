#!/usr/bin/env python3
"""Add the hardware-validated entry marker to the pinned rebuilt kernel.

Local preparation only. Keeps the diagnostic kernel's ABI, module set and
release unchanged. The previous stock calibration must have passed first.
"""
from pathlib import Path
import datetime
import gzip
import json
import re
import struct
import hashlib
from prepare_visual_kernel_control import ROOT, WORK, TOOL, run, sha


def main():
    control = json.loads((ROOT / 'reports/kernel-visual-stock-control.json').read_text())
    observed = json.loads((ROOT / 'reports/kernel-visual-stock-control-v2-device-test.json').read_text())
    assert observed['status'] == 'stock_visual_control_passed_green_marker_observed'
    assert observed['user_observation']['green_bar_seen'] is True
    assert observed['candidate_sha256'] == control['files']['kernel.img']['sha256']
    assert control['host_tests']['cases'] == 29
    source = ROOT / 'scripts/device/lya-visual-entry.S'
    obj = WORK / 'entry.o'
    assert sha(source.read_bytes()) == control['assembly_source_sha256']
    assert sha(obj.read_bytes()) == control['assembly_object_sha256']
    relocs = run(str(TOOL) + 'readelf', '-r', obj)
    assert 'contains 1 entries' in relocs
    resume_offset = int(re.search(r'^([0-9a-f]+)\s+\S+\s+R_AARCH64_JUMP26.*lya_resume',
                                 relocs, re.M)[1], 16)
    control_gz = ROOT / 'artifacts/kernel-visual-stock-control-20261108-v2/Image.gz'
    assert sha(control_gz.read_bytes()) == control['files']['Image.gz']['sha256']
    control_raw = gzip.decompress(control_gz.read_bytes())
    control_stub = control_raw[64:64 + control['stub_size']]
    assert sha(control_stub) == control['stub_sha256']

    original_path = ROOT / 'artifacts/kernel-diag-boot-test-20261108/kernel.img'
    original = original_path.read_bytes()
    original_sha = '41e4cb3412e18f62dedce5851a84ad00cbc41b842380c0c3e605bc0721f78bf3'
    assert sha(original) == original_sha and len(original) == 25165824
    fields = struct.unpack_from('<10I', original, 8)
    assert original[:8] == b'ANDROID!' and fields[2] == fields[4] == 0
    assert fields[7:9] == (2048, 1)
    raw = gzip.decompress(original[2048:2048 + fields[0]])
    raw_sha = 'becc1004697771c073765ebac1e98732346f80a6686ea0bbe1983dc5ee341c57'
    assert sha(raw) == raw_sha and raw[56:64] == b'ARM\x64\0\0\0\0'
    assert struct.unpack_from('<I', raw)[0] == 0x14784000
    original_entry = 0x1e10000
    assert (0x14784000 & 0x3ffffff) * 4 == original_entry
    assert raw[64:4096] == bytes(4096 - 64)

    out = ROOT / 'artifacts/kernel-visual-candidate-20261108'
    out.mkdir(parents=True, exist_ok=True)
    linked = WORK / 'candidate-entry.elf'
    blob_path = WORK / 'candidate-entry.bin'
    run(str(TOOL) + 'ld', '-Ttext=0x40', '--defsym=lya_resume=0x1e10000',
        '-e', 'lya_marker', '-o', linked, obj)
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    assert len(blob) == len(control_stub) and len(blob) < 4096 - 64
    assert blob[:resume_offset] == control_stub[:resume_offset]
    assert blob[resume_offset + 4:] == control_stub[resume_offset + 4:]
    instruction = struct.unpack_from('<I', blob, resume_offset)[0]
    assert instruction >> 26 == 5  # unconditional B, positive in-image offset
    assert 64 + resume_offset + (instruction & 0x3ffffff) * 4 == original_entry
    (WORK / 'candidate-entry-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))
    changed = bytearray(raw)
    struct.pack_into('<I', changed, 0, 0x14000010)
    changed[64:64 + len(blob)] = blob
    assert changed[4:64] == raw[4:64] and changed[64 + len(blob):] == raw[64 + len(blob):]
    assert len(changed) == len(raw)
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

    # The existing, previously control-tested ramdisk already carries these
    # exact modules and selects them using the unchanged diagnostic release.
    prep = json.loads((ROOT / 'reports/kernel-diag-boot-test-preparation.json').read_text())
    for name in ['hisi_dummy_ko.ko', 'sw.ko', 'balong_modem.ko']:
        module = ROOT / 'artifacts/kernel-diag-20261108/modules' / name
        assert sha(module.read_bytes()) == prep['module_sha256']['candidate-' + name]
    assert prep['kernel_release'] == '4.9.148-lya-diag-20261108+'
    assert prep['files']['recovery_ramdisk.img']['sha256'] == 'b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183'
    (out / 'kernel.img').write_bytes(image)
    (out / 'Image.gz').write_bytes(gz)
    (out / 'entry.S').write_bytes(source.read_bytes())
    manifest = {
        'status': 'prepared_using_hardware_validated_entry_marker',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'purpose': 'Determine whether the rebuilt kernel is entered; not a boot fix',
        'parent_image_sha256': original_sha, 'parent_raw_sha256': raw_sha,
        'stock_control_report': 'reports/kernel-visual-stock-control-v2-device-test.json',
        'same_marker_except_resume_branch': True,
        'resume_branch_relocation_offset': hex(resume_offset),
        'original_entry_offset': hex(original_entry), 'stub_size': len(blob),
        'stub_sha256': sha(blob), 'assembly_object_sha256': sha(obj.read_bytes()),
        'raw_changed_ranges': [[0, 4], [64, 64 + len(blob)]],
        'rest_of_raw_kernel_and_oem_metadata_unchanged': True,
        'kernel_release': prep['kernel_release'],
        'required_ramdisk_sha256': prep['files']['recovery_ramdisk.img']['sha256'],
        'module_set_unchanged': True, 'module_sha256': prep['module_sha256'],
        'files': {'kernel.img': {'size': len(image), 'sha256': sha(image)},
                  'Image.gz': {'size': len(gz), 'sha256': sha(gz)}},
        'limitations': ['The green entry marker does not prove MMU setup or later initialization.',
                        'The diagnostic early console may overwrite the entry record later.',
                        'No change addressing the rebuilt kernel hang has been made.'],
    }
    data = json.dumps(manifest, indent=2) + '\n'
    (out / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-candidate-preparation.json').write_text(data)
    print('PREPARED', out / 'kernel.img', sha(image))


if __name__ == '__main__':
    main()
