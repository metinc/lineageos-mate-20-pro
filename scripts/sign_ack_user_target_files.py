#!/usr/bin/env python3
"""Sign the compiled LYA user target files with private ROM keys."""
import argparse
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from ack_signed_gpu import require_signed_gpu
from package_ack_huawei_camera import CAMERA_INSTALL, CAMERA_STAGING, camera_hashes
from stage_ack_camera_prebuilts import CAMERA as CAMERA_SOURCE, FIRMWARE as CAMERA_FIRMWARE
from stage_ack_gnss_prebuilts import GNSS_SOURCE, gnss_files
from stage_ack_trustedcore_prebuilts import CLIENT_LINKS, runtime_files, seed


ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / 'work/android'
SPECIAL = {'PRESIGNED', 'EXTERNAL'}
CERT_SUFFIX = '.x509.pem'
SUBJECT = '/CN=LYA LineageOS Release/'
AVB_PARTITIONS = ('system', 'vendor', 'system_other', 'vbmeta', 'vbmeta_system', 'vbmeta_vendor')
GMS_CORE_APK = 'PrebuiltGmsCoreVic.apk'
GMS_CORE_TARGET = f'SYSTEM/product/priv-app/LyaGmsCore/{GMS_CORE_APK}'
GMS_CORE_SOURCE = ANDROID / 'device/huawei/lya/gapps/proprietary' / GMS_CORE_APK
VANILLA_PRODUCT = 'lineage_lya_ack_mali'
GAPPS_PRODUCT = 'lineage_lya_ack_mali_gapps'
GAPPS_PACKAGES = {
    'LyaGmsCore.apk': GMS_CORE_TARGET,
    'Phonesky.apk': 'SYSTEM/product/priv-app/Phonesky/Phonesky.apk',
    'GoogleServicesFramework.apk':
        'SYSTEM/system_ext/priv-app/GoogleServicesFramework/GoogleServicesFramework.apk',
}
DEBUG_KEYMINT_FILES = {
    'lya-ack-keymint-software-test',
    'init.lya-ack-keymint-test.rc',
    'manifest.lya-ack-keymint-test.xml',
}
TRUSTEDCORE_SERVICES_RC = 'SYSTEM/etc/init/init.lya-trustedcore-services.rc'
TRUSTEDCORE_SOURCE = ROOT / 'device/huawei/lya_ack/authentication/trustedcore'
HUAWEI_KEYMASTER_MANIFEST = 'VENDOR/etc/vintf/manifest/manifest-keymaster.xml'
HUAWEI_GATEKEEPER_MANIFEST = 'VENDOR/etc/vintf/manifest/manifest-stock-gatekeeper.xml'
VENDOR_MANIFEST = 'VENDOR/etc/vintf/manifest.xml'
STOCK_HAL_PROVIDERS = (
    'android.hardware.biometrics.fingerprint-service.lya',
)
AUTH_PROVIDERS = (
    *STOCK_HAL_PROVIDERS,
    'android.hardware.security.keymint-service.lya',
)
WIFI_SOURCE = ROOT / 'device/huawei/lya_ack/wifi'
WIFI_STANDBY_OVERLAY = WIFI_SOURCE / 'wpa_supplicant_overlay.conf'
WIFI_STANDBY_ENTRY = 'VENDOR/etc/wifi/' + WIFI_STANDBY_OVERLAY.name
WIFI_COUNTRY_OVERLAY = 'VENDOR/overlay/LyaWifiVendorOverlay.apk'
WIFI_SUPPLICANT = 'VENDOR/bin/hw/wpa_supplicant'
USB_SOURCE = ROOT / 'device/huawei/lya_ack/usb/init.lya-usb.configfs.rc'
SENSORS_HAL = 'VENDOR/bin/hw/android.hardware.sensors-service.lya'
SENSORS_RC = 'VENDOR/etc/init/motion-lya-user.rc'
SENSORS_PAYLOADS = {
    SENSORS_HAL, SENSORS_RC, 'VENDOR/etc/vintf/manifest/motion-lya.xml',
    'VENDOR/etc/permissions/lya-motion-features.xml',
    'VENDOR/etc/permissions/lya-light-feature.xml',
    'VENDOR/etc/permissions/lya-proximity-feature.xml',
    'SYSTEM/product/overlay/LyaAmbientLightOverlay.apk',
}
NFC_HAL = 'VENDOR/bin/hw/android.hardware.nfc-service.lya'
NFC_RC = 'VENDOR/etc/init/nfc-lya.rc'
NFC_MANIFEST = 'VENDOR/etc/vintf/manifest/nfc-lya.xml'
NFC_FEATURE = 'VENDOR/etc/permissions/android.hardware.nfc.xml'
NFC_PAYLOADS = {
    NFC_HAL, NFC_RC, NFC_MANIFEST, NFC_FEATURE, 'VENDOR/etc/ueventd.rc',
    'VENDOR/lib64/android.hardware.nfc-V2-ndk.so',
}
NFC_NCI_CONFIG = 'VENDOR/etc/libnfc-nci.conf'
NFC_HCE_FEATURES = {
    'VENDOR/etc/permissions/android.hardware.nfc.hce.xml',
    'VENDOR/etc/permissions/android.hardware.nfc.hcef.xml',
}
NFC_HCE_PAYLOADS = NFC_HCE_FEATURES | {NFC_NCI_CONFIG}
BLUETOOTH_HAL = 'VENDOR/bin/hw/android.hardware.bluetooth-service.lya'
BLUETOOTH_RC = 'VENDOR/etc/init/bluetooth-lya-user.rc'
BLUETOOTH_MANIFEST = 'VENDOR/etc/vintf/manifest/bluetooth-lya.xml'
BLUETOOTH_FEATURES = {
    'VENDOR/etc/permissions/android.hardware.bluetooth.xml',
    'VENDOR/etc/permissions/android.hardware.bluetooth_le.xml',
}
BLUETOOTH_PAYLOADS = BLUETOOTH_FEATURES | {
    BLUETOOTH_HAL, BLUETOOTH_RC, BLUETOOTH_MANIFEST, 'VENDOR/etc/ueventd.rc',
    'VENDOR/lib64/android.hardware.bluetooth-V1-ndk.so',
}
AUDIO_BROKER = 'VENDOR/bin/lya-speaker-broker'
AUDIO_RC = 'VENDOR/etc/init/lya-speaker-user.rc'
AUDIO_APEX = 'VENDOR/apex/com.android.hardware.audio.apex'
AUDIO_PAYLOADS = {AUDIO_BROKER, AUDIO_RC, AUDIO_APEX, 'VENDOR/etc/ueventd.rc'}
VIBRATOR_HAL = 'VENDOR/bin/hw/android.hardware.vibrator-service.lya'
VIBRATOR_RC = 'VENDOR/etc/init/vibrator-lya.rc'
VIBRATOR_MANIFEST = 'VENDOR/etc/vintf/manifest/vibrator-lya.xml'
VIBRATOR_PAYLOADS = {
    VIBRATOR_HAL, VIBRATOR_RC, VIBRATOR_MANIFEST, 'VENDOR/etc/ueventd.rc',
    'VENDOR/lib64/android.hardware.vibrator-V1-ndk.so',
}
CAMERA_HAL = 'VENDOR/bin/hw/android.hardware.camera.provider-V4-lya-capture'
CAMERA_RC = 'VENDOR/etc/init/capture-lya-user.rc'
CAMERA_MANIFEST = 'VENDOR/etc/vintf/manifest/torch-lya.xml'
CAMERA_CONFIG = {
    'VENDOR/etc/permissions/android.hardware.camera.xml',
    'VENDOR/etc/permissions/android.hardware.camera.flash.xml',
    'VENDOR/etc/media_profiles_V1_0.xml',
}
CAMERA_PAYLOADS = CAMERA_CONFIG | {
    CAMERA_HAL, CAMERA_RC, CAMERA_MANIFEST, 'VENDOR/etc/ueventd.rc',
    'VENDOR/lib64/libminigbm_gralloc.so',
    *(f'VENDOR/firmware/lya/{name}' for name in CAMERA_FIRMWARE),
}
GNSS_HAL = 'VENDOR/bin/hw/android.hardware.gnss-service.lya'
GNSS_RC = 'VENDOR/etc/init/gnss-lya-user.rc'
GNSS_MANIFEST = 'VENDOR/etc/vintf/manifest/gnss-lya.xml'
GNSS_FEATURE = 'VENDOR/etc/permissions/android.hardware.location.gps.xml'
RUNTIME_APEX = 'SYSTEM/apex/com.android.runtime.apex'
GNSS_RUNTIME = {f'VENDOR/{path.relative_to("vendor")}': digest for path, _, digest in gnss_files()}
GNSS_PAYLOADS = set(GNSS_RUNTIME) | {
    GNSS_HAL, GNSS_RC, GNSS_MANIFEST, GNSS_FEATURE, RUNTIME_APEX,
    'SYSTEM/bin/init', 'VENDOR/etc/ueventd.rc',
    'VENDOR/lib64/android.hardware.gnss-V2-ndk.so', 'VENDOR/lib64/libhidltransport.so',
    'VENDOR/lib64/android.frameworks.sensorservice@1.0.so', 'VENDOR/lib64/android.hardware.sensors@1.0.so',
}


