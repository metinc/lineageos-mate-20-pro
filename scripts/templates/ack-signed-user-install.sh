#!/system/bin/sh
# Switch a known native boot to one verified signed system/vendor/kernel set.
set -eu
[ "$#" = 12 ]
action=$1
shift
case "$action" in install|restore) ;; *) exit 2 ;; esac
boot=$1
notes=$2
label=$3
# A native recovery boot can occupy the kernel partition during an update.
current_kernel=$4
previous_kernel=$5
previous_vendor=$6
previous_system=$7
kernel=$8
vendor=$9
system=${10}
ramdisk=${11}

tb() { /system/bin/toybox "$@"; }
digest() { tb sha256sum "$1" | tb cut -d' ' -f1; }
case "$label" in signed-user-vanilla|signed-user-gapps) ;; *) exit 2 ;; esac
for hash in "$notes" "$current_kernel" "$previous_kernel" "$previous_vendor" "$previous_system" \
            "$kernel" "$vendor" "$system" "$ramdisk"; do
    [ "${#hash}" = 64 ]
    case "$hash" in *[!0-9a-f]*) exit 2 ;; esac
done
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(digest /sys/kernel/notes)" = "$notes" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
battery_capacity=$(tb cat /sys/class/power_supply/lya-battery/capacity)
battery_temperature=$(tb cat /sys/class/power_supply/lya-battery/temp)
if ! [ "$battery_capacity" -ge 35 ] || ! [ "$battery_temperature" -le 380 ]; then
    printf 'Install requires at least 35%% battery and at most 38 C. Reported %s%% and %s tenths of C.\n' \
        "$battery_capacity" "$battery_temperature" >&2
    exit 1
fi
for dev in /sys/class/block/sd*; do
    [ "$(tb cat "$dev/ro")" = 1 ]
done
for loop in 0 1 2 3; do
    [ ! -e "/sys/class/block/loop$loop/loop/backing_file" ]
done

check_partition() {
    local node=$1 name=$2 bytes=$3 part type_id
    part=$(tb sed -n 's/^PARTNAME=//p' "/sys/class/block/$node/uevent")
    [ "$part" = "$name" ] || [ "$part" = "${name}_a" ]
    [ "$(tb blockdev --getsize64 "/dev/$node")" = "$bytes" ]
    [ -z "$(tb ls -A "/sys/class/block/$node/holders")" ]
    type_id=$(tb cat "/sys/class/block/$node/dev")
    while IFS=' ' read -r mount_id parent dev rest; do
        [ "$type_id" != "$dev" ]
    done < /proc/self/mountinfo
}
check_partition sdd40 kernel 25165824
check_partition sdd42 recovery_ramdisk 33554432
check_partition sdd60 vendor 1115684864
check_partition sdd63 system 3741319168
check_partition sdd67 userdata 115947339776
[ "$(digest /dev/sdd42)" = "$ramdisk" ]
if [ "$action" = install ]; then
    [ "$(digest /dev/sdd40)" = "$current_kernel" ]
    [ "$(digest /dev/sdd60)" = "$previous_vendor" ]
    [ "$(digest /dev/sdd63)" = "$previous_system" ]
fi

mount=/mnt/lya-release-install
[ ! -e "$mount" ] && [ ! -L "$mount" ]
base="$mount/unencrypted/lya-ack"
staged="$base/$label"
marker="$base/.partition-storage-v1"
held_marker="$staged/boot-marker"
mounted=0
umask 077
tb mkdir "$mount"
cleanup() {
    trap - EXIT
    local failed=0
    tb sync || failed=1
    for node in sdd40 sdd60 sdd63; do
        tb blockdev --setro "/dev/$node" || failed=1
    done
    if [ "$mounted" = 1 ]; then
        tb umount "$mount" || failed=1
    fi
    tb blockdev --setro /dev/sdd67 || failed=1
    tb blockdev --setro /dev/sdd || failed=1
    tb rmdir "$mount" || failed=1
    return "$failed"
}
trap cleanup EXIT
tb blockdev --setrw /dev/sdd
tb blockdev --setrw /dev/sdd67
tb mount -t f2fs -o rw,nosuid,nodev,noexec,noatime,nodiscard,background_gc=off /dev/sdd67 "$mount"
mounted=1
[ ! -L "$staged" ]
[ "$(tb stat -c '%u:%a:%F' "$staged")" = '0:700:directory' ]
[ ! -L "$marker" ] && [ ! -L "$held_marker" ]
if [ -f "$marker" ]; then
    [ ! -e "$held_marker" ]
    [ "$(tb cat "$marker")" = LYA_ANDROID17_PARTITION_DATA ]
