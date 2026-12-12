#!/usr/bin/env python3
"""Create a private v149 supervisor variant pinned to the inspected WLAN vendor.

Only the vendor file hashes inside the existing handoff check list are changed;
Wi-Fi firmware and service files receive additional checks. Nothing is flashed.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil

from check_image import Ext4
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT / 'work/kernel-ack-6.18/keymint-test-v149'
OUT = ROOT / 'work/lya-wifi-private-build/handoff'
VENDOR = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor.img'
VENDOR_SHA = '2189f2392747d2b297237c2f1233390b2f0811b69e49808db8b0cc20c6cb91e5'
EXPECTED_CHANGED = {'build.prop', 'etc/NOTICE.xml.gz', 'lib/libui.so', 'lib64/libui.so',
                    'odm/etc/build.prop', 'odm_dlkm/etc/build.prop', 'vendor_dlkm/etc/build.prop'}
EXTRA = ('bin/hw/android.hardware.wifi-service', 'bin/hw/wpa_supplicant',
         'etc/init/lya-wpa-supplicant.rc', 'etc/wifi/wpa_supplicant.conf',
         'etc/permissions/android.hardware.wifi.xml', 'etc/init/init.lya-wifi.rc',
         'etc/vintf/manifest/android.hardware.wifi-service.xml',
         'etc/vintf/manifest/android.hardware.wifi.supplicant.xml',
         'lib64/libwifi-hal-lya-reference-bridge.so', 'lib64/libhwwifi-hal.so',
         'lib64/lya-wifi/libwifi-hal-reference.so', 'etc/wifi/vendor_hals/lya-reference.xml',
         'bin/lya-wifi-start.sh')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = json.loads((PARENT / 'kernel-inputs.json').read_text())
    report = json.loads((PARENT / 'graphics-handoff.json').read_text())
    check = json.loads((ROOT / 'reports/hi1103-vendorimage-check.json').read_text())
    assert all(manifest['graphics_handoff'][key] == report[key]
               for key in ('system_image', 'vendor_image', 'checks'))
    assert sha(VENDOR) == VENDOR_SHA == check['image_sha256']
    assert check['services_checked'] and check['helper_matches_current_source']
    assert VENDOR.stat().st_size == report['vendor_image']['bytes']
    parent_cpio = ROOT / manifest['cpio']['path']
    assert sha(parent_cpio) == manifest['cpio']['sha256']
    for name, digest in manifest['parent_inputs'].items():
        if name.startswith(str((PARENT / 'runtime').relative_to(ROOT)) + '/'):
            assert sha(ROOT / name) == digest, name
    source = PARENT / 'runtime'
    staged = OUT / 'runtime'
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(source, staged)
    header = staged / 'android-handoff.h'
    text = header.read_text()
    fs = Ext4(VENDOR, OUT)
    prefix = '/mnt/lya-a17-vendor/'
    changed = {}
    for path, expected in report['checks'].items():
        if not path.startswith(prefix):
            continue
        relative = path.removeprefix(prefix)
        content = fs.read('/' + relative, limit=256 * 1024 * 1024)
        actual = hashlib.sha256(content).hexdigest()
        old = '{"' + path + '", "' + expected + '"}'
        new = '{"' + path + '", "' + actual + '"}'
        assert text.count(old) == 1, path
        text = text.replace(old, new, 1)
        if actual != expected:
            changed[relative] = {'old': expected, 'new': actual}
    assert set(changed) == EXPECTED_CHANGED, changed.keys()
    firmware = json.loads((ROOT / 'reports/hi1103-reference-firmware.json').read_text())['files']
    extras = {}
    for relative in sorted(set(EXTRA) | set(firmware)):
        path = prefix + relative
        if path in report['checks']:
            continue
        content = fs.read('/' + relative, limit=128 * 1024 * 1024)
        digest = hashlib.sha256(content).hexdigest()
        if relative in firmware:
            assert digest == firmware[relative], relative
        extras[path] = digest
    start = text.index('static bool handoff_graphics_images()')
    end = text.index('\n    };', start)
    additions = ''.join('\n        {"' + path + '", "' + digest + '"},' for path, digest in extras.items())
    text = text[:end] + additions + text[end:]
    header.write_text(text)
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT / 'build'
    binary, _, commands, _ = runtime.compile_runtime(False)
    before = read_archive(parent_cpio.read_bytes())
    after = dict(before)
    mode, _, major, minor = before['sbin/lya-usb-init']
    after['sbin/lya-usb-init'] = (mode, binary.read_bytes(), major, minor)
    payload = runtime.archive([(name, *record) for name, record in after.items()])
    assert read_archive(payload) == after
    assert [name for name in before if before[name] != after[name]] == ['sbin/lya-usb-init']
    output = OUT / 'lya-wifi-handoff.cpio'
    output.write_bytes(payload)
    result = {'status': 'host_prepared_not_device_tested', 'vendor_sha256': VENDOR_SHA,
              'system_sha256': report['system_image']['sha256'],
              'parent_cpio_sha256': manifest['cpio']['sha256'], 'cpio_sha256': sha(output),
              'changed_vendor_checks': changed, 'additional_wifi_checks': extras,
              'only_changed_cpio_entry': 'sbin/lya-usb-init', 'compile_commands': commands,
              'limitations': ['No device handoff, Wi-Fi service, or network association tested.']}
    (OUT / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n')
    print('WIFI_HANDOFF_PREPARED', result['cpio_sha256'], len(changed), len(extras))


if __name__ == '__main__':
    main()