def trustedcore_payloads():
    prebuilt = {}
    for path, _, digest in runtime_files():
        partition, relative = path.as_posix().split('/', 1)
        prebuilt[f'{partition.upper()}/{relative}'] = digest
    prebuilt['SYSTEM/etc/lya-trustedcore/empty-store.img'] = seed()[1]
    required = set(prebuilt) | {
        'SYSTEM/bin/lya_trustedcore_storage',
        'SYSTEM/etc/init/hw/init.lya-ack-platform.rc',
        'SYSTEM/etc/init/init.lya-trustedcore-storage.rc',
        TRUSTEDCORE_SERVICES_RC,
        'VENDOR/etc/permissions/android.hardware.fingerprint.xml',
        'VENDOR/etc/selinux/precompiled_sepolicy',
        HUAWEI_KEYMASTER_MANIFEST,
        HUAWEI_GATEKEEPER_MANIFEST,
        VENDOR_MANIFEST,
    }
    for provider in AUTH_PROVIDERS:
        required.update((f'VENDOR/bin/hw/lya-auth/{provider}', f'VENDOR/etc/init/{provider}.rc',
                         f'VENDOR/etc/vintf/manifest/{provider}.xml'))
    return required, prebuilt


def require_auth_provider_paths(target):
    for provider in AUTH_PROVIDERS:
        rc = f'VENDOR/etc/init/{provider}.rc'
        executable = f'/vendor/bin/hw/lya-auth/{provider}'
        fields = map(str.split, target.read(rc).decode().splitlines())
        services = [tokens for tokens in fields if tokens[:1] == ['service']]
        if len(services) != 1 or services[0][2:3] != [executable]:
            raise ValueError(f'{rc} must start the installed executable {executable}')


