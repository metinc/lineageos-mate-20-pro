#!/usr/bin/env python3
"""Reject unrelated edits before applying the overlapping ACK patch series."""
import json
from pathlib import Path

from apply_patches import dirty_paths, relative_path, touched_paths

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/android'
DEVICE_PATCHES = ROOT / 'device/huawei/lya_ack/patches'
DEVICE_OVERLAYS = {
    'frameworks/base': (
        '0004-settingslib-media-without-bluetooth.patch',
    ),
    'hardware/interfaces': (
        '0006-audio-lya-speaker.patch',
        '0007-audio-lya-microphone.patch',
        '0008-silence-lya-telephony-stub-input.patch',
        '0009-audio-lya-voice-mode.patch',
        '0032-use-confined-lya-audio-broker.patch',
    ),
    'system/core': (
        '0001-libcutils-sandboxed-memfd.patch',
    ),
}


def main():
    allowed = {}
    for path in (ROOT / 'patches/legacy/series.json', ROOT / 'patches/ack-graphics/series.json',
                 DEVICE_PATCHES / 'fingerprint-framework-series.json',
                 DEVICE_PATCHES / 'keymint-compat-series.json'):
        for entry in json.loads(path.read_text())['patches']:
            project = relative_path(entry['project'])
            patch = path.parent / relative_path(entry['file'])
            allowed.setdefault(project, set()).update(touched_paths(patch))
    for project, paths in sorted(allowed.items()):
        for name in DEVICE_OVERLAYS.get(project, ()):
            paths.update(touched_paths(DEVICE_PATCHES / name))
        unexpected = dirty_paths(SOURCE / project) - paths
        if unexpected:
            raise SystemExit(f'Unexpected edits in {project}: {sorted(unexpected)}')
    print('ACK_SHARED_PATCH_PATHS_VERIFIED')


if __name__ == '__main__':
    main()
