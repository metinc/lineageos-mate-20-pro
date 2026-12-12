#!/usr/bin/env python3
"""Build a host-independent supervisor from a matched Android 17 handoff."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess

from ack_rmi_hwlock import replace_once
import ack_standalone_partition_data as partitions
from check_image import Ext4, debug_quote
import prepare_ack_alpha_system as alpha
import prepare_ack_usb_initramfs as runtime
from prepare_ack_usb_startup_initramfs import read_archive


ROOT = Path(__file__).resolve().parents[1]
WATCHDOG = 'sbin/lya-android-return-watchdog'
SUPERVISOR = 'sbin/lya-usb-init'
SYSTEM = 's-standalone.img'
ARCHIVE = 'standalone-handoff.cpio'
MANIFEST = 'standalone-manifest.json'
BOOTLOG_RC = '/system/etc/init/init.lya-ack-bootlog.rc'
USB_RC = '/system/etc/init/init.lya-ack-usb.rc'


def remove_lines(text, *lines):
    for line in lines:
        text = replace_once(text, line + '\n', '')
    return text


def permit_charger_boot(source):
    init = source / 'init.cpp'
    text = replace_once(init.read_text(), 'gadget_write("configs/c.1/MaxPower", "100")',
                        'gadget_write("configs/c.1/MaxPower", "500")')
    anchor = '                if (!(t % 100)) log_message("waiting for expected UDC, no controller writes from PID1");\n'
    init.write_text(replace_once(text, anchor, '''                // Give a data source time to create its UDC. A wall charger or
                // an unplugged boot has none, but can still start Android.
                if (found == 0 && t == 20 &&
                    !access("/proc/device-tree/usb2-dwc3/hisilicon,bc12-source-managed", F_OK))
                    try_standalone_boot(child);
''' + anchor))

    header = source / 'android-handoff.h'
    header.write_text(replace_once(header.read_text(), '    if (gadget_write("UDC", "\\n")) {\n',
        '    if (!handoff_read_equals("/sys/kernel/config/usb_gadget/lya_ack/UDC", "") &&\n'
        '        gadget_write("UDC", "\\n")) {\n'))


def edit_runtime(source):
    header = source / 'android-handoff.h'
    text = header.read_text()
    start = text.index('static pid_t handoff_start_watchdog()')
    end = text.index('static bool handoff_release_diagnostic_gadget()', start)
    text = text[:start] + text[end:]
    text = remove_lines(
        text, '    if (!handoff_request()) return;',
        '        {"/dev/sdd40", LYA_REFERENCE_KERNEL_SHA},',
        '        {"/dev/sdd42", LYA_REFERENCE_RAMDISK_SHA},',
        '        {"/sbin/lya-android-return-watchdog", LYA_RETURN_WATCHDOG_SHA},',
        '    pid_t watchdog=handoff_start_watchdog();',
        '    if (watchdog<0) return;',
        '        kill(watchdog,SIGKILL);',
        '    // No block writes occur here. The authenticated caller must restore first.',
        '    // Never exit PID1; the reference kernel is already installed for a restart.',
    )
    text = text.replace(' // The already armed watchdog restores the reference route.', '')
    text = text.replace(' // Armed watchdog returns to the verified reference.', '')
    text = text.replace(' // Armed return watchdog retains the reference route.', '')
    header.write_text(text.replace('reference verified; exec first-stage init',
                                   'standalone boot; exec first-stage init'))

    header = source / 'gpu-diagnostic-arm.h'
    text = header.read_text()
    start = text.index('static pid_t lya_gpu_diagnostic_watchdog')
    end = text.index('#ifdef LYA_GPU_ANDROID_HANDOFF', start)
    text = text[:start] + text[end:]
    start = text.index('    int status = 0;')
    end = text.index('        !handoff_read_equals', start)
    text = text[:start] + '    if (' + text[end:].lstrip()
    header.write_text(text.split('static void maybe_lya_gpu_diagnostic_arm()', 1)[0])

    header = source / 'android-rebind.h'
    text = header.read_text()
    start = text.index('#include "android-uevent-probe.h"')
    header.write_text(text[:start] + '''#include "gpu-diagnostic-arm.h"
#include "standalone-boot.h"
static int supervise_binding(pid_t child, const char* expected, RebindState* state) {
    try_standalone_boot(child);
    return baseline_supervise_binding(child, expected, state);
}
''')
    # Standalone boot takes its mode from the flashed archive, with no request file.
    header = source / 'android-handoff.h'
    text = header.read_text()
    start = text.index('static bool handoff_request(')
    end = text.index('#include <poll.h>', start)
    header.write_text(text[:start] + text[end:])
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/android-init/standalone-boot.h',
                    source / 'standalone-boot.h')
    permit_charger_boot(source)


def quiet_system(original, out, source, partition_data=False):
    image = out / SYSTEM
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', original, image], check=True)
    filesystem = Ext4(image, out)
    ids = source / 'android-handoff-ids.h'
    hashes = ids.read_text()
    prefix = '/system/etc/init/'
    names = ('init.lya-ack-bootlog.rc', 'init.lya-ack-usb.rc')
    edits = []
    expected = {}
    targets = [prefix + name for name in names]
    if partition_data:
        targets.append(partitions.PLATFORM_RC)
    for target in targets:
        name = Path(target).name
        data = filesystem.read(target)
        if target == partitions.PLATFORM_RC:
            text = partitions.platform_rc(data.decode())
        else:
            text = remove_lines(data.decode(), '    start lya_ack_bootlog')
            if name == names[0]:
                text = remove_lines(text, 'on early-fs && property:ro.boot.init_rc=/system/etc/init/hw/init.lya-ack.rc')
            else:
                text = remove_lines(text, '    # Keep daemon errors visible while this early action waits for FunctionFS.')
        payload = out / name
        payload.write_text(text)
        label = out / (name + '.label')
        path = debug_quote(target)
        filesystem.command('ea_get -f ' + debug_quote(str(label)) + ' ' + path + ' security.selinux')
        label_bytes = label.read_bytes()
        hashes = replace_once(hashes, runtime.digest(data), runtime.digest(payload.read_bytes()))
        edits += [
            'rm ' + path,
            'write ' + debug_quote(str(payload)) + ' ' + path,
            'set_inode_field ' + path + ' mode 0100644',
            'set_inode_field ' + path + ' uid 0',
            'set_inode_field ' + path + ' gid 0',
            'ea_set -f ' + debug_quote(str(label)) + ' ' + path + ' security.selinux',
        ]
        expected[target] = (payload.read_bytes(), label, label_bytes)
    script = out / 'debugfs.edits'
    script.write_text('\n'.join(edits) + '\n')
    subprocess.run(['debugfs', '-w', '-f', script, image], check=True)
    updated = Ext4(image, out)
    for target, (data, label, label_bytes) in expected.items():
        if updated.read(target) != data or updated.stat(target)['mode'] != 0o644:
            raise ValueError(f'Android init edit did not stick in {target}')
        label.unlink()
        updated.command('ea_get -f ' + debug_quote(str(label)) + ' ' +
                        debug_quote(target) + ' security.selinux')
        if label.read_bytes() != label_bytes:
            raise ValueError(f'Android init label changed in {target}')
    install_startup_rc(image, out)
    ids.write_text(hashes)
    set_system_name(source, original.name)
    return image


def set_system_name(source, original_name):
    header = source / 'android-handoff.h'
    text = header.read_text()
    if original_name not in text:
        raise ValueError('Handoff does not select the original system image')
    header.write_text(text.replace(original_name, SYSTEM))


def install_startup_rc(image, out):
    template = ROOT / 'scripts/templates/init.lya-standalone.rc'
    filesystem = Ext4(image, out)
    target = '/system/etc/init/' + template.name
    if filesystem.stat(target) is not None:
        raise ValueError(f'Standalone init file already exists in {image}')
    label = out / 'standalone-init.label'
    filesystem.command('ea_get -f ' + debug_quote(str(label)) +
                       ' "/system/etc/init/init.lya-ack-bootlog.rc" security.selinux')
    expected_label = label.read_bytes()
    path = debug_quote(target)
    script = out / 'standalone-init.edits'
    script.write_text('\n'.join([
        'write ' + debug_quote(str(template)) + ' ' + path,
        'set_inode_field ' + path + ' mode 0100644',
        'set_inode_field ' + path + ' uid 0',
        'set_inode_field ' + path + ' gid 0',
        'ea_set -f ' + debug_quote(str(label)) + ' ' + path + ' security.selinux',
    ]) + '\n')
    subprocess.run(['debugfs', '-w', '-f', script, image], check=True)
    updated = Ext4(image, out)
    label.unlink()
    updated.command('ea_get -f ' + debug_quote(str(label)) + ' ' + path + ' security.selinux')
    if updated.read(target) != template.read_bytes() or label.read_bytes() != expected_label:
        raise ValueError('Standalone init file readback differs')
    subprocess.run(['e2fsck', '-fn', image], check=True)


def personalize_alpha(original, clean, out, source, key):
    report = json.loads(clean.with_suffix('.json').read_text())
    if report['base_sha256'] != alpha.BASE_SHA256 or report['system_sha256'] != file_hash(clean):
        raise ValueError('Alpha system does not match its release preparation manifest')
    alpha.verify_image(clean, out, gapps=report.get('gapps', False),
                       quiet_tracing=not report.get('perfetto_enabled_by_default', True),
                       camera=report.get('huawei_camera'))
    image = out / SYSTEM
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', clean, image], check=True)
    filesystem = Ext4(image, out)
    alpha.replace_file(filesystem, alpha.ADB_KEY, key, out)
    (out / 'replacement').unlink()
    (out / 'label').unlink()
    previous = Ext4(original, out)
    ids = source / 'android-handoff-ids.h'
    text = ids.read_text()
    for path in (BOOTLOG_RC, USB_RC, partitions.PLATFORM_RC, alpha.ADB_KEY):
        text = replace_once(text, runtime.digest(previous.read(path)), runtime.digest(filesystem.read(path)))
    ids.write_text(text)
    set_system_name(source, original.name)
    subprocess.run(['e2fsck', '-fn', image], check=True)


def partition_images(text):
    images = []
    for pattern in (r'v-kbase-[0-9a-f]+\.img', r'radio-t-[0-9a-f]+\.img'):
        name, = set(re.findall(pattern, text))
        images.append(name)
    return images


def mount_setup(paired, replacement, partition_data=False):
    text = paired.read_text()
    if replacement:
        text = text.replace(replacement.name, SYSTEM)
    omitted = [
        row for row in text.splitlines()
        if row.startswith('[ "$(tb sha256sum /dev/sdd') and
        any(row.startswith(f'[ "$(tb sha256sum /dev/sdd{part})') for part in (40, 42))
    ]
    if len(omitted) != 2:
        raise ValueError('Expected the paired stock kernel and ramdisk checks')
    text = remove_lines(text, *omitted)
    if partition_data:
        text = partitions.mount_setup(text, SYSTEM, *partition_images(text))
    # Use the generated matched mount checks and paths. PID1 handles hardware
    # readiness and opens the GPU gate before allowing userdata writes.
    setup = (ROOT / 'scripts/templates/ack-standalone-setup.sh').read_text()
    checks = [
        (name, (ROOT / 'scripts' / name).read_bytes())
        for name in ('ack_display_backlight_prepare.sh', 'ack_usb_system_pm_test_prepare.sh')
    ]
    files = {'sbin/lya-standalone-setup': setup.encode(),
             'sbin/lya-standalone-mounts': text.encode()}
    files.update({f'sbin/{name}': contents for name, contents in checks})
    return files


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save_manifest(paired, archive, image, partition_data=False, key=None):
    report = {
        'parent': str(paired.relative_to(ROOT)),
        'parent_sha256': file_hash(paired),
        'archive_sha256': file_hash(archive),
        'quiet_system_sha256': file_hash(image) if image else None,
        'partition_data': partition_data,
    }
    if key is not None:
        report['alpha_adb_key_sha256'] = runtime.digest(key)
    archive.with_name(MANIFEST).write_text(json.dumps(report, indent=2) + '\n')


def verify_standalone_handoff(archive):
    report = json.loads(archive.with_name(MANIFEST).read_text())
    paired = (ROOT / report['parent']).resolve()
    if not paired.is_relative_to(ROOT / 'work') or paired.name != 'art-handoff.cpio':
        raise ValueError('Standalone handoff requires a matched ART archive')
    if file_hash(archive) != report['archive_sha256'] or file_hash(paired) != report['parent_sha256']:
        raise ValueError('Standalone handoff manifest does not match the archives')
    old = read_archive(paired.read_bytes())
    new = read_archive(archive.read_bytes())
    original = None
    if report['quiet_system_sha256']:
        if file_hash(archive.with_name(SYSTEM)) != report['quiet_system_sha256']:
            raise ValueError('Quiet system image does not match the archive manifest')
        metadata = json.loads(paired.with_name('manifest.json').read_text())
        name, = (name for name in metadata['files'] if name.endswith('.img'))
        original = paired.with_name(name)
    if new[SUPERVISOR][1] == old[SUPERVISOR][1]:
        raise ValueError('Standalone handoff still contains the original supervisor')
    mode, _, major, minor = old[SUPERVISOR]
    old[SUPERVISOR] = mode, (archive.parent / 'build/init').read_bytes(), major, minor
    if 'alpha_adb_key_sha256' in report:
        if not original or not report['partition_data']:
            raise ValueError('Personalized ADB requires the matched partition system image')
        key = Ext4(archive.with_name(SYSTEM), archive.parent).read(alpha.ADB_KEY)
        mode, _, major, minor = old['adb_keys']
        if not key.strip() or runtime.digest(key) != report['alpha_adb_key_sha256']:
            raise ValueError('Personalized ADB key differs from the paired manifest')
        old['adb_keys'] = mode, key, major, minor
    del old[WATCHDOG]
    for name, content in mount_setup(paired.with_name('mounts.sh'), original,
                                     report.get('partition_data', False)).items():
        old[name] = stat.S_IFREG | 0o700, content, 0, 0
    if new != old:
        raise ValueError('Standalone archive contains an unexpected handoff change')
    return paired


def rebuild_charger_supervisor(installed, out):
    verify_standalone_handoff(installed)
    report = json.loads(installed.with_name(MANIFEST).read_text())
    if not report['partition_data'] or not report['quiet_system_sha256']:
        raise ValueError('Expected an installed full-storage standalone system')
    out.mkdir(mode=0o700, parents=True)
    source = out / 'runtime'
    shutil.copytree(installed.parent / 'runtime', source)
    runtime.RUNTIME = source
    runtime.WORKDIR = out / 'build'
    permit_charger_boot(source)
    binary, _, _, _ = runtime.compile_runtime()
    entries = read_archive(installed.read_bytes())
    mode, _, major, minor = entries[SUPERVISOR]
    entries[SUPERVISOR] = mode, binary.read_bytes(), major, minor
    result = out / ARCHIVE
    result.write_bytes(runtime.archive([(name, *record) for name, record in entries.items()]))
    # Share the already verified image. This rebuild writes only the CPIO.
    (out / SYSTEM).hardlink_to(installed.with_name(SYSTEM))
    report['archive_sha256'] = file_hash(result)
    (out / MANIFEST).write_text(json.dumps(report, indent=2) + '\n')
    verify_standalone_handoff(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paired_handoff', type=Path, help='Matched art-handoff.cpio')
    parser.add_argument('output', type=Path, help='New directory under work/')
    parser.add_argument('--quiet-system', action='store_true',
                        help='Generate the matched system image with boot logging off')
    parser.add_argument('--partition-data', action='store_true',
                        help='Use GPT system, vendor, product and full userdata partitions')
    parser.add_argument('--alpha-system', type=Path, help='Verified key-free alpha system image')
    parser.add_argument('--adb-pubkey', type=Path, help='Recipient-owned Android ADB .pub file')
    parser.add_argument('--charger-supervisor', action='store_true',
                        help='Rebuild the supervisor of an existing standalone archive for charger boot')
    args = parser.parse_args()
    if args.partition_data and not args.quiet_system:
        parser.error('--partition-data requires --quiet-system')
    if (bool(args.alpha_system) != bool(args.adb_pubkey) or
            (args.alpha_system and not args.partition_data)):
        parser.error('Alpha boot requires --quiet-system --partition-data --alpha-system and --adb-pubkey')
    paired = args.paired_handoff.resolve()
    out = args.output.resolve()
    if not paired.is_relative_to(ROOT / 'work') or not out.is_relative_to(ROOT / 'work'):
        parser.error('handoff and output must be under work/')
    if args.charger_supervisor:
        if args.quiet_system or args.partition_data or args.alpha_system or args.adb_pubkey:
            parser.error('--charger-supervisor takes the existing standalone archive and a new output directory')
        print(rebuild_charger_supervisor(paired, out))
        return
    manifest = json.loads(paired.with_name('manifest.json').read_text())
    payload = paired.read_bytes()
    mounts = paired.with_name('mounts.sh')
    if (runtime.digest(payload) != manifest['files'][paired.name] or
            runtime.digest(mounts.read_bytes()) != manifest['files'][mounts.name]):
        raise ValueError('The handoff and mounts must match the ART image manifest')
    entries = read_archive(payload)
    if entries[SUPERVISOR][1] != (paired.parent / 'runtime-build/init').read_bytes():
        raise ValueError('The handoff does not contain its paired supervisor')
    key = None
    if args.adb_pubkey:
        key, _ = runtime.public_key(args.adb_pubkey)
        mode, _, major, minor = entries['adb_keys']
        entries['adb_keys'] = mode, key, major, minor
    out.mkdir(parents=True)
    source = out / 'runtime'
    shutil.copytree(paired.with_name('runtime'), source)
    edit_runtime(source)
    original = None
    if args.quiet_system:
        system_name, = (name for name in manifest['files'] if name.endswith('.img'))
        original = paired.with_name(system_name)
        if file_hash(original) != manifest['files'][system_name]:
            raise ValueError('Original system image differs from the paired manifest')
        if args.alpha_system:
            personalize_alpha(original, args.alpha_system.resolve(), out, source, key)
        else:
            quiet_system(original, out, source, args.partition_data)
    if args.partition_data:
        partitions.adapt_runtime(source, SYSTEM, *partition_images(mounts.read_text()))
    runtime.RUNTIME = source
    runtime.WORKDIR = out / 'build'
    binary, _, _, _ = runtime.compile_runtime()
    mode, _, major, minor = entries[SUPERVISOR]
    entries[SUPERVISOR] = mode, binary.read_bytes(), major, minor
    del entries[WATCHDOG]
    for name, content in mount_setup(mounts, original, args.partition_data).items():
        if name in entries:
            raise ValueError(f'Archive already contains {name}')
        entries[name] = stat.S_IFREG | 0o700, content, 0, 0
    result = out / ARCHIVE
    packed = runtime.archive([(name, *record) for name, record in entries.items()])
    if read_archive(packed) != entries:
        raise ValueError('Standalone archive readback differs')
    result.write_bytes(packed)
    save_manifest(paired, result, out / SYSTEM if original else None, args.partition_data, key)
    print(result)


if __name__ == '__main__':
    main()