def require_auth_provider_loaders(target):
    for provider in STOCK_HAL_PROVIDERS:
        path = f'VENDOR/bin/hw/lya-auth/{provider}'
        data = target.read(path)
        if (not data.startswith(b'\x7fELF')
                or b'android_get_exported_namespace\0' not in data
                or b'lya_trustedcore\0' not in data
                or b'android_create_namespace\0' in data):
            raise ValueError(f'{path} must use the exported TrustedCore linker namespace')


def require_trustedcore(target, entries):
    required, prebuilt = trustedcore_payloads()
    required.update(CLIENT_LINKS)
    required.add('ROOT/sec_storage/')
    if missing := required - entries:
        raise ValueError(f'TrustedCore target files are missing {sorted(missing)}')
    gatekeeper_entries = []
    for path in sorted(entries):
        if not (path == VENDOR_MANIFEST or
                (path.startswith('VENDOR/etc/vintf/manifest/') and path.endswith('.xml'))):
            continue
        for hal in ElementTree.fromstring(target.read(path)).findall('hal'):
            if hal.findtext('name') == 'android.hardware.gatekeeper':
                gatekeeper_entries.append((path, hal.get('format'), hal.findtext('transport'),
                                           hal.findtext('fqname')))
    if gatekeeper_entries != [(HUAWEI_GATEKEEPER_MANIFEST, 'hidl', 'hwbinder',
                               '@1.0::IGatekeeper/default')]:
        raise ValueError('Expected only the stock Huawei Gatekeeper HwBinder declaration')
    obsolete_gatekeeper = {
        'VENDOR/etc/init/android.hardware.gatekeeper-service.lya.rc',
        'VENDOR/bin/hw/lya-auth/android.hardware.gatekeeper-service.lya',
    }
    if obsolete_gatekeeper & entries:
        raise ValueError('The obsolete Gatekeeper AIDL service is still installed')
    require_auth_provider_paths(target)
    require_auth_provider_loaders(target)
    for path, destination in CLIENT_LINKS.items():
        info = target.getinfo(path)
        if not stat.S_ISLNK(info.external_attr >> 16) or target.read(info).decode() != destination:
            raise ValueError(f'TrustedCore authorization link differs at {path}')
    source_rc = TRUSTEDCORE_SOURCE / Path(TRUSTEDCORE_SERVICES_RC).name
    if target.read(TRUSTEDCORE_SERVICES_RC) != source_rc.read_bytes():
        raise ValueError('TrustedCore service init configuration is stale')
    stock_manifest = ElementTree.fromstring(target.read(HUAWEI_KEYMASTER_MANIFEST))
    hal = stock_manifest.find('hal')
    if (hal is None or hal.get('format') != 'hidl' or
            hal.findtext('name') != 'android.hardware.keymaster' or
            hal.findtext('transport') != 'hwbinder' or
            hal.findtext('fqname') != '@3.0::IKeymasterDevice/default'):
        raise ValueError('The Huawei Keymaster HwBinder declaration is stale')
    manifest = ElementTree.fromstring(target.read(VENDOR_MANIFEST))
    if manifest.get('target-level') != '7':
        raise ValueError('The Huawei authentication services require device FCM 7')
    for path, digest in prebuilt.items():
        with target.open(path) as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'TrustedCore prebuilt differs from verified input: {path}')


