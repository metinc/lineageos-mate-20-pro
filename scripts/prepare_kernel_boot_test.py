#!/usr/bin/env python3
"""Package the pinned EMUI-9 kernel experiment locally; never writes a device.

Requires the existing Magisk-27 recovery ramdisk and exact USB-repaired backup.
OEM AVB signatures cannot be regenerated. This experiment requires the already
unlocked bootloader, like the currently running patched kernel/recovery images.
"""
from lya_local import ARCHIVE_ROOT, REFERENCE_SERIAL
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/kernel-boot-test'
OUT = ROOT / 'artifacts/kernel-boot-test-overlay-20261108'
BACKUP = (ARCHIVE_ROOT / 'Mate20Pro-Backup-2026-11-06-USB-Repaired/run-20261106-203234')
CANDIDATE = ROOT / 'artifacts/kernel-bpf-20261107'
MAGISKBOOT = WORK / 'tools/libmagiskboot.so'
EXPECTED = {
    'kernel': '464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6',
    'recovery_ramdisk': '4ed58c382eb6b1a0dd445c36f1603d4958332a0acb2f731a4ebe9657626c3f8a',
    'modem_driver': '40590bb074bdb28f9152bb5712854c2dba17f55106ba5a412d0e334d27848d7d',
}
STOCK_MODULE_HASHES = {
    'hisi_dummy_ko.ko': '4652e7b8f687b48ac0c194b59d69de1ccbc9ab7e8ac281b98a733f7b23cd262f',
    'sw.ko': 'ed74ba00b649fe255bbdc0bbfedb8139d3eb96a618d582238eb5f4f14491f9e3',
    'balong_modem.ko': '8a0c8ff94045c5356a9378a8708bcfa3eab443a5c17c7d156cd8760a442f88bd',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, cwd=None):
    p = subprocess.run([str(x) for x in args], cwd=cwd, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(p.stdout.decode(errors='replace'), end='')
    return p.stdout


def ramdisk_entries(image):
    """Independent newc parser for checking preservation of the original CPIO."""
    size = struct.unpack_from('<I', image, 16)[0]
    data = gzip.decompress(image[2048:2048 + size])
    result, offset = {}, 0
    while True:
        assert data[offset:offset + 6] == b'070701'
        fields = [int(data[offset + 6 + i*8:offset + 14 + i*8], 16) for i in range(13)]
        name = data[offset + 110:offset + 109 + fields[11]].decode()
        offset = (offset + 110 + fields[11] + 3) & ~3
        if name == 'TRAILER!!!':
            return result
        result[name] = (fields[1:4], data[offset:offset + fields[6]])
        offset = (offset + fields[6] + 3) & ~3


def main():
    global OUT, CANDIDATE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--early-diagnostics', action='store_true',
                        help='Add an early-fs log snapshot; use a separate artifact directory')
    parser.add_argument('--candidate-dir', type=Path, default=CANDIDATE,
                        help='Locally verified kernel/module artifact set with manifest.json')
    parser.add_argument('--output-dir', type=Path,
                        help='Separate packaging directory under this project artifacts/')
    parser.add_argument('--report', type=Path,
                        help='Optional copy of the resulting packaging manifest')
    args = parser.parse_args()
    CANDIDATE = args.candidate_dir.resolve()
    if args.early_diagnostics:
        OUT = ROOT / 'artifacts/kernel-early-diag-20261108'
    if args.output_dir:
        OUT = args.output_dir.resolve()
    if CANDIDATE != ROOT / 'artifacts/kernel-bpf-20261107' and not args.output_dir:
        parser.error('A different candidate requires a separate --output-dir')
    assert OUT.resolve().is_relative_to(ROOT / 'artifacts') and OUT.resolve() != CANDIDATE
    OUT.mkdir(parents=True, exist_ok=True)
    original = {n: (BACKUP / (n + '.img')).read_bytes() for n in EXPECTED}
    for name, data in original.items():
        assert digest(data) == EXPECTED[name], name
    manifest = json.loads((CANDIDATE / 'manifest.json').read_text())
    for name, entry in manifest['files'].items():
        assert digest((CANDIDATE / name).read_bytes()) == entry['sha256'], name
    release = manifest['kernel_release']
    # This becomes a literal shell case pattern. Forbid shell metacharacters.
    assert re.fullmatch(r'4\.9\.148-lya-[a-z0-9-]+\+', release), release
    assert digest(MAGISKBOOT.read_bytes()) == 'b5e3c57d26735efb4e37a058cf21e6b8c1db2cb1c832a7b1da0989cceb22cabe'

    # Huawei boot-v1 kernel partition: preserve all addresses, cmdline and OEM
    # metadata, replace only gzip payload, its size and Android boot SHA-1 ID.
    kernel = bytearray(original['kernel'])
    fields = struct.unpack_from('<10I', kernel, 8)
    assert kernel[:8] == b'ANDROID!' and fields[2] == fields[4] == 0
    assert fields[7:9] == (2048, 1)
    assert struct.unpack_from('<IQI', kernel, 1632) == (0, 0, 1648)
    gz = (CANDIDATE / 'Image.gz').read_bytes()
    raw = gzip.decompress(gz)
    assert raw[56:60] == b'ARM\x64'
    metadata = 0xf27000
    assert kernel[metadata:metadata+4] == b'AVB0'
    assert 2048 + len(gz) < metadata
    kernel[2048:metadata] = gz + bytes(metadata - 2048 - len(gz))
    struct.pack_into('<I', kernel, 8, len(gz))
    kernel[576:608] = hashlib.sha1(gz + struct.pack('<I', len(gz)) + bytes(12)).digest() + bytes(12)
    assert kernel[metadata:] == original['kernel'][metadata:]
    (OUT / 'kernel.img').write_bytes(kernel)

    # The captured first-stage init log proves modem_driver is already mounted
    # before early-fs. Later mount_all calls explicitly skip this mounted path.
    # Supply all three modules via the ramdisk; modem_driver cannot be flashed
    # through this bootloader even when unlocked. Its partition stays stock.
    stock_modem = WORK / 'stock-modules/balong_modem.ko'
    run('debugfs', '-R', f'dump /balong_modem.ko {stock_modem}', BACKUP / 'modem_driver.img')
    assert digest(stock_modem.read_bytes()) == STOCK_MODULE_HASHES['balong_modem.ko']
    # Both complete module sets allow a stock-kernel control boot before the
    # experimental kernel. Existing Huawei services still insert the modules.
    rd = WORK / 'ramdisk-build'
    rd.mkdir(exist_ok=True)
    run(MAGISKBOOT, 'unpack', BACKUP / 'recovery_ramdisk.img', cwd=rd)
    commands = []
    hashes = {}
    for label, source in [('stock', WORK / 'stock-modules'), ('candidate', CANDIDATE / 'modules')]:
        for name in STOCK_MODULE_HASHES:
            path = source / name
            hashes[label + '-' + name] = digest(path.read_bytes())
            if label == 'stock':
                assert hashes[label + '-' + name] == STOCK_MODULE_HASHES[name]
                # Both large modem modules would exceed the 32-MiB partition.
                # During the stock control boot, copy its mounted original to
                # the same tmpfs used by the packaged candidate instead.
                if name == 'balong_modem.ko':
                    continue
            commands.append(f'add 0644 overlay.d/sbin/lya-{label}-{name} {path}')
    script = '''#!/system/bin/sh
set -eu
exec >>/dev/kmsg 2>&1
echo "LYA_BOOT_TEST: early-fs begin"
fail() {
    echo "LYA_BOOT_TEST: FAIL $*"
    # The stock kernel can safely continue with its original vendor modules.
    # On this Huawei, reboot,bootloader has repeatedly returned to Android:
    # do not create a restart loop if the experimental overlay fails.
    if [ "${release:-unknown}" != 4.9.148 ]; then
        /system/bin/setprop sys.powerctl shutdown
    fi
    exit 1
}
release=$(/system/bin/uname -r)
case "$release" in
    4.9.148) variant=stock ;;
    4.9.148-lya-bpf-20261107+) variant=candidate ;;
    *) fail "unexpected kernel $release" ;;
esac
echo "LYA_BOOT_TEST: kernel=$release variant=$variant"
if /system/bin/grep -Eq '^(hisi_dummy_ko|balong_modem|sw) ' /proc/modules; then
    fail "modules already loaded before overlay"
fi
if [ "$variant" = stock ]; then
    original=/vendor/modem/modem_driver/balong_modem.ko
    actual=$(/system/bin/sha256sum "$original") || fail "stock modem unavailable"
    [ "${actual%% *}" = 8a0c8ff94045c5356a9378a8708bcfa3eab443a5c17c7d156cd8760a442f88bd ] || fail "stock modem hash"
    /system/bin/cp "$original" /sbin/lya-stock-balong_modem.ko || fail "copy stock modem"
    /system/bin/chmod 0644 /sbin/lya-stock-balong_modem.ko || fail "stock modem mode"
fi
for name in hisi_dummy_ko.ko sw.ko balong_modem.ko; do
    src="/sbin/lya-$variant-$name"
    case "$name" in
        balong_modem.ko) dst=/vendor/modem/modem_driver/balong_modem.ko ;;
        *) dst="/vendor/lib/modules/$name" ;;
    esac
    test -f "$dst" || fail "vendor target missing $dst"
    /system/bin/chcon u:object_r:vendor_file:s0 "$src" || fail "label $src"
    /system/bin/mount -o bind "$src" "$dst" || fail "bind $dst"
    /system/bin/sha256sum "$dst" || fail "read $dst"
done
echo "LYA_BOOT_TEST: early-fs overlays ready variant=$variant"
'''
    assert script.count('4.9.148-lya-bpf-20261107+') == 1
    script = script.replace('4.9.148-lya-bpf-20261107+', release)
    (OUT / 'lya-modules.sh').write_text(script)
    rc = 'on early-fs\n'
    if args.early_diagnostics:
        capture = ROOT / 'scripts/device/lya-early-capture.sh'
        commands.append(f'add 0755 overlay.d/sbin/lya-early-capture.sh {capture}')
        rc += ('    exec u:r:magisk:s0 root root -- /system/bin/sh '
               f'${{MAGISKTMP}}/lya-early-capture.sh {REFERENCE_SERIAL}\n')
    rc += '    exec u:r:magisk:s0 root root -- /system/bin/sh ${MAGISKTMP}/lya-modules.sh\n'
    (OUT / 'lya-modules.rc').write_text(rc)
    commands += [f'add 0755 overlay.d/sbin/lya-modules.sh {OUT / "lya-modules.sh"}',
                 f'add 0644 overlay.d/lya-modules.rc {OUT / "lya-modules.rc"}']
    run(MAGISKBOOT, 'cpio', rd / 'ramdisk.cpio', *commands)
    run(MAGISKBOOT, 'repack', BACKUP / 'recovery_ramdisk.img', OUT / 'recovery_ramdisk.img', cwd=rd)
    recovery = (OUT / 'recovery_ramdisk.img').read_bytes()
    assert len(recovery) <= len(original['recovery_ramdisk'])
    assert recovery[:8] == b'ANDROID!'
    assert struct.unpack_from('<I', recovery, 8)[0] == 0
    # MagiskBoot pads to the source partition size and relocates the AVB footer.
    assert len(recovery) == len(original['recovery_ramdisk'])
    assert recovery[-64:-60] == b'AVBf'
    before = ramdisk_entries(original['recovery_ramdisk'])
    after = ramdisk_entries(recovery)
    assert all(after[name] == entry for name, entry in before.items())
    additions = {'overlay.d/lya-modules.rc', 'overlay.d/sbin/lya-modules.sh'} | {
        'overlay.d/sbin/lya-' + label + '-' + name
        for label in ['stock', 'candidate'] for name in STOCK_MODULE_HASHES
        if (label, name) != ('stock', 'balong_modem.ko')}
    if args.early_diagnostics:
        additions.add('overlay.d/sbin/lya-early-capture.sh')
    assert set(after) - set(before) == additions
    for name in ['kernel', 'recovery_ramdisk']:
        header = bytearray((OUT / (name + '.img')).read_bytes()[:2048])
        reference = bytearray(original[name][:2048])
        offset = 8 if name == 'kernel' else 16
        header[offset:offset+4] = reference[offset:offset+4]
        header[576:608] = reference[576:608]
        assert header == reference, name

    report = {
        'purpose': 'EMUI9 kernel experiment; not LineageOS system installation',
        'kernel_release': manifest['kernel_release'],
        'candidate_directory': str(CANDIDATE),
        'candidate_manifest_sha256': digest((CANDIDATE / 'manifest.json').read_bytes()),
        'rollback_archive': str(BACKUP), 'rollback_sha256': EXPECTED,
        'stock_control_boot_required': True,
        'early_module_trigger': 'early-fs, before vendor fs/post-fs module loads',
        'modem_delivery': 'early-fs bind mount over first-stage-mounted stock modem module',
        'modem_partition_write_required': False,
        'hardware_control_boot_required_for_this_revision': True,
        'early_diagnostics': args.early_diagnostics,
        'original_ramdisk_entries_preserved': len(before),
        'ramdisk_additions': sorted(additions),
        'module_sha256': hashes,
        'candidate_raw_kernel_sha256': digest(raw),
        'magiskboot_sha256': digest(MAGISKBOOT.read_bytes()),
        'oem_avb_signature_valid_after_modification': False,
        'bootloader_must_remain_unlocked': True,
        'files': {p.name: {'bytes': p.stat().st_size, 'sha256': digest(p.read_bytes())}
                  for p in OUT.iterdir() if p.suffix in ['.img', '.rc', '.sh']},
    }
    (OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
