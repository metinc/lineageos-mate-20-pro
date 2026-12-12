#!/usr/bin/env python3
"""Stage the device-tested Mesa libraries for the experimental Soong product."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/ack-mali-vendor-v5/vendor'
VENDOR_REPORT = ROOT / 'reports/ack-mali-four-buffer-vendor.json'
TEMPLATE = ROOT / 'device/huawei/lya_ack_mali/mesa-prebuilts.bp.in'
DEST = ROOT / 'work/android/vendor/huawei/lya_mesa_generated'
OUTPUT = ROOT / 'reports/ack-mali-soong-prebuilts.json'
FILES = [f'{abi}/{name}' for abi in ('lib', 'lib64') for name in
         ('libgallium_dri.so', 'egl/libEGL_mesa.so',
          'egl/libGLESv1_CM_mesa.so', 'egl/libGLESv2_mesa.so')]


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify(directory, expected):
    files = {p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()}
    if files != set(FILES) | {'Android.bp'}:
        raise ValueError('staging directory contains missing or unexpected files')
    if sha(directory / 'Android.bp') != sha(TEMPLATE):
        raise ValueError('staged Soong blueprint differs from template')
    for name in FILES:
        path = directory / name
        if path.is_symlink() or sha(path) != expected[name]:
            raise ValueError(f'staged Mesa artifact mismatch: {name}')


def main():
    report = json.loads(VENDOR_REPORT.read_text())
    expected = {name: report['files']['vendor/' + name]['sha256'] for name in FILES}
    for name in FILES:
        if sha(SOURCE / name) != expected[name]:
            raise ValueError(f'verified vendor source mismatch: {name}')
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.exists():
        verify(DEST, expected)
    else:
        with tempfile.TemporaryDirectory(prefix='.lya-mesa-', dir=DEST.parent) as tmp:
            stage = Path(tmp) / 'product'
            stage.mkdir()
            shutil.copyfile(TEMPLATE, stage / 'Android.bp')
            for name in FILES:
                dst = stage / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SOURCE / name, dst)
            verify(stage, expected)
            stage.rename(DEST)
    result = {'status': 'pinned_vendor_image_mesa_libraries_staged_for_soong',
              'vendor_report_sha256': sha(VENDOR_REPORT), 'template_sha256': sha(TEMPLATE),
              'stager_sha256': sha(Path(__file__).resolve()),
              'destination': str(DEST.relative_to(ROOT)), 'files': expected,
              'limitations': ['The ARM32 runtime path has not been device-tested.',
                              'Staging alone does not build an image or validate Soong dependencies.']}
    OUTPUT.write_text(json.dumps(result, indent=2) + '\n')
    print('ACK_MALI_SOONG_PREBUILTS_STAGED', len(FILES))


if __name__ == '__main__':
    main()
