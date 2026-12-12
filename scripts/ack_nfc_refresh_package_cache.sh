#!/system/bin/sh
# Android caches NFC's persistent-app flag using the previous profile's features.
set -eu
tb() { /system/bin/toybox "$@"; }
[ "$#" = 1 ]
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ "$(tb cat /sys/class/block/loop2/loop/backing_file)" = /mnt/lya-a17-stage/unencrypted/lya-ack/userdata.img ]
[ "$(tb blockdev --getro /dev/loop2)" = 0 ]

mountpoint=$(tb mktemp -d /mnt/lya-nfc-cache.XXXXXXXX)
mounted=0
cleanup() {
    if [ "$mounted" = 1 ]; then tb umount -D "$mountpoint"; fi
    tb rmdir "$mountpoint"
}
trap cleanup EXIT
tb mount -t ext4 -o rw,nosuid,nodev,noexec /dev/loop2 "$mountpoint"
mounted=1
cache="$mountpoint/system/package_cache"
[ ! -L "$mountpoint/system" ] && [ ! -L "$cache" ]
for entry in "$cache"/*/NfcNciApex*-*; do
    [ -f "$entry" ] || continue
    [ ! -L "${entry%/*}" ] && [ ! -L "$entry" ]
    tb rm "$entry"
done
# Toybox otherwise detaches loop2, which the persistent Android handoff needs.
tb umount -D "$mountpoint"
mounted=0
echo ACK_NFC_PACKAGE_CACHE_REFRESHED
