#!/usr/bin/env python3
"""Recover a named power trial from rooted EMUI without writing the data image."""
import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from start_android17 import REFERENCE, REFERENCE_SHA, RAMDISK_SHA, ROOT


REFERENCE_READ = r'''
set -eu
[ "$(id -u)" = 0 ]
[ "$(/system/bin/getprop ro.serialno)" = "$serial" ]
[ "$(/system/bin/getprop ro.build.version.sdk)" = 28 ]
[ "$(/system/bin/getprop sys.boot_completed)" = 1 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" != "$boot" ]
[ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]
mount --make-rprivate /
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = "$kernel_sha" ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = "$ramdisk_sha" ]

image=/data/unencrypted/lya-ack/userdata.img
[ -f "$image" ] && [ ! -L "$image" ] && [ "$(stat -c %s "$image")" = 4294967296 ]
where=$(mktemp -d /dev/lya-power-recovery.XXXXXX)
loop=
mounted=0
cleanup() {
    code=$?
    trap - EXIT
    set +e
    cd /
    [ "$mounted" = 0 ] || umount "$where" || code=1
    [ -z "$loop" ] || losetup -d "$loop" || code=1
    rmdir "$where" || code=1
    exit "$code"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
for node in /dev/block/loop[0-9]*; do
    [ -b "$node" ] || continue
    [ ! -e "/sys/class/block/${node##*/}/loop/backing_file" ] || continue
    if losetup -r "$node" "$image"; then
        loop=$node
        break
    fi
done
[ -n "$loop" ]
block=/sys/class/block/${loop##*/}
[ "$(cat "$block/ro")" = 1 ]
[ "$(cat "$block/loop/backing_file")" = "$image" ]
blkid "$loop" | grep -Fq "UUID=\"$uuid\""
mount -t ext4 -o ro,noload,nosuid,nodev,noexec "$loop" "$where"
mounted=1
awk -v point="$where" -v source="$loop" '
    $5 == point && $6 ~ /^ro(,|$)/ {
        for (i = 7; i <= NF; i++)
            if ($i == "-" && $(i + 1) == "ext4" && $(i + 2) == source) ok = 1
    }
    END { exit !ok }
' /proc/self/mountinfo
# A mounted 4.9 loop marks itself autoclear when detached with open users.
losetup -d "$loop"
loop=
for component in local local/tmp; do
    [ -d "$where/$component" ] && [ ! -L "$where/$component" ]
done
cd "$where/local/tmp"
small_file() {
    [ -f "$1" ] && [ ! -L "$1" ] && [ "$(stat -c %s "$1")" -le 16777216 ]
}
small_file "$log"
wlan=$(sed -n 's|^WLAN_EVIDENCE=/data/local/tmp/||p' "$log")
power=$(sed -n 's|^EVIDENCE_DIR=/data/local/tmp/||p' "$log")
set -- "$log"
if printf '%s' "$wlan" | grep -Eq '^lya-wlan-resume\.[[:alnum:]]{6}$' &&
        [ -d "$wlan" ] && [ ! -L "$wlan" ]; then
    for name in dmesg.txt wifi-logcat.txt link.txt network-logcat.txt pm.txt pm-before.txt status.txt; do
        if small_file "$wlan/$name"; then set -- "$@" "$wlan/$name"; fi
    done
fi
if printf '%s' "$power" | grep -Eq "^lya-power-$boot\.[[:alnum:]]{6}$" &&
        [ -d "$power" ] && [ ! -L "$power" ]; then
    for name in before.txt after.txt trace.txt dmesg.txt android-battery.txt alarm.txt alarm-ready.txt result.txt; do
        if small_file "$power/$name"; then set -- "$@" "$power/$name"; fi
    done
fi
tar -cf - "$@"
'''


def unpack(archive, destination, boot, log):
    allowed = re.compile(rf'(?:{re.escape(log)}|'
                         rf'(?:lya-power-{boot}|lya-wlan-resume)\.[A-Za-z0-9]{{6}}/'
                         r'(?:dmesg|wifi-logcat|link|network-logcat|pm|pm-before|status|before|'
                         r'after|trace|android-battery|alarm|alarm-ready|result)\.txt)')
    seen = set()
    with tarfile.open(archive, 'r:') as bundle:
        for member in bundle:
            if (not member.isfile() or not allowed.fullmatch(member.name) or member.name in seen
                    or len(seen) >= 16 or member.size > 16 * 1024**2):
                raise ValueError(f'Unexpected recovery archive member {member.name!r}')
            seen.add(member.name)
            target = destination / member.name
            target.parent.mkdir(mode=0o700, exist_ok=True)
            with bundle.extractfile(member) as source, target.open('xb') as output:
                output.write(source.read())
    if log not in seen:
        raise ValueError('The trial worker log is missing from the recovery archive')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial_report', type=Path)
    parser.add_argument('output', type=Path, help='New evidence directory under work/')
    parser.add_argument('--watchdog', action='store_true',
                        help='Recover the standby return observer log')
    args = parser.parse_args()
    trial = json.loads(args.trial_report.read_text())
    boot = trial['boot_id']
    uuid = json.loads((ROOT / 'work/ack-persistent-data-v1/manifest.json').read_text())['userdata_uuid']
    uuid_pattern = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
    if (trial['status'] != 'handoff_and_diagnostic_profile_verified'
            or not re.fullmatch(uuid_pattern, boot) or not re.fullmatch(uuid_pattern, uuid)):
        parser.error('Use a verified guarded Android trial and the prepared persistent data manifest')
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT / 'work'):
        parser.error('Output must be a new directory under work/')
    output.parent.mkdir(parents=True, exist_ok=True)
    observer = 'watchdog' if args.watchdog else 'wlan-dcp'
    log = f'lya-observe-{observer}-{boot[:8]}.log'
    values = dict(serial=REFERENCE, boot=boot, uuid=uuid, log=log,
                  kernel_sha=REFERENCE_SHA, ramdisk_sha=RAMDISK_SHA)
    script = ''.join(f'{name}={shlex.quote(value)}\n' for name, value in values.items())
    busybox = '/data/adb/magisk/busybox'
    remote = 'su -c ' + shlex.quote(f'ASH_STANDALONE=1 {busybox} unshare -m {busybox} sh')
    with TemporaryDirectory(dir=output.parent, prefix='.lya-power-recovery-') as temp:
        directory = Path(temp)
        archive = directory / 'records.tar'
        with archive.open('xb') as stream:
            subprocess.run(['adb', '-s', REFERENCE, 'shell', '-T', remote],
                           input=(script + REFERENCE_READ).encode(), stdout=stream, check=True, timeout=120)
        recovered = directory / 'evidence'
        recovered.mkdir(mode=0o700)
        unpack(archive, recovered, boot, log)
        recovered.rename(output)
    print(output)


if __name__ == '__main__':
    main()
