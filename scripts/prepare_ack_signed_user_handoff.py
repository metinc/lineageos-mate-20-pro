#!/usr/bin/env python3
"""Pair the standalone LYA supervisor with unmodified signed user images."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import ack_standalone_partition_data as partitions
import prepare_ack_standalone_handoff as standalone
import prepare_ack_usb_initramfs as runtime
from ack_modem_first_stage import build_first_stage
from ack_rmi_hwlock import replace_once
from ack_signed_gpu import (GPU_DRIVERS, R18_PAYLOADS, R18_RUNTIME, RENDERER, r18_hashes,
                            require_r18_display_profile, require_signed_gpu)
from check_image import Ext4
from prepare_ack_modem_nv_handoff import FIRST_STAGE, HOOK
from prepare_ack_recovery_runtime import elf_info
from prepare_ack_usb_startup_initramfs import read_archive
from sign_ack_user_target_files import (
    AUDIO_BROKER, AUDIO_PAYLOADS, BLUETOOTH_HAL, BLUETOOTH_PAYLOADS,
    CAMERA_HAL, CAMERA_PAYLOADS, GAPPS_PRODUCT,
    GNSS_HAL, GNSS_PAYLOADS, NFC_HAL, NFC_HCE_PAYLOADS, NFC_PAYLOADS,
    SENSORS_HAL, SENSORS_PAYLOADS, VANILLA_PRODUCT, VIBRATOR_HAL, VIBRATOR_PAYLOADS,
    WIFI_COUNTRY_OVERLAY, WIFI_STANDBY_ENTRY, WIFI_STANDBY_OVERLAY, WIFI_SUPPLICANT,
    require_audio, require_auth_provider_loaders,
    require_auth_provider_paths, require_bluetooth, require_camera, require_gnss, require_nfc, require_nfc_hce,
    require_sensors,
    require_user_build, require_vibrator, require_wifi, trustedcore_payloads,
)
from stage_ack_trustedcore_prebuilts import CLIENT_LINKS


ROOT = standalone.ROOT
FIRST_STAGE_ENTRY = 'sbin/lya-android-first-stage'
FSTAB_ENTRY = 'first_stage_ramdisk/fstab.lya'
TRUSTEDCORE_START = '/sys/module/lya_trustedcore/parameters/start_after_handoff'
IMAGE_NAMES = {name: f'{name}.img' for name in ('system', 'vendor', 'vbmeta')}
MANIFEST = 'signed-handoff-manifest.json'
OMITTED = ('adb_keys', 'system/bin/adbd', 'system/lib64/libadbd_auth.so',
           'system/lib64/libadbd_fs.so', standalone.WATCHDOG)
ROOT_ADB_KEY = 'ROOT/adb_keys'
ADB_KEY_LINK = b'/product/etc/security/adb_keys'
PRODUCT_ADB_KEYS = ('SYSTEM/product/etc/security/adb_keys', 'PRODUCT/etc/security/adb_keys')
SYSTEM_PM_RC = ROOT / 'device/huawei/lya_ack/init.lya-system-pm.rc'
SYSTEM_PM_ENTRY = f'SYSTEM/etc/init/{SYSTEM_PM_RC.name}'
SYSTEM_PM_SETUP = 'sbin/ack_signed_system_pm_prepare.sh'


def verify_adb_key_files(target):
    entries = set(target.namelist())
    if ROOT_ADB_KEY in entries:
        info = target.getinfo(ROOT_ADB_KEY)
        key = target.read(info)
        if stat.S_ISLNK(info.external_attr >> 16):
            if key != ADB_KEY_LINK:
                raise ValueError('Signed user target has an unexpected root ADB key link')
        elif key.strip():
            raise ValueError(f'Signed user target contains an ADB authorization key at {ROOT_ADB_KEY}')
    for path in PRODUCT_ADB_KEYS:
        if path in entries and target.read(path).strip():
            raise ValueError(f'Signed user target contains an ADB authorization key at {path}')


def copy_images(target, output):
    images = {name: output / filename for name, filename in IMAGE_NAMES.items()}
    for name, image in images.items():
        info = target.getinfo(f'IMAGES/{name}.img')
        if info.file_size != partitions.PARTITION_BYTES.get(name, 4096):
            raise ValueError(f'The signed {name} image does not fit its LYA partition')
        with target.open(info) as source, image.open('xb') as destination:
            shutil.copyfileobj(source, destination, length=1024**2)
    return images


def verify_avb(images, tool, system_key, vbmeta_key):
    # avbtool resolves the vendor descriptor to vendor.img next to vbmeta.img.
    with tempfile.TemporaryDirectory(dir=images['vbmeta'].parent) as temporary:
        chain_key = Path(temporary) / 'system.avbpubkey'
        subprocess.run([tool, 'extract_public_key', '--key', system_key, '--output', chain_key],
                       check=True)
        subprocess.run([tool, 'verify_image', '--image', images['vbmeta'], '--key', vbmeta_key,
                        '--expected_chain_partition', f'system:1:{chain_key}'], check=True)
        subprocess.run([tool, 'verify_image', '--image', images['system'], '--key', system_key],
                       check=True)


def verify_trustedcore_images(target, images):
    require_auth_provider_paths(target)
    require_auth_provider_loaders(target)
    system = Ext4(images['system'], images['system'].parent)
    vendor = Ext4(images['vendor'], images['vendor'].parent)
    storage = system.stat('/sec_storage')
    if not storage or storage['type'] != 'directory':
        raise ValueError('Signed system image lacks the TrustedCore mount point')
    for entry, destination in CLIENT_LINKS.items():
        partition, relative = entry.split('/', 1)
        path = f'/system/{relative}' if partition == 'SYSTEM' else f'/{relative}'
        packages = system.stat(path)
        if not packages or packages['type'] != 'symlink' or packages['link'] != destination:
            raise ValueError(f'Signed system image lacks the TrustedCore authorization link at {path}')

    required, _ = trustedcore_payloads()
    required.update(('SYSTEM/build.prop', 'SYSTEM/etc/fstab.lya'))
    verify_image_entries(target, system, vendor, required)


def verify_image_entries(target, system, vendor, required):
    for entry in sorted(required):
        partition, relative = entry.split('/', 1)
        if partition == 'SYSTEM':
            filesystem, path = system, f'/system/{relative}'
        else:
            filesystem, path = vendor, f'/{relative}'
        expected = target.getinfo(entry)
        if filesystem.read(path, limit=expected.file_size) != target.read(expected):
            raise ValueError(f'Signed image differs from the target archive at {entry}')


def write_entry(entries, name, data):
    mode, _, major, minor = entries[name]
    entries[name] = mode, data, major, minor


def adapt_runtime(source, original_names, hashes, first_stage, gpu_backend):
    standalone.edit_runtime(source)
    partitions.adapt_runtime(source, *original_names)
    gpu_guard = source / 'gpu-diagnostic-arm.h'
    text = gpu_guard.read_text().replace('#define LYA_KBASE_ANDROID_HANDOFF 1\n', '')
    if gpu_backend == 'kbase':
        text = '#define LYA_KBASE_ANDROID_HANDOFF 1\n' + text
    gpu_guard.write_text(text)
    header = source / 'android-handoff.h'
    text = header.read_text()
    vendor_sectors = partitions.PARTITION_BYTES['vendor'] // 512
    text = replace_once(text, '"/sys/class/block/loop1/size", "705640"',
                        f'"/sys/class/block/loop1/size", "{vendor_sectors}"')
    start = text.index('static bool handoff_graphics_images()')
    end = text.index('static void maybe_android_handoff', start)
    text = text[:start] + f'''static bool handoff_graphics_images() {{
    return handoff_hash("/dev/loop0", "{hashes['system']}") &&
           handoff_hash("/dev/loop1", "{hashes['vendor']}");
}}

''' + text[end:]
    text = re.sub(r'^        \{"/mnt/lya-a17-system/[^\n]+\n', '', text, flags=re.MULTILINE)
    text = standalone.remove_lines(text, '#include "radio-extension-handoff.h"',
                                   '        for (const auto& item : lya_radio::mounts) keep |= fd == item.fd;')
    start = text.index('    if (!lya_prepare_radio_extension())')
    gadget_check = '    if (!handoff_read_equals("/sys/kernel/config/usb_gadget'
    end = text.index(gadget_check, start)
    text = text[:start] + f'''    // The TrustedCore driver requires private NV before it can register.
    if (write_text("{TRUSTEDCORE_START}", "1\\n")) {{
        log_message("Android handoff rejected: TrustedCore startup");
        close(lya_modem::firmware_fd);
        for (const auto& tree : lya_modem::trees) close(tree.fd);
        return;
    }}
''' + text[end:]
    # TrustedCore starts on signed boots even when diagnostic adbd was never started.
    start = text.index(gadget_check, start)
    end = text.index('    // FirstStageMain covers /mnt', start)
    text = text[:start] + '    if (adbd >= 0) {\n' + ''.join(
        '    ' + line for line in text[start:end].splitlines(keepends=True)) + '    }\n' + text[end:]
    header.write_text(text)

    ids = source / 'android-handoff-ids.h'
    text = ids.read_text()
    for name, value in (('LYA_FIRST_STAGE_BYTES', str(first_stage.stat().st_size)),
                        ('LYA_FIRST_STAGE_SHA', f'"{standalone.file_hash(first_stage)}"')):
        text, count = re.subn(rf'(?m)^#define {name} .*$', f'#define {name} {value}', text)
        if count != 1:
            raise ValueError(f'Missing paired first-stage definition {name}')
    ids.write_text(text)

    init = source / 'init.cpp'
    anchor = '    if (!keys_valid() || lya_create_properties("/dev/__properties__") || lya_check_properties())'
    init.write_text(replace_once(init.read_text(), anchor, '''    // Signed user boot uses Android's own ADB authorization after handoff.
    try_standalone_boot(-1);
    idle("signed Android handoff failed");
''' + anchor))


def paired_entries(paired):
    mounts = paired.with_name('mounts.sh')
    manifest = json.loads(paired.with_name('manifest.json').read_text())
    if any(standalone.file_hash(path) != manifest['files'][path.name] for path in (paired, mounts)):
        raise ValueError('The ART ramdisk and mounts differ from their paired manifest')
    entries = read_archive(paired.read_bytes())
    if entries[standalone.SUPERVISOR][1] != (paired.parent / 'runtime-build/init').read_bytes():
        raise ValueError('The ART ramdisk does not contain its paired supervisor')
    for path in OMITTED:
        entries.pop(path, None)
    return entries, mounts, manifest


def add_mount_scripts(entries, mounts, gpu_backend, system_pm=False):
    scripts = standalone.mount_setup(mounts, None)
    setup = scripts['sbin/lya-standalone-setup'].decode()
    start = setup.index('for step in $(tb seq 1 45); do\n')
    ready = setup.index('/system/bin/sh /sbin/ack_display_backlight_prepare.sh', start)
    node_check = '    [ -c /dev/mali0 ]\n' if gpu_backend == 'kbase' else '''    for render in /sys/bus/platform/devices/e82c0000.gpu/drm/renderD*; do
        [ -c "/dev/dri/${render##*/}" ] && return 0
    done
    return 1
'''
    setup = setup[:start] + f'''gpu_ready() {{
    [ "$(tb readlink /sys/bus/platform/devices/e82c0000.gpu/driver)" = ../../../bus/platform/drivers/{GPU_DRIVERS[gpu_backend]} ] || return 1
    [ "$(tb readlink /sys/bus/platform/devices/e8650000.boot-display/driver)" = ../../../bus/platform/drivers/lya-boot-display ] || return 1
{node_check}}}
for step in $(tb seq 1 45); do
    if gpu_ready; then
        break
    fi
    tb sleep 1
done
gpu_ready

''' + setup[ready:]
    diagnostic_pm = '/system/bin/sh /sbin/ack_usb_system_pm_test_prepare.sh "$boot" automatic'
    if system_pm:
        setup = replace_once(setup, diagnostic_pm, f'/system/bin/sh /{SYSTEM_PM_SETUP}')
        scripts[SYSTEM_PM_SETUP] = (ROOT / 'scripts' / Path(SYSTEM_PM_SETUP).name).read_bytes()
    else:
        setup = standalone.remove_lines(setup, diagnostic_pm)
    scripts['sbin/lya-standalone-setup'] = setup.encode()
    del scripts['sbin/ack_usb_system_pm_test_prepare.sh']
    signed_mounts = (ROOT / 'scripts/templates/ack-signed-user-mounts.sh').read_text()
    for name in ('system', 'vendor'):
        signed_mounts = signed_mounts.replace(f'@{name.upper()}_BYTES@',
                                              str(partitions.PARTITION_BYTES[name]))
    scripts['sbin/lya-standalone-mounts'] = signed_mounts.encode()
    for name, data in scripts.items():
        if name in entries:
            raise ValueError(f'The ART ramdisk already contains {name}')
        entries[name] = stat.S_IFREG | 0o700, data, 0, 0


def reuse_first_stage(paired, entries, system_hash, previous_handoff, output):
    """Copy the first stage verified for the source system and matching mounts."""
    previous = json.loads(previous_handoff.with_name(MANIFEST).read_text())
    if (previous['product'] not in (VANILLA_PRODUCT, GAPPS_PRODUCT)
            or (ROOT / previous['parent']).resolve() != paired.resolve()
            or previous['parent_sha256'] != standalone.file_hash(paired)
            or previous['archive_sha256'] != standalone.file_hash(previous_handoff)
            or previous['images']['system.img'] != system_hash):
        raise ValueError('The previous handoff must match the ART parent and signed system image')
    old_entries = read_archive(previous_handoff.read_bytes())
    if old_entries[FSTAB_ENTRY] != entries[FSTAB_ENTRY]:
        raise ValueError('The previous handoff has different first-stage mounts')
    first = output / 'first-stage/init'
    first.parent.mkdir()
    first.write_bytes(old_entries[FIRST_STAGE_ENTRY][1])
    first.chmod(0o755)
    return first


def assemble_handoff(paired, output, entries, mounts, manifest, hashes, first, gpu_backend, *, system_pm=False):
    """Compile the supervisor for the final image hashes and a verified first stage."""
    if elf_info(first)['interpreter']:
        raise ValueError('The signed handoff requires a static first-stage init')
    write_entry(entries, FIRST_STAGE_ENTRY, first.read_bytes())

    source = output / 'runtime'
    shutil.copytree(paired.with_name('runtime'), source)
    system_name, = (name for name in manifest['files'] if name.endswith('.img'))
    adapt_runtime(source, (system_name, *standalone.partition_images(mounts.read_text())),
                  hashes, first, gpu_backend)
    runtime.RUNTIME = source
    runtime.WORKDIR = output / 'build'
    supervisor, _, _, _ = runtime.compile_runtime()
    write_entry(entries, standalone.SUPERVISOR, supervisor.read_bytes())

    add_mount_scripts(entries, mounts, gpu_backend, system_pm=system_pm)
    archive = output / standalone.ARCHIVE
    packed = runtime.archive([(name, *entry) for name, entry in entries.items()])
    if read_archive(packed) != entries:
        raise ValueError('Signed standalone ramdisk readback differs')
    archive.write_bytes(packed)
    return archive, hashes


def prepare(paired, output, images, fstab, *, previous_handoff=None, gpu_backend='panfrost', system_pm=False):
    if gpu_backend not in GPU_DRIVERS:
        raise ValueError(f'Unsupported LYA GPU backend: {gpu_backend}')
    entries, mounts, manifest = paired_entries(paired)
    if entries[FSTAB_ENTRY][1] != fstab:
        raise ValueError('The signed target and the ART ramdisk need matching first-stage mounts')
    hashes = {name: standalone.file_hash(path) for name, path in images.items()}

    if previous_handoff is None:
        spec = json.loads(FIRST_STAGE.read_text())
        first_input = ROOT / spec['binary']['path']
        if standalone.file_hash(first_input) != spec['binary']['sha256']:
            raise ValueError('The recorded first-stage base binary changed')
        first, _, _ = build_first_stage(ROOT / 'work/android', output / 'first-stage', HOOK.parent,
                                       spec, first_input.read_bytes())
    else:
        first = reuse_first_stage(paired, entries, hashes['system'], previous_handoff, output)
    return assemble_handoff(paired, output, entries, mounts, manifest, hashes, first, gpu_backend,
                            system_pm=system_pm)


def verify_signed_handoff(archive):
    report = json.loads(archive.with_name(MANIFEST).read_text())
    gpu_backend = report.get('gpu_backend', 'panfrost')
    if gpu_backend not in GPU_DRIVERS:
        raise ValueError(f'Unsupported signed GPU backend: {gpu_backend}')
    paired = (ROOT / report['parent']).resolve()
    if paired.name != 'art-handoff.cpio' or not paired.is_relative_to(ROOT / 'work'):
        raise ValueError('Signed user handoff requires a matched ART archive')
    if report['product'] not in (VANILLA_PRODUCT, GAPPS_PRODUCT):
        raise ValueError('Signed handoff product is not an LYA user release')
    if (standalone.file_hash(paired) != report['parent_sha256'] or
            standalone.file_hash(archive) != report['archive_sha256']):
        raise ValueError('Signed handoff archives differ from their manifest')
    hashes = report['images']
    if hashes.keys() != set(IMAGE_NAMES.values()):
        raise ValueError('Signed handoff requires the system, vendor and vbmeta images')
    for name, filename in IMAGE_NAMES.items():
        image = archive.with_name(filename)
        if (image.stat().st_size != partitions.PARTITION_BYTES.get(name, 4096) or
                standalone.file_hash(image) != hashes[filename]):
            raise ValueError(f'Signed handoff image differs from its manifest: {filename}')
    vendor = Ext4(archive.with_name('vendor.img'), archive.parent)
    optional_sensors = {sensor: markers for sensor, markers in
                        (('pressure', (b'airpress-bmp380\0',)),
                         ('magnetometer', (b'mag-ak09918\0',)),
                         ('step_events', (b'step-counter-iomcu\0', b'step-detector-iomcu\0',
                                          b'significant-motion-iomcu\0')))
                        if report.get(sensor) is True}
    if optional_sensors:
        sensor_hal = vendor.read('/' + SENSORS_HAL.removeprefix('VENDOR/'))
        for sensor, markers in optional_sensors.items():
            if not report.get('sensors') or not all(marker in sensor_hal for marker in markers):
                raise ValueError(f'Signed {sensor} trial requires the matched Sensors HAL')
    if gpu_backend == 'kbase':
        for path, digest in r18_hashes().items():
            contents = vendor.read('/' + path, limit=(R18_RUNTIME / path).stat().st_size)
            if hashlib.sha256(contents).hexdigest() != digest:
                raise ValueError(f'Signed handoff is missing the verified R18 library {path}')
    elif any(vendor.stat(f'/{abi}/egl/{RENDERER}') for abi in ('lib', 'lib64')):
        raise ValueError('Signed Panfrost handoff contains the Huawei R18 renderer')
    system_pm = report.get('system_pm') is True
    if report.get('r18_display') or system_pm:
        system = Ext4(archive.with_name('system.img'), archive.parent)
    if report.get('r18_display'):
        if gpu_backend != 'kbase':
            raise ValueError('The R18 display profile requires the signed KBase handoff')
        require_r18_display_profile(system.read('/system/build.prop').decode().splitlines())
    if system_pm and system.read('/system/etc/init/' + SYSTEM_PM_RC.name) != SYSTEM_PM_RC.read_bytes():
        raise ValueError('Signed system PM requires its platform init wake lock release')
    if report.get('retained_wifi') is True:
        if not system_pm:
            raise ValueError('Signed retained Wi-Fi requires the system PM handoff')
        overlay_path = '/' + WIFI_STANDBY_ENTRY.removeprefix('VENDOR/')
        if vendor.read(overlay_path) != WIFI_STANDBY_OVERLAY.read_bytes():
            raise ValueError('Signed retained Wi-Fi requires its station supplicant overlay')
    entries, mounts, _ = paired_entries(paired)
    first_stage = (archive.parent / 'first-stage/init').read_bytes()
    supervisor = (archive.parent / 'build/init').read_bytes()
    write_entry(entries, FIRST_STAGE_ENTRY, first_stage)
    write_entry(entries, standalone.SUPERVISOR, supervisor)
    add_mount_scripts(entries, mounts, gpu_backend, system_pm=system_pm)
    if TRUSTEDCORE_START.encode() not in supervisor:
        raise ValueError('Signed handoff supervisor lacks TrustedCore startup')
    driver = f'../../../bus/platform/drivers/{GPU_DRIVERS[gpu_backend]}'.encode() + b'\0'
    if driver not in supervisor:
        raise ValueError('Signed supervisor GPU binding differs from the manifest')
    if (read_archive(archive.read_bytes()) != entries or
            any(hashes[IMAGE_NAMES[name]].encode() not in supervisor for name in ('system', 'vendor'))):
        raise ValueError('Signed ramdisk does not match the prepared binaries and image hashes')
    return paired, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paired_handoff', type=Path)
    parser.add_argument('signed_target_files', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--system-key', type=Path, required=True, help='Release system AVB public PEM')
    parser.add_argument('--vbmeta-key', type=Path, required=True, help='Release vbmeta AVB public PEM')
    parser.add_argument('--system-pm', action='store_true', help='Pair the signed USB, UFS and WLAN suspend profile')
    parser.add_argument('--retained-wifi-standby', action='store_true',
                        help='Pair single-station wake on WLAN with signed system PM')
    args = parser.parse_args()
    if args.retained_wifi_standby and not args.system_pm:
        parser.error('--retained-wifi-standby requires --system-pm')
    paired, output = args.paired_handoff.resolve(), args.output.resolve()
    if paired.name != 'art-handoff.cpio' or not all(p.is_relative_to(ROOT / 'work') for p in (paired, output)):
        parser.error('Choose the matched ART handoff and a new output directory under work/')
    if output.exists():
        parser.error('The signed handoff output directory already exists')
    tool = ROOT / 'work/android/out/lya-signed-user/host/linux-x86/bin/avbtool'
    os.umask(0o077)
    with ZipFile(args.signed_target_files) as target:
        product = require_user_build(target, signed=True)
        gpu_backend = require_signed_gpu(target)
        verify_adb_key_files(target)
        entries = set(target.namelist())
        features = {}
        hardware_payloads = set()
        if args.system_pm:
            if target.read(SYSTEM_PM_ENTRY) != SYSTEM_PM_RC.read_bytes():
                raise ValueError('The signed target does not contain the matched system PM init action')
            features['system_pm'] = True
            hardware_payloads.add(SYSTEM_PM_ENTRY)
        if args.retained_wifi_standby:
            if target.read(WIFI_STANDBY_ENTRY) != WIFI_STANDBY_OVERLAY.read_bytes():
                raise ValueError('The signed target does not contain the matched Wi-Fi standby overlay')
            features['retained_wifi'] = True
            hardware_payloads.add(WIFI_STANDBY_ENTRY)
        if WIFI_COUNTRY_OVERLAY in entries:
            require_wifi(target, country_policy=True)
            features['wifi_country'] = True
            hardware_payloads.update({WIFI_COUNTRY_OVERLAY, WIFI_SUPPLICANT})
        if gpu_backend == 'kbase':
            hardware_payloads.update(R18_PAYLOADS)
            if b'drm.gpu.vendor_name=mali' in target.read('SYSTEM/build.prop').splitlines():
                features['r18_display'] = True
        for feature, hal, verify, payloads in (
            ('sensors', SENSORS_HAL, require_sensors, SENSORS_PAYLOADS),
            ('nfc', NFC_HAL, require_nfc, NFC_PAYLOADS),
            ('bluetooth', BLUETOOTH_HAL, require_bluetooth, BLUETOOTH_PAYLOADS),
            ('gnss', GNSS_HAL, require_gnss, GNSS_PAYLOADS),
            ('audio', AUDIO_BROKER, require_audio, AUDIO_PAYLOADS),
            ('vibrator', VIBRATOR_HAL, require_vibrator, VIBRATOR_PAYLOADS),
            ('camera', CAMERA_HAL, require_camera, CAMERA_PAYLOADS),
        ):
            if hal in entries:
                verify(target)
                features[feature] = True
                hardware_payloads.update(payloads)
        if NFC_HCE_PAYLOADS & entries:
            if not features.get('nfc'):
                raise ValueError('LYA NFC card emulation requires the PN80T HAL')
            require_nfc_hce(target)
            features['nfc_hce'] = True
            hardware_payloads.update(NFC_HCE_PAYLOADS)
        if features.get('gnss') and 'SYSTEM/bin/linkerconfig' in entries:
            hardware_payloads.add('SYSTEM/bin/linkerconfig')
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent, prefix='signed-handoff-') as name:
            staging = Path(name) / 'handoff'
            staging.mkdir()
            images = copy_images(target, staging)
            verify_avb(images, tool, args.system_key, args.vbmeta_key)
            verify_trustedcore_images(target, images)
            if hardware_payloads:
                verify_image_entries(target, Ext4(images['system'], staging),
                                     Ext4(images['vendor'], staging), hardware_payloads)
            archive, hashes = prepare(paired, staging, images, target.read('SYSTEM/etc/fstab.lya'),
                                      gpu_backend=gpu_backend, system_pm=args.system_pm)
            report = {'product': product, 'gpu_backend': gpu_backend, 'parent': str(paired.relative_to(ROOT)),
                      'parent_sha256': standalone.file_hash(paired),
                      'target_sha256': standalone.file_hash(args.signed_target_files),
                      'archive_sha256': standalone.file_hash(archive),
                      'images': {path.name: hashes[name] for name, path in images.items()}}
            report.update(features)
            (staging / MANIFEST).write_text(json.dumps(report, indent=2) + '\n')
            staging.rename(output)
    print(output / standalone.ARCHIVE)


if __name__ == '__main__':
    main()
