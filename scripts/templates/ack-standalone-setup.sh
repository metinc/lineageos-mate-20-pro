#!/system/bin/sh
set -eu
export PATH=/system/bin
tb() { /system/bin/toybox "$@"; }
boot=$1
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]

for step in $(tb seq 1 60); do
    if [ -b /dev/sdd40 ] && [ -b /dev/sdd42 ] && [ -b /dev/sdd67 ]; then
        break
    fi
    tb sleep 1
done
case "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd67/uevent)" in
    userdata|userdata_a) ;;
    *) exit 1 ;;
esac
for node in /sys/class/block/sd*; do
    tb blockdev --setro "/dev/${node##*/}"
    [ "$(tb cat "$node/ro")" = 1 ]
done

gate=/sys/module/lya_gpu_diag_gate/parameters/armed
[ "$(tb cat "$gate")" = N ]
echo 1 > "$gate"
[ "$(tb cat "$gate")" = Y ]
for target in lya-gpu-power e8612000.dss-irq; do
    echo "$target" > /sys/bus/platform/drivers_probe || true
done

for step in $(tb seq 1 45); do
    if [ -c /dev/mali0 ] &&
       [ "$(tb readlink /sys/bus/platform/devices/e8650000.boot-display/driver)" = ../../../bus/platform/drivers/lya-boot-display ]; then
        break
    fi
    tb sleep 1
done
[ -c /dev/mali0 ]
[ "$(tb readlink /sys/bus/platform/devices/e82c0000.gpu/driver)" = ../../../bus/platform/drivers/mali ]
[ "$(tb readlink /sys/bus/platform/devices/e8650000.boot-display/driver)" = ../../../bus/platform/drivers/lya-boot-display ]

/system/bin/sh /sbin/ack_display_backlight_prepare.sh "$boot"
/system/bin/sh /sbin/ack_usb_system_pm_test_prepare.sh "$boot" automatic
/system/bin/sh /sbin/lya-standalone-mounts "$boot"
