#!/usr/bin/env python3
"""Build and stage the Huawei Camera inputs from verified local EMUI files."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

from package_ack_huawei_camera import CAMERA_SET, SPLITS
from prepare_ack_huawei_camera import PATCH
from prepare_lya_stock import PREPARED, ROOT, verify_prepared
from stage_ack_camera_prebuilts import FIRMWARE
from stage_ack_trustedcore_prebuilts import sha, write


SCRIPTS = ROOT / 'scripts'
CAMERA_WORK = CAMERA_SET.parent.parent
TUNING = ROOT / 'work/generated-stock/camera'


def camera_key():
    legacy = (CAMERA_WORK / 'local-key.p12', CAMERA_WORK / 'local-key.pass')
    if any(path.exists() for path in legacy):
        if not all(path.is_file() for path in legacy):
            raise ValueError('The existing local Camera signing key is incomplete')
        return legacy
    directory = CAMERA_WORK / 'signing'
    key, password = directory / 'camera.p12', directory / 'password'
    if not directory.exists():
        with TemporaryDirectory(dir=CAMERA_WORK) as temp:
            pending = Path(temp) / 'signing'
            pending.mkdir(mode=0o700)
            secret = pending / password.name
            secret.write_text(secrets.token_urlsafe(32) + '\n')
            subprocess.run(['keytool', '-genkeypair', '-alias', 'camera', '-keyalg', 'RSA',
                            '-keysize', '2048', '-validity', '36500', '-dname', 'CN=LYA Local Camera',
                            '-storetype', 'PKCS12', '-keystore', pending / key.name,
                            '-storepass:file', secret, '-keypass:file', secret], check=True)
            pending.rename(directory)
    if not key.is_file() or not password.is_file():
        raise ValueError('The local Camera signing key is incomplete')
    return key, password


def run(script, *args):
    subprocess.run([sys.executable, SCRIPTS / script, *args], check=True)


def prepare_tuning(android, output, tools, temp):
    if all((TUNING / name).is_file() and sha(TUNING / name) == digest
           for name, (_, digest) in FIRMWARE.items() if name != 'isp_firmware.bin'):
        return
    product = output / 'target/product/lya'
    runtime = product / 'apex/com.android.runtime'
    if not (runtime / 'bin/linker64').is_file():
        apex = product / 'system/apex/com.android.runtime.apex'
        if not apex.is_file():
            compressed = apex.with_suffix('.capex')
            apex = temp / apex.name
            subprocess.run([tools / 'deapexer', 'decompress', '--input', compressed,
                            '--output', apex], check=True)
        runtime = temp / 'runtime'
        subprocess.run([tools / 'deapexer', '--debugfs_path', tools / 'debugfs_static',
                        '--fsckerofs_path', tools / 'fsck.erofs', 'extract', apex, runtime],
                       check=True)
    run('prepare_lya_camera_tuning.py', '--clang',
        android / 'prebuilts/clang/host/linux-x86/clang-r596125/bin/clang',
        '--sysroot', output / 'soong/ndk/sysroot', '--soong-out', output / 'soong',
        '--runtime-apex', runtime, '--system-lib64', product / 'system/lib64')


def prepare_app(android, tools, temp):
    key, password = camera_key()
    framework = android / 'prebuilts/sdk/current/public/android.jar'
    stock = PREPARED / 'emui12/camera'
    inputs = [key, PATCH, framework, stock / 'base-master.apk',
              *(stock / f'{split}-master.apk' for split in sorted(SPLITS)),
              *(SCRIPTS / name for name in ('package_ack_huawei_camera.py', 'prepare_ack_huawei_camera.py'))]
    provenance = CAMERA_SET.with_suffix('.json')
    digests = {str(path): sha(path) for path in inputs}
    if provenance.is_file() and CAMERA_SET.is_file():
        expected = {'inputs': digests, 'apk_set_sha256': sha(CAMERA_SET)}
        if json.loads(provenance.read_text()) == expected:
            return
    run('package_ack_huawei_camera.py', '--from-stock', '--android-source', android,
        '--tools', tools, '--framework-res', framework, '--keystore', key,
        '--password-file', password)
    write(provenance, json.dumps({'inputs': digests, 'apk_set_sha256': sha(CAMERA_SET)},
                                 indent=2) + '\n', temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--android-source', type=Path, required=True)
    parser.add_argument('--android-out', type=Path, required=True, help='Android bootstrap build output')
    args = parser.parse_args()
    os.umask(0o077)
    verify_prepared(PREPARED)
    android = args.android_source.resolve()
    output = args.android_out.resolve()
    tools = output / 'host/linux-x86/bin'
    CAMERA_WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CAMERA_WORK) as tmp:
        temp = Path(tmp)
        prepare_tuning(android, output, tools, temp)
        prepare_app(android, tools, temp)
    run('stage_ack_camera_prebuilts.py', '--android-dir', android)


if __name__ == '__main__':
    main()
