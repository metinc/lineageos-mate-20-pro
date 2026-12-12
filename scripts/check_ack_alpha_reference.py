#!/usr/bin/env python3
"""Read-only preflight for rooted EMUI on a prospective LYA-L29 alpha handset."""
import argparse
import base64
import re
import subprocess

from ack_standalone_partition_data import PARTITIONS, PARTITION_BYTES
from capture_lya_battery_power_state import KERNEL_SHA, RAMDISK_SHA
from verify_ack_ufs_resources_device import build_id


MODEL = 'LYA-L29'
FIRMWARE = 'LYA-L29 9.1.0.358(C432E10R1P16)'
STOCK_BUILD_ID = 'ca2af5b7bcf5abfad4c633551c2e56d20d0793f2'
DATA_BYTES = 115947339776


def reference_script(serial):
    parts = [(node, 'product' if name == 'radio' else name, PARTITION_BYTES[name])
             for name, (node, _) in PARTITIONS.items()]
    parts.append(('sdd67', 'userdata', DATA_BYTES))
    checks = '\n'.join(f'partition {node} {name} {size}' for node, name, size in parts)
    return f'''set -eu
test "$(id -u)" = 0 || {{ echo 'Root shell unavailable' >&2; exit 1; }}
test "$(getprop ro.serialno)" = '{serial}' || {{ echo 'USB serial mismatch' >&2; exit 1; }}
test "$(getprop ro.product.model)" = '{MODEL}' || {{ echo 'Expected {MODEL}' >&2; exit 1; }}
test "$(getprop ro.build.display.id)" = '{FIRMWARE}' || {{ echo 'EMUI build mismatch' >&2; exit 1; }}
test "$(getprop sys.boot_completed)" = 1 || {{ echo 'EMUI still booting' >&2; exit 1; }}
test "$(getprop ro.boot.flash.locked)" = 0 || {{ echo 'Expected an unlocked bootloader' >&2; exit 1; }}
test "$(getprop ro.build.version.sdk)" = 28
boot=$(cat /proc/sys/kernel/random/boot_id)
test -n "$boot"
partition() {{
    actual=$(sed -n 's/^PARTNAME=//p' "/sys/class/block/$1/uevent")
    if {{ test "$actual" != "$2" && test "$actual" != "${{2}}_a"; }} ||
       test "$(blockdev --getsize64 "/dev/block/$1")" != "$3"; then
        echo "Partition name or size mismatch for $2" >&2
        exit 1
    fi
}}
{checks}
test "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = {KERNEL_SHA} ||
    {{ echo 'Reference kernel hash mismatch' >&2; exit 1; }}
test "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = {RAMDISK_SHA} ||
    {{ echo 'Reference recovery ramdisk hash mismatch' >&2; exit 1; }}
test "$(cat /proc/sys/kernel/random/boot_id)" = "$boot"
cat /sys/kernel/notes | base64
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial', help='USB serial from adb devices on rooted EMUI')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9]+', args.serial):
        parser.error('Use the explicit alphanumeric USB ADB serial')
    transport = ['adb', '-s', args.serial]
    try:
        check = subprocess.run([*transport, 'shell', '-T', 'su', '-c', 'sh'],
                               input=reference_script(args.serial), text=True, capture_output=True,
                               timeout=75)
        if check.returncode:
            raise SystemExit(check.stderr.strip() or 'Reference checks failed')
        notes = base64.b64decode(''.join(check.stdout.splitlines()), validate=True)
        if build_id(notes) != STOCK_BUILD_ID:
            raise SystemExit('Running reference kernel build ID mismatch')
    except (OSError, ValueError, AssertionError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f'Reference preflight failed: {exc}') from exc
    print(f'{FIRMWARE} matched the reference boot and 128 GB partition layout.')
    print('This check is read-only. A matched alpha boot package and recovery test are still required.')


if __name__ == '__main__':
    main()
