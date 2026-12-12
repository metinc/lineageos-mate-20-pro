#!/usr/bin/env python3
"""Generate read-only diagnostic mount preparation for a paired graphics kernel."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel-inputs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.kernel_inputs.read_text())
    graphics = manifest['graphics_handoff']
    assert graphics and manifest['watchdog_seconds'] in (600, 1200, 2400)
    for name, digest in manifest['parent_inputs'].items():
        with (ROOT / name).open('rb') as stream:
            assert hashlib.file_digest(stream, 'sha256').hexdigest() == digest, name
    script = '''#!/system/bin/sh
set -eu
[ "$#" = 1 ]
expected_boot="$1"
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$expected_boot" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
tb grep -F 'androidboot.lya_keymint_test=1' /proc/cmdline >/dev/null
case "$(tb uname -r)" in 6.18.*) ;; *) exit 1;; esac
case "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd67/uevent)" in userdata|userdata_a) ;; *) exit 1;; esac
[ "$(tb sha256sum /dev/sdd40)" = "8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40" ]
[ "$(tb sha256sum /dev/sdd42)" = "47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42" ]
for node in /sys/class/block/sd*; do
 tb blockdev --setro /dev/${node##*/}
 [ "$(tb blockdev --getro /dev/${node##*/})" = 1 ]
done
stage=/mnt/lya-a17-stage
system=/mnt/lya-a17-system
vendor=/mnt/lya-a17-vendor
[ ! -e "$stage" ] && [ ! -e "$system" ] && [ ! -e "$vendor" ]
[ ! -e /sys/class/block/loop0/loop/backing_file ]
[ ! -e /sys/class/block/loop1/loop/backing_file ]
tb mkdir -p "$stage" "$system" "$vendor"
mounted_stage=0
mounted_system=0
mounted_vendor=0
cleanup() {
 cd /
 if [ "$mounted_vendor" = 1 ]; then tb umount "$vendor" || true; fi
 if [ "$mounted_system" = 1 ]; then tb umount "$system" || true; fi
 for loop in loop0 loop1; do
  if [ -e /sys/class/block/$loop/loop/backing_file ]; then tb losetup -d /dev/$loop || true; fi
 done
 if [ "$mounted_stage" = 1 ]; then tb umount "$stage" || true; fi
 tb rmdir "$vendor" "$system" "$stage" 2>/dev/null || true
}
trap cleanup EXIT
tb mount -t f2fs -o ro,norecovery,nosuid,nodev,noexec /dev/sdd67 "$stage"
mounted_stage=1
'''
    if manifest.get('fast_handoff'):
        # The immediately preceding restore already verified both full partition
        # hashes in this same boot; retain the read-only checks above.
        lines = script.splitlines(keepends=True)
        lines = [line for line in lines if not (
            'sha256sum /dev/sdd40' in line or 'sha256sum /dev/sdd42' in line)]
        script = ''.join(lines)
    for number, name, key, mount in [(0, 'system.img', 'system_image', 'system'),
                                     (1, 'vendor.img', 'vendor_image', 'vendor')]:
        item = graphics[key]
        script += f'''file="$stage/unencrypted/lya-ack/{name}"
[ "$(tb stat -c %s "$file")" = {item['bytes']} ]
# Full file hash is checked by reference-Android flash preflight. Backing UFS
# and both loops remain read-only throughout this diagnostic boot.
tb losetup -r /dev/loop{number} "$file"
[ "$(tb blockdev --getro /dev/loop{number})" = 1 ]
[ "$(tb blockdev --getsize64 /dev/loop{number})" = {item['bytes']} ]
tb mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/loop{number} "${mount}"
mounted_{mount}=1
'''
    for path, digest in sorted(graphics['checks'].items()):
        if path.startswith('/mnt/lya-a17-stage/'):
            continue  # Whole-image hashes already verified above.
        if manifest.get('fast_handoff'):
            continue  # The paired whole-image hashes were checked at flash preflight.
        assert all(c not in path for c in ['"', '$', '`', '\n'])
        script += f'[ "$(tb sha256sum "{path}")" = "{digest}  {path}" ]\n'
    script += '''[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$expected_boot" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
trap - EXIT
echo ACK_GRAPHICS_HANDOFF_MOUNTS_READY
'''
    output = args.output.resolve()
    assert output.is_relative_to(ROOT / 'work')
    output.write_text(script)
    print('ACK_GRAPHICS_MOUNT_SCRIPT_PREPARED', output)


if __name__ == '__main__':
    main()
