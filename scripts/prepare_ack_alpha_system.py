#!/usr/bin/env python3
"""Derive quiet alpha system variants from the verified LYA standalone build."""
import argparse
import hashlib
import json
import mmap
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from ack_standalone_partition_data import PARTITIONS
from check_image import Ext4, apk_identity, debug_quote, image_info
from package_ack_huawei_camera import CAMERA_INSTALL, CAMERA_SET, camera_apks
from prepare_ack_radio_vendor import read_label


BASE_SHA256 = '1d13560f66d12f1994f60b8dbabd9c2222a711778988b7cf27ce568fac6c2966'
ADB_KEY = '/system/product/etc/security/adb_keys'
TRACING_PROPERTY = b'persist.traced.enable='
PRODUCT = '/system/product'
PRODUCT_BUILD_PROP = f'{PRODUCT}/etc/build.prop'
SYSTEM_EXT = '/system/system_ext'
GAPPS_APKS = {
    'com.google.android.gms': f'{PRODUCT}/priv-app/LyaGmsCore/PrebuiltGmsCoreVic.apk',
    'com.android.vending': f'{PRODUCT}/priv-app/Phonesky/Phonesky.apk',
    'com.google.android.gsf': f'{SYSTEM_EXT}/priv-app/GoogleServicesFramework/GoogleServicesFramework.apk',
}
GAPPS_ENTRIES = (
    *(f'{PRODUCT}/app/{app}' for app in (
        'GoogleCalendarSyncAdapter', 'GoogleContactsSyncAdapter', 'PrebuiltExchange3Google',
        'SpeechServicesByGoogle', 'talkback',
    )),
    *(f'{PRODUCT}/priv-app/{app}' for app in (
        'AndroidAutoStub', 'FamilyLinkParentalControls', 'GooglePartnerSetup', 'GoogleRestore',
        'LyaGmsCore', 'Phonesky', 'Velvet', 'Wellbeing',
    )),
    *(f'{SYSTEM_EXT}/priv-app/{app}' for app in (
        'GoogleFeedback', 'GoogleServicesFramework', 'SetupWizard',
    )),
    *(f'{PRODUCT}/overlay/{name}.apk' for name in (
        'GmsOverlay', 'GmsSettingsOverlay', 'GmsSettingsProviderOverlay', 'GmsSetupWizardOverlay',
    )),
    f'{PRODUCT}/framework/com.google.android.dialer.support.jar',
    *(f'{PRODUCT}/framework/oat/{abi}/com.google.android.dialer.support.{ext}'
      for abi in ('arm', 'arm64') for ext in ('odex', 'vdex')),
    f'{PRODUCT}/lib/libjni_latinimegoogle.so',
    f'{PRODUCT}/lib64/libjni_latinimegoogle.so',
    *(f'{PRODUCT}/etc/{name}' for name in (
        'default-permissions/default-permissions-google.xml',
        'default-permissions/default-permissions-mtg.xml',
        'init/gapps.rc',
        'permissions/com.google.android.dialer.support.xml',
        'permissions/privapp-permissions-google-product.xml',
        'permissions/privapp-permissions-mtg.xml',
        'permissions/privapp_allowlist_com.google.android.gmssystem.xml',
        'security/fsverity/gms_fsverity_cert.der',
        'sysconfig/d2d_cable_migration_feature.xml',
        'sysconfig/google-hiddenapi-package-allowlist.xml',
        'sysconfig/google.xml',
        'sysconfig/preinstalled_packages_com.google.android.gmssystem.xml',
        'sysconfig/sysconfig-mtg.xml',
        'sysconfig/wellbeing.xml',
    )),
    f'{SYSTEM_EXT}/etc/permissions/privapp-permissions-google-system_ext.xml',
)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def remove_tree(filesystem, path):
    inode = filesystem.stat(path)
    if inode is None:
        raise ValueError(f'Expected the pinned image entry {path}')
    if inode['type'] == 'directory':
        for item in filesystem.listdir(path):
            yield from remove_tree(filesystem, item['path'])
        yield 'rmdir ' + debug_quote(path)
    else:
        yield 'rm ' + debug_quote(path)


