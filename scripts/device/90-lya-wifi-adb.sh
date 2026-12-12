#!/system/bin/sh
# User-requested WLAN ADB for the Mate 20 Pro kernel experiments.
# Install root:root, mode 0755, as /data/adb/service.d/90-lya-wifi-adb.sh.
# Magisk runs service.d scripts during late_start service mode.
set -eu

[ "$(/system/bin/getprop ro.product.device)" = HWLYA ]
# Keep the existing ADB host-key authentication requirement.
[ "$(/system/bin/getprop ro.adb.secure)" = 1 ]

/system/bin/setprop persist.adb.tcp.port 5555
if [ "$(/system/bin/getprop service.adb.tcp.port)" != 5555 ]; then
    /system/bin/setprop service.adb.tcp.port 5555
    /system/bin/setprop ctl.restart adbd
elif [ "$(/system/bin/getprop init.svc.adbd)" != running ]; then
    /system/bin/setprop ctl.start adbd
fi
/system/bin/log -p i -t LYA-WIFI-ADB 'TCP port 5555 enabled; ADB host-key authentication retained'
