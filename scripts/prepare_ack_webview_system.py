#!/usr/bin/env python3
"""Create a diagnostic system image with the sandboxed-memfd libcutils fix."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/ack-client-fence-diagnostic-system/system.img'
LIB = ROOT / 'work/android/out/gapps/soong/.intermediates/system/core/libcutils/libcutils/android_arm_armv8-a_shared/libcutils.so'
OUT = ROOT / 'work/ack-webview-system-v1'
BASE_SHA = '29b7df04fc46d9fb04665eda0dc32ed27bf55bc1992393267927e1bd3f3845f2'
OLD_LIB_SHA = 'e1bc6377c1c688607a35ec0ccb4ea1662d6ad78f467279ed0d29a39662e42f94'
NEW_LIB_SHA = 'bd2494a489f8814d736aa481020cefc579dd850998a4fa225afb7730daf048c8'
TARGET = '/system/lib/libcutils.so'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(*args):
    return subprocess.run([str(x) for x in args], check=True, text=True,
                          capture_output=True).stdout


def main():
    if OUT.exists():
        raise SystemExit('Refusing to replace existing diagnostic image')
    if sha(BASE) != BASE_SHA or sha(LIB) != NEW_LIB_SHA:
        raise SystemExit('Unexpected base image or library; rebuild and review inputs')
    OUT.mkdir(mode=0o700, parents=True)
    old = Ext4(BASE, OUT)
    assert hashlib.sha256(old.read(TARGET)).hexdigest() == OLD_LIB_SHA
    info = old.stat(TARGET)
    assert info and info['type'] == 'regular'
    stat_text = old.command('stat ' + debug_quote(TARGET)).stdout.decode()
    assert re.search(r'User:\s+0\s+Group:\s+0\b', stat_text)
    label = OUT / 'label'
    old.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(TARGET) + ' security.selinux')
    assert label.read_bytes() == b'u:object_r:system_lib_file:s0\x00'
    image = OUT / 'system.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(image)], check=True)
    commands = [
        'rm ' + debug_quote(TARGET),
        'write ' + debug_quote(str(LIB)) + ' ' + debug_quote(TARGET),
        'set_inode_field ' + debug_quote(TARGET) + ' mode 0' + format(0o100000 | info['mode'], 'o'),
        'set_inode_field ' + debug_quote(TARGET) + ' uid 0',
        'set_inode_field ' + debug_quote(TARGET) + ' gid 0',
        'ea_set -f ' + debug_quote(str(label)) + ' ' + debug_quote(TARGET) + ' security.selinux',
    ]
    batch = OUT / 'debugfs-commands'
    batch.write_text('\n'.join(commands) + '\n')
    output = run('debugfs', '-w', '-f', batch, image)
    (OUT / 'debugfs.log').write_text(output)
    assert not any(s in output for s in ("Couldn't", 'File not found', 'No space left', 'while writing'))
    fs = Ext4(image, OUT)
    assert hashlib.sha256(fs.read(TARGET)).hexdigest() == NEW_LIB_SHA
    assert fs.stat(TARGET)['mode'] == info['mode']
    checked = OUT / 'label-check'
    fs.command('ea_get -f ' + debug_quote(str(checked)) + ' ' + debug_quote(TARGET) + ' security.selinux')
    assert checked.read_bytes() == label.read_bytes()
    subprocess.run(['e2fsck', '-fn', str(image)], stdout=(OUT / 'e2fsck.log').open('w'),
                   stderr=subprocess.STDOUT, check=True)
    report = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
              'image_sha256': sha(image), 'bytes': image.stat().st_size,
              'old_lib_sha256': OLD_LIB_SHA, 'new_lib_sha256': NEW_LIB_SHA,
              'limitations': ['Diagnostics only; WebView sandbox compatibility remains to be tested on device.']}
    (OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print('WEBVIEW_SYSTEM_PREPARED', report['image_sha256'])


if __name__ == '__main__':
    main()
