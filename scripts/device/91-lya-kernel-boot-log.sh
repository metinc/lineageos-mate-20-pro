#!/system/bin/sh
# Preserve early kernel diagnostics before the small stock ring buffer wraps.
# Install root:root, mode 0755, in /data/adb/service.d/ for the kernel tests.
set -eu
umask 077
[ "$(/system/bin/getprop ro.product.device)" = HWLYA ]
boot_id=$(/system/bin/cat /proc/sys/kernel/random/boot_id)
directory="/data/adb/lya-boot-logs/$boot_id"
/system/bin/mkdir -p "$directory"
if [ -d /sbin/lya-early-diag ]; then
    /system/bin/mkdir -p "$directory/early"
    /system/bin/cp -R /sbin/lya-early-diag/. "$directory/early/"
fi
/system/bin/dmesg > "$directory/dmesg.txt"
{
    /system/bin/date -u
    /system/bin/uname -a
    /system/bin/cat /proc/modules
    /system/bin/cat /proc/mounts
    /system/bin/getprop sys.boot_completed
    /system/bin/getprop service.adb.tcp.port
    /system/bin/getprop persist.adb.tcp.port
    /system/bin/getprop ro.adb.secure
    /system/bin/sha256sum /vendor/lib/modules/hisi_dummy_ko.ko \
        /vendor/lib/modules/sw.ko /vendor/modem/modem_driver/balong_modem.ko
} > "$directory/state.txt" 2>&1
/system/bin/sync

# A one-shot snapshot can precede a graphics-service restart or late panic.
# Keep a bounded trace on experimental boots, without delaying Android init.
case "$(/system/bin/uname -r)" in
    4.9.148-lya-*)
        (
            trap '' HUP
            ulimit -f 32768
            exec /system/bin/timeout 180 /system/bin/dmesg -w
        ) </dev/null > "$directory/late-dmesg.txt" 2> "$directory/late-dmesg-error.txt" &
        (
            trap '' HUP
            exec /system/bin/timeout 180 /system/bin/logcat -b all -v threadtime \
                -f "$directory/late-logcat.txt" -r 4096 -n 2
        ) </dev/null > "$directory/late-logcat-output.txt" 2> "$directory/late-logcat-error.txt" &
        ;;
esac
