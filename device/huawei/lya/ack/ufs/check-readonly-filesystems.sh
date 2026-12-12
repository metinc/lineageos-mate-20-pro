#!/system/bin/sh
# Run only from the authenticated diagnostic ACK root shell. No device writes.
set -eu
[ "$#" -eq 0 ]
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
case "$(tb uname -r)" in 6.18.32-android17-*-lya-early) ;; *) exit 1;; esac
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
boot=$(tb cat /proc/sys/kernel/random/boot_id)
# Guard the actual fixed GPT mapping before mounting any partition.
for entry in '60 vendor' '61 odm' '63 system' '65 version'; do
 set -- $entry
 name=$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd"$1"/uevent)
 case "$name" in "$2"|"$2"_a) ;; *) echo "Unexpected GPT mapping: $1 $name"; exit 1;; esac
done
# Whole-disk RO is inherited; each partition also gets its own RO flag.
for entry in /sys/class/block/sd*; do
 node=/dev/${entry##*/}
 tb blockdev --setro "$node"
 [ "$(tb blockdev --getro "$node")" = 1 ]
done
base=/mnt/lya-ro-filesystems
[ ! -e "$base" ]
tb mkdir -p "$base"
mounted=
cleanup() {
 for point in $mounted; do tb umount "$point" || true; done
}
trap cleanup EXIT
mount_ro() {
 type=$1; device=$2; point=$3; options=$4
 tb mkdir "$base/$point"
 tb mount -t "$type" -o "$options" "$device" "$base/$point"
 mounted="$base/$point $mounted"
}
mount_ro erofs /dev/sdd60 vendor ro,nosuid,nodev,noexec
mount_ro erofs /dev/sdd61 odm ro,nosuid,nodev,noexec
mount_ro erofs /dev/sdd63 system ro,nosuid,nodev,noexec
# noload prevents ext4 journal replay even on an otherwise read-only mount.
mount_ro ext4 /dev/sdd65 version ro,noload,nosuid,nodev,noexec
cd "$base"
tb sha256sum vendor/build.prop odm/build.prop system/system/build.prop version/etc/component_version.txt version/etc/meta.prop
printf '%s\n' \
 'e1117b62aa9f22569e1ee38a9aa05e1b6fe7f54d64fbdd8295eabbc3bb8fac0f  vendor/build.prop' \
 '5e10affe7c116061d01a0614dd1d9a779f36c136aa9225998524fc83b92a10f4  odm/build.prop' \
 '5fd548ba37164fc024adfe804c8c72715f3f0cabad0549d5d4257ba9ebfd6c05  system/system/build.prop' \
 'bbfba3d5733cf18f757f2c3c15aea94076a5dd4d4f11345027fef1dcd3a39955  version/etc/component_version.txt' \
 'df998f5ab56399eabb51d70fcbb33fea5cf5c5adb77b0bd95f76f30203c8da77  version/etc/meta.prop' | tb sha256sum -c -
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
tb cat /proc/mounts
# Unmount explicitly so an unsuccessful unmount cannot yield a success marker.
cd /
for point in $mounted; do tb umount "$point"; done
mounted=
echo ACK_EROFS_EXT4_READONLY_FILES_VERIFIED
