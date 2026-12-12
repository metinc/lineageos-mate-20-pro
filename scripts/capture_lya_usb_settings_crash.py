#!/usr/bin/env python3
"""Read Settings crash reports from the verified LYA native recovery."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re

from install_ack_signed_user import recovery_identity, verify_recovery
from stage_ack_signed_user import NATIVE_SERIAL, ROOT, adb


READ_REPORTS = r'''set -eu
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb sha256sum /sys/kernel/notes | tb cut -d ' ' -f1)" = "$2" ]
[ "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd67/uevent)" = userdata ]
if tb grep -Eq '^/dev/(block/)?sd' /proc/mounts; then exit 1; fi
tb blockdev --setro /dev/sdd67
[ "$(tb cat /sys/class/block/sdd67/ro)" = 1 ]
umask 077
point=$(tb mktemp -d /mnt/lya-usb-crash.XXXXXX)
mounted=0
cleanup() {
    if [ "$mounted" = 1 ]; then tb umount "$point" || return 1; fi
    tb rmdir "$point"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
tb mount -t f2fs -o ro,norecovery,nosuid,nodev,noexec,nodiscard /dev/sdd67 "$point"
mounted=1
dropbox="$point/system/dropbox"
for path in "$point/system" "$dropbox"; do
    [ -d "$path" ] && [ ! -L "$path" ] || exit 1
done
for path in "$dropbox"/system_app_crash@*.txt "$dropbox"/system_app_crash@*.txt.gz; do
    [ -f "$path" ] && [ ! -L "$path" ] || continue
    filename=${path##*/}
    timestamp=${filename#system_app_crash@}
    timestamp=${timestamp%%.*}
    case "$timestamp" in ''|*[!0-9]*) continue ;; esac
    [ "$timestamp" -ge "$3" ] && [ "$(tb stat -c '%s' "$path")" -le 1048576 ] || continue
    printf '%s\n' "$path"
done | tb sort | tb tail -n 64 | while IFS= read -r path; do
    body=$(
        case "$path" in
            *.gz) tb gzip -dc "$path" | tb head -c 65536 ;;
            *) tb head -c 65536 "$path" ;;
        esac | tb tr -d '\000'
    )
    printf '%s\n' "$body" | tb grep -Fxq 'Process: com.android.settings' || continue
    printf '\nLYA_SETTINGS_CRASH %s\n%s\n' "${path##*/}" "$body"
done
'''


def parse_reports(data):
    parts = re.split(r'^LYA_SETTINGS_CRASH (system_app_crash@(\d+)\.txt(?:\.gz)?)\n', data,
                     flags=re.MULTILINE)
    reports = []
    for filename, timestamp, report in zip(parts[1::3], parts[2::3], parts[3::3], strict=True):
        header, _, stack = report.strip().partition('\n\n')
        if not stack or 'Process: com.android.settings' not in header.splitlines():
            continue
        fields = dict(line.split(': ', 1) for line in header.splitlines() if ': ' in line)
        reports.append({'file': filename, 'timestamp_ms': int(timestamp), 'build': fields.get('Build'),
                        'mentions_usb_settings': bool(re.search(r'connecteddevice\.usb\.|UsbDetails', stack)),
                        'stack': stack})
    return sorted(reports, key=lambda report: report['timestamp_ms'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recovery', type=Path, help='Verified native recovery manifest')
    parser.add_argument('output', type=Path, help='New private report under work/')
    parser.add_argument('--since', type=datetime.fromisoformat, help='Earliest crash time with UTC offset')
    args = parser.parse_args()
    if args.since is not None and args.since.utcoffset() is None:
        parser.error('--since needs a UTC offset')
    earliest = int(args.since.timestamp() * 1000) if args.since is not None else 0
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT / 'work'):
        parser.error('Use a new report path under work/')
    recovery = verify_recovery(args.recovery)
    boot, notes_hash = recovery_identity(recovery)
    data = adb('shell', '-T', '/system/bin/sh', '-s', '--', str(boot), notes_hash, str(earliest),
               serial=NATIVE_SERIAL, input=READ_REPORTS, timeout=30, text=True, capture_output=True,
               errors='replace')
    reports = parse_reports(data)
    record = {'native_boot_id': str(boot), 'native_kernel_build_id': recovery['kernel_build_id'],
              'earliest_timestamp_ms': earliest, 'reports': reports}
    os.umask(0o077)
    with output.open('x') as stream:
        json.dump(record, stream, indent=2)
        stream.write('\n')
    count = sum(report['mentions_usb_settings'] for report in reports)
    print(f'{len(reports)} Settings reports, {count} mentioning USB Settings; recovery boot {boot}')


if __name__ == '__main__':
    main()