def require_wifi(target, *, country_policy=False):
    firmware = json.loads((ROOT / 'reports/hi1103-reference-firmware.json').read_text())['files']
    init_files = ('init.lya-wifi.rc', 'lya-wpa-supplicant.rc')
    required = {
        'bin/lya-wifi-init', 'bin/hw/android.hardware.wifi-service', 'bin/hw/wpa_supplicant',
        'etc/init/android.hardware.wifi-service.rc', 'etc/permissions/android.hardware.wifi.xml',
        'etc/vintf/manifest/android.hardware.wifi-service.xml',
        'etc/vintf/manifest/android.hardware.wifi.supplicant.xml',
        'etc/wifi/vendor_hals/lya-reference.xml', 'etc/wifi/wpa_supplicant.conf',
        'lib64/libwifi-hal-lya-reference-bridge.so', 'lib64/libhwwifi-hal.so',
        'lib64/lya-wifi/libwifi-hal-reference.so',
        *(f'etc/init/{name}' for name in init_files), *firmware,
    }
    if country_policy:
        required.add(WIFI_COUNTRY_OVERLAY.removeprefix('VENDOR/'))
    entries = set(target.namelist())
    if missing := {f'VENDOR/{path}' for path in required} - entries:
        raise ValueError(f'HI1103 Wi-Fi target files are missing {sorted(missing)}')
    if 'VENDOR/bin/lya-wifi-start.sh' in entries:
        raise ValueError('Signed user target contains the diagnostic Wi-Fi startup script')
    if WIFI_STANDBY_ENTRY in entries and target.read(WIFI_STANDBY_ENTRY) != WIFI_STANDBY_OVERLAY.read_bytes():
        raise ValueError('Unexpected signed Wi-Fi standby overlay')
    properties = target.read('VENDOR/build.prop').decode().splitlines()
    if [line for line in properties if line.startswith('wifi.interface=')] != ['wifi.interface=wlan0']:
        raise ValueError('HI1103 requires wifi.interface=wlan0')
    for name in init_files:
        if target.read(f'VENDOR/etc/init/{name}') != (WIFI_SOURCE / name).read_bytes():
            raise ValueError(f'Wi-Fi init configuration is stale: {name}')
    for path, digest in firmware.items():
        with target.open(f'VENDOR/{path}') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'Wi-Fi firmware differs from verified input: {path}')


def require_usb(target):
    rc = 'SYSTEM/etc/init/hw/init.usb.configfs.rc'
    required = {rc, 'VENDOR/bin/hw/android.hardware.usb-service.lya',
                'VENDOR/etc/init/usb-lya.rc', 'VENDOR/etc/vintf/manifest/usb-lya.xml'}
    if missing := required - set(target.namelist()):
        raise ValueError(f'LYA USB target files are missing {sorted(missing)}')
    if target.read(rc) != USB_SOURCE.read_bytes():
        raise ValueError('USB FunctionFS init configuration is stale')
    properties = target.read('SYSTEM/build.prop').decode().splitlines()
    if [line for line in properties if line.startswith('persist.sys.usb.config=')] != [
        'persist.sys.usb.config=none'
    ]:
        raise ValueError('USB debugging must default to off on fresh user builds')


def require_sensors(target):
    if missing := SENSORS_PAYLOADS - set(target.namelist()):
        raise ValueError(f'LYA sensor target files are missing {sorted(missing)}')
    source = ROOT / 'device/huawei/lya/ack/motion/motion-lya-user.rc'
    if target.read(SENSORS_RC) != source.read_bytes():
        raise ValueError('Sensor hub init configuration is stale')


def require_hal_manifest(target, entry, source):
    manifest = ElementTree.fromstring(target.read(entry))
    expected_hal = ElementTree.parse(source).getroot().find('hal')
    declared_hal = manifest.find('hal')
    if (manifest.tag != 'manifest' or manifest.get('type') != 'device' or len(manifest) != 1
            or declared_hal is None or declared_hal.attrib != expected_hal.attrib):
        raise ValueError(f'Unexpected LYA AIDL HAL declaration: {entry}')
    expected = [(item.tag, item.text) for item in expected_hal]
    declared = [(item.tag, item.text) for item in declared_hal]
    # assemble_vintf omits the default AIDL version in generated manifests.
    if declared_hal.find('version') is None:
        declared.append(('version', '1'))
    if sorted(declared) != sorted(expected):
        raise ValueError(f'Unexpected LYA AIDL HAL declaration: {entry}')


def require_device_permissions(target, device, owner, mode='0660'):
    rules = [line.split() for line in target.read('VENDOR/etc/ueventd.rc').decode().splitlines()]
    if [rule for rule in rules if rule[:1] == [device]] != [[device, mode, owner, owner]]:
        raise ValueError(f'Unexpected ueventd permissions for {device}')


def require_nfc(target):
    if missing := NFC_PAYLOADS - set(target.namelist()):
        raise ValueError(f'LYA NFC target files are missing {sorted(missing)}')
    hal = ROOT / 'device/huawei/lya/ack/nfc'
    for entry, source in (
        (NFC_RC, hal / 'nfc-lya.rc'),
        (NFC_FEATURE, ANDROID / 'frameworks/native/data/etc/android.hardware.nfc.xml'),
    ):
        if target.read(entry) != source.read_bytes():
            raise ValueError(f'LYA NFC configuration is stale: {entry}')
    require_hal_manifest(target, NFC_MANIFEST, hal / 'nfc-lya.xml')
    require_device_permissions(target, '/dev/pn544', 'nfc')


def require_nfc_hce(target):
    entries = set(target.namelist())
    if missing := NFC_HCE_PAYLOADS - entries:
        raise ValueError(f'LYA NFC card emulation files are missing {sorted(missing)}')
    for entry in sorted(NFC_HCE_FEATURES):
        source = ANDROID / 'frameworks/native/data/etc' / Path(entry).name
        if target.read(entry) != source.read_bytes():
            raise ValueError(f'LYA NFC card emulation feature is stale: {entry}')
    if target.read(NFC_NCI_CONFIG) != (ROOT / 'device/huawei/lya/ack/nfc/libnfc-nci.conf').read_bytes():
        raise ValueError(f'LYA NFC card emulation configuration is stale: {NFC_NCI_CONFIG}')
    shadowed = {'SYSTEM/product/etc/libnfc-nci.conf', 'PRODUCT/etc/libnfc-nci.conf',
                'VENDOR/odm/etc/libnfc-nci.conf', 'ODM/etc/libnfc-nci.conf'} & entries
    if shadowed:
        raise ValueError(f'LYA NFC card emulation configuration is shadowed by {sorted(shadowed)}')


