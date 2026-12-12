#!/usr/bin/env python3
"""Stage/restore the measured battery consumer in the locked ACK build tree."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from ack_battery_power import prepare

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / 'work/kernel-ack-6.18/keymint-kernel'
PATHS = ('drivers/soc/hisilicon/lya-coul-observe.c',
         'drivers/soc/hisilicon/lya-hi6523-observe.c', 'drivers/soc/hisilicon/lya-hi6523.h',
         'drivers/soc/hisilicon/Makefile', 'drivers/soc/hisilicon/Kconfig',
         'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stage(backup, capture):
    if backup.exists():
        raise SystemExit('Battery overlay backup already exists')
    overlays = {name: (KERNEL / name).read_bytes() for name in PATHS}
    if capture is None:
        dts = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-coul.dtsi'
        overlays[dts] = (KERNEL / dts).read_bytes()
    existing = set(overlays)
    fragment, inputs, parameters = prepare(overlays, capture.resolve() if capture else None)
    for name in overlays:
        path = KERNEL / name
        if path.is_symlink() or (path.exists() and name not in existing):
            raise SystemExit('Unexpected existing overlay path: ' + name)
    backup.mkdir(mode=0o700, parents=True)
    manifest = {'files': {}, 'inputs': {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in inputs},
                'settings': parameters, 'fragment': fragment}
    for name, data in overlays.items():
        path = KERNEL / name
        old = path.read_bytes() if path.exists() else None
        if old is not None:
            saved = backup / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(old)
        manifest['files'][name] = {'before': digest(old) if old is not None else None,
                                   'staged': digest(data)}
    (backup / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    for name, data in overlays.items():
        (KERNEL / name).write_bytes(data)
    print('UNIFIED_BATTERY_OVERLAY_STAGED', flush=True)


def restore(backup):
    manifest = json.loads((backup / 'manifest.json').read_text())
    for name, entry in manifest['files'].items():
        path = KERNEL / name
        if not path.is_file() or path.is_symlink() or digest(path.read_bytes()) != entry['staged']:
            raise SystemExit('Staged file changed; preserve backup: ' + str(path))
        if entry['before'] is not None and digest((backup / name).read_bytes()) != entry['before']:
            raise SystemExit('Backup changed: ' + name)
    for name, entry in manifest['files'].items():
        path = KERNEL / name
        if entry['before'] is None:
            path.unlink()
        else:
            path.write_bytes((backup / name).read_bytes())
    shutil.rmtree(backup)
    print('UNIFIED_BATTERY_OVERLAY_RESTORED', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('stage', 'restore'))
    parser.add_argument('backup', type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--capture', type=Path)
    source.add_argument('--device-calibration', action='store_true')
    args = parser.parse_args()
    if not args.backup.resolve().is_relative_to(ROOT / 'work'):
        raise SystemExit('Backup must be inside work/')
    if args.action == 'stage':
        if not args.capture and not args.device_calibration:
            parser.error('stage requires --capture or --device-calibration')
        stage(args.backup, args.capture)
    else:
        restore(args.backup)


if __name__ == '__main__':
    main()
