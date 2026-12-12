#!/system/bin/sh
# Grant the Android composer its two standard backlight controls before handoff.
set -eu
[ "$#" = 1 ]
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
if [ ! -e /proc/device-tree/boot-display@e8650000/huawei,experimental-boe-sleep ]; then
 echo ACK_BACKLIGHT_NOT_SELECTED
 exit 0
fi
node=/sys/class/backlight/lya-panel
[ "$(tb readlink -f "$node/device")" = /sys/devices/platform/e8650000.boot-display ]
[ "$(tb cat "$node/max_brightness")" = 4095 ]
[ "$(tb cat "$node/type")" = raw ]
for attribute in brightness bl_power; do
 tb chown 1000:1003 "$node/$attribute"
 tb chmod 0660 "$node/$attribute"
 [ "$(tb stat -c '%a %u %g' "$node/$attribute")" = '660 1000 1003' ]
done
echo ACK_BACKLIGHT_COMPOSER_PERMISSIONS_READY