def require_bluetooth(target):
    entries = set(target.namelist())
    if missing := BLUETOOTH_PAYLOADS - entries:
        raise ValueError(f'LYA Bluetooth target files are missing {sorted(missing)}')
    if 'SYSTEM/etc/permissions/lya-unavailable-features.xml' in entries:
        raise ValueError('LYA Bluetooth requires removing the diagnostic feature suppression')
    hal = ROOT / 'device/huawei/lya/ack/bluetooth'
    if target.read(BLUETOOTH_RC) != (hal / 'bluetooth-lya-user.rc').read_bytes():
        raise ValueError('LYA Bluetooth init configuration is stale')
    for entry in sorted(BLUETOOTH_FEATURES):
        source = ANDROID / 'frameworks/native/data/etc' / Path(entry).name
        if target.read(entry) != source.read_bytes():
            raise ValueError(f'LYA Bluetooth feature configuration is stale: {entry}')
    require_hal_manifest(target, BLUETOOTH_MANIFEST, hal / 'bluetooth-lya.xml')
    require_device_permissions(target, '/dev/hwbt', 'bluetooth')


def require_audio(target, tools=ANDROID / 'out/lya-signed-user/host/linux-x86/bin'):
    if missing := AUDIO_PAYLOADS - set(target.namelist()):
        raise ValueError(f'LYA audio target files are missing {sorted(missing)}')
    source = ROOT / 'device/huawei/lya_ack/audio/lya-speaker-user.rc'
    if target.read(AUDIO_RC) != source.read_bytes():
        raise ValueError('LYA audio broker init configuration is stale')
    endpoints = ('lya-speaker', 'lya-microphone', 'lya-voice')
    for endpoint in endpoints:
        require_device_permissions(target, f'/dev/{endpoint}', 'audio', mode='0600')
    with tempfile.TemporaryDirectory(prefix='lya-audio-apex-') as name:
        scratch = Path(name)
        apex = scratch / Path(AUDIO_APEX).name
        apex.write_bytes(target.read(AUDIO_APEX))
        tree = scratch / 'audio'
        subprocess.run([tools / 'deapexer', '--debugfs_path', tools / 'debugfs_static',
                        '--fsckerofs_path', tools / 'fsck.erofs', 'extract', apex, tree],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        service = 'android.hardware.audio.service-aidl.example'
        implementation = (tree / 'bin/hw' / service).read_bytes()
        init_rc = (tree / 'etc' / f'{service}.rc').read_text()
    routes = [f'/dev/socket/{endpoint}'.encode() + b'\0' for endpoint in endpoints]
    if not all(token in implementation for token in (*routes, b'ro.build.type\0')):
        raise ValueError('The Audio APEX lacks the LYA user broker routes')
    primary = init_rc.partition('service vendor.audio-hal-aidl ')[2].split('\nservice ', 1)[0]
    declarations = [line.split() for line in primary.splitlines()]
    if (['user', 'audioserver'] not in declarations
            or not any(rule[:1] == ['group'] and 'audio' in rule[1:] for rule in declarations)):
        raise ValueError('The primary Audio HAL must run as audioserver in group audio')


def require_vibrator(target):
    if missing := VIBRATOR_PAYLOADS - set(target.namelist()):
        raise ValueError(f'LYA vibrator target files are missing {sorted(missing)}')
    source = ROOT / 'device/huawei/lya_ack/vibrator'
    if target.read(VIBRATOR_RC) != (source / Path(VIBRATOR_RC).name).read_bytes():
        raise ValueError('LYA vibrator init configuration is stale')
    require_hal_manifest(target, VIBRATOR_MANIFEST, source / Path(VIBRATOR_MANIFEST).name)
    rules = [line.split() for line in target.read('VENDOR/etc/ueventd.rc').decode().splitlines()]
    path = '/sys/devices/virtual/timed_output/vibrator'
    if [rule for rule in rules if rule[:2] == [path, 'enable']] != [
            [path, 'enable', '0640', 'system', 'system']]:
        raise ValueError('Unexpected ueventd permissions for the vibrator')
    if f'{path}/enable'.encode() + b'\0' not in target.read(VIBRATOR_HAL):
        raise ValueError('The vibrator HAL lacks the LYA timed-output path')


def require_camera(target, *, enabled=True):
    entries = set(target.namelist())
    if not enabled:
        app_path = f'SYSTEM/{CAMERA_INSTALL.removeprefix("system/")}/'
        hardware = CAMERA_PAYLOADS - {'VENDOR/etc/ueventd.rc', 'VENDOR/lib64/libminigbm_gralloc.so',
                                      'VENDOR/etc/media_profiles_V1_0.xml'}
        if hardware.intersection(entries) or any(entry.startswith(app_path) for entry in entries):
            raise ValueError('The target files contain the LYA camera payload despite --without-camera')
        return
    if missing := CAMERA_PAYLOADS - entries:
        raise ValueError(f'LYA camera target files are missing {sorted(missing)}')
    for entry in sorted(CAMERA_CONFIG | {CAMERA_RC}):
        if target.read(entry) != (CAMERA_SOURCE / Path(entry).name).read_bytes():
            raise ValueError(f'LYA camera configuration is stale: {entry}')
    require_hal_manifest(target, CAMERA_MANIFEST, CAMERA_SOURCE / Path(CAMERA_MANIFEST).name)
    rules = [line.split() for line in target.read('VENDOR/etc/ueventd.rc').decode().splitlines()]
    led = '/sys/devices/virtual/leds/white:torch'
    for command in ('torch_mode', 'flash_mode'):
        if [rule for rule in rules if rule[:2] == [led, command]] != [
                [led, command, '0660', 'cameraserver', 'camera']]:
            raise ValueError(f'Unexpected ueventd permissions for the camera {command} control')
    if [rule for rule in rules if rule[:1] == ['/dev/video*']] != [
            ['/dev/video*', '0660', 'cameraserver', 'camera']]:
        raise ValueError('Unexpected ueventd permissions for the HISP200 video devices')
    provider = target.read(CAMERA_HAL)
    if not all(name in provider for name in (b'LYA IMX600 rear\0', b'LYA IMX576 front\0')):
        raise ValueError('The LYA camera provider lacks HISP200 capture support')
    for name, (_, digest) in CAMERA_FIRMWARE.items():
        with target.open(f'VENDOR/firmware/lya/{name}') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'Camera firmware differs from the verified input: {name}')


