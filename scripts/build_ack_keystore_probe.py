#!/usr/bin/env python3
"""Build the temporary Android Keystore acceptance probe outside the firmware."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / 'work/android'
SOURCES = ROOT / 'scripts/tests/ack-keystore'
TOOLS = ANDROID / 'out/lya-signed-user/host/linux-x86/bin'
SDK = ANDROID / 'prebuilts/sdk/37.0/public/android.jar'
JDK = ANDROID / 'prebuilts/jdk/jdk21/linux-x86'
TEST_KEY = ANDROID / 'build/make/target/product/security/testkey'


def build(output, pie_import_order=False):
    if not output.is_relative_to(ROOT / 'work') or output.exists():
        raise ValueError('Choose a new probe APK under the ignored work directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, JAVA_HOME=str(JDK), PATH=f"{JDK / 'bin'}:{os.environ['PATH']}")
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        classes = stage / 'classes'
        classes.mkdir()
        subprocess.run([JDK / 'bin/javac', '--release', '11', '-cp', SDK, '-d', classes,
                        SOURCES / 'KeystoreCheck.java'], check=True, env=env)
        subprocess.run([TOOLS / 'd8', '--lib', SDK, '--min-api', '28', '--output', stage,
                        classes / 'org/lya/trustedcore/probe/KeystoreCheck.class'], check=True, env=env)
        manifest = SOURCES / 'AndroidManifest.xml'
        if pie_import_order:
            # Pie permits its legacy Keystore methods for apps targeting the prior API level.
            tree = ElementTree.parse(manifest)
            tree.find('uses-sdk').set('{http://schemas.android.com/apk/res/android}targetSdkVersion', '27')
            manifest = stage / 'AndroidManifest.xml'
            tree.write(manifest, encoding='utf-8', xml_declaration=True)
        unsigned = stage / 'unsigned.apk'
        subprocess.run([TOOLS / 'aapt2', 'link', '-I', SDK, '--manifest',
                        manifest, '-o', unsigned], check=True, env=env)
        with ZipFile(unsigned, 'a') as apk:
            apk.write(stage / 'classes.dex', 'classes.dex')
        signed = stage / 'probe.apk'
        subprocess.run([TOOLS / 'apksigner', 'sign', '--key', TEST_KEY.with_suffix('.pk8'),
                        '--cert', TEST_KEY.with_suffix('.x509.pem'), '--v4-signing-enabled', 'false',
                        '--out', signed, unsigned], check=True, env=env)
        subprocess.run([TOOLS / 'apksigner', 'verify', signed], check=True, env=env)
        signed.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_apk', type=Path)
    parser.add_argument('--pie-import-order', action='store_true',
                        help='Target the Android 9 legacy Keystore compatibility interface')
    args = parser.parse_args()
    build(args.output_apk.resolve(), args.pie_import_order)
    print(args.output_apk)


if __name__ == '__main__':
    main()
