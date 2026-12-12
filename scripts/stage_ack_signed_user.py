#!/usr/bin/env python3
"""Transfer an authenticated LYA release to the diagnostic phone's staging directory."""
from lya_local import NATIVE_SERIAL
import argparse
from functools import partial
import json
from pathlib import Path
import re
import subprocess
import uuid

from prepare_ack_signed_user_handoff import verify_signed_handoff
from prepare_ack_standalone_handoff import file_hash
from sign_ack_user_target_files import GAPPS_PRODUCT, ROOT, VANILLA_PRODUCT
from verify_ack_ufs_resources_device import build_id


SERIAL = 'LYA-ACK-ANDROID17'
BASE = '/data/unencrypted/lya-ack'
NATIVE_MOUNT = '/mnt/lya-release-staging'
NATIVE_APPLETS = ('cat', 'chmod', 'cut', 'df', 'id', 'mktemp', 'mv', 'rm',
                  'sha256sum', 'stat', 'sync')
PROBE = ROOT / 'work/ack-persistent-data-v1/fscrypt-policy-probe'
PROBE_SHA256 = 'fd2ff072ec81974634e5e74057267c5858fd1678178c7f330e0d3413e9a91f66'
PARTITIONS = {'sdd40': ('kernel', 25165824), 'sdd60': ('vendor', 1115684864),
              'sdd63': ('system', 3741319168)}
VARIANTS = {VANILLA_PRODUCT: 'vanilla', GAPPS_PRODUCT: 'gapps'}


def adb(*args, serial=SERIAL, **kwargs):
    return subprocess.run(['adb', '-s', serial, *args], check=True, **kwargs).stdout


def shell(script, *args, serial=SERIAL):
    namespace = ()
    if serial == NATIVE_SERIAL:
        script = ''.join(f'{name}() {{ /system/bin/toybox {name} "$@"; }}\n'
                         for name in NATIVE_APPLETS) + script
    else:
        namespace = ('/system/bin/nsenter', '-t', '1', '-m', '--')
    return adb('shell', '-T', *namespace, '/system/bin/sh', '-s', '--', *args,
               serial=serial, input=script, text=True,
               stdout=subprocess.PIPE, timeout=165)


def read_rollback_inventory(path):
    previous = json.loads(path.read_text())
    for node, (_, size) in PARTITIONS.items():
        if previous[node]['bytes'] != size or not re.fullmatch(r'[0-9a-f]{64}', previous[node]['sha256']):
            raise ValueError(f'Invalid rollback record for {node}')
    return previous


def verify_bundle(handoff, kernel, kernel_manifest, rollback):
    _, release = verify_signed_handoff(handoff)
    report = json.loads(kernel_manifest.read_text())
    kernel_backend = 'kbase' if 'kbase' in report.get('unified_inputs', {}) else 'panfrost'
    if kernel_backend != release.get('gpu_backend', 'panfrost'):
        raise ValueError('The kernel GPU backend does not match the signed EGL payload')
    if (report.get('signed_user_handoff') != release
            or report.get('handoff_cpio_sha256') != release['archive_sha256']
            or not re.fullmatch(r'[0-9a-f]{40}', report.get('kernel_build_id', ''))
            or kernel.stat().st_size != PARTITIONS['sdd40'][1]
            or report.get('image_sha256') != file_hash(kernel)):
        raise ValueError('The verified kernel and release handoff do not match')
    previous = read_rollback_inventory(rollback)
    images = {'kernel': (kernel, report['image_sha256'])}
    for name in ('vendor', 'system'):
        filename = f'{name}.img'
        images[name] = (handoff.with_name(filename), release['images'][filename])
    return VARIANTS[release['product']], images, previous