def gnss_linkerconfig(target, tools):
    init = target.read('SYSTEM/bin/init')
    if b'/apex/com.android.runtime/bin/linkerconfig\0' not in init:
        if (b'/system/bin/linkerconfig\0' not in init
                or 'SYSTEM/bin/linkerconfig' not in target.namelist()):
            raise ValueError('The LYA init linkerconfig path was not recognized')
        return target.read('SYSTEM/bin/linkerconfig')
    with tempfile.TemporaryDirectory(prefix='lya-gnss-runtime-') as name:
        scratch = Path(name)
        apex = scratch / 'com.android.runtime.apex'
        apex.write_bytes(target.read(RUNTIME_APEX))
        tree = scratch / 'runtime'
        subprocess.run([tools / 'deapexer', '--debugfs_path', tools / 'debugfs_static',
                        '--fsckerofs_path', tools / 'fsck.erofs', 'extract', apex, tree],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return (tree / 'bin/linkerconfig').read_bytes()


def require_gnss(target, tools=ANDROID / 'out/lya-signed-user/host/linux-x86/bin'):
    if missing := GNSS_PAYLOADS - set(target.namelist()):
        raise ValueError(f'LYA GNSS target files are missing {sorted(missing)}')
    if target.read(GNSS_RC) != (GNSS_SOURCE / 'gnss-lya-user.rc').read_bytes():
        raise ValueError('LYA GNSS init configuration is stale')
    if target.read(GNSS_FEATURE) != (ANDROID / 'frameworks/native/data/etc' / Path(GNSS_FEATURE).name).read_bytes():
        raise ValueError('LYA GPS feature configuration is stale')
    require_hal_manifest(target, GNSS_MANIFEST, GNSS_SOURCE / 'gnss-lya.xml')
    require_device_permissions(target, '/dev/hwgnss', 'gps')
    linkerconfig = gnss_linkerconfig(target, tools)
    if not all(name in linkerconfig for name in (
            b'/vendor/${LIB}/lya-gnss\0', b'/vendor/bin/hignss_hisi\0',
            b'/vendor/bin/hw/android.hardware.gnss-service.lya\0')):
        raise ValueError('The LYA GNSS linker section is missing or stale')
    for path, digest in GNSS_RUNTIME.items():
        with target.open(path) as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'GNSS runtime differs from verified EMUI 9 input: {path}')


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs).stdout


def metadata(target, name):
    return [dict(field.split('=', 1) for field in shlex.split(line))
            for line in target.read(f'META/{name}.txt').decode().splitlines() if line.strip()]


def cert_stem(certificate):
    if not certificate.endswith(CERT_SUFFIX):
        raise ValueError(f'Unexpected certificate format: {certificate}')
    return certificate.removesuffix(CERT_SUFFIX)


def key_name(source):
    digest = hashlib.sha256(source.encode()).hexdigest()[:16]
    return f'{Path(source).stem}-{digest}'


def new_rsa(path, bits):
    run('openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', f'rsa_keygen_bits:{bits}',
        '-out', path, stderr=subprocess.PIPE)


def create_cert(directory, name):
    stem = directory / name
    cert = directory / (name + CERT_SUFFIX)
    private = directory / (name + '.pk8')
    if cert.is_file() and private.is_file():
        return str(stem)
    if cert.exists() or private.exists():
        raise ValueError(f'Incomplete existing signing key: {stem}')
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        temporary = Path(temporary)
        private_pem = temporary / 'key.pem'
        new_rsa(private_pem, 2048)
        run('openssl', 'req', '-new', '-x509', '-key', private_pem, '-sha256',
            '-days', '10000', '-subj', SUBJECT, '-out', temporary / 'cert.pem')
        run('openssl', 'pkcs8', '-topk8', '-nocrypt', '-in', private_pem,
            '-outform', 'DER', '-out', temporary / 'key.pk8')
        (temporary / 'cert.pem').rename(cert)
        (temporary / 'key.pk8').rename(private)
    return str(stem)


