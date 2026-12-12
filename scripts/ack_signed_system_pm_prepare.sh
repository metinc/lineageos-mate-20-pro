#!/system/bin/sh
# Keep suspend blocked until Android can own the matched USB/UFS/WLAN profile.
set -eu
[ -e /proc/device-tree/usb2-dwc3/hisilicon,system-sleep-cold-reentry ]
[ -e /proc/device-tree/usb2-dwc3/dwc3@ff100000/huawei,rebind-after-suspend ]
[ -e /proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8 ]
rebind=/sys/class/udc/ff100000.dwc3/rebind_after_suspend
if [ -e "$rebind" ]; then
    [ "$(/system/bin/toybox cat "$rebind")" = 1 ]
fi

echo lya-signed-boot > /sys/power/wake_lock
case " $(/system/bin/toybox cat /sys/power/wake_lock) " in
    *' lya-signed-boot '*) ;;
    *) exit 1 ;;
esac

host_pm=/sys/module/lya_pcie_host/parameters/host_pm
echo Y > "$host_pm"
[ "$(/system/bin/toybox cat "$host_pm")" = Y ]