def stage(variant, images, previous, boot, kernel_id, *, native=False):
    serial = NATIVE_SERIAL if native else SERIAL
    command = partial(adb, serial=serial)
    remote = partial(shell, serial=serial)
    if file_hash(PROBE) != PROBE_SHA256:
        raise ValueError('The expected Fscrypt policy probe changed')
    if build_id(command('exec-out', '/system/bin/toybox', 'cat', '/sys/kernel/notes',
                        stdout=subprocess.PIPE, timeout=15)) != kernel_id:
        raise ValueError('The connected kernel is not the selected staging build')
    data = NATIVE_MOUNT if native else '/data'
    base = f'{NATIVE_MOUNT}/unencrypted/lya-ack' if native else BASE
    destination = f'{base}/signed-user-{variant}'
    uploads = dict(images)
    if native:
        backup = previous['sdd40']
        kernel = (ROOT / backup['image']).resolve()
        if (not kernel.is_relative_to(ROOT / 'work') or kernel.stat().st_size != backup['bytes']
                or file_hash(kernel) != backup['sha256']):
            raise ValueError('The previous release kernel differs from its rollback inventory')
        uploads['previous-kernel'] = (kernel, backup['sha256'])
    result = remote('''set -eu
boot=$1
base=$2
destination=$3
data=$4
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
if [ "$data" = /data ]; then
    [ "$(getprop sys.boot_completed)" = 1 ]
    [ "$(getprop ro.build.type)" = userdebug ]
    [ "$(getprop ro.crypto.state)" = unencrypted ]
else
    [ "$(cat /proc/sys/kernel/tainted)" = 0 ]
    found=0
    while IFS=' ' read -r source mount fs options rest; do
        [ "$source" = /dev/sdd67 ] && [ "$mount" = "$data" ] && [ "$fs" = f2fs ] || continue
        case "$options" in rw,*) found=1 ;; esac
    done < /proc/mounts
    [ "$found" = 1 ]
fi
[ "$(cat /sys/class/block/sdd7/ro)" = 1 ]
[ "$(cat "$base/.partition-storage-v1")" = LYA_ANDROID17_PARTITION_DATA ]
[ "$(stat -c '%u:%a:%F' "$base")" = '0:700:directory' ]
[ ! -L "$destination" ]
[ "$(stat -c '%u:%a:%F' "$destination")" = '0:700:directory' ]
[ "$(stat -c '%u:%a:%h:%s' "$destination/previous-vendor.img")" = '0:600:1:1115684864' ]
[ "$(stat -c '%u:%a:%h:%s' "$destination/previous-system.img")" = '0:600:1:3741319168' ]
specs='kernel:24576 vendor:1089536 system:3653632'
if [ "$data" = /data ]; then
    [ "$(stat -c '%u:%a:%h:%s' "$destination/previous-kernel.img")" = '0:600:1:25165824' ]
else
    specs="$specs previous-kernel:24576"
fi
umask 077
required_kib=0
for spec in $specs; do
    name=${spec%:*}
    [ -e "$destination/$name.img" ] || [ -L "$destination/$name.img" ] ||
        required_kib=$((required_kib + ${spec#*:}))
done
available_kib=$(df -k "$data" | {
    read -r header
    read -r filesystem total used available rest
    printf '%s\\n' "$available"
})
[ "$available_kib" -gt "$required_kib" ]
mktemp -d "$destination/.incoming-XXXXXX"
for spec in $specs; do
    name=${spec%:*}
    [ -e "$destination/$name.img" ] || [ -L "$destination/$name.img" ] || printf '%s\\n' "$name"
done
''', str(boot), base, destination, data).splitlines()
    incoming, *pending = result
    if not re.fullmatch(re.escape(destination) + r'/\.incoming-[A-Za-z0-9]{6}', incoming):
        raise ValueError('The phone did not return the expected private staging path')
    probe = None
    try:
        if len(pending) != len(set(pending)) or not set(pending) <= uploads.keys():
            raise ValueError('The phone returned an unexpected set of pending images')
        if native:
            path = remote('set -eu\n[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]\n'
                          'umask 077\nmktemp /tmp/lya-fscrypt-XXXXXX\n', str(boot)).strip()
            if not re.fullmatch(r'/tmp/lya-fscrypt-[A-Za-z0-9]{6}', path):
                raise ValueError('The native phone did not return the expected Fscrypt probe path')
            probe = path
        else:
            probe = f'{incoming}/fscrypt-policy-probe'
        command('push', str(PROBE), probe, timeout=30)
        for name in pending:
            image, _ = uploads[name]
            command('push', str(image), f'{incoming}/{name}.img', timeout=480)
        hashes = [images[name][1] for name, _ in PARTITIONS.values()]
        rollback_hashes = [previous[node]['sha256'] for node in PARTITIONS]
        print(remote('''set -eu
boot=$1
destination=$2
incoming=$3
probe_sha=$4
probe=$5
shift 5
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
digest() { sha256sum "$1" | cut -d' ' -f1; }
[ "$(digest "$probe")" = "$probe_sha" ]
chmod 0700 "$probe"
verify() {
    local file=$1 bytes=$2 expected=$3
    [ -f "$file" ] && [ ! -L "$file" ]
    [ "$(stat -c '%u:%a:%h:%s' "$file")" = "0:600:1:$bytes" ]
    [ "$(digest "$file")" = "$expected" ]
    "$probe" "$file"
}
verify "$destination/previous-vendor.img" 1115684864 "$5"
verify "$destination/previous-system.img" 3741319168 "$6"
verify_signed() {
    local name=$1 bytes=$2 expected=$3 target
    target="$destination/$name.img"
    if [ -e "$target" ] || [ -L "$target" ]; then
        verify "$target" "$bytes" "$expected"
    else
        chmod 0600 "$incoming/$name.img"
        verify "$incoming/$name.img" "$bytes" "$expected"
    fi
}
verify_signed kernel 25165824 "$1"
verify_signed vendor 1115684864 "$2"
verify_signed system 3741319168 "$3"
verify_signed previous-kernel 25165824 "$4"
for name in kernel vendor system previous-kernel; do
    if [ -e "$incoming/$name.img" ]; then
        [ ! -e "$destination/$name.img" ] && [ ! -L "$destination/$name.img" ]
        mv -T "$incoming/$name.img" "$destination/$name.img"
    fi
done
sync
printf 'SIGNED_USER_STAGE_VERIFIED %s\\n' "$destination"
''', str(boot), destination, incoming, PROBE_SHA256, probe, *hashes, *rollback_hashes).strip())
    finally:
        remote('set -eu\n[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]\n'
               '[ "$3" = - ] || rm -f -- "$3"\nrm -rf -- "$2"\n',
               str(boot), incoming, probe if native and probe else '-')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handoff', type=Path)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('kernel_manifest', type=Path)
    parser.add_argument('rollback_inventory', type=Path)
    parser.add_argument('--boot-id', required=True, type=uuid.UUID)
    parser.add_argument('--kernel-build-id', required=True)
    parser.add_argument('--native', action='store_true',
                        help=f'Transfer through native recovery with userdata at {NATIVE_MOUNT}')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}', args.kernel_build_id):
        parser.error('Expected the verified diagnostic kernel build ID')
    variant, images, previous = verify_bundle(args.handoff.resolve(), args.kernel.resolve(),
                                              args.kernel_manifest, args.rollback_inventory)
    stage(variant, images, previous, args.boot_id, args.kernel_build_id, native=args.native)


if __name__ == '__main__':
    main()
