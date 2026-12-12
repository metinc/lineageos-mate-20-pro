#!/usr/bin/env python3
"""Build a locally signed Android 17 port of the archived LYA EMUI 12 camera."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build_ack_gnss_hal import ANDROID, OUT, ROOT

STOCK_SHA256 = '9ae24710e91203510bd9aa19caf95ff5e91ca00df853addc414fb31edfad11a8'
PATCH = ROOT / 'device/huawei/lya/ack/camera/huawei-app/emui12-photo.patch'
TOOLS = OUT / 'host/linux-x86/bin'
SMALI = ANDROID / 'prebuilts/extract-tools/common/smali'
FRAMEWORK = OUT / 'target/product/lya/system/framework/framework-res.apk'
DEX_NAMES = ('classes', 'classes2')


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def compile_interpolators(stock, apk, staging, tools, framework):
    # Compile standard PathInterpolators while retaining the stock resource IDs.
    resources = staging / 'path-interpolators'
    resources.mkdir()
    replacements = []
    tag = 'cubicBezierInterpolator'
    for name in apk.namelist():
        if not name.startswith(('res/anim/', 'res/interpolator/')) or not name.endswith('.xml'):
            continue
        data = apk.read(name)
        if tag.encode() not in data and tag.encode('utf-16le') not in data:
            continue
        xml = run(tools / 'aapt2', 'dump', 'xmltree', '--file', name, stock,
                  text=True, capture_output=True).stdout
        attrs = dict(re.findall(r':(fromXDelta|fromYDelta|toXDelta|toYDelta)\([^)]*\)=([^\s]+)', xml))
        if f'E: {tag} ' not in xml or len(attrs) != 4:
            raise ValueError(f'Unexpected Huawei interpolator layout in {name}')
        path = resources / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '<pathInterpolator xmlns:android="http://schemas.android.com/apk/res/android"\n'
            f'    android:controlX1="{float(attrs["fromXDelta"]):g}"\n'
            f'    android:controlY1="{float(attrs["fromYDelta"]):g}"\n'
            f'    android:controlX2="{float(attrs["toXDelta"]):g}"\n'
            f'    android:controlY2="{float(attrs["toYDelta"]):g}"/>\n'
        )
        replacements.append(name)
    if len(replacements) != 4:
        raise ValueError('Expected four EMUI-specific animation resources')
    manifest = resources / 'AndroidManifest.xml'
    manifest.write_text('<manifest package="com.huawei.camera.interpolators"/>\n')
    compiled = resources / 'compiled.zip'
    linked = resources / 'linked.apk'
    run(tools / 'aapt2', 'compile', '--dir', resources / 'res', '-o', compiled)
    run(tools / 'aapt2', 'link', '--no-auto-version', '--min-sdk-version', '28',
        '-I', framework, '--manifest', manifest, '-o', linked, compiled)
    with ZipFile(linked) as compiled_apk:
        for name in replacements:
            compiled_apk.extract(name, staging)
    return replacements


def build(stock, output, keystore, password_file, *, tools=TOOLS, smali=SMALI, framework=FRAMEWORK):
    if hashlib.sha256(stock.read_bytes()).hexdigest() != STOCK_SHA256:
        raise ValueError('Expected the checksum-pinned EMUI 12 HwCamera2 base-master.apk')
    if not output.is_relative_to(ROOT / 'work'):
        raise ValueError('Keep the patched APK under the ignored work directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)
        dex_files = [f'{name}.dex' for name in DEX_NAMES]
        with ZipFile(stock) as apk:
            for name, dex in zip(DEX_NAMES, dex_files, strict=True):
                apk.extract(dex, staging)
                run('java', '-jar', smali / 'baksmali.jar', 'disassemble', '-j', '24',
                    staging / dex, '-o', staging / name)
            animations = compile_interpolators(stock, apk, staging, tools, framework)
        run('patch', '--batch', '--fuzz=0', '-p1', '-i', PATCH, cwd=staging)
        for name, dex in zip(DEX_NAMES, dex_files, strict=True):
            run('java', '-jar', smali / 'smali.jar', 'assemble', '-j', '24',
                '-o', staging / dex, staging / name)
        unsigned = staging / 'unsigned.apk'
        aligned = staging / 'aligned.apk'
        signed = staging / 'signed.apk'
        shutil.copyfile(stock, unsigned)
        run('zip', '-q', '-0', unsigned, *dex_files, cwd=staging)
        run('zip', '-q', unsigned, *animations, cwd=staging)
        run(tools / 'zipalign', '-p', '-f', '4', unsigned, aligned)
        run(tools / 'apksigner', 'sign', '--ks', keystore, '--ks-pass', f'file:{password_file}',
            '--v4-signing-enabled', 'false', '--out', signed, aligned)
        run(tools / 'apksigner', 'verify', signed)
        signed.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_base_apk', type=Path)
    parser.add_argument('output_apk', type=Path)
    parser.add_argument('--keystore', type=Path, required=True)
    parser.add_argument('--password-file', type=Path, required=True)
    parser.add_argument('--tools', type=Path, default=TOOLS)
    parser.add_argument('--smali', type=Path, default=SMALI)
    parser.add_argument('--framework-res', type=Path, default=FRAMEWORK)
    args = parser.parse_args()
    build(args.stock_base_apk.resolve(), args.output_apk.resolve(),
          args.keystore.resolve(), args.password_file.resolve(),
          tools=args.tools.resolve(), smali=args.smali.resolve(), framework=args.framework_res.resolve())


if __name__ == '__main__':
    main()