def payload_key(directory, source):
    path = directory / (key_name(source) + '.pem')
    if not path.exists():
        public_key = run('openssl', 'pkey', '-in', ANDROID / source, '-pubout',
                         stdout=subprocess.PIPE)
        info = run('openssl', 'pkey', '-pubin', '-text', '-noout', input=public_key,
                   stdout=subprocess.PIPE)
        match = re.search(rb'^Public-Key: \((2048|4096|8192) bit\)', info)
        if not match:
            raise ValueError(f'Unsupported APEX payload signing key: {source}')
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            temporary_key = Path(temporary) / 'payload.pem'
            new_rsa(temporary_key, int(match[1]))
            temporary_key.rename(path)
    return str(path)


def signing_options(target, keys, product, *, camera_enabled=True):
    apks = metadata(target, 'apkcerts')
    if product == GAPPS_PRODUCT:
        with target.open(GMS_CORE_TARGET) as packaged, GMS_CORE_SOURCE.open('rb') as google:
            if hashlib.file_digest(packaged, 'sha256').digest() != hashlib.file_digest(google, 'sha256').digest():
                raise ValueError('Packaged Play Services differs from the original presigned APK')
    if camera_enabled:
        camera = camera_hashes(ANDROID / CAMERA_STAGING)
        presigned = {row['name'] for row in apks if row['certificate'] == 'PRESIGNED'}
        if not camera.keys() <= presigned:
            raise ValueError('The Huawei Camera base and splits must all be presigned')
        for name, digest in camera.items():
            entry = f'SYSTEM/{CAMERA_INSTALL.removeprefix("system/")}/{name}'
            with target.open(entry) as apk:
                if hashlib.file_digest(apk, 'sha256').hexdigest() != digest:
                    raise ValueError(f'Packaged Huawei Camera APK differs from the staged input: {entry}')
    certificate_keys = {cert_stem(row['certificate']) for row in apks
                        if row['certificate'] not in SPECIAL}
    # The release tool also uses the default certificate and maps OTA public keys.
    misc = dict(line.split('=', 1) for line in target.read('META/misc_info.txt').decode().splitlines()
                if '=' in line and not line.startswith('#'))
    default_cert = misc['default_system_dev_certificate']
    certificate_keys.add(default_cert)
    if 'META/otakeys.txt' in target.namelist():
        certificate_keys.update(cert_stem(cert) for cert in
                                target.read('META/otakeys.txt').decode().split())
    apex_containers = {}
    payload_options = []
    for apex in metadata(target, 'apexkeys'):
        if apex['container_certificate'] in SPECIAL:
            if apex['container_certificate'] != 'PRESIGNED':
                raise ValueError(f'Unexpected third-party APEX configuration: {apex["name"]}')
            continue
        apex_containers[apex['name']] = cert_stem(apex['container_certificate'])
        source_payload = apex['private_key']
        if source_payload in SPECIAL:
            raise ValueError(f'Mixed APEX signing configuration: {apex["name"]}')
        payload_options.extend(['--extra_apex_payload_key',
                                f'{apex["name"]}={payload_key(keys, source_payload)}'])
    certificate_keys.update(apex_containers.values())
    key_map = {}
    options = []
    for certificate in sorted(certificate_keys):
        name = 'releasekey' if certificate == default_cert else key_name(certificate)
        key_map[certificate] = create_cert(keys, name)
        options.extend(['--key_mapping', f'{certificate}={key_map[certificate]}'])
    # This releasetools revision resolves APEX containers through the APK
    # filename table. Set their certificate explicitly under that filename.
    for apex_name, certificate in apex_containers.items():
        options.extend(['--extra_apks', f'{apex_name}={key_map[certificate]}'])
    for partition in AVB_PARTITIONS:
        if misc.get('avb_enable') != 'true' or not misc.get(f'avb_{partition}_key_path'):
            continue
        original_key = misc[f'avb_{partition}_key_path']
        algorithm = misc[f'avb_{partition}_algorithm']
        options.extend([f'--avb_{partition}_key', payload_key(keys, original_key),
                        f'--avb_{partition}_algorithm', algorithm])
    # Soong records PRESIGNED under the module name, while releasetools looks
    # up the filename and finds the unrelated certificate for the old module.
    return options + payload_options + ['--extra_apks', f'{GMS_CORE_APK}=']


