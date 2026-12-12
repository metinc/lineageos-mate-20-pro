#!/usr/bin/env python3
"""Prepare a pinned vendor/handoff pair for the device-tested DSS baseline."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from check_image import Ext4
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT / 'work/ack-country-integration-v1'
OUT = ROOT / 'work/ack-display-integration-v1'
BASE_SHA = '5e902a3c4098ef835adb9adb74a3368d5cc039d02792a78c811b51206972727c'
CPIO_SHA = 'bf9852ee123e3cc258bfb8929b50262fff3fff043b98729a8e90018c6c8448d2'
OLD_COMPOSER = '269d23ba321904db9e781c396e539c8024aa12ad8b12df5a30f6beb33c16c545'
NEW_COMPOSER = 'd55f5731cc7b72704d65290d7e06d995eb1a2193b80d7fec52457b7418b81f24'
OLD_PROP = 'da6061b4f27143b2b67cd8d330d9e741ab6c8f93829406d4763a978bad11f22f'
COMPOSER = '/bin/hw/android.hardware.composer.hwc3-service.drm'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def quote(value):
    value = str(value)
    if any(x in value for x in ('"', '\n', '\r')):
        raise ValueError('Unsafe debugfs path')
    return '"' + value + '"'


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise SystemExit('Unexpected integration anchor: ' + old)
    return text.replace(old, new)


def main():
    base = PARENT / 'vendor-country.img'
    binary = ROOT / 'work/display-reliability/composer-patched'
    cpio = PARENT / 'country-handoff.cpio'
    if sha(base) != BASE_SHA or sha(binary) != NEW_COMPOSER or sha(cpio) != CPIO_SHA:
        raise SystemExit('Input identity mismatch')
    if OUT.exists():
        raise SystemExit('Refusing to overwrite display integration inputs')
    if shutil.disk_usage(ROOT).free < 3 * 1024**3:
        raise SystemExit('At least 3 GiB free required')
    OUT.mkdir(mode=0o700)
    old = Ext4(base, OUT)
    if hashlib.sha256(old.read(COMPOSER)).hexdigest() != OLD_COMPOSER:
        raise SystemExit('Unexpected original composer')
    props = old.read('/build.prop')
    if hashlib.sha256(props).hexdigest() != OLD_PROP or b'vendor.hwc.drm.lya_release_sync=' in props:
        raise SystemExit('Unexpected original properties')
    props += b'\n# DSS client-target read dependency\nvendor.hwc.drm.lya_release_sync=1\n'
    prop_path = OUT / 'vendor-build.prop'
    prop_path.write_bytes(props)
    new_prop = sha(prop_path)
    image = OUT / 'vendor-display-v1.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(base), str(image)], check=True)
    commands = []
    metadata = {}
    for target, source in ((COMPOSER, binary), ('/build.prop', prop_path)):
        st = old.stat(target)
        if not st or st['type'] != 'regular':
            raise SystemExit('Unexpected original type')
        raw = old.command('stat ' + quote(target)).stdout.decode()
        ids = re.search(r'User:\s*(\d+)\s+Group:\s*(\d+)', raw)
        if not ids:
            raise SystemExit('Cannot read inode ownership')
        label = OUT / (source.name + '.selinux')
        old.command('ea_get -f ' + quote(label) + ' ' + quote(target) + ' security.selinux')
        if not label.read_bytes().endswith(b':s0\0'):
            raise SystemExit('Unexpected SELinux label')
        commands += ['rm ' + quote(target), 'write ' + quote(source) + ' ' + quote(target),
                     'set_inode_field ' + quote(target) + ' mode 0' + format(0o100000 | st['mode'], 'o'),
                     'set_inode_field ' + quote(target) + ' uid ' + ids[1],
                     'set_inode_field ' + quote(target) + ' gid ' + ids[2],
                     'ea_set -f ' + quote(label) + ' ' + quote(target) + ' security.selinux']
        metadata[target] = (source, st['mode'], ids.groups(), label)
    command_file = OUT / 'vendor-debugfs.cmd'
    command_file.write_text('\n'.join(commands) + '\n')
    p = subprocess.run(['debugfs', '-w', '-f', str(command_file), str(image)], text=True, capture_output=True, check=True)
    log = p.stdout + p.stderr
    (OUT / 'vendor-debugfs.log').write_text(log)
    if any(x in log for x in ("Couldn't", 'File not found', 'No space left', 'while writing')):
        raise SystemExit('debugfs failed')
    new = Ext4(image, OUT)
    for target, (source, mode, ids, label) in metadata.items():
        if hashlib.sha256(new.read(target)).hexdigest() != sha(source) or new.stat(target)['mode'] != mode:
            raise SystemExit('Replacement content/mode mismatch')
        raw = new.command('stat ' + quote(target)).stdout.decode()
        if re.search(r'User:\s*(\d+)\s+Group:\s*(\d+)', raw).groups() != ids:
            raise SystemExit('Replacement ownership mismatch')
        check = OUT / (source.name + '.check-label')
        new.command('ea_get -f ' + quote(check) + ' ' + quote(target) + ' security.selinux')
        if check.read_bytes() != label.read_bytes():
            raise SystemExit('Replacement SELinux mismatch')
    check = subprocess.run(['e2fsck', '-fn', str(image)], text=True, capture_output=True)
    (OUT / 'vendor-e2fsck.log').write_text(check.stdout + check.stderr)
    if check.returncode:
        raise SystemExit('Vendor filesystem check failed')
    staged = OUT / 'runtime'
    shutil.copytree(PARENT / 'runtime', staged)
    header = staged / 'android-handoff.h'
    text = replace(header.read_text(), OLD_COMPOSER, NEW_COMPOSER)
    text = replace(text, OLD_PROP, new_prop)
    header.write_text(replace(text, '/unencrypted/lya-ack/vendor.img', '/unencrypted/lya-ack/vendor-display-v1.img', 2))
    mounts = replace((PARENT / 'prepare-mounts-country.sh').read_text(), OLD_COMPOSER, NEW_COMPOSER)
    mounts = replace(mounts, OLD_PROP, new_prop)
    mounts = replace(mounts, '/unencrypted/lya-ack/vendor.img', '/unencrypted/lya-ack/vendor-display-v1.img')
    (OUT / 'prepare-mounts-display.sh').write_text(mounts)
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT / 'runtime-build'
    init, _, commands, _ = runtime.compile_runtime(False)
    before = read_archive(cpio.read_bytes())
    if before['sbin/lya-usb-init'][1] != (PARENT / 'runtime-build/init').read_bytes():
        raise SystemExit('Parent runtime differs from cpio')
    after = dict(before)
    mode, _, major, minor = before['sbin/lya-usb-init']
    after['sbin/lya-usb-init'] = (mode, init.read_bytes(), major, minor)
    payload = runtime.archive([(name, *entry) for name, entry in after.items()])
    if read_archive(payload) != after or [n for n in before if before[n] != after[n]] != ['sbin/lya-usb-init']:
        raise SystemExit('Unexpected cpio changes')
    output = OUT / 'display-handoff.cpio'
    output.write_bytes(payload)
    manifest = {'status': 'host_prepared_not_staged_or_booted', 'base_vendor_sha256': BASE_SHA,
                'parent_cpio_sha256': CPIO_SHA, 'vendor_sha256': sha(image),
                'cpio_sha256': sha(output), 'composer_sha256': NEW_COMPOSER,
                'vendor_properties_sha256': new_prop,
                'prepare_mounts_sha256': sha(OUT / 'prepare-mounts-display.sh'),
                'compile_commands': commands}
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('DISPLAY_INTEGRATION_PREPARED', manifest['vendor_sha256'], manifest['cpio_sha256'])


if __name__ == '__main__':
    main()
