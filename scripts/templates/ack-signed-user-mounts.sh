#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu
[ "$#" = 1 ]
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]

guard_partition() {
    local node=$1 name=$2 bytes=$3 part
    part=$(tb sed -n 's/^PARTNAME=//p' "/sys/class/block/$node/uevent")
    [ "$part" = "$name" ] || [ "$part" = "${name}_a" ]
    [ "$(tb blockdev --getsize64 "/dev/$node")" = "$bytes" ]
    [ "$(tb blockdev --getro "/dev/$node")" = 1 ]
}

guard_partition sdd63 system @SYSTEM_BYTES@
guard_partition sdd60 vendor @VENDOR_BYTES@
for loop in loop0 loop1 loop2; do
    [ ! -e "/sys/class/block/$loop/loop/backing_file" ]
done

stage=/mnt/lya-a17-stage
system=/mnt/lya-a17-system
vendor=/mnt/lya-a17-vendor
[ ! -e "$stage" ] && [ ! -e "$system" ] && [ ! -e "$vendor" ]
tb mkdir "$stage" "$system" "$vendor"
cleanup() {
    tb umount "$vendor" 2>/dev/null || true
    tb umount "$system" 2>/dev/null || true
    tb umount "$stage" 2>/dev/null || true
    tb losetup -d /dev/loop1 2>/dev/null || true
    tb losetup -d /dev/loop0 2>/dev/null || true
    tb blockdev --setro /dev/sdd67
    tb blockdev --setro /dev/sdd
    tb rmdir "$stage" "$system" "$vendor"
}
trap cleanup EXIT

tb losetup -r /dev/loop0 /dev/sdd63
tb losetup -r /dev/loop1 /dev/sdd60
[ "$(tb blockdev --getro /dev/loop0)" = 1 ]
[ "$(tb blockdev --getro /dev/loop1)" = 1 ]
tb mount -t ext4 -o ro,noload,nosuid,nodev /dev/loop0 "$system"
tb mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/loop1 "$vendor"

tb blockdev --setrw /dev/sdd
tb blockdev --setrw /dev/sdd67
tb mount -t f2fs -o rw,nosuid,nodev,noexec,noatime,nodiscard,background_gc=off /dev/sdd67 "$stage"
[ "$(tb cat "$stage/unencrypted/lya-ack/.partition-storage-v1")" = LYA_ANDROID17_PARTITION_DATA ]
trap - EXIT
