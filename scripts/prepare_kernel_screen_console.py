#!/usr/bin/env python3
"""Package the source-built text-console kernel; preserve current ramdisk/modules."""
from lya_local import ARCHIVE_ROOT
import datetime
import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/kernel-screen-log'
BACKUP = (ARCHIVE_ROOT / 'Mate20Pro-Backup-2026-11-06-USB-Repaired/run-20261106-203234/kernel.img')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', choices=['initial', 'handoff', 'hold', 'ufs-native'], default='initial')
    args = parser.parse_args()
    prefix = ('kernel-ufs-native' if args.revision == 'ufs-native' else
              'kernel-screen-' + ('console' if args.revision == 'initial' else args.revision))
    out = ROOT / f'artifacts/{prefix}-20261108'
    build = json.loads((ROOT / f'reports/{prefix}-build.json').read_text())
    test_report = 'reports/kernel-screen-hold-host-tests.json' if args.revision == 'hold' else 'reports/kernel-screen-console-host-tests.json'
    tests = json.loads((ROOT / test_report).read_text())
    modules = json.loads((ROOT / f'reports/{prefix}-modules.json').read_text())
    assert build['exit_code'] == 0 and tests['status'] == 'host_tests_passed'
    assert modules['status'] == 'signed_symbol_checks_passed' and not modules['errors']
    assert modules['certificate_in_kernel_image']
    if args.revision != 'initial':
        assert build['patch_application_verified'] and build['configuration_unchanged']
        for relative, expected in build['changed_source_hashes'].items():
            assert sha((WORK / 'kernel/source' / relative).read_bytes()) == expected
    if args.revision == 'ufs-native':
        parent = json.loads((ROOT / 'reports/kernel-ufs-abi-preparation.json').read_text())
        callbacks = json.loads((ROOT / 'reports/kernel-ufs-abi-after-tests.json').read_text())
        assert callbacks['status'] == 'callback_dispatch_passed'
        # These are the freshly jointly built UFS modules already installed in
        # the paired ramdisk; do not silently substitute the old diagnostic set.
        for name, entry in modules['modules'].items():
            assert entry['sha256'] == parent['files']['modules/' + name]['sha256']
        assert build['fresh_module_bytes_unchanged']
    for name, key in [('lya_screen_console.c', 'source_sha256'),
                      ('lya_screen_text.h', 'text_model_sha256'),
                      ('lya_screen_font.h', 'font_sha256')]:
        assert sha((WORK / 'kernel/source/arch/arm64/kernel' / name).read_bytes()) == tests[key]
    assert (WORK / 'out/.config').read_bytes() == (ROOT / 'work/kernel-early-diag/out/.config').read_bytes()
    release = (WORK / 'out/include/config/kernel.release').read_text().strip()
    assert release == '4.9.148-lya-diag-20261108+'
    raw = (WORK / 'out/arch/arm64/boot/Image').read_bytes()
    gz = (WORK / 'out/arch/arm64/boot/Image.gz').read_bytes()
    assert gzip.decompress(gz) == raw and sha(raw) == modules['image_sha256']
    assert raw[56:60] == b'ARM\x64'
    original = BACKUP.read_bytes()
    assert len(original) == 25165824
    assert sha(original) == '464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6'
    metadata = 0xf27000
    assert original[:8] == b'ANDROID!' and original[metadata:metadata + 4] == b'AVB0'
    assert 2048 + len(gz) < metadata
    image = bytearray(original)
    image[2048:metadata] = gz + bytes(metadata - 2048 - len(gz))
    struct.pack_into('<I', image, 8, len(gz))
    image[576:608] = hashlib.sha1(gz + struct.pack('<I', len(gz)) + bytes(12)).digest() + bytes(12)
    header = bytearray(image[:2048])
    header[8:12] = original[8:12]
    header[576:608] = original[576:608]
    assert header == original[:2048] and image[metadata:] == original[metadata:]
    # Preserve every tested image and its manifest as an immutable revision.
    assert not out.exists(), f'Artifact revision already exists: {out}'
    out.mkdir(parents=True)
    (out / 'kernel.img').write_bytes(image)
    (out / 'Image.gz').write_bytes(gz)
    report = {
        'status': 'text_console_kernel_host_verified_not_device_tested',
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'kernel_release': release, 'raw_image_sha256': sha(raw),
        'vmlinux_sha256': sha((WORK / 'out/vmlinux').read_bytes()),
        'patch': 'patches/kernel/0021-lya-early-screen-console.patch',
        'patch_sha256': sha((ROOT / 'patches/kernel/0021-lya-early-screen-console.patch').read_bytes()),
        'host_test_report': test_report,
        'module_report': f'reports/{prefix}-modules.json',
        'module_imports_verified': sum(m['import_count'] for m in modules['modules'].values()),
        'existing_signed_modules_reused': {name: m['sha256'] for name, m in modules['modules'].items()},
        'required_ramdisk_sha256': 'b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183',
        'required_modem_driver_sha256': '40590bb074bdb28f9152bb5712854c2dba17f55106ba5a412d0e334d27848d7d',
        'display': {'rows': 52, 'text_columns': 46, 'glyph_pixels': [24, 48],
                    'behavior': 'Numbered circular rows; newest row yellow; real printk and initcall output.',
                    'start': 'setup_arch after early_ioremap_init, before FDT scan',
                    'stop': ('Before native panel power, MIPI/DPE clock setup, framebuffer publication and logo release'
                             if args.revision in ['handoff', 'ufs-native'] else
                             'Before hisi_fb_init and before any hisifb_free_logo_buffer page release')},
        'files': {'kernel.img': {'bytes': len(image), 'sha256': sha(image)},
                  'Image.gz': {'bytes': len(gz), 'sha256': sha(gz)}},
        'limitations': ['Hardware text rendering and candidate boot still unverified.',
                        'No output before this early setup_arch point or after display handoff.'],
    }
    if args.revision == 'handoff':
        report['followup_patch'] = 'patches/kernel/0022-lya-screen-console-handoff.patch'
        report['followup_patch_sha256'] = sha((ROOT / report['followup_patch']).read_bytes())
        report['parent_preparation_report'] = 'reports/kernel-screen-console-preparation.json'
        report['limitations'][0] = 'Renderer hardware-verified in parent; extended lifetime and this image still unverified.'
    if args.revision == 'hold':
        assert tests['display_hold_latch_tested']
        report['followup_patches'] = {
            name: sha((ROOT / name).read_bytes()) for name in [
                'patches/kernel/0022-lya-screen-console-handoff.patch',
                'patches/kernel/0023-lya-screen-console-hold-display.patch']}
        report['parent_preparation_report'] = 'reports/kernel-screen-handoff-preparation.json'
        report['display']['stop'] = 'Native display activation intentionally skipped; mode-change and logo-release guards remain.'
        report['diagnostic_only_behavior'] = build['diagnostic_only_behavior']
        report['limitations'] = build['limitations'] + ['Hardware boot of this diagnostic variant remains unverified.']
    if args.revision == 'ufs-native':
        report['followup_patches'] = {
            name: sha((ROOT / name).read_bytes()) for name in [
                'patches/kernel/0022-lya-screen-console-handoff.patch',
                'patches/kernel/0024-hisi-block-fixed-callback-abi.patch']}
        report['parent_preparation_report'] = 'reports/kernel-ufs-abi-preparation.json'
        report['required_ramdisk_sha256'] = parent['required_ramdisk_sha256']
        report['native_display_enabled'] = True
        report['normal_unused_clock_regulator_cleanup'] = True
        report['callback_test_report'] = 'reports/kernel-ufs-abi-after-tests.json'
        report['limitations'] = ['UFS fix hardware-verified in display-hold parent; this full-display boot remains unverified.',
                                 'Early display logging stops before native display activation; RAM logging remains.']
    data = json.dumps(report, indent=2) + '\n'
    (out / 'manifest.json').write_text(data)
    (ROOT / f'reports/{prefix}-preparation.json').write_text(data)
    build['status'] = 'build_and_host_module_checks_passed'
    build['preparation_report'] = f'reports/{prefix}-preparation.json'
    (ROOT / f'reports/{prefix}-build.json').write_text(json.dumps(build, indent=2) + '\n')
    print('PREPARED_TEXT_CONSOLE_KERNEL', sha(image))


if __name__ == '__main__':
    main()
