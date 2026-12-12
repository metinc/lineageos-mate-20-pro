#!/usr/bin/env python3
"""Prepare the thermal v4 image set with Android's MTP FunctionFS gadget."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from check_image import Ext4, debug_quote
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime
from start_android17 import ROOT, sha

PARENT = ROOT / 'work/ack-thermal-hal-integration-v4'
BASE = ROOT / 'work/ack-charging-system-v1/system.img'
SYSTEM_NAME = 'system-mtp-v1.img'
VENDOR_NAME = 'vendor-mtp-v1.img'
TARGET = '/system/etc/init/hw/init.usb.configfs.rc'
DEVICE_TARGET = '/mnt/lya-a17-system' + TARGET
GADGET = '/config/usb_gadget/g1'
HAL = ROOT / 'device/huawei/lya/ack/usb/hal'


def replace(text, before, after, *, count=1):
    if text.count(before) != count:
        raise ValueError(f'Unexpected source text for {before!r}')
    return text.replace(before, after)


def configfs_rc(original):
    text = replace(original, f'    write {GADGET}/UDC "none"\n',
                   f'    write {GADGET}/UDC "none"\n'
                   f'    write {GADGET}/idProduct 0x4ee7\n')
    for mode, pid in (('mtp', '0x4ee1'), ('mtp_adb', '0x4ee2')):
        line = f'    write {GADGET}/configs/b.1/strings/0x409/configuration "{mode}"'
        text = replace(text, line, f'    wait /dev/usb-ffs/mtp/ep3 1\n'
                       f'    write {GADGET}/idProduct {pid}\n{line}')
    text = replace(text, GADGET + '/functions/mtp.gs0', GADGET + '/functions/ffs.mtp', count=2)
    return text + '''
# Mount after the LYA early ADB setup, before UsbDeviceManager opens ep0.
on late-init && property:ro.boot.init_rc=/system/etc/init/hw/init.lya-ack.rc
    chmod 0775 /dev/usb-ffs
    mkdir /config/usb_gadget/g1/functions/ffs.mtp
    mkdir /dev/usb-ffs/mtp 0770 mtp mtp
    mount functionfs mtp /dev/usb-ffs/mtp noatime rmode=0770,fmode=0660,uid=1024,gid=1024,no_disconnect=1
'''


def build_hal(out):
    android = ROOT / 'work/android'
    tools = ROOT / 'work/out-vanilla'
    binder = android / 'frameworks/native/libs/binder/ndk'
    compiler = android / 'prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang++'
    api = android / 'hardware/interfaces/usb/aidl/aidl_api/android.hardware.usb/1'
    generated = out / 'generated'
    generated.mkdir()
    subprocess.run([
        tools / 'host/linux-x86/bin/aidl', '--lang=ndk', '--structured', '--stability=vintf',
        '--version=1', '--hash=' + (api / '.hash').read_text().strip(), '-I' + str(api),
        '-o' + str(generated), '-h' + str(generated), *sorted(api.rglob('*.aidl')),
    ], check=True)
    flags = [
        compiler, '--target=aarch64-linux-android35', '--sysroot=' + str(tools / 'soong/ndk/sysroot'),
        '-B' + str(ROOT / 'work/ack-mesa-host/crt64'), '-std=c++20', '-DBINDER_STABILITY_SUPPORT',
        '-D__ANDROID_VENDOR__', '-O2', '-Wall', '-Wextra', '-Werror',
        '-isystem' + str(compiler.parents[1] / 'include/c++/v1'), '-I' + str(generated),
        '-I' + str(android / 'system/core/libcutils/include'),
        *('-I' + str(binder / name) for name in ('include_cpp', 'include_ndk', 'include_platform')),
    ]
    sources = [*sorted(generated.rglob('*.cpp')), HAL / 'UsbPort.cpp']
    objects = [out / f'usb-{index}.o' for index in range(len(sources))]
    with ThreadPoolExecutor(max_workers=24) as pool:
        jobs = [pool.submit(subprocess.run, [*flags, '-c', src, '-o', obj], check=True)
                for src, obj in zip(sources, objects)]
        for job in jobs:
            job.result()
    binary = out / 'android.hardware.usb-service.lya'
    libraries = tools / 'target/product/lya/system/lib64'
    subprocess.run([*flags, *objects, '-L' + str(libraries), '-Wl,-rpath-link,' + str(libraries),
                    '-lbinder_ndk', '-lcutils', '-o', binary], check=True)
    return binary


def prepare_vendor(base, out, binary):
    original = Ext4(base, out)
    if b'hal_usb_default_exec' not in original.read('/etc/selinux/precompiled_sepolicy'):
        raise ValueError('USB port HAL domain is missing')
    vendor = out / VENDOR_NAME
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', base, vendor], check=True)
    contexts = out / 'vendor_file_contexts'
    contexts_path = '/etc/selinux/vendor_file_contexts'
    old_contexts = original.read(contexts_path)
    contexts.write_bytes(old_contexts +
                         b'\n/vendor/bin/hw/android\\.hardware\\.usb-service\\.lya u:object_r:hal_usb_default_exec:s0\n')
    context_label = out / 'vendor_file_contexts.label'
    original.command(f'ea_get -f {debug_quote(str(context_label))} {contexts_path} security.selinux')
    files = {
        '/bin/hw/android.hardware.usb-service.lya': (binary, 0o755, 'hal_usb_default_exec'),
        '/etc/init/usb-lya.rc': (HAL / 'usb-lya.rc', 0o644, 'vendor_configs_file'),
        '/etc/vintf/manifest/usb-lya.xml': (HAL / 'usb-lya.xml', 0o644, 'vendor_configs_file'),
        contexts_path: (contexts, 0o644, None),
    }
    commands = [f'rm {contexts_path}']
    for path, (source, mode, label_type) in files.items():
        if label_type:
            if original.stat(path) is not None:
                raise ValueError(f'Unexpected existing vendor path {path}')
            label = out / (source.name + '.label')
            label.write_bytes(f'u:object_r:{label_type}:s0\0'.encode())
        else:
            label = context_label
        commands.extend([
            f'write {debug_quote(str(source))} {path}',
            f'set_inode_field {path} mode {0o100000 | mode:07o}',
            f'set_inode_field {path} uid 0',
            f'set_inode_field {path} gid 0',
            f'ea_set -f {debug_quote(str(label))} {path} security.selinux',
        ])
    batch = out / 'vendor-patch.cmd'
    batch.write_text('\n'.join(commands) + '\n')
    with (out / 'vendor-debugfs.log').open('w') as log:
        subprocess.run(['debugfs', '-w', '-f', batch, vendor], stdout=log, stderr=subprocess.STDOUT, check=True)
    changed = Ext4(vendor, out)
    label_check = out / 'vendor-label-check'
    for path, (source, mode, label_type) in files.items():
        label = out / (source.name + '.label') if label_type else context_label
        changed.command(f'ea_get -f {debug_quote(str(label_check))} {path} security.selinux')
        if (changed.read(path) != source.read_bytes() or changed.stat(path)['mode'] != mode
                or label_check.read_bytes() != label.read_bytes()):
            raise ValueError(f'Vendor readback failed at {path}')
    with (out / 'vendor-e2fsck.log').open('w') as log:
        subprocess.run(['e2fsck', '-fn', vendor], stdout=log, stderr=subprocess.STDOUT, check=True)
    checks = {'/mnt/lya-a17-vendor' + path: sha(source)
              for path, (source, _, label_type) in files.items() if label_type}
    return vendor, checks, hashlib.sha256(old_contexts).hexdigest(), sha(contexts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New output directory under work/')
    out = parser.parse_args().output.resolve()
    if not out.is_relative_to(ROOT / 'work') or out.exists():
        parser.error('Select a new output directory under work/')
    parent_path = PARENT / 'manifest.json'
    parent = json.loads(parent_path.read_text())
    staged = json.loads((ROOT / 'reports/ack-thermal-hal-staged-v4.json').read_text())
    if sha(parent_path) != staged['manifest_sha256']:
        raise ValueError('Thermal v4 manifest identity mismatch')
    cpio = ROOT / parent['handoff_path']
    mounts = ROOT / parent['mounts_path']
    vendor_base = ROOT / parent['vendor_path']
    for path, key in ((BASE, 'system_sha256'), (cpio, 'handoff_sha256'),
                      (mounts, 'mounts_sha256'), (vendor_base, 'vendor_sha256')):
        if sha(path) != parent[key]:
            raise ValueError(f'Parent image set mismatch at {path}')
    if shutil.disk_usage(out.parent).free < 5 * 1024**3:
        raise ValueError('Insufficient local space for the system image')

    out.mkdir(mode=0o700)
    vendor, vendor_checks, old_contexts, new_contexts = prepare_vendor(vendor_base, out, build_hal(out))
    original = Ext4(BASE, out)
    rc = out / 'init.usb.configfs.rc'
    rc.write_text(configfs_rc(original.read(TARGET).decode()))
    label = out / 'init.usb.configfs.rc.label'
    original.command(f'ea_get -f {debug_quote(str(label))} {TARGET} security.selinux')
    image = out / SYSTEM_NAME
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', BASE, image], check=True)
    batch = out / 'patch.cmd'
    batch.write_text(f'''rm {TARGET}
write {debug_quote(str(rc))} {TARGET}
set_inode_field {TARGET} mode 0100644
set_inode_field {TARGET} uid 0
set_inode_field {TARGET} gid 0
ea_set -f {debug_quote(str(label))} {TARGET} security.selinux
''')
    with (out / 'debugfs.log').open('w') as log:
        subprocess.run(['debugfs', '-w', '-f', batch, image], stdout=log, stderr=subprocess.STDOUT, check=True)
    changed = Ext4(image, out)
    label_check = out / 'label-check'
    changed.command(f'ea_get -f {debug_quote(str(label_check))} {TARGET} security.selinux')
    if (changed.read(TARGET) != rc.read_bytes() or label_check.read_bytes() != label.read_bytes()
            or changed.stat(TARGET)['mode'] != 0o644 or image.stat().st_size != BASE.stat().st_size):
        raise ValueError('System image readback failed')
    with (out / 'e2fsck.log').open('w') as log:
        subprocess.run(['e2fsck', '-fn', image], stdout=log, stderr=subprocess.STDOUT, check=True)

    staged_runtime = out / 'runtime'
    shutil.copytree(PARENT / 'runtime', staged_runtime)
    header = staged_runtime / 'android-handoff.h'
    body = replace(header.read_text(), '/unencrypted/lya-ack/system.img',
                   '/unencrypted/lya-ack/' + SYSTEM_NAME, count=4)
    body = replace(body, parent['vendor_name'], VENDOR_NAME, count=2)
    body = replace(body, old_contexts, new_contexts)
    checks = 'static bool handoff_graphics_images() {\n    const struct { const char *path, *sha; } checks[] = {\n'
    body = replace(body, checks, checks + ''.join(f'        {{"{path}", "{digest}"}},\n'
                                                 for path, digest in vendor_checks.items()))
    rc_digest = sha(rc)
    marker = '        {"/mnt/lya-a17-system/system/etc/init/init.lya-ack-usb.rc", LYA_ANDROID_USB_RC_SHA},\n'
    header.write_text(replace(body, marker, marker + f'        {{"{DEVICE_TARGET}", "{rc_digest}"}},\n'))
    runtime.RUNTIME = staged_runtime
    runtime.WORKDIR = out / 'runtime-build'
    binary, _, _, _ = runtime.compile_runtime(False)
    entries = read_archive(cpio.read_bytes())
    mode, previous, major, minor = entries['sbin/lya-usb-init']
    if previous != (PARENT / 'runtime-build/init').read_bytes():
        raise ValueError('Parent CPIO does not contain the matched handoff binary')
    entries['sbin/lya-usb-init'] = (mode, binary.read_bytes(), major, minor)
    handoff = out / 'mtp-handoff.cpio'
    handoff.write_bytes(runtime.archive([(name, *entry) for name, entry in entries.items()]))
    if read_archive(handoff.read_bytes()) != entries:
        raise ValueError('MTP handoff archive readback failed')

    mount_script = out / 'prepare-mounts-mtp.sh'
    script = replace(mounts.read_text(), '/unencrypted/lya-ack/system.img',
                     '/unencrypted/lya-ack/' + SYSTEM_NAME)
    script = replace(script, parent['vendor_name'], VENDOR_NAME)
    script = replace(script, old_contexts, new_contexts)
    anchor = 'file="$stage/unencrypted/lya-ack/userdata.img"'
    checks = vendor_checks | {DEVICE_TARGET: rc_digest}
    check = ''.join(f'[ "$(tb sha256sum {path})" = "{digest}  {path}" ]\n' for path, digest in checks.items())
    mount_script.write_text(replace(script, anchor, check + anchor))
    manifest = {
        'system_name': SYSTEM_NAME,
        'system_sha256': sha(image),
        'system_bytes': image.stat().st_size,
        'base_system_sha256': parent['system_sha256'],
        'base_handoff_sha256': parent['handoff_sha256'],
        'base_mounts_sha256': parent['mounts_sha256'],
        'base_vendor_sha256': parent['vendor_sha256'],
        'vendor_name': VENDOR_NAME,
        'vendor_sha256': sha(vendor),
        'vendor_bytes': vendor.stat().st_size,
        'handoff_sha256': sha(handoff),
        'mounts_sha256': sha(mount_script),
        'configfs_rc_sha256': rc_digest,
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
