#!/system/bin/sh
# Read-only F2FS and loop-backed Android17 EXT4 inspection in diagnostic ACK.
set -eu
keep_mounts=0
if [ "$#" = 1 ] && [ "$1" = --prepare-handoff ]; then
 keep_mounts=1
elif [ "$#" != 0 ]; then
 exit 64
fi
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
boot=$(tb cat /proc/sys/kernel/random/boot_id)
name=$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd67/uevent)
case "$name" in userdata|userdata_a) ;; *) exit 1;; esac
for node in /sys/class/block/sd*; do
 tb blockdev --setro /dev/${node##*/}
 [ "$(tb blockdev --getro /dev/${node##*/})" = 1 ]
done
stage=/mnt/lya-a17-stage
system=/mnt/lya-a17-system
[ ! -e "$stage" ] && [ ! -e "$system" ]
[ ! -e /sys/class/block/loop0/loop/backing_file ]
tb mkdir -p "$stage" "$system"
mounted_stage=0
mounted_system=0
loop_bound=0
detach_loop() {
 # Unmount may already detach the loop; verify its remaining association.
 if [ -e /sys/class/block/loop0/loop/backing_file ]; then
  tb losetup -d /dev/loop0
 fi
 [ ! -e /sys/class/block/loop0/loop/backing_file ]
}
cleanup() {
 cd /
 if [ "$mounted_system" = 1 ]; then tb umount "$system" || true; fi
 if [ "$loop_bound" = 1 ]; then detach_loop || true; fi
 if [ "$mounted_stage" = 1 ]; then tb umount "$stage" || true; fi
 tb rmdir "$system" "$stage" 2>/dev/null || true
}
trap cleanup EXIT
tb mount -t f2fs -o ro,norecovery,nosuid,nodev,noexec /dev/sdd67 "$stage"
mounted_stage=1
file="$stage/unencrypted/lya-ack/system.img"
[ "$(tb stat -c %s "$file")" = 3741319168 ]
[ "$(tb sha256sum "$stage/unencrypted/lya-ack/staging-probe.bin")" = "a041b39dd9803e5ceb988eb09973441f20693c39a50b7599e4d4684d878d18d5  $stage/unencrypted/lya-ack/staging-probe.bin" ]
echo F2FS_UNENCRYPTED_STAGING_READ_VERIFIED
tb losetup -r /dev/loop0 "$file"
loop_bound=1
[ "$(tb blockdev --getro /dev/loop0)" = 1 ]
[ "$(tb blockdev --getsize64 /dev/loop0)" = 3741319168 ]
tb mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/loop0 "$system"
mounted_system=1
cd "$system"
[ "$(tb sha256sum system/bin/init)" = "16ab89e856152bd3a47214e746d3abc400daf6b1cb6732444821229fc8c7e5a6  system/bin/init" ]
echo ANDROID17_FILE_HASH_OK system/bin/init
[ "$(tb sha256sum system/bin/bootstrap/linker64)" = "3d7ed14c64641a309872a7ac6999d48205c45564bfecfe5cbc0b119905f96bc7  system/bin/bootstrap/linker64" ]
echo ANDROID17_FILE_HASH_OK system/bin/bootstrap/linker64
[ "$(tb sha256sum system/build.prop)" = "a7c4321167ff9fa34fcbc85ca04e1a7038d38ac9d372f2cbf27093ad2e692157  system/build.prop" ]
echo ANDROID17_FILE_HASH_OK system/build.prop
[ "$(tb sha256sum system/etc/task_profiles/cgroups_28.json)" = "161b4354ba862af4f24808d5ced6716bd20ee7af5ef76efe9efafc92879fce65  system/etc/task_profiles/cgroups_28.json" ]
echo ANDROID17_FILE_HASH_OK system/etc/task_profiles/cgroups_28.json
[ "$(tb sha256sum system/etc/init/hw/init.lya-ack.rc)" = "6070ba8772d49aa1b37b1aabbfd4fe15895c6fd25e15684646465dae7b03dba6  system/etc/init/hw/init.lya-ack.rc" ]
echo ANDROID17_FILE_HASH_OK system/etc/init/hw/init.lya-ack.rc
[ "$(tb sha256sum system/etc/init/hw/init.lya-ack-platform.rc)" = "68f9d3ecf6d983b9ef8efe07f91ef6669dc73e78c8dd8c4dbd3a4e0511cd001d  system/etc/init/hw/init.lya-ack-platform.rc" ]
echo ANDROID17_FILE_HASH_OK system/etc/init/hw/init.lya-ack-platform.rc
[ "$(tb sha256sum system/etc/fstab.lya)" = "5d14077a217e76e44c6f82821c1131673fb2febdf3c3ae1930914158c4a555be  system/etc/fstab.lya" ]
echo ANDROID17_FILE_HASH_OK system/etc/fstab.lya
[ "$(tb sha256sum system/bin/rw-system.sh)" = "466946e33ee14fbbec0c4b07f696c5c49ab646400e13d268caccf74d1d188a5a  system/bin/rw-system.sh" ]
echo ANDROID17_FILE_HASH_OK system/bin/rw-system.sh
[ "$(tb sha256sum system/etc/init/init.lya-ack-bootlog.rc)" = "c5149edf838f1f52e7603c2fc41e8b30a351e7e29452cc7fb4808bf2833d3440  system/etc/init/init.lya-ack-bootlog.rc" ]
echo ANDROID17_FILE_HASH_OK system/etc/init/init.lya-ack-bootlog.rc
[ "$(tb sha256sum system/system_ext/etc/selinux/system_ext_sepolicy.cil)" = "24008d3e6a64304242b5328a2da9bfc05c831fef86ed8a8e228fba8cc0b64649  system/system_ext/etc/selinux/system_ext_sepolicy.cil" ]
echo ANDROID17_FILE_HASH_OK system/system_ext/etc/selinux/system_ext_sepolicy.cil
[ "$(tb sha256sum system/etc/init/init.lya-ack-usb.rc)" = "beadc5aaaf0e6eabd6f068f0f11a479d36745ee73e9ab82495c52f4d2b0dbc7f  system/etc/init/init.lya-ack-usb.rc" ]
echo ANDROID17_FILE_HASH_OK system/etc/init/init.lya-ack-usb.rc
[ "$(tb sha256sum system/product/etc/security/adb_keys)" = "68e76bf7c60fdfa3afd822becf9d76bf2461ee5011df9d47e67b137a319038a6  system/product/etc/security/adb_keys" ]
echo ANDROID17_FILE_HASH_OK system/product/etc/security/adb_keys
[ "$(tb sha256sum system/apex/com.android.adbd.lya_early.apex)" = "472dfbc2c33ad5538bc14b2d605a3b6d191dcf59715cd1d735ecb767866c6feb  system/apex/com.android.adbd.lya_early.apex" ]
echo ANDROID17_FILE_HASH_OK system/apex/com.android.adbd.lya_early.apex
tb grep '^ro.build.version.' system/build.prop
tb cat /proc/mounts
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
if [ "$keep_mounts" = 1 ]; then
 # PID1 verifies these files again, then unmounts the inspection mount directly.
 trap - EXIT
 echo ANDROID17_HANDOFF_MOUNTS_READY
 exit 0
fi
cd /
tb umount "$system"
mounted_system=0
detach_loop
loop_bound=0
tb umount "$stage"
mounted_stage=0
tb rmdir "$system" "$stage"
echo ACK_ANDROID17_IMAGE_READONLY_MOUNT_VERIFIED
