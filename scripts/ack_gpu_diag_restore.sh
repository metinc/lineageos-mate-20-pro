#!/system/bin/sh
# Run in the native trial only, after pushing the verified reference image.
set -eu
[ "$#" = 1 ]
boot_id=$1
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
tb grep -F 'androidboot.lya_keymint_test=1' /proc/cmdline >/dev/null
[ "$(tb blockdev --getsize64 /dev/sdd40)" = 25165824 ]
[ "$(tb blockdev --getsize64 /dev/sdd42)" = 33554432 ]
[ "$(tb sha256sum /data/local/tmp/lya-reference-kernel.img)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /data/local/tmp/lya-reference-kernel.img' ]
[ "$(tb sha256sum /dev/sdd40)" = '2e8af3e78e9274422c1c62923b19afb13889f6b04dfcc4eec2d2dad486a36fbe  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
for node in /sys/class/block/sd*; do
 tb blockdev --setro /dev/${node##*/}
 [ "$(tb blockdev --getro /dev/${node##*/})" = 1 ]
done
trap 'tb blockdev --setro /dev/sdd40; tb blockdev --setro /dev/sdd' EXIT
tb blockdev --setrw /dev/sdd
tb blockdev --setrw /dev/sdd40
for node in /sys/class/block/sdd*; do
 case "${node##*/}" in sdd|sdd40) continue;; esac
 [ "$(tb blockdev --getro /dev/${node##*/})" = 1 ]
done
tb dd if=/data/local/tmp/lya-reference-kernel.img of=/dev/sdd40 bs=1048576
tb sync
tb blockdev --flushbufs /dev/sdd40
tb blockdev --setro /dev/sdd40
tb blockdev --setro /dev/sdd
[ "$(tb sha256sum /dev/sdd40)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
echo GPU_DIAG_REFERENCE_RESTORED_AND_READBACK_VERIFIED