def require_user_build(target, *, signed=False):
    props = dict(line.split('=', 1) for line in target.read('SYSTEM/build.prop').decode().splitlines()
                 if '=' in line and not line.startswith('#'))
    if props.get('ro.build.type') != 'user' or props.get('ro.build.version.sdk') != '37':
        raise ValueError('Expected compiled Android 17 user target files')
    if signed and props.get('ro.build.tags') != 'release-keys':
        raise ValueError('Signed output lacks the expected release build tags')
    product_props = target.read('SYSTEM/product/etc/build.prop').decode().splitlines()
    tracing = [line for line in product_props if line.startswith('persist.traced.enable=')]
    if tracing != ['persist.traced.enable=0']:
        raise ValueError('User target files must disable Perfetto by default')
    if any(Path(entry).name in DEBUG_KEYMINT_FILES for entry in target.namelist()):
        raise ValueError('User target files contain the debug-only KeyMint service')
    product = props.get('ro.product.system.name')
    if props.get('ro.product.system.device') != 'lya_ack' or product not in (VANILLA_PRODUCT, GAPPS_PRODUCT):
        raise ValueError('Expected one of the two LYA ACK Mali user products')
    apkcerts = {row['name']: row['certificate'] for row in metadata(target, 'apkcerts')}
    entries = set(target.namelist())
    if props.get('ro.keystore.boot_level_key.strategy') != 'TRUSTED_ENVIRONMENT:MAX_USES_PER_BOOT':
        raise ValueError('Expected the hardware-backed legacy TrustedCore boot key strategy')
    require_trustedcore(target, entries)
    if product == GAPPS_PRODUCT:
        for package, path in GAPPS_PACKAGES.items():
            if apkcerts.get(package) != 'PRESIGNED' or path not in entries:
                raise ValueError(f'The GApps product needs its original presigned {package}')
    else:
        google_apks = set(GAPPS_PACKAGES) | {GMS_CORE_APK}
        # Soong can list uninstalled modules in the APK certificate metadata.
        if any(Path(entry).name in google_apks for entry in entries):
            raise ValueError('Vanilla target files contain Google Apps')
    return product


def verify_presigned(original, signed):
    pre_signed = {row['name'] for row in metadata(original, 'apkcerts')
                  if row['certificate'] in SPECIAL}
    pre_signed.add(GMS_CORE_APK)
    pre_signed.update(row['name'] for row in metadata(original, 'apexkeys')
                      if row['container_certificate'] in SPECIAL)
    for entry in original.namelist():
        name = Path(entry).name
        if name.endswith('.capex'):
            name = name.removesuffix('.capex') + '.apex'
        if name in pre_signed or name.removesuffix('.gz') in pre_signed:
            with original.open(entry) as before, signed.open(entry) as after:
                if hashlib.file_digest(before, 'sha256').digest() != hashlib.file_digest(after, 'sha256').digest():
                    raise ValueError(f'Presigned package changed: {entry}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tools', type=Path, help='Android host directory containing bin and framework')
    parser.add_argument('target_files', type=Path)
    parser.add_argument('signed_target_files', type=Path)
    parser.add_argument('--keys', required=True, type=Path, help='Private directory for persistent release keys')
    parser.add_argument('--without-camera', action='store_true', help='Validate a build with camera work deferred')
    args = parser.parse_args()
    os.umask(0o077)
    tools = args.tools.resolve() / 'bin'
    keys = args.keys.absolute()
    keys.mkdir(exist_ok=True, mode=0o700)
    if keys.stat().st_mode & 0o077 or keys.is_symlink():
        raise ValueError('Signing keys must use a private directory')
    destination = args.signed_target_files.resolve()
    partial = destination.with_name(destination.name + '.partial.zip')
    if destination.exists() or partial.exists():
        raise ValueError('Signing output already exists')
    original_target = args.target_files.resolve()
    jdk = ANDROID / 'prebuilts/jdk/jdk21/linux-x86'
    with ZipFile(original_target) as original:
        product = require_user_build(original)
        gpu_backend = require_signed_gpu(original)
        require_wifi(original, country_policy=True)
        require_usb(original)
        require_sensors(original)
        require_nfc(original)
        require_nfc_hce(original)
        require_bluetooth(original)
        require_audio(original, tools)
        require_vibrator(original)
        require_camera(original, enabled=not args.without_camera)
        require_gnss(original, tools)
        options = signing_options(original, keys, product, camera_enabled=not args.without_camera)
        with tempfile.TemporaryDirectory(prefix='signing-', dir=destination.parent) as temp:
            environment = dict(os.environ, PATH=f'{tools}:{jdk / "bin"}:{os.environ["PATH"]}',
                               TMPDIR=temp)
            run(tools / 'sign_target_files_apks', '-o', *options, original_target, partial,
                cwd=ANDROID, env=environment)
        with ZipFile(partial) as signed:
            if require_user_build(signed, signed=True) != product:
                raise ValueError('Signed output product differs from the input')
            if require_signed_gpu(signed) != gpu_backend:
                raise ValueError('Signed output GPU backend differs from the input')
            require_wifi(signed, country_policy=True)
            require_usb(signed)
            require_sensors(signed)
            require_nfc(signed)
            require_nfc_hce(signed)
            require_bluetooth(signed)
            require_audio(signed, tools)
            require_vibrator(signed)
            require_camera(signed, enabled=not args.without_camera)
            require_gnss(signed, tools)
            if not {'IMAGES/system.img', 'IMAGES/vendor.img'}.issubset(signed.namelist()):
                raise ValueError('Signed target files are missing the system/vendor image pair')
            verify_presigned(original, signed)
    partial.rename(destination)


if __name__ == '__main__':
    main()
