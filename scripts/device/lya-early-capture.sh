#!/system/bin/sh
# Invoked by the test ramdisk at early-fs, before vendor module services.
# Keep each read independent so unavailable diagnostics cannot block boot.
umask 077
# ro.product.device is finalized later on this EMUI build. The bootloader's
# serial is already present here and pins this laboratory image to its phone.
[ -n "${1:-}" ] || exit 1
/system/bin/grep -Fq "androidboot.serialno=$1 " /proc/cmdline || exit 1
directory=/sbin/lya-early-diag
/system/bin/mkdir -p "$directory" || exit 1
exec > "$directory/capture.txt" 2>&1
/system/bin/date -u
/system/bin/uname -a
/system/bin/cat /proc/sys/kernel/random/boot_id
/system/bin/cat /proc/cmdline
/system/bin/ls -la /sys/fs/pstore /proc/balong/pstore
/system/bin/dmesg > "$directory/dmesg.txt"
for file in /sys/fs/pstore/* /proc/balong/pstore/* \
    /proc/balong/log/fastboot_log /proc/balong/log/last_fastboot_log; do
    [ -f "$file" ] || continue
    case "$file" in
        /sys/fs/pstore/*) name="sys-pstore-${file##*/}" ;;
        /proc/balong/pstore/*) name="balong-pstore-${file##*/}" ;;
        *) name="balong-${file##*/}" ;;
    esac
    /system/bin/cp "$file" "$directory/$name" || echo "copy failed: $file"
done
echo "LYA_EARLY_CAPTURE: complete" > /dev/kmsg
exit 0
