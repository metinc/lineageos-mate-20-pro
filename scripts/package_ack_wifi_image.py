#!/usr/bin/env python3
"""Package an existing private HI1103 Image without flashing the phone."""
import argparse
import ctypes
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import audit_ack_wifi_staging
from build_ack_modem_rnic_check import MOUNT_HEADER
from prepare_ack_usb_observe_test import STOCK_PAYLOAD_LIMIT, package_stock

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/lya-wifi-private-build'
NVE = ROOT / 'work/wifi-private-ramfs/lib/firmware/huawei/lya/hi1103-nve.bin'
NVE_REFERENCE = ROOT / 'work/wifi-nv-reference/reference-nv-records.bin'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def kernel_build_id(vmlinux, raw):
    notes = subprocess.run(['readelf', '-n', vmlinux], check=True, capture_output=True,
                           text=True).stdout
    ids = re.findall(r'Build ID: ([0-9a-f]{40})\b', notes)
    if len(ids) != 1 or bytes.fromhex(ids[0]) not in raw:
        raise ValueError('Kernel Image and vmlinux build ID differ')
    return ids[0]


def require_signed_user_drivers(config, symbols, gpu_backend='panfrost'):
    from ack_signed_gpu import GPU_DRIVERS

    if gpu_backend not in GPU_DRIVERS:
        raise ValueError(f'Unsupported signed GPU backend: {gpu_backend}')
    options = ('HUAWEI_LYA_FINGERPRINT', 'HUAWEI_LYA_CELLULAR',
               'HUAWEI_LYA_TC_CFC', 'HUAWEI_LYA_TC_BOOTSTRAP',
               'HUAWEI_LYA_BATTERY_POWER', 'HUAWEI_LYA_PMIC_POWERKEY',
               'HUAWEI_LYA_USB2_GLUE', 'HUAWEI_LYA_USB2_PHY')
    enabled = set(config.splitlines())
    for option in options:
        if f'CONFIG_{option}=y'.encode() not in enabled:
            raise ValueError(f'Signed user kernel is missing built-in {option}')
    for name in ('lya_fp_probe', 'lya_iomcu_mbox_probe', 'lya_iomcu_boot_probe',
                 'tc_init', 'tc_start_after_handoff', 'lya_battery_power_probe',
                 'lya_usb2_glue_probe', 'lya_hi6523_probe', 'lya_powerkey_probe'):
        if not re.search(rf'(?m)^\w+\s+\w\s+{name}$', symbols):
            raise ValueError(f'Signed user kernel is missing {name}')
    for backend, symbol in (('panfrost', 'panfrost_probe'), ('kbase', 'kbase_platform_device_probe')):
        present = re.search(rf'(?m)^\w+\s+\w\s+{symbol}$', symbols) is not None
        if present != (gpu_backend == backend):
            raise ValueError(f'Signed kernel binding does not match the {gpu_backend} EGL payload')
    if (b'CONFIG_DRM_PANFROST=y' in enabled) != (gpu_backend == 'panfrost') or b'CONFIG_DRM_PANFROST=m' in enabled:
        raise ValueError('Signed user kernel config does not match the GPU backend')
    if gpu_backend == 'kbase' and b'CONFIG_ARM64_4K_PAGES=y' not in enabled:
        raise ValueError('The verified LYA R18 binaries require the 4 KiB kernel')


def require_signed_charging(raw, dtb):
    from ack_battery_power import USB_NODE
    from collect_lya_usb_reference import fdt_nodes

    if dtb not in raw:
        raise ValueError('Signed user kernel lacks its embedded charging device tree')
    nodes = fdt_nodes(dtb)
    battery = nodes.get('/battery-power', {})
    source = nodes.get('/usb2-dwc3', {})
    for node, prop in (
            (battery, 'huawei,conservative-charge-control'),
            (battery, 'huawei,bc12-source-managed'),
            (source, 'hisilicon,bc12-source-managed'),
            (nodes.get(USB_NODE, {}), 'huawei,rebind-after-suspend')):
        if node.get(prop) != b'':
            raise ValueError(f'Signed user charging requires {prop}')
    vbus = nodes.get('/pmic-powerkey', {}).get('phandle', b'')
    if (len(vbus) != 4 or battery.get('hisilicon,vbus-events') != vbus
            or source.get('hisilicon,vbus-events') != vbus):
        raise ValueError('Signed user charging must use the shared PMIC VBUS event provider')
    if ('hisilicon,initial-bc12-diagnostic' in source or
            nodes.get(USB_NODE, {}).get('usb-psy-name') != b'lya-usb\0'):
        raise ValueError('Signed user charging requires the managed DWC3 power supply')