def replace_file(filesystem, path, content, scratch, *, mode=0o644):
    label = scratch / 'label'
    if label.exists():
        label.unlink()
    expected_label = read_label(filesystem, path, label)
    target = debug_quote(path)
    payload = scratch / 'replacement'
    payload.write_bytes(content)
    subprocess.run(['debugfs', '-w', '-f', '-', filesystem.image], input='\n'.join((
        f'rm {target}',
        f'write {debug_quote(str(payload))} {target}',
        f'set_inode_field {target} mode 0100{mode:03o}',
        f'set_inode_field {target} uid 0',
        f'set_inode_field {target} gid 0',
        f'ea_set -f {debug_quote(str(label))} {target} security.selinux',
        '',
    )), text=True, capture_output=True, check=True)
    label.unlink()
    updated = Ext4(filesystem.image, scratch)
    if (updated.read(path) != content or updated.stat(path)['mode'] != mode or
            read_label(updated, path, label) != expected_label):
        raise ValueError(f'File or metadata readback failed at {path}')


def install_camera(filesystem, scratch):
    target = '/' + CAMERA_INSTALL
    if filesystem.stat(target) is not None:
        raise ValueError(f'Huawei Camera already exists at {target}')
    label = scratch / 'camera.label'
    expected_label = read_label(filesystem, '/system/app', label)
    commands = [f'mkdir {target}', f'set_inode_field {target} mode 040755',
                f'set_inode_field {target} uid 0', f'set_inode_field {target} gid 0',
                f'ea_set -f {debug_quote(str(label))} {target} security.selinux']
    hashes = {}
    with ZipFile(CAMERA_SET) as archive:
        for entry, name in camera_apks(archive):
            apk = Path(archive.extract(entry, scratch))
            path = f'{target}/{name}'
            commands.extend([
                f'write {debug_quote(str(apk))} {path}',
                f'set_inode_field {path} mode 0100644',
                f'set_inode_field {path} uid 0', f'set_inode_field {path} gid 0',
                f'ea_set -f {debug_quote(str(label))} {path} security.selinux',
            ])
            hashes[name] = sha(apk)
    subprocess.run(['debugfs', '-w', '-f', '-', filesystem.image],
                   input='\n'.join(commands) + '\n', text=True, capture_output=True, check=True)
    return hashes, expected_label.hex()


def verify_camera(filesystem, scratch, camera):
    target = '/' + CAMERA_INSTALL
    expected = camera['apks']
    paths = {Path(item['path']).name: item['path'] for item in filesystem.listdir(target)}
    if paths.keys() != expected.keys():
        raise ValueError('Huawei Camera APK inventory differs from the alpha manifest')
    with tempfile.TemporaryDirectory(dir=scratch) as temporary:
        temporary = Path(temporary)
        for path, mode in [(target, 0o755), *((path, 0o644) for path in paths.values())]:
            info = filesystem.stat(path)
            label = temporary / 'selinux'
            if (info['mode'], read_label(filesystem, path, label).hex()) != (
                    mode, camera['selinux_label']):
                raise ValueError(f'Incorrect Huawei Camera metadata at {path}')
            label.unlink()
        for name, path in paths.items():
            apk = filesystem.dump(path, temporary / name)
            if sha(apk) != expected[name]:
                raise ValueError(f'Huawei Camera APK readback differs at {path}')
            apk.unlink()


