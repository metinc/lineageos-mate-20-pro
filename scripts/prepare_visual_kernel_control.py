#!/usr/bin/env python3
"""Build/test a visual-entry control for the pinned, working LYA stock kernel.

Local artifacts only. Never flashes or contacts the phone. Requires the existing
readonly backup, live DT capture, local GCC/binutils and qemu-aarch64.
"""
from lya_local import ARCHIVE_ROOT, REFERENCE_SERIAL
from pathlib import Path
import datetime
import gzip
import hashlib
import json
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/kernel-visual-diag'
OUT = ROOT / 'artifacts/kernel-visual-stock-control-20261108-v2'
BACKUP = (ARCHIVE_ROOT / 'Mate20Pro-Backup-2026-11-06-USB-Repaired/run-20261106-203234/kernel.img')
TOOL = ROOT / 'work/kernel-experimental/toolchain-review/bin/aarch64-linux-gnu-'
STOCK_SHA = '464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6'
RAW_SHA = '98594e2ef631baee3d84968ab6a6ad31f539439901f103100175a67eb228b5d2'
DT_SHA = '3fdf4489eef448375d607c4e65f35262d6134d565f939cc4089ba0923ac953bb'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(*argv):
    p = subprocess.run([str(a) for a in argv], check=True, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    return p.stdout


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    original = BACKUP.read_bytes()
    assert len(original) == 25165824 and sha(original) == STOCK_SHA
    assert original[:8] == b'ANDROID!'
    fields = struct.unpack_from('<10I', original, 8)
    assert fields[2] == fields[4] == 0 and fields[7:9] == (2048, 1)
    assert struct.unpack_from('<IQI', original, 1632) == (0, 0, 1648)
    raw = gzip.decompress(original[2048:2048 + fields[0]])
    assert sha(raw) == RAW_SHA and raw[56:64] == b'ARM\x64\0\0\0\0'
    assert struct.unpack_from('<I', raw)[0] == 0x147a8000
    original_entry = 0x1ea0000
    assert (0x147a8000 & 0x3ffffff) * 4 == original_entry
    assert raw[64:4096] == bytes(4096 - 64)

    dt = ROOT / 'work/kernel-boot-test/early-diag/stock-live.dtb'
    assert sha(dt.read_bytes()) == DT_SHA
    assert run('fdtget', '-t', 'x', dt, '/reserved-memory/logo-buffer', 'reg').strip() == '0 36500000 0 3f00000'
    assert run('fdtget', '-t', 'x', dt, '/ramoops', 'console-size').strip() == '0 80000'
    assert run('fdtget', '-t', 'x', dt, '/ramoops', 'ecc-size').strip() == '0'

    source = ROOT / 'scripts/device/lya-visual-entry.S'
    obj = WORK / 'entry.o'
    run(str(TOOL) + 'as', '-o', obj, source)
    relocs = run(str(TOOL) + 'readelf', '-r', obj)
    assert "contains 1 entries" in relocs and 'R_AARCH64_JUMP26' in relocs and 'lya_resume' in relocs
    (WORK / 'entry-relocations.txt').write_text(relocs)

    # Test and production images link the SAME assembly object. Only the
    # resume-branch relocation differs; no test-only code in the trampoline.
    tests = WORK / 'entry-tests'
    run(str(TOOL) + 'gcc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror',
        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
        '-static', '-no-pie', '-Wl,-e,_start', '-o', tests,
        ROOT / 'scripts/tests/lya-visual-entry-test.c',
        ROOT / 'scripts/tests/lya-visual-entry-wrapper.S', obj)
    test_output = run('qemu-aarch64', tests)
    assert test_output.startswith('PASS: 29 cases;')
    (WORK / 'entry-tests.log').write_text(test_output)
    print(test_output, end='')
    linked = WORK / 'entry.elf'
    run(str(TOOL) + 'ld', '-Ttext=0x40', '--defsym=lya_resume=0x1ea0000',
        '-e', 'lya_marker', '-o', linked, obj)
    blob_path = WORK / 'entry.bin'
    run(str(TOOL) + 'objcopy', '-O', 'binary', '-j', '.text', linked, blob_path)
    blob = blob_path.read_bytes()
    assert 0 < len(blob) <= 4096 - 64 and len(blob) % 4 == 0
    (WORK / 'entry-disassembly.txt').write_text(run(str(TOOL) + 'objdump', '-d', linked))

    changed = bytearray(raw)
    struct.pack_into('<I', changed, 0, 0x14000010)  # b Image+0x40
    changed[64:64 + len(blob)] = blob
    assert changed[4:64] == raw[4:64] and changed[64 + len(blob):] == raw[64 + len(blob):]
    assert len(changed) == len(raw)
    gz = gzip.compress(changed, compresslevel=9, mtime=0)
    metadata = 0xf27000
    assert original[metadata:metadata + 4] == b'AVB0'
    assert 2048 + len(gz) < metadata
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
    (OUT / 'entry.S').write_bytes(source.read_bytes())

    manifest = {
        'status': 'host_verified_stock_control_not_device_tested',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'device_serial': REFERENCE_SERIAL,
        'firmware': 'LYA-L29 9.1.0.358(C432E10R1P16)',
        'kernel_release_unchanged': '4.9.148',
        'stock_partition_sha256': STOCK_SHA, 'stock_raw_sha256': RAW_SHA,
        'live_dt_sha256': DT_SHA,
        'assembly_source_sha256': sha(source.read_bytes()),
        'assembly_object_sha256': sha(obj.read_bytes()),
        'stub_sha256': sha(blob), 'stub_size': len(blob),
        'raw_changed_ranges': [[0, 4], [64, 64 + len(blob)]],
        'original_entry_offset': hex(original_entry),
        'header_except_payload_size_and_boot_id_preserved': True,
        'oem_metadata_and_partition_size_preserved': True,
        'oem_signature_regenerated': False,
        'host_tests': {'cases': 29, 'engine': 'qemu-aarch64', 'result': test_output.strip(),
                       'same_assembly_object_as_image': True,
                       'hardware_access_or_refresh_emulated': False},
        'marker': {'color_argb': '0xff00ff00', 'rectangle_xywh': [160, 256, 1120, 128],
                   'rdma': '0xe8650000', 'logo_bounds': ['0x36500000', '0x3a400000'],
                   'format_ctrl': '0x28', 'channel_ctrl': '0xf001', 'stride_bytes': 5760,
                   'refresh_bit0_rmw': ['0xe867d048', '0xe867d024'],
                   'pstore_record_prefix': 'LYA_VISUAL_V2',
                   'pstore_status': {'E': 'entered_before_MMIO_snapshot', 'S': 'guard_rejected',
                                     'D': 'pixels_written', 'U': 'refresh_writes_completed'}},
        'files': {'kernel.img': {'size': len(image), 'sha256': sha(image)},
                  'Image.gz': {'size': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Host tests cannot establish hardware access or visible refresh.',
                        'Only for this pinned device and firmware; no generic FDT layout parser.',
                        'Replaces previous ramoops console during this stock control boot.',
                        'Do not run against logo RAM after Android has booted.'],
    }
    data = json.dumps(manifest, indent=2) + '\n'
    (OUT / 'manifest.json').write_text(data)
    (ROOT / 'reports/kernel-visual-stock-control.json').write_text(data)
    print('PREPARED', OUT / 'kernel.img', sha(image))


if __name__ == '__main__':
    main()