def require_signed_system_pm(config, raw, dtb, *, retained_wifi=False):
    from collect_lya_usb_reference import fdt_nodes

    cmdlines = re.findall(rb'(?m)^CONFIG_CMDLINE="([^"\n]*)"$', config)
    if (b'CONFIG_PM_WAKELOCKS=y' not in config.splitlines()
            or b'CONFIG_PM_DEBUG=y' in config.splitlines()
            or len(cmdlines) != 1 or cmdlines[0] + b'\0' not in raw or dtb not in raw):
        raise ValueError('The signed system PM kernel lacks its boot wake lock configuration')
    arguments = [arg.partition(b'=') for arg in cmdlines[0].split()]
    if [value for key, _, value in arguments if key == b'androidboot.lya_system_pm'] != [b'1']:
        raise ValueError('The signed system PM kernel lacks its boot wake lock argument')
    nodes = fdt_nodes(dtb)
    for path, prop in (
            ('/usb2-dwc3', 'hisilicon,system-sleep-cold-reentry'),
            ('/usb2-dwc3/dwc3@ff100000', 'huawei,rebind-after-suspend'),
            ('/ufs@ff3c0000', 'hisilicon,system-sleep-hibern8')):
        if prop not in nodes.get(path, {}):
            raise ValueError(f'The embedded system PM device tree lacks {prop}')
    wifi_values = [b'1'] if retained_wifi else []
    for argument in (b'lya_pcie_host.wowlan', b'lya_pcie_host.station_pm'):
        if [value for key, _, value in arguments if key == argument] != wifi_values:
            raise ValueError('The kernel WLAN wake settings differ from the signed handoff')


def compress_stock_payload(raw):
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    if len(packed) < STOCK_PAYLOAD_LIMIT:
        return packed, 'gzip-9'

    # Keep the bootloader's gzip format and leave the stock AVB offset intact.
    library = ctypes.CDLL('libdeflate.so.0')
    library.libdeflate_alloc_compressor.argtypes = [ctypes.c_int]
    library.libdeflate_alloc_compressor.restype = ctypes.c_void_p
    library.libdeflate_gzip_compress.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                               ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    library.libdeflate_gzip_compress.restype = ctypes.c_size_t
    library.libdeflate_free_compressor.argtypes = [ctypes.c_void_p]
    library.libdeflate_free_compressor.restype = None
    compressor = library.libdeflate_alloc_compressor(12)
    if not compressor:
        raise RuntimeError('Unable to allocate the stock payload compressor')
    output = ctypes.create_string_buffer(STOCK_PAYLOAD_LIMIT - 1)
    try:
        size = library.libdeflate_gzip_compress(compressor, raw, len(raw), output, len(output))
    finally:
        library.libdeflate_free_compressor(compressor)
    if size:
        return output.raw[:size], 'libdeflate-gzip-12'

    encoder = shutil.which('7z')
    if encoder:
        packed = subprocess.run(
            [encoder, 'a', '-tgzip', '-mx=9', '-mfb=258', '-mpass=15', '-si', '-so', 'kernel.gz'],
            input=raw, capture_output=True, check=True, timeout=120,
        ).stdout
        if packed.startswith(b'\x1f\x8b\x08\x00') and 18 <= len(packed) < STOCK_PAYLOAD_LIMIT:
            # 7z writes the time at which it reads stdin. Clear the optional mtime.
            return packed[:4] + bytes(4) + packed[8:], '7z-gzip-15-pass'
    raise RuntimeError(f'Kernel gzip exceeds the {STOCK_PAYLOAD_LIMIT - 1}-byte stock payload capacity')