def verify_image(image, scratch, *, gapps=False, quiet_tracing=True, camera=None):
    if image_info(image)['format'] != 'raw_ext4' or image.stat().st_size != PARTITIONS['system'][1]:
        raise ValueError('System image does not fit the tested LYA partition')
    subprocess.run(['e2fsck', '-fn', image], check=True, stdout=subprocess.DEVNULL)
    filesystem = Ext4(image, scratch)
    if camera is not None:
        verify_camera(filesystem, scratch, camera)
    for path in GAPPS_ENTRIES:
        if (filesystem.stat(path) is not None) != gapps:
            raise ValueError(f'Google Apps content does not match the selected variant at {path}')
    if gapps:
        with tempfile.TemporaryDirectory(dir=scratch) as temp:
            for package, path in GAPPS_APKS.items():
                apk = filesystem.dump(path, Path(temp) / Path(path).name)
                identity = apk_identity(apk)
                if identity['package'] != package or not identity['has_dex']:
                    raise ValueError(f'Incorrect Google Apps payload at {path}')
    if filesystem.read(ADB_KEY) != b'':
        raise ValueError('System image has a preauthorized ADB key')
    properties = filesystem.read(PRODUCT_BUILD_PROP).splitlines()
    tracing = [line for line in properties if line.startswith(TRACING_PROPERTY)]
    expected_tracing = [TRACING_PROPERTY + b'0'] if quiet_tracing else []
    if tracing != expected_tracing:
        raise ValueError('Perfetto default differs from the alpha preparation manifest')
    if not filesystem.stat(f'{SYSTEM_EXT}/priv-app/LineageSetupWizard/LineageSetupWizard.apk'):
        raise ValueError('LineageOS setup wizard is missing')
    platform = filesystem.read('/system/etc/init/hw/init.lya-ack-platform.rc')
    if b'mount f2fs /dev/block/sdd67 /data ' not in platform:
        raise ValueError('The full-userdata mount is missing')


def prepare(base, output, *, gapps=False):
    if sha(base) != BASE_SHA256:
        raise ValueError('Expected the verified full-storage standalone system image')
    if not CAMERA_SET.is_file():
        raise FileNotFoundError('Prepare the local camera APK set with scripts/package_ack_huawei_camera.py')
    with tempfile.TemporaryDirectory(prefix='.lya-alpha-', dir=output.parent) as temp:
        scratch = Path(temp)
        working = scratch / 'working.img'
        subprocess.run(['cp', '--reflink=auto', '--sparse=always', base, working], check=True)
        filesystem = Ext4(working, scratch)
        original_key = filesystem.read(ADB_KEY).split()[0]
        removed = () if gapps else GAPPS_ENTRIES
        if removed:
            edits = '\n'.join(cmd for path in removed for cmd in remove_tree(filesystem, path)) + '\n'
            subprocess.run(['debugfs', '-w', '-f', '-', working], input=edits,
                           text=True, capture_output=True, check=True)
        replace_file(filesystem, ADB_KEY, b'', scratch)
        # Android loads the product properties after its system defaults.
        properties = filesystem.read(PRODUCT_BUILD_PROP)
        if any(line.startswith(TRACING_PROPERTY) for line in properties.splitlines()):
            raise ValueError('The pinned product already specifies a Perfetto default')
        mode = filesystem.stat(PRODUCT_BUILD_PROP)['mode']
        replace_file(filesystem, PRODUCT_BUILD_PROP,
                     properties.rstrip(b'\n') + b'\n' + TRACING_PROPERTY + b'0\n', scratch, mode=mode)
        hashes, label = install_camera(filesystem, scratch)
        camera = {'apks': hashes, 'selinux_label': label}
        # e2image copies the blocks still in use. The removed APK and key data
        # must not survive as unallocated blocks in a distributed image.
        clean = scratch / 'system.img'
        subprocess.run(['e2image', '-rap', working, clean], check=True)
        with clean.open('r+b') as stream:
            stream.truncate(base.stat().st_size)
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if data.find(original_key) != -1:
                    raise ValueError('Previous ADB key bytes survived filesystem sanitization')
        verify_image(clean, scratch, gapps=gapps, camera=camera)
        output.hardlink_to(clean)
    return {'base_sha256': BASE_SHA256, 'system_sha256': sha(output),
            'system_bytes': output.stat().st_size, 'removed_entries': list(removed),
            'gapps': gapps, 'huawei_camera': camera,
            'preauthorized_adb_key': False, 'perfetto_enabled_by_default': False,
            'hardware_boot_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--gapps', action='store_true', help='Keep the verified bundled Google Apps for local use')
    args = parser.parse_args()
    output = args.output.resolve()
    report = output.with_suffix('.json')
    if output.suffix != '.img' or output.exists() or report.exists():
        parser.error('Choose a new .img output with no existing .json manifest')
    output.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output.parent).free < 2 * args.base.stat().st_size:
        parser.error('The output filesystem needs room for two system images')
    report.write_text(json.dumps(prepare(args.base.resolve(), output, gapps=args.gapps), indent=2) + '\n')
    print(output)


if __name__ == '__main__':
    main()
