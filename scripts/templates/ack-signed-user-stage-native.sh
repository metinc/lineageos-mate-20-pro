#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Mount only userdata and stage rollback images of the signed Android partitions.
set -eu
[ "$#" = 6 ]
action=$1
boot=$2
notes=$3
label=$4
vendor_sha=$5
system_sha=$6
case "$action" in open|close) ;; *) exit 2 ;; esac
case "$label" in signed-user-vanilla|signed-user-gapps) ;; *) exit 2 ;; esac
for hash in "$notes" "$vendor_sha" "$system_sha"; do
    [ "${#hash}" = 64 ]
    case "$hash" in *[!0-9a-f]*) exit 2 ;; esac
done

tb() { /system/bin/toybox "$@"; }
digest() { tb sha256sum "$1" | tb cut -d' ' -f1; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(digest /sys/kernel/notes)" = "$notes" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/class/block/sdd7/ro)" = 1 ]

mount=/mnt/lya-release-staging
mounted=0
temporary=
cleanup() {
    trap - EXIT
    local failed=0
    if [ -n "$temporary" ]; then tb rm -rf -- "$temporary" || failed=1; fi
    tb sync || failed=1
    if [ "$mounted" = 1 ]; then tb umount "$mount" || failed=1; fi
    tb blockdev --setro /dev/sdd67 || failed=1
    tb blockdev --setro /dev/sdd || failed=1
    tb rmdir "$mount" || failed=1
    return "$failed"
}
if [ "$action" = close ]; then
    while IFS=' ' read -r source target fs options rest; do
        [ "$source" = /dev/sdd67 ] && [ "$target" = "$mount" ] && [ "$fs" = f2fs ] || continue
        case "$options" in rw,*) mounted=1 ;; esac
    done < /proc/mounts
    [ "$mounted" = 1 ]
    cleanup
    exit 0
fi

case "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd67/uevent)" in
    userdata|userdata_a) ;; *) exit 1 ;; esac
[ "$(tb blockdev --getsize64 /dev/sdd67)" = 115947339776 ]
[ -z "$(tb ls -A /sys/class/block/sdd67/holders)" ]
userdata=$(tb cat /sys/class/block/sdd67/dev)
while IFS=' ' read -r mount_id parent device rest; do
    [ "$device" != "$userdata" ]
done < /proc/self/mountinfo
for node in /sys/class/block/sd*; do [ "$(tb cat "$node/ro")" = 1 ]; done
[ ! -e "$mount" ] && [ ! -L "$mount" ]
umask 077
tb mkdir "$mount"
trap cleanup EXIT
tb blockdev --setrw /dev/sdd
tb blockdev --setrw /dev/sdd67
tb mount -t f2fs -o rw,nosuid,nodev,noexec,noatime,nodiscard,background_gc=off /dev/sdd67 "$mount"
mounted=1
base="$mount/unencrypted/lya-ack"
[ "$(tb cat "$base/.partition-storage-v1")" = LYA_ANDROID17_PARTITION_DATA ]
[ "$(tb stat -c '%u:%a:%F' "$base")" = '0:700:directory' ]
target="$base/$label"
[ ! -L "$target" ]
if [ ! -e "$target" ]; then tb mkdir "$target"; fi
[ "$(tb stat -c '%u:%a:%F' "$target")" = '0:700:directory' ]
temporary=$(tb mktemp -d "$target/.rollback-XXXXXX")

prepare_previous() {
    local node=$1 name=$2 bytes=$3 sha=$4 file
    file="$target/previous-$name.img"
    [ "$(tb cat "/sys/class/block/$node/ro")" = 1 ]
    [ "$(tb blockdev --getsize64 "/dev/$node")" = "$bytes" ]
    [ ! -L "$file" ]
    if [ ! -e "$file" ]; then
        file="$temporary/previous-$name.img"
        tb dd if="/dev/$node" of="$file" bs=4194304
    fi
    [ "$(tb stat -c '%u:%a:%h:%s' "$file")" = "0:600:1:$bytes" ]
    [ "$(digest "$file")" = "$sha" ]
}
prepare_previous sdd60 vendor 1115684864 "$vendor_sha"
prepare_previous sdd63 system 3741319168 "$system_sha"
for name in vendor system; do
    if [ -f "$temporary/previous-$name.img" ]; then
        [ ! -e "$target/previous-$name.img" ] && [ ! -L "$target/previous-$name.img" ]
        tb mv -T "$temporary/previous-$name.img" "$target/previous-$name.img"
    fi
done
tb rmdir "$temporary"
tb sync
trap - EXIT
printf 'NATIVE_USERDATA_STAGE_READY %s\n' "$target"
