#!/usr/bin/env python3
"""Package the locally signed Huawei Camera port and its EMUI 12 splits."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build_ack_gnss_hal import ANDROID, OUT, ROOT
from prepare_ack_huawei_camera import build
from prepare_lya_stock import PREPARED, verify_prepared

CAMERA_SET = ROOT / 'work/ack-huawei-camera/prebuilt/HuaweiCamera.apks'
CAMERA_STAGING = Path('device/huawei/lya/ack/camera/huawei-app/proprietary/HuaweiCamera.apks')
CAMERA_INSTALL = 'system/app/HuaweiCamera'
TOOLS = OUT / 'host/linux-x86/bin'
PACKAGE = 'com.huawei.camera'
VERSION_CODE = '100110016'
SPLITS = frozenset('''
    AR3DAnimojiMode ARGestureMode ARGestureModel980 AperturePhotoMode BeautyMode
    DistributedCameraMode DocumentRecognitionMode DualVideoMode FoodMode HDRMode
    LightPaintingMode LivePhotoMode MorphoPanoramaSoLib PanoramaMode ProPhotoMode
    SlowMotionMode StickerMode SuperMacroMode SuperNightMode SuperSlowMotionMode
    TimeLapseMode UltraHighPixelMode UnderWaterMode
'''.split())
BASE_ENTRY = 'splits/base-master.apk'
INSTALL_NAMES = {
    BASE_ENTRY: 'HuaweiCamera.apk',
    **{f'splits/base-{split}.apk': f'HuaweiCamera-{split}.apk' for split in SPLITS},
}


def camera_apks(archive):
    names = archive.namelist()
    if sorted(names) != sorted(('toc.pb', *INSTALL_NAMES)):
        raise ValueError('The Huawei Camera APK set must contain the base and all 23 feature splits')
    return INSTALL_NAMES.items()


def camera_hashes(path):
    with ZipFile(path) as archive:
        return {name: hashlib.sha256(archive.read(entry)).hexdigest()
                for entry, name in camera_apks(archive)}


def verify_apk(apk, split, tools):
    badging = subprocess.check_output([tools / 'aapt2', 'dump', 'badging', apk], text=True)
    identity = dict(re.findall(r"(\w+)='([^']*)'", badging.splitlines()[0]))
    if (identity.get('name'), identity.get('versionCode'), identity.get('split')) != (
            PACKAGE, VERSION_CODE, split):
        raise ValueError(f'Unexpected Huawei Camera APK identity: {apk}')
    subprocess.run([tools / 'zipalign', '-c', '-p', '4', apk], check=True)
    certificate = subprocess.check_output([
        tools / 'apksigner', 'verify', '--print-certs', apk,
    ], text=True)
    signers = set(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})$', certificate, re.M))
    if len(signers) != 1:
        raise ValueError(f'Expected one Huawei Camera app signer: {apk}')
    return signers.pop()


def package(base, splits, android, tools=TOOLS, output=CAMERA_SET):
    apks = {BASE_ENTRY: base}
    signer = verify_apk(base, None, tools)
    for split in sorted(SPLITS):
        apk = splits / f'{split}-master.apk'
        if verify_apk(apk, split, tools) != signer:
            raise ValueError(f'{split} must use the same signing certificate as the base APK')
        apks[f'splits/base-{split}.apk'] = apk

    # Soong's APK set extractor selects a single install-time module. Group
    # the stock splits into that module without modifying their signed bytes.
    descriptions = '\n'.join(f'apk_description {{ path: "{entry}" }}' for entry in apks)
    toc = f'''package_name: "{PACKAGE}"
variant {{ apk_set {{
  module_metadata {{ name: "base" delivery_type: INSTALL_TIME }}
  {descriptions}
}} }}
'''
    schema = android / 'build/soong/cmd/extract_apks/bundle_proto'
    encoded = subprocess.check_output([
        'protoc', '-I', schema, '--encode=android.bundle.BuildApksResult', schema / 'commands.proto',
    ], input=toc.encode())
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        path = Path(temp) / output.name
        with ZipFile(path, 'w') as archive:
            archive.writestr('toc.pb', encoded)
            for entry, apk in apks.items():
                archive.write(apk, entry)
        path.replace(output)
    print(f'{output} · {len(apks)} APKs · signer SHA-256 {signer}')


def package_stock(args):
    path = Path('emui12/camera')
    names = [f'{split}-master.apk' for split in sorted(SPLITS)]
    verify_prepared(PREPARED, [str(path / name) for name in ['base-master.apk', *names]])
    source = PREPARED / path
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        directory = Path(tmp)
        base = directory / 'base.apk'
        tools = args.tools.resolve()
        key = args.keystore.resolve()
        password = f'file:{args.password_file.resolve()}'
        build(source / 'base-master.apk', base, key, args.password_file.resolve(), tools=tools,
              smali=args.android_source / 'prebuilts/extract-tools/common/smali',
              framework=args.framework_res.resolve())
        aligned = directory / 'aligned.apk'
        for name in names:
            subprocess.run([tools / 'zipalign', '-p', '-f', '4', source / name, aligned], check=True)
            subprocess.run([tools / 'apksigner', 'sign', '--ks', key, '--ks-pass', password,
                            '--v4-signing-enabled', 'false', '--out', directory / name, aligned], check=True)
        package(base, directory, args.android_source, tools, args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path, nargs='?', help='Patched and locally signed Huawei Camera base APK')
    parser.add_argument('splits', type=Path, nargs='?', help='Directory of the 23 splits signed with the same key')
    parser.add_argument('--android-source', type=Path, default=ANDROID)
    parser.add_argument('--tools', type=Path, default=TOOLS)
    parser.add_argument('--output', type=Path, default=CAMERA_SET)
    parser.add_argument('--from-stock', action='store_true', help='Patch and sign the verified EMUI 12 APKs locally')
    parser.add_argument('--keystore', type=Path)
    parser.add_argument('--password-file', type=Path)
    parser.add_argument('--framework-res', type=Path)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if not args.output.is_relative_to(ROOT / 'work'):
        parser.error('Keep the camera APK set below work/')
    if args.from_stock:
        if args.base or args.splits or not (args.keystore and args.password_file and args.framework_res):
            parser.error('--from-stock requires --keystore, --password-file and --framework-res')
        package_stock(args)
    else:
        if not (args.base and args.splits):
            parser.error('Provide the base APK and splits directory, or use --from-stock')
        package(args.base, args.splits, args.android_source, args.tools, args.output)


if __name__ == '__main__':
    main()