else
    [ ! -e "$marker" ]
    [ "$(tb cat "$held_marker")" = LYA_ANDROID17_PARTITION_DATA ]
fi

check_image() {
    local file=$1 bytes=$2 expected=$3
    [ -f "$file" ] && [ ! -L "$file" ]
    [ "$(tb stat -c '%u:%a:%h:%s' "$file")" = "0:600:1:$bytes" ]
    [ "$(digest "$file")" = "$expected" ]
}
check_image "$staged/previous-kernel.img" 25165824 "$previous_kernel"
check_image "$staged/previous-vendor.img" 1115684864 "$previous_vendor"
check_image "$staged/previous-system.img" 3741319168 "$previous_system"
if [ "$action" = install ]; then
    raw="$base/modem-nv-v1/raw"
    if [ ! -d "$raw" ] || [ -L "$raw" ]; then
        printf 'Restore the private modem NV backing directory before installing.\n' >&2
        exit 1
    fi
    for spec in modemnvm_backup.raw:16777216 modemnvm_update.raw:16777216 modemnvm_cust.raw:16777216 \
                modemnvm_factory.raw:16777216 modem_patch_nv.raw:4194304; do
        file="$raw/${spec%:*}"
        if [ ! -f "$file" ] || [ -L "$file" ] || [ "$(tb stat -c '%s' "$file")" != "${spec#*:}" ]; then
            printf 'Missing or invalid private modem NV backing %s\n' "${spec%:*}" >&2
            exit 1
        fi
    done
    check_image "$staged/kernel.img" 25165824 "$kernel"
    check_image "$staged/vendor.img" 1115684864 "$vendor"
    check_image "$staged/system.img" 3741319168 "$system"
    prefix=
else
    prefix=previous-
    kernel=$previous_kernel
    vendor=$previous_vendor
    system=$previous_system
fi
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(tb cat /sys/class/block/sdd7/ro)" = 1 ]
if [ -f "$marker" ]; then
    tb mv -T "$marker" "$held_marker"
    tb sync
fi

write_image() {
    local node=$1 image=$2 expected=$3 write_status=0
    tb blockdev --setrw "/dev/$node"
    tb dd if="$image" of="/dev/$node" bs=4194304 || write_status=$?
    tb sync
    tb blockdev --flushbufs "/dev/$node"
    tb blockdev --setro "/dev/$node"
    if [ "$write_status" -ne 0 ]; then
        [ "$(digest "/dev/$node")" = "$expected" ] || return "$write_status"
        printf 'Readback matched %s after a write error\n' "$node"
    fi
    printf 'Installed %s from %s\n' "$node" "$image"
}
write_image sdd60 "$staged/${prefix}vendor.img" "$vendor"
write_image sdd63 "$staged/${prefix}system.img" "$system"
# Publish the marker before installing the key-free kernel. The native shell
# remains available on write failure until the operator explicitly reboots.
if [ -e "$held_marker" ]; then
    tb mv -T "$held_marker" "$marker"
fi
tb sync
write_image sdd40 "$staged/${prefix}kernel.img" "$kernel"
[ "$(tb cat /sys/class/block/sdd7/ro)" = 1 ]
cleanup
printf 'SIGNED_USER_IMAGES_VERIFIED %s\n' "$action"
