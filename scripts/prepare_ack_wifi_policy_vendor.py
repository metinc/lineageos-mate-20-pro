#!/usr/bin/env python3
"""Prepare a private WLAN vendor image with the freshly built graphics policy.

This only changes a copy on the host. It does not stage or flash the phone.
"""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor.img'
POLICY = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor/etc/selinux'
OUT = ROOT / 'work/lya-wifi-private-build/policy-v44'
LOG = ROOT / 'work/lya-wifi-private-build/v44-policy-build.log'
EXIT = ROOT / 'work/lya-wifi-private-build/v44-policy-build.exit'
BASE_SHA = 'f2f63b379da6fb427533f138682c542db41e59a92ab80aec2fae2c5d56d11b77'
FILES = ('vendor_sepolicy.cil', 'precompiled_sepolicy')
HASHES = ('precompiled_sepolicy.plat_sepolicy_and_mapping.sha256',
          'precompiled_sepolicy.product_sepolicy_and_mapping.sha256',
          'precompiled_sepolicy.system_ext_sepolicy_and_mapping.sha256')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(*args):
    result = subprocess.run([str(x) for x in args], capture_output=True, text=True, check=True)
    return result.stdout + result.stderr


def main():
    if OUT.exists():
        raise SystemExit('Preserve the existing policy-v44 candidate')
    if (not EXIT.is_file() or EXIT.read_text().strip() != '0' or
            'target Prebuilt: precompiled_sepolicy' not in LOG.read_text(errors='replace')):
        raise SystemExit('The policy build has not finished successfully')
    if sha(BASE) != BASE_SHA or shutil.disk_usage(ROOT).free < 3 * 1024**3:
        raise SystemExit('Unexpected base image or insufficient free space')
    OUT.mkdir(mode=0o700)
    old = Ext4(BASE, OUT)
    for name in HASHES:
        assert old.read('/etc/selinux/' + name) == (POLICY / name).read_bytes(), name
    assert old.read('/etc/selinux/vendor_file_contexts') == (POLICY / 'vendor_file_contexts').read_bytes()
    cil = (POLICY / FILES[0]).read_text()
    # Soong emits the source set as an expanded versioned CIL attribute.
    rule = re.search(r'\(allow\s+(\S+)\s+sysfs_lya_drm_uevent\s+\(file\s+\(([^)]*)\)', cil)
    assert rule and {'read', 'open', 'getattr'} <= set(rule.group(2).split())
    members = re.search(r'\(typeattributeset\s+' + re.escape(rule.group(1)) + r'\s+([^\n]+)', cil)
    assert members and re.search(r'\bsystem_server(?:_\d+)?\b', members.group(1))
    image = OUT / 'vendor.img'
    run('cp', '--reflink=auto', '--sparse=always', BASE, image)
    commands = []
    for name in FILES:
        target = '/etc/selinux/' + name
        info = old.stat(target)
        assert info and info['type'] == 'regular'
        st = old.command('stat ' + debug_quote(target)).stdout.decode()
        assert re.search(r'User:\s+0\s+Group:\s+0\b', st), target
        label = OUT / (name + '.label')
        old.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(target) + ' security.selinux')
        assert label.read_bytes().endswith(b'\0')
        source = OUT / name
        shutil.copyfile(POLICY / name, source)
        commands.extend(('rm ' + debug_quote(target),
                         'write ' + debug_quote(str(source)) + ' ' + debug_quote(target),
                         'set_inode_field ' + debug_quote(target) + ' mode 0' + format(0o100000 | info['mode'], 'o'),
                         'set_inode_field ' + debug_quote(target) + ' uid 0',
                         'set_inode_field ' + debug_quote(target) + ' gid 0',
                         'ea_set -f ' + debug_quote(str(label)) + ' ' + debug_quote(target) + ' security.selinux'))
    batch = OUT / 'debugfs-commands'
    batch.write_text('\n'.join(commands) + '\n')
    output = run('debugfs', '-w', '-f', batch, image)
    (OUT / 'debugfs.log').write_text(output)
    assert not any(s in output for s in ("Couldn't", 'File not found', 'No space left', 'while writing'))
    new = Ext4(image, OUT)
    for name in FILES:
        target = '/etc/selinux/' + name
        assert new.read(target) == (OUT / name).read_bytes()
        assert new.stat(target)['mode'] == old.stat(target)['mode']
        label = OUT / (name + '.check-label')
        new.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(target) + ' security.selinux')
        assert label.read_bytes() == (OUT / (name + '.label')).read_bytes()
    (OUT / 'e2fsck.log').write_text(run('e2fsck', '-fn', image))
    report = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
              'vendor_sha256': sha(image), 'policy': {name: sha(OUT / name) for name in FILES},
              'limitations': ['Requires matching handoff checks and device validation.']}
    (OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print('WIFI_POLICY_VENDOR_PREPARED', report['vendor_sha256'])


if __name__ == '__main__':
    main()
