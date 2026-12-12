#!/system/bin/sh
# Bound opt-in cold USB PM trials before Android can request automatic suspend.
set -eu
[ "$#" = 1 ] || [ "$#" = 2 ]
mode=${2:-bounded}
case "$mode" in bounded|automatic) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
if [ ! -e /proc/device-tree/usb2-dwc3/hisilicon,system-sleep-cold-reentry ]; then
 [ "$mode" = bounded ]
 echo ACK_USB_SYSTEM_PM_NOT_SELECTED
 exit 0
fi
[ -w /sys/power/pm_test ]
[ -w /sys/module/suspend/parameters/pm_test_delay ]
echo 1 > /sys/module/suspend/parameters/pm_test_delay
echo freezer > /sys/power/pm_test
[ "$(cat /sys/module/suspend/parameters/pm_test_delay)" = 1 ]
case "$(cat /sys/power/pm_test)" in *'[freezer]'*) ;; *) exit 1 ;; esac
echo ACK_USB_SYSTEM_PM_FREEZER_TEST_ARMED
if [ "$mode" = automatic ]; then
 [ -e /proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8 ]
 [ "$(cat /sys/module/lya_pcie_host/parameters/host_pm)" = N ]
 # Select the normal vendor transport handshake before Android first opens
 # WLAN. Its firmware ACK, traffic checks and station guard remain intact.
 echo Y > /sys/module/lya_pcie_host/parameters/host_pm
 [ "$(cat /sys/module/lya_pcie_host/parameters/host_pm)" = Y ]
 echo ACK_WLAN_SYSTEM_PM_ARMED_BEFORE_HANDOFF
fi
