#!/usr/bin/env python3
"""Verify the LYA authentication stack on an enforcing, signed Android build."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

from sign_ack_user_target_files import AUTH_PROVIDERS, HUAWEI_GATEKEEPER_MANIFEST, require_user_build
from stage_ack_signed_user import adb


SERVICES = {
    'android.hardware.biometrics.fingerprint.IFingerprint/default',
    'android.hardware.security.keymint.IKeyMintDevice/default',
}
GATEKEEPER_AIDL = 'android.hardware.gatekeeper.IGatekeeper/default'
GATEKEEPER_HIDL = 'android.hardware.gatekeeper@1.0::IGatekeeper/default'
INIT_SERVICES = ('teecd', 'libteec-2-0', 'teeauth', 'vendor.keymaster-3-0', 'vendor.lya-fingerprint',
                 'vendor.lya-gatekeeper', 'vendor.lya-keymint')
PROBE = 'org.lya.trustedcore.probe/.KeystoreCheck'
MODES = ('preflight', 'check', 'provision', 'verify-expired', 'verify-unlocked', 'cleanup')
TRUSTED_ENVIRONMENT = '1'
FILES = {
    'SYSTEM/etc/init/hw/init.lya-ack-platform.rc': '/system/etc/init/hw/init.lya-ack-platform.rc',
    'SYSTEM/etc/init/init.lya-trustedcore-services.rc': '/system/etc/init/init.lya-trustedcore-services.rc',
    'SYSTEM/etc/init/init.lya-trustedcore-storage.rc': '/system/etc/init/init.lya-trustedcore-storage.rc',
    'VENDOR/etc/vintf/manifest/manifest-keymaster.xml': '/vendor/etc/vintf/manifest/manifest-keymaster.xml',
    **{f'VENDOR/etc/{path}': f'/vendor/etc/{path}' for provider in AUTH_PROVIDERS
       for path in (f'init/{provider}.rc', f'vintf/manifest/{provider}.xml')},
}


def shell(*args, script=None, timeout=30):
    return adb('shell', '-T', *args, input=script, text=True, capture_output=True, timeout=timeout)


def mount_at(mountinfo, path):
    matches = []
    for line in mountinfo.splitlines():
        fields, separator, details = line.partition(' - ')
        fields = fields.split()
        if separator and fields[4] == path:
            filesystem, source, options = details.split()
            matches.append((fields[3], fields[5].split(','), filesystem, source,
                            options.split(',')))
    if len(matches) != 1:
        raise ValueError(f'Expected one mount at {path}, got {len(matches)}')
    return matches[0]


def check_mounts(mountinfo):
    _, flags, filesystem, source, _ = mount_at(mountinfo, '/data')
    if (filesystem, source) != ('f2fs', '/dev/block/sdd67') or 'rw' not in flags:
        raise ValueError('Expected writable LYA userdata')
    root, flags, filesystem, source, options = mount_at(mountinfo, '/sec_storage')
    if (root != '/' or not {'rw', 'nodev', 'nosuid', 'noexec'} <= set(flags)
            or filesystem != 'ext4' or not re.fullmatch(r'/dev/block/loop[0-9]+', source)
            or 'data=journal' not in options):
        raise ValueError('Expected the journaled TrustedCore storage mount')
    return source


def verify_runtime(product, fingerprint, vendor_fingerprint, expected_hashes, gatekeeper_hidl):
    identity = shell('/system/bin/sh', '-s', '--', *INIT_SERVICES, script='''set -eu
getprop sys.boot_completed
getprop ro.product.system.name
getprop ro.build.fingerprint
getprop ro.vendor.build.fingerprint
getenforce
uname -v
cat /proc/sys/kernel/random/boot_id
for service do
    getprop "init.svc.$service"
done
''').splitlines()
    expected_identity = ['1', product, fingerprint, vendor_fingerprint, 'Enforcing']
    if len(identity) != 7 + len(INIT_SERVICES) or identity[:5] != expected_identity:
        raise ValueError(f'Expected the selected signed system and vendor under enforcing SELinux, got {identity[:5]}')
    kernel_version, boot_id = identity[5:7]
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', boot_id):
        raise ValueError('Missing kernel boot ID')
    states = dict(zip(INIT_SERVICES, identity[7:]))
    if stopped := {service: state for service, state in states.items() if state != 'running'}:
        raise ValueError(f'TrustedCore init services did not stay running {stopped}')

    hashes = shell('sha256sum', *expected_hashes)
    installed = {path: digest for digest, path in
                 re.findall(r'^([0-9a-f]{64}) +(/\S+)$', hashes, re.MULTILINE)}
    if installed != expected_hashes:
        raise ValueError('The installed authentication configuration differs from the signed target')
    services = set(re.findall(r'^\s*\d+\s+(\S+):\s+\[', shell('service', 'list'), re.MULTILINE))
    expected_aidl = SERVICES if gatekeeper_hidl else SERVICES | {GATEKEEPER_AIDL}
    if missing := expected_aidl - services:
        raise ValueError(f'Authentication AIDL services are missing {sorted(missing)}')
    registered = expected_aidl
    if gatekeeper_hidl:
        hwservices = set(shell('lshal', 'list', '--neat', '--types=b', '-i').split())
        if GATEKEEPER_HIDL not in hwservices:
            raise ValueError('The stock Huawei Gatekeeper HwBinder service is missing')
        registered = registered | {GATEKEEPER_HIDL}
    source = check_mounts(shell('cat', '/proc/self/mountinfo'))
    return {'product': product, 'build_fingerprint': fingerprint, 'vendor_fingerprint': vendor_fingerprint,
            'kernel_version': kernel_version, 'boot_id': boot_id, 'init_services': states,
            'selinux': 'Enforcing', 'registered_services': sorted(registered),
            'journaled_storage_mount': source, 'authentication_config_sha256': expected_hashes}


def verify_probe(mode, fingerprint):
    output = shell('am', 'instrument', '-w', '-r', '--user', '0',
                   '-e', 'mode', mode, PROBE, timeout=80)
    result = dict(re.findall(r'^INSTRUMENTATION_RESULT: (\w+)=(.*)$', output, re.MULTILINE))
    if (re.findall(r'^INSTRUMENTATION_CODE: (-?\d+)$', output, re.MULTILINE) != ['-1']
            or result.get('verified_mode') != mode
            or result.get('build_fingerprint') != fingerprint
            or not result.get('boot_count', '').isdigit()):
        raise ValueError(f'Keystore probe did not verify {mode}\n{output.rstrip()}')
    if mode != 'cleanup' and result.get('aes_security_level') != TRUSTED_ENVIRONMENT:
        raise ValueError('Keystore did not report a trusted environment for the AES key')
    if mode == 'provision' or mode.startswith('verify-'):
        if (result.get('credential_security_level') != TRUSTED_ENVIRONMENT
                or result.get('credential_hardware_enforced') != 'true'):
            raise ValueError('Keystore did not report hardware credential enforcement')
    if mode.startswith('verify-'):
        previous = result.get('provisioned_boot_count', '')
        if not previous.isdigit() or int(previous) >= int(result['boot_count']):
            raise ValueError('Expected hardware key use on a later boot')
    if mode == 'verify-expired' and result.get('expired_credential_rejected') != 'true':
        raise ValueError('The probe did not confirm rejection of expired credentials')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('signed_target_files', type=Path)
    parser.add_argument('mode', choices=MODES)
    args = parser.parse_args()
    with ZipFile(args.signed_target_files) as target:
        product = require_user_build(target, signed=True)
        props = target.read('SYSTEM/build.prop').decode()
        fingerprint = re.search(r'^ro\.build\.fingerprint=(\S+)$', props, re.MULTILINE)
        vendor_props = target.read('VENDOR/build.prop').decode()
        vendor_fingerprint = re.search(r'^ro\.vendor\.build\.fingerprint=(\S+)$', vendor_props, re.MULTILINE)
        if fingerprint is None or vendor_fingerprint is None:
            raise ValueError('Missing signed system or vendor build fingerprint')
        gatekeeper_hidl = HUAWEI_GATEKEEPER_MANIFEST in target.namelist()
        gatekeeper_paths = ('vintf/manifest/manifest-stock-gatekeeper.xml',) if gatekeeper_hidl else (
            'init/android.hardware.gatekeeper-service.lya.rc',
            'vintf/manifest/android.hardware.gatekeeper-service.lya.xml',
        )
        config_files = FILES | {f'VENDOR/etc/{path}': f'/vendor/etc/{path}' for path in gatekeeper_paths}
        expected_hashes = {}
        for entry, path in config_files.items():
            with target.open(entry) as config:
                expected_hashes[path] = hashlib.file_digest(config, 'sha256').hexdigest()
    report = verify_runtime(product, fingerprint[1], vendor_fingerprint[1], expected_hashes, gatekeeper_hidl)
    if args.mode != 'preflight':
        report['keystore_probe'] = verify_probe(args.mode, fingerprint[1])
    if shell('cat', '/proc/sys/kernel/random/boot_id').strip() != report['boot_id']:
        raise ValueError('The phone rebooted while authentication was being verified')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