def package(args):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,31}', args.label):
        raise SystemExit('Invalid image label')
    image_path = OUT / f'kernel-wifi-full-{args.label}.img'
    manifest_path = OUT / f'{args.label}-manifest.json'
    if image_path.exists() or manifest_path.exists():
        raise SystemExit('Refusing to overwrite an existing image or manifest')
    config = (OUT / '.config').read_bytes()
    cellular = b'CONFIG_HUAWEI_LYA_CELLULAR=y\n' in config
    matches = re.findall(rb'^CONFIG_INITRAMFS_SOURCE="([^"\\]+)"$', config, re.M)
    if len(matches) != 1:
        raise SystemExit('Expected exactly one prepared initramfs source')
    ramfs = Path(os.fsdecode(matches[0])).resolve()
    if not ramfs.is_relative_to(ROOT / 'work') or ramfs.suffix != '.cpio':
        raise SystemExit('Initramfs must be a prepared cpio inside work/')
    if not OUT.is_dir() or not ramfs.is_file():
        raise SystemExit('Kernel build or handoff input missing')
    device_calibration = b'CONFIG_HUAWEI_LYA_NVME_CALIBRATION=y' in config.splitlines()
    watchdog_profile = None
    optical_proximity = None
    signed_user = None
    profile_ramfs = ramfs
    if profile_ramfs.name == 'ambient-light-handoff.cpio':
        from prepare_ack_light_vendor import MOUNT_ROOT, PROXIMITY_FEATURE, verify_light_handoff

        profile_ramfs = verify_light_handoff(profile_ramfs)
        optical = json.loads(ramfs.with_name('manifest.json').read_text())
        optical_proximity = MOUNT_ROOT + PROXIMITY_FEATURE in optical['new_entries']
    if ramfs.name == 'rtc-return-handoff.cpio':
        from build_ack_keymint_extended_watchdog import verify_rtc_return_handoff

        profile_ramfs, watchdog_profile = verify_rtc_return_handoff(ramfs)
    if profile_ramfs.name == 'standalone-handoff.cpio':
        from prepare_ack_signed_user_handoff import MANIFEST, verify_signed_handoff

        if profile_ramfs.with_name(MANIFEST).is_file():
            profile_ramfs, signed_user = verify_signed_handoff(profile_ramfs)
        else:
            from prepare_ack_standalone_handoff import verify_standalone_handoff

            profile_ramfs = verify_standalone_handoff(profile_ramfs)
    if profile_ramfs.name == 'art-handoff.cpio':
        from prepare_ack_art_system import verify_art_handoff

        profile_ramfs = verify_art_handoff(profile_ramfs)
    kbase_android = profile_ramfs.name == 'kbase-android-handoff.cpio'
    if kbase_android:
        from prepare_ack_kbase_android import verify_kbase_handoff

        profile_ramfs = verify_kbase_handoff(profile_ramfs)
    if profile_ramfs.name == 'media-handoff.cpio':
        from prepare_ack_media_boot import verify_media_handoff

        profile_ramfs = verify_media_handoff(profile_ramfs)
    if profile_ramfs.name == 'motion-handoff.cpio':
        from prepare_ack_motion_boot import verify_motion_handoff

        profile_ramfs = verify_motion_handoff(profile_ramfs)
    parent_manifest = profile_ramfs.with_name('modem-parent.json')
    derived_modem = profile_ramfs.name == 'speaker-handoff.cpio' and parent_manifest.is_file()
    modem_handoff = profile_ramfs.name == 'modem-nv-handoff.cpio' or derived_modem
    if cellular != modem_handoff or (cellular and not args.unified):
        raise SystemExit('Cellular Kconfig and the matched modem handoff must be used together')
    handoff_hash = sha(ramfs.read_bytes())
    if cellular:
        base_ramfs = profile_ramfs
        base_hash = sha(profile_ramfs.read_bytes())
        manifest = profile_ramfs.with_name('manifest.json')
        if derived_modem:
            derived = json.loads(manifest.read_text())
            if (derived['files'][profile_ramfs.name] != base_hash or
                    derived['inputs']['modem_manifest'] != sha(parent_manifest.read_bytes())):
                raise SystemExit('Speaker handoff does not match the modem parent manifest')
            manifest = parent_manifest
        matched = json.loads(manifest.read_text())
        if derived_modem:
            base_ramfs = (ROOT / matched['handoff_path']).resolve()
            if not base_ramfs.is_relative_to(ROOT / 'work') or base_ramfs.name != 'modem-nv-handoff.cpio':
                raise SystemExit('Invalid parent modem handoff')
            base_hash = sha(base_ramfs.read_bytes())
            if base_hash != derived['inputs']['handoff']:
                raise SystemExit('Speaker handoff parent is not the verified modem CPIO')
        cellular_inputs = json.loads((OUT / 'unified-cellular-inputs.json').read_text())
        if (matched['status'] != 'private_modem_storage_matched_handoff_host_prepared' or
                matched['handoff_path'] != str(base_ramfs.relative_to(ROOT)) or
                matched['handoff_sha256'] != base_hash or
                matched['inputs'][str(MOUNT_HEADER.relative_to(ROOT))] !=
                cellular_inputs['inputs']['mount_paths_sha256']):
            raise SystemExit('Cellular handoff does not match its preparation manifest')
    if (OUT.stat().st_mode & 0o777) != 0o700:
        raise SystemExit('Private build directory must have mode 0700')
    if device_calibration:
        if not signed_user or not args.unified:
            raise SystemExit('Device calibration requires a signed unified kernel')
        expected_firmware = b'CONFIG_EXTRA_FIRMWARE=""'
    else:
        if not NVE.is_file() or NVE.is_symlink() or (NVE.stat().st_mode & 0o777) != 0o600:
            raise SystemExit('Private calibration input must be a regular mode-0600 file')
        if sha(NVE.read_bytes()) != sha(NVE_REFERENCE.read_bytes()):
            raise SystemExit('Private calibration input differs from the captured reference')
        expected_firmware = b'CONFIG_EXTRA_FIRMWARE="huawei/lya/hi1103-nve.bin"'
    os.umask(0o077)
    audit_ack_wifi_staging.audit_sources()
    if (b'CONFIG_LYA_HI1103_DIAGNOSTIC=y' not in config or
            expected_firmware not in config.splitlines() or
            str(ramfs).encode() not in config):
        raise SystemExit('Build configuration does not match the private handoff')
    symbols = (OUT / 'System.map').read_text()
    if device_calibration and not re.search(r'(?m)^\w+\s+\w\s+lya_nvme_read$', symbols):
        raise SystemExit('Device calibration reader is missing from the kernel')
    if signed_user:
        require_signed_user_drivers(config, symbols, signed_user.get('gpu_backend', 'panfrost'))
    kbase = re.search(r'(?m)^\w+\s+\w\s+kbase_platform_device_probe$', symbols)
    # Signed handoffs match the final payload, even when their parent is a
    # KBase diagnostic archive. Diagnostic handoffs select the driver by profile.
    if kbase_android and not signed_user and (not args.unified or not kbase):
        raise SystemExit('Mali Android handoff requires the unified Mali Job Manager build')
    for symbol in ('kirin_pcie_diag_snapshot', 'lya_wifi_retry_transient'):
        if not re.search(r'(?m)^[0-9a-f]+\s+\w\s+' + symbol + r'$', symbols):
            raise SystemExit(f'Missing expected kernel symbol: {symbol}')
    raw = (OUT / 'arch/arm64/boot/Image').read_bytes()
    if raw[56:60] != b'ARM\x64':
        raise SystemExit('Build output is not an arm64 kernel Image')
    if signed_user:
        ramfs_data = ramfs.read_bytes()
        if (not args.unified or ramfs_data not in raw or
                b'androidboot.selinux=permissive' in config or
                b'androidboot.lya_keymint_test=' in config or
                b'androidboot.apex.early_adbd=' in config):
            raise SystemExit('Kernel Image does not embed the matched signed user boot configuration')
        from ack_signed_gpu import GPU_DRIVERS

        binding = GPU_DRIVERS[signed_user.get('gpu_backend', 'panfrost')]
        if f'../../../bus/platform/drivers/{binding}\0'.encode() not in ramfs_data:
            raise SystemExit('Signed LYA user handoff is missing its GPU readiness check')
        dtb = (OUT / 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dtb').read_bytes()
        require_signed_charging(raw, dtb)
        if signed_user.get('system_pm') is True:
            require_signed_system_pm(config, raw, dtb, retained_wifi=signed_user.get('retained_wifi') is True)
    if optical_proximity is not None:
        from capture_lya_light_calibration import PROXIMITY_SIZE
        from collect_lya_usb_reference import fdt_nodes

        dtb = (OUT / 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dtb').read_bytes()
        nodes = fdt_nodes(dtb)
        offset = nodes.get('/sensorhub-boot@119bf000', {}).get('huawei,tof-offset')
        wakeup = 'wakeup-source' in nodes.get('/mailbox@fff22000', {})
        if (dtb not in raw or (offset is not None) != optical_proximity or
                (optical_proximity and (len(offset) != (0 if device_calibration else PROXIMITY_SIZE)
                                        or not wakeup))):
            raise SystemExit('Proximity feature, embedded sensor calibration and wake IRQ must match')
    optional_sensors = (
        ('pressure', 'LYA_PRESSURE_CALIBRATION', 'huawei,airpress-offset'),
        ('magnetometer', 'LYA_MAGNETOMETER_CALIBRATION', 'huawei,mag-offset'),
    )
    selected_sensors = [entry for entry in optional_sensors if signed_user and signed_user.get(entry[0]) is True]
    step_events = signed_user and signed_user.get('step_events') is True
    sar_capture = os.environ.get('LYA_SAR_CALIBRATION')
    if selected_sensors or step_events or sar_capture or device_calibration:
        from capture_lya_light_calibration import calibration_data
        from collect_lya_usb_reference import fdt_nodes

        dtb = (OUT / 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dtb').read_bytes()
        nodes = fdt_nodes(dtb)
        sensorhub = nodes.get('/sensorhub-boot@119bf000', {})
        if device_calibration:
            if dtb not in raw or any(
                    prop in nodes.get('/coul-observer', {})
                    for prop in ('huawei,v-gain', 'huawei,v-offset', 'huawei,c-gain', 'huawei,c-offset')):
                raise SystemExit('Device calibration kernel DT contains embedded Coul coefficients')
            if any(sensorhub.get(prop) for prop in (
                    'huawei,accel-offset', 'huawei,gyro-offset', 'huawei,gyro-temp-offset',
                    'huawei,als-offset', 'huawei,tof-offset', 'huawei,airpress-offset',
                    'huawei,mag-offset', 'huawei,sx9323-offset')):
                raise SystemExit('Device calibration kernel DT contains embedded sensor offsets')
            if signed_user.get('sensors') and (
                    'huawei,lsm6dsm' not in sensorhub or
                    any(sensorhub.get(prop) != b'' for prop in ('huawei,als-offset', 'huawei,tof-offset'))):
                raise SystemExit('Device calibration kernel lacks the signed sensor configuration')
        if step_events and (dtb not in raw or 'huawei,lsm6dsm' not in sensorhub or
                            'huawei,step-events' not in sensorhub or
                            'wakeup-source' not in nodes.get('/mailbox@fff22000', {})):
            raise SystemExit('Signed step events require the embedded motion hub and mailbox wake IRQ')
        for sensor, setting, prop in selected_sensors:
            capture = os.environ.get(setting)
            expected = b'' if device_calibration else (
                calibration_data(Path(capture), **{sensor: True}) if capture else None)
            if expected is None or dtb not in raw or sensorhub.get(prop) != expected:
                raise SystemExit(f'Signed {sensor} trial requires its verified offset in the embedded device tree')
        if sar_capture and (dtb not in raw or
                            sensorhub.get('huawei,sx9323-offset') != calibration_data(Path(sar_capture), sar=True) or
                            not sensorhub.get('reg-names', b'').endswith(b'\0rpc-config\0') or
                            not sensorhub.get('reg', b'').endswith(bytes.fromhex('00000000 11922600 00000000 0001da00'))):
            raise SystemExit('SX9323 trial requires its factory offset and RPC transmit slot in the embedded device tree')
    packed, encoder = compress_stock_payload(raw)
    if gzip.decompress(packed) != raw:
        raise SystemExit('Compressed kernel round-trip failed')
    image = package_stock(packed)
    report = {
        'status': 'packaged_not_device_tested',
        'image_sha256': sha(image),
        'raw_sha256': sha(raw),
        'gzip_sha256': sha(packed),
        'gzip_encoder': encoder,
        'config_sha256': sha(config),
        'handoff_cpio_path': str(ramfs.relative_to(ROOT)),
        'handoff_cpio_sha256': handoff_hash,
        'calibration_source': 'nvme' if device_calibration else 'embedded',
        'generator_sha256': sha((ROOT / 'scripts/prepare_ack_hi1105_port.py').read_bytes()),
        'disconnect_origin_adapter_sha256': sha((ROOT / 'scripts/ack_wifi_disconnect_origin.py').read_bytes()),
        'limitations': [
            'Input hashes are observed at packaging time, not proof of build-time provenance.',
            'No device test is implied.',
        ],
    }
    if not device_calibration:
        report['private_nve_sha256'] = sha(NVE.read_bytes())
        report['limitations'].append('Contains device-specific calibration; keep image and manifest private.')
    if args.unified:
        # Embed the build-time overlay snapshots rather than relying on mutable
        # files in the output directory after the next iterative build.
        report['unified_inputs'] = {
            name: json.loads((OUT / ('unified-' + name + '-inputs.json')).read_text())
            for name in ('battery', 'display')}
        if b'CONFIG_HUAWEI_LYA_THERMAL=y\n' in config:
            report['unified_inputs']['thermal'] = json.loads((OUT/'unified-thermal-inputs.json').read_text())
        if cellular:
            report['unified_inputs']['cellular'] = cellular_inputs
        if kbase:
            report['unified_inputs']['kbase'] = json.loads((OUT / 'unified-kbase-inputs.json').read_text())
    if watchdog_profile:
        report['return_watchdog'] = watchdog_profile
    if signed_user:
        report['signed_user_handoff'] = signed_user
        report['kernel_build_id'] = kernel_build_id(OUT / 'vmlinux', raw)
    # Exclusive creation prevents silently replacing a previously tested image.
    with image_path.open('xb') as output:
        output.write(image)
    with manifest_path.open('x') as output:
        json.dump(report, output, indent=2)
        output.write('\n')
    print(f'WIFI_IMAGE_PACKAGED {image_path} sha256={report["image_sha256"]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', help='new lowercase identifier, e.g. v60')
    parser.add_argument('--unified', action='store_true',
                        help='Require and freeze the battery and display build-time overlays')
    parser.add_argument('--build-lock-fd', type=int,
                        help='Reuse the exclusive lock inherited from the kernel build')
    args = parser.parse_args()
    lock_path = ROOT / 'work/sync.lock'
    if args.build_lock_fd is not None:
        try:
            if not os.path.samestat(os.fstat(args.build_lock_fd), lock_path.stat()):
                raise SystemExit('Inherited descriptor does not refer to the project build lock')
            fcntl.flock(args.build_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise SystemExit(f'Cannot use the inherited project build lock: {error}') from error
        package(args)
        return
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('A build or sync is running; retry packaging later')
        package(args)


if __name__ == '__main__':
    main()
