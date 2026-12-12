#!/usr/bin/env python3
"""Stage the patched camera provider and verified LYA ISP inputs for Soong."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from prepare_lya_stock import ISP, PREPARED
from stage_ack_trustedcore_prebuilts import ROOT, sha, stage, write


CAMERA = ROOT / 'device/huawei/lya/ack/camera'
ANDROID = ROOT / 'work/android'
ALLOCATOR_PATCHES = (
    '018-minigbm-lya-single-row-blobs.patch',
    '021-minigbm-lya-yv12-textures.patch',
)
FIRMWARE = {
    'isp_firmware.bin': (
        'ack-hisp200-firmware-v1/isp_firmware.bin',
        '596ae1c9dc09abc532fc52eb8187fa7d9a62b8021f0baabc59f614d313a048b3'),
    'imx600-liteon-preview.bin': (
        'ack-imx600-stock-tuning/pq-preview-liteon.bin',
        '455839da26dbad7650908c0929aa194659fdc66bb4d4ab21c550bfc84920a34d'),
    'imx576-liteon-preview.bin': (
        'ack-multi-camera-stock/tuning/imx576-liteon-preview.bin',
        'f55b86602a620589b02ef34822c23af506253b0dd6e78ff0c391060c4915b2c9'),
    'imx350t-liteon-preview-zoom.bin': (
        'ack-multi-camera-stock/tuning/imx350t-liteon-preview-zoom.bin',
        '8fdfbee87a695375de40cf211aa9d805b95d526351afb231a07d5e447b20133c'),
    'ov08a10-liteon-preview.bin': (
        'ack-multi-camera-stock/tuning/ov08a10-liteon-preview.bin',
        'e1da27d8775bc0b5a354f792e1c71d0c2a29c12a30a026d210b8e1176af47f35'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--android-dir', type=Path, default=ANDROID)
    parser.add_argument('--provider-only', action='store_true', help='Stage the diagnostic HAL sources')
    args = parser.parse_args()
    android = args.android_dir.resolve()
    relative = Path('vendor/huawei/lya_camera_capture')
    destination = android / relative
    upstream = android / 'hardware/interfaces/camera/device/default'
    firmware_inputs = {}
    if not args.provider_only:
        for name, (legacy, digest) in FIRMWARE.items():
            path = ROOT / 'work' / legacy
            if PREPARED.is_dir():
                path = (PREPARED / ISP if name == 'isp_firmware.bin'
                        else ROOT / 'work/generated-stock/camera' / name)
            firmware_inputs[name] = (path, digest)
    for name, (source, digest) in firmware_inputs.items():
        if not source.is_file() or sha(source) != digest:
            raise ValueError(f'Missing or changed camera firmware input: {source}')
    for filename in ALLOCATOR_PATCHES:
        patch = ROOT / 'patches/ack-graphics' / filename
        command = ['git', '-C', android / 'external/minigbm', 'apply']
        if subprocess.run([*command, '--reverse', '--check', patch],
                          stderr=subprocess.DEVNULL).returncode:
            subprocess.run([*command, patch], check=True)
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as name:
        scratch = Path(name)
        sources = scratch / 'sources'
        sources.mkdir()
        for stem in ('ExternalCameraDevice', 'ExternalCameraDeviceSession',
                     'ExternalCameraOfflineSession', 'ExternalCameraUtils', 'convert'):
            for suffix in ('.cpp', '.h'):
                shutil.copyfile(upstream / (stem + suffix), sources / (stem + suffix))
        subprocess.run(['patch', '--batch', '--fuzz=0', '-p1'], cwd=sources,
                       input=(CAMERA / 'aosp-lya-capture.patch').read_bytes(), check=True)
        for filename in ('TorchProvider.cpp', 'LyaCameraZoom.h', 'capture-lya-user.rc', 'torch-lya.xml'):
            shutil.copyfile(CAMERA / filename, sources / filename)
        shutil.copyfile(CAMERA / 'CameraCapture.bp', sources / 'Android.bp')
        for source in sources.iterdir():
            stage(source, destination / source.name, sha(source), scratch)
        copies = []
        for firmware, (source, digest) in firmware_inputs.items():
            stage(source, destination / 'firmware' / firmware, digest, scratch)
            copies.append(f'{relative}/firmware/{firmware}:$(TARGET_COPY_OUT_VENDOR)/firmware/lya/{firmware}')
        if copies:
            write(destination / 'firmware.mk', 'PRODUCT_COPY_FILES += ' + ' '.join(copies) + '\n', scratch)
    print(f'Staged the camera provider in {destination}')
    if firmware_inputs:
        print(f'Staged {len(firmware_inputs)} verified ISP files')


if __name__ == '__main__':
    main()
