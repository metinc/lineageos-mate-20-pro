#!/usr/bin/env python3
"""Package locally built framework files for the LYA fingerprint session."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile

from start_ack_android_radio import (
    ROOT, check_fingerprint_optical_framework, fingerprint_framework_inputs,
)

DEVICE = ROOT / 'device/huawei/lya_ack'
RRO = DEVICE / 'overlay/LyaFingerprintOverlay'
ANDROID = ROOT / 'work/android'
HOST = ANDROID / 'out/gapps/host/linux-x86'
PLATFORM = ANDROID / 'build/target/product/security/platform'
HWUI_PATCHES = (
    ROOT / 'patches/ack-graphics/019-hwui-handle-surface-recreation-failure.patch',
    ROOT / 'patches/ack-graphics/020-hwui-skip-frames-after-surface-loss.patch',
)
SOURCES = (
    DEVICE / 'patches/0010-fingerprint-lya-panel-illumination.patch',
    DEVICE / 'patches/0011-fingerprint-isolate-gatekeeper-user-ids.patch',
    DEVICE / 'patches/0012-fingerprint-lya-optical-capture.patch',
    DEVICE / 'patches/0013-fingerprint-present-lya-illumination-dot.patch',
    DEVICE / 'patches/0014-fingerprint-complete-single-lya-removal.patch',
    RRO / 'AndroidManifest.xml',
    RRO / 'res/values/config.xml',
)


def check_framework(services, gatekeeper):
    check_fingerprint_optical_framework(services)
    with gatekeeper.open('rb') as stream:
        elf = ELFFile(stream)
        if (elf.header.e_machine != 'EM_AARCH64' or
                not any(segment.header.p_type == 'PT_INTERP' and
                        segment.get_interp_name() == '/system/bin/linker64'
                        for segment in elf.iter_segments())):
            raise ValueError('Expected the ARM64 Android gatekeeperd executable')
        stream.seek(0)
        if b'/system/etc/permissions/lya-fingerprint.xml\0' not in stream.read():
            raise ValueError('gatekeeperd lacks the LYA user-ID isolation marker')


def signer(apk):
    result = subprocess.check_output([HOST / 'bin/apksigner', 'verify', '--print-certs', apk],
                                     text=True)
    digests = set(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', result))
    if len(digests) != 1:
        raise ValueError(f'Expected one platform signing certificate in {apk}')
    return digests.pop()


def check_hwui(library):
    with library.open('rb') as stream:
        elf = ELFFile(stream)
        dynamic = elf.get_section_by_name('.dynamic')
        if (elf.header.e_machine != 'EM_AARCH64' or elf.header.e_type != 'ET_DYN' or
                dynamic is None or not any(tag.soname == 'libhwui.so'
                                           for tag in dynamic.iter_tags('DT_SONAME'))):
            raise ValueError('Expected the ARM64 Android libhwui.so')


def build_overlay(work, output, framework, source=RRO):
    aapt = HOST / 'bin/aapt2'
    resources = work / 'resources.zip'
    unsigned = work / 'overlay-unsigned.apk'
    subprocess.run([aapt, 'compile', '--dir', source / 'res', '-o', resources], check=True)
    subprocess.run([aapt, 'link', '--manifest', source / 'AndroidManifest.xml', '-I', framework,
                    '--auto-add-overlay', '-o', unsigned, resources], check=True)
    subprocess.run(['java', f'-Djava.library.path={HOST / "lib64"}', '-jar',
                    HOST / 'framework/signapk.jar', PLATFORM.with_suffix('.x509.pem'),
                    PLATFORM.with_suffix('.pk8'), unsigned, output], check=True)
    if signer(output) != signer(framework):
        raise ValueError('The overlay signer differs from the active framework signer')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--services', required=True, type=Path, help='Patched DEX services.jar')
    parser.add_argument('--gatekeeper', required=True, type=Path, help='Patched gatekeeperd')
    parser.add_argument('--framework-res', required=True, type=Path, help='Matched framework-res.apk')
    parser.add_argument('--libhwui', type=Path, help='Patched ARM64 libhwui.so for the fingerprint trial')
    parser.add_argument('--output', required=True, type=Path, help='New bundle directory under work/')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work') or output.exists():
        parser.error('--output must be a new directory under work/')

    check_framework(args.services, args.gatekeeper)
    if args.libhwui:
        check_hwui(args.libhwui)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        staging = work / 'bundle'
        staging.mkdir(mode=0o700)
        shutil.copyfile(args.services, staging / 'services.jar')
        shutil.copyfile(args.gatekeeper, staging / 'gatekeeperd')
        sources = SOURCES
        if args.libhwui:
            shutil.copyfile(args.libhwui, staging / 'libhwui.so')
            sources = (*sources, *HWUI_PATCHES)
        build_overlay(work, staging / 'LyaFingerprintOverlay.apk', args.framework_res)
        manifest = {
            'status': 'ack_fingerprint_framework_prepared',
            'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in sorted(staging.iterdir())},
            'sources': {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                        for path in sources},
        }
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        fingerprint_framework_inputs(staging)
        staging.rename(output)
    print('ACK_FINGERPRINT_FRAMEWORK_PREPARED', output.relative_to(ROOT))


if __name__ == '__main__':
    main()
