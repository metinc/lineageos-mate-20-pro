#!/system/bin/sh
# Request Android only in the verified, freshly armed GPU diagnostic boot.
set -eu
[ "$#" -ge 1 ] && [ "$#" -le 3 ]
boot_id=$1
data_mode=${2:-ram}
case "$data_mode" in ram|persistent) ;; *) exit 1;; esac
case "${3:-panfrost}" in
 panfrost) gpu_driver=panfrost ;;
 kbase) gpu_driver=mali; [ -c /dev/mali0 ] ;;
 *) exit 1 ;;
esac
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
# The PID1 handoff later unmounts /sys after releasing USB. A diagnostic
# submount left behind (notably tracefs) can make that unmount fail after
# ADB has already disappeared. Reject it while the device is still reachable.
while read -r source target fstype options remainder; do
 case "$target" in
  /sys|/sys/kernel/config|/sys/fs/selinux) ;;
  /sys/*) echo "GPU_ANDROID_HANDOFF_UNEXPECTED_SYS_MOUNT: $target" >&2; exit 1 ;;
 esac
done < /proc/mounts
for block in sdd40 sdd42 loop0 loop1; do
 [ "$(tb cat /sys/class/block/$block/ro)" = 1 ]
done
if [ "$data_mode" = persistent ]; then
 [ "$(tb cat /sys/class/block/sdd/ro)" = 0 ]
 [ "$(tb cat /sys/class/block/sdd67/ro)" = 0 ]
 [ "$(tb cat /sys/class/block/loop2/ro)" = 0 ]
 [ "$(tb cat /sys/class/block/loop2/size)" = 8388608 ]
 [ "$(tb cat /sys/class/block/loop2/loop/backing_file)" = /mnt/lya-a17-stage/unencrypted/lya-ack/userdata.img ]
 for node in /sys/class/block/sd*; do
  case "${node##*/}" in sdd|sdd67) continue;; esac
  [ "$(tb cat "$node/ro")" = 1 ]
 done
else
 [ "$(tb cat /sys/class/block/sdd/ro)" = 1 ]
 [ "$(tb cat /sys/class/block/sdd67/ro)" = 1 ]
fi
[ "$(tb sha256sum /dev/sdd40)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
[ "$(tb readlink /sys/bus/platform/devices/e82c0000.gpu/driver)" = "../../../bus/platform/drivers/$gpu_driver" ]
[ "$(tb readlink /sys/bus/platform/devices/e8650000.boot-display/driver)" = '../../../bus/platform/drivers/lya-boot-display' ]
[ -e /proc/device-tree/boot-display@e8650000/huawei,experimental-dss-recycle ]
[ ! -e /tmp/lya-android17-start ]
[ ! -e /tmp/lya-android17-start.tmp ]
umask 077
printf 'ANDROID17_PID1_HANDOFF\n' > /tmp/lya-android17-start.tmp
tb mv /tmp/lya-android17-start.tmp /tmp/lya-android17-start
echo GPU_ANDROID_HANDOFF_REQUESTED
