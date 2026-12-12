#!/usr/bin/env python3
"""Export the verified camera tuning tables from the local EMUI 9 libraries."""
import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare_lya_stock import PREPARED, ROOT, verify_prepared
from stage_ack_camera_prebuilts import FIRMWARE
from stage_ack_trustedcore_prebuilts import stage

OUTPUT = ROOT / 'work/generated-stock/camera'
SENSORS = {
    'imx600': ('pq_preview', 'imx600-liteon-preview.bin'),
    'imx576': ('pq_preview', 'imx576-liteon-preview.bin'),
    'imx350t': ('pq_preview_zoom', 'imx350t-liteon-preview-zoom.bin'),
    'ov08a10': ('pq_preview', 'ov08a10-liteon-preview.bin'),
}
SECURE = 'trustedcore/vendor/lib64/libc_secshared.so'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clang', required=True, type=Path, help='Android or NDK host clang')
    parser.add_argument('--sysroot', required=True, type=Path, help='Built Android NDK sysroot')
    parser.add_argument('--soong-out', type=Path, help='Soong directory providing CRT objects when using its sysroot')
    parser.add_argument('--runtime-apex', required=True, type=Path, help='Unpacked Android com.android.runtime APEX')
    parser.add_argument('--system-lib64', required=True, type=Path, help='Built Android system/lib64')
    args = parser.parse_args()
    sources = {sensor: f'emui9/odm/lib64/hwcam/pq.kirin980.laya.{sensor}.so' for sensor in SENSORS}
    verify_prepared(PREPARED, [SECURE, *sources.values()])
    OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = ':'.join(str(path.resolve()) for path in (
        args.runtime_apex / 'lib64/bionic', args.runtime_apex / 'lib64', args.system_lib64,
        (PREPARED / SECURE).parent,
    ))
    crt = []
    if args.soong_out:
        bionic = args.soong_out.resolve() / '.intermediates/bionic/libc'
        crt = [f'-B{bionic / name / "android_arm64_armv8-a_apex31"}/'
               for name in ('crtbegin_dynamic', 'crtend_android')]
    with TemporaryDirectory(dir=OUTPUT) as tmp:
        scratch = Path(tmp)
        exporter = scratch / 'export-pq'
        subprocess.run([args.clang.resolve(), '--target=aarch64-linux-android31',
                        f'--sysroot={args.sysroot.resolve()}', *crt, '-o', exporter,
                        ROOT / 'device/huawei/lya_ack/camera-export-pq.c', '-ldl'], check=True)
        for sensor, (scene, filename) in SENSORS.items():
            extracted = scratch / filename
            with extracted.open('wb') as stream:
                subprocess.run(['qemu-aarch64', '-E', f'LD_LIBRARY_PATH={env}',
                                args.runtime_apex.resolve() / 'bin/linker64', exporter,
                                PREPARED / sources[sensor], scene, 'liteon'],
                               stdout=stream, check=True)
            stage(extracted, OUTPUT / filename, FIRMWARE[filename][1], scratch)
    print(f'Generated {len(SENSORS)} verified camera tuning files in {OUTPUT}')


if __name__ == '__main__':
    main()
