#!/usr/bin/env python3
"""Prepare a separate ACK DRM checkout from the exact verified UFS/USB source."""
import hashlib
import json
from pathlib import Path
import subprocess
from prepare_ack_erofs_overlay import prepare as prepare_erofs

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
SOURCE = BASE / 'display-kernel'
FILES = ROOT / 'device/huawei/lya/ack/display'
MANIFEST = BASE / 'display-port/kernel-inputs.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    baseline_path = BASE / 'ufs-port/kernel-inputs.json'
    baseline = json.loads(baseline_path.read_text())
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    assert pin == baseline['ack_commit']
    assert not subprocess.check_output(['git', '-C', str(BASE / 'common'), 'status', '--porcelain'])
    for name, digest in baseline['prepared_files'].items():
        assert sha(BASE / 'ufs-kernel' / name) == digest, name
    for name, digest in baseline['parent_inputs'].items():
        assert sha(ROOT / name) == digest, name
    if MANIFEST.exists():
        previous = json.loads(MANIFEST.read_text())
        for name, digest in previous['prepared_files'].items():
            assert sha(SOURCE / name) == digest, 'Prepared DRM checkout changed: ' + name
    if not SOURCE.exists():
        subprocess.run(['git', 'clone', '--shared', '--no-checkout', str(BASE / 'common'), str(SOURCE)], check=True)
        subprocess.run(['git', '-C', str(SOURCE), 'checkout', '--detach', pin], check=True)
    assert subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', 'HEAD'], text=True).strip() == pin
    overlays = {name: (BASE / 'ufs-kernel' / name).read_bytes()
                for name in baseline['prepared_files']}
    for name in ['lya-boot-display.c', 'lya-boot-display-core.h']:
        overlays['drivers/gpu/drm/sysfb/' + name] = (FILES / name).read_bytes()
    kconfig = 'drivers/gpu/drm/sysfb/Kconfig'
    addition = '''config DRM_LYA_BOOT_DISPLAY
	bool "Huawei LYA retained boot display"
	depends on DRM && MMU && OF && HUAWEI_LYA_DIAG
	select APERTURE_HELPERS
	select DRM_GEM_SHMEM_HELPER
	select DRM_KMS_HELPER
	select DRM_SYSFB_HELPER
	help
	  Initial fixed-mode DRM output for the measured LYA BOE boot pipeline.
	  Panel power, DSI mode programming and GPU support are not provided.

'''
    text = (BASE / 'common' / kconfig).read_text()
    assert text.count('endmenu') == 1
    overlays[kconfig] = text.replace('endmenu', addition + 'endmenu').encode()
    name = 'drivers/gpu/drm/sysfb/Makefile'
    overlays[name] = (BASE / 'common' / name).read_bytes() + b'\nobj-$(CONFIG_DRM_LYA_BOOT_DISPLAY) += lya-boot-display.o\n'
    name = 'arch/arm64/Kconfig'
    text = overlays[name].decode()
    marker = 'config BUILTIN_DTB_NAME\n\tstring\n'
    assert text.count(marker) == 1
    overlays[name] = text.replace(marker, marker + '\tdefault "hisilicon/kirin980-lya-ufs-native" if HUAWEI_LYA_UFS_NATIVE_STAGE\n\tdefault "hisilicon/kirin980-lya-display" if DRM_LYA_BOOT_DISPLAY\n').encode()
    name = 'arch/arm64/boot/dts/hisilicon/Makefile'
    overlays[name] += b'\ndtb-$(CONFIG_DRM_LYA_BOOT_DISPLAY) += kirin980-lya-display.dtb\n'
    overlays['arch/arm64/boot/dts/hisilicon/kirin980-lya-display.dts'] = (FILES / 'kirin980-lya-display.dts').read_bytes()
    erofs_overlays, erofs_inputs = prepare_erofs()
    overlays.update(erofs_overlays)
    extra_inputs = list(erofs_inputs)
    handoff_report = ROOT/'reports/kernel-ack-android-initramfs.json'
    if handoff_report.exists():
        handoff = json.loads(handoff_report.read_text())
        for name, digest in handoff['source_hashes'].items():
            assert sha(ROOT/name) == digest, 'Handoff source changed: '+name
        archive = ROOT/handoff['cpio']
        assert sha(archive) == handoff['cpio_sha256']
        overlays['usr/lya-android-initramfs.cpio'] = archive.read_bytes()
        extra_inputs += [handoff_report, archive, *[ROOT/n for n in handoff['source_hashes']]]
    changed = set(subprocess.check_output(['git', '-C', str(SOURCE), 'diff', '--name-only'], text=True).splitlines())
    changed.update(subprocess.check_output(['git', '-C', str(SOURCE), 'ls-files', '--others', '--exclude-standard'], text=True).splitlines())
    assert changed <= set(overlays), 'Unexpected checkout changes: ' + repr(changed - set(overlays))
    for name, data in overlays.items():
        dest = SOURCE / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    target = BASE / 'devices/huawei/lya/display'
    if not target.exists():
        target.symlink_to(FILES, target_is_directory=True)
    assert target.resolve() == FILES
    manifest = dict(ack_commit=pin, baseline_manifest=dict(path=str(baseline_path.relative_to(ROOT)), sha256=sha(baseline_path)),
                    prepared_files={name: sha(SOURCE / name) for name in sorted(overlays)},
                    parent_inputs={str(p.relative_to(ROOT)): sha(p) for p in
                                   [Path(__file__), *sorted(FILES.glob('*')), *extra_inputs] if p.is_file()})
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + '\n')
    print('ACK_DRM_CHECKOUT_PREPARED', len(overlays), 'files')


if __name__ == '__main__':
    main()
