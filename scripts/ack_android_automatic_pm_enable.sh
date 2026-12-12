#!/system/bin/sh
# Release only the startup freezer guard after the matched Android profile.
set -eu
[ "$#" = 2 ] || [ "$#" = 3 ]
profile=${3:-standard}
case "$profile" in standard|retained-wifi) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(sha256sum /sys/kernel/notes | cut -d ' ' -f 1)" = "$2" ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ -e /proc/device-tree/usb2-dwc3/hisilicon,system-sleep-cold-reentry ]
[ -e /proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8 ]
[ "$(cat /sys/module/lya_pcie_host/parameters/host_pm)" = Y ]
[ "$(getprop vendor.hwc.drm.lya_release_sync)" = 1 ]
[ "$(cat /sys/class/udc/ff100000.dwc3/rebind_after_suspend)" = 1 ]
case "$(cat /sys/power/pm_test)" in *'[freezer]'*) ;; *) exit 1 ;; esac
ready=0
for attempt in $(seq 1 60); do
 if [ "$(getprop sys.boot_completed)" = 1 ]; then ready=1; break; fi
 sleep 1
done
[ "$ready" = 1 ]
[ -n "$(pidof surfaceflinger)" ]
[ -n "$(pidof android.system.suspend-service)" ]
# Keep the screen awake while the launcher finishes recording its report.
# Android owns future suspend requests; do not write state or wakeup_count.
input keyevent 224
wm dismiss-keyguard
lit=0
for attempt in $(seq 1 30); do
 if [ "$(cat /sys/class/backlight/lya-panel/actual_brightness)" -gt 0 ]; then lit=1; break; fi
 sleep 0.1
done
[ "$lit" = 1 ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
if [ "$profile" = retained-wifi ]; then
    params=/sys/module/lya_pcie_host/parameters
    [ "$(cat "$params/wowlan")" = Y ]
    [ "$(cat "$params/station_pm")" = N ]
    iw phy phy0 wowlan show | grep -Fq 'WoWLAN is disabled'
    saved_ps=
    restore_wifi() {
        set +e
        echo freezer > /sys/power/pm_test
        iw phy phy0 wowlan disable
        echo N > "$params/station_pm"
        if [ -n "$saved_ps" ]; then iw dev wlan0 set power_save "$saved_ps"; fi
    }
    trap restore_wifi EXIT
    echo Y > "$params/station_pm"
    [ "$(cat "$params/station_pm")" = Y ]
    if [ -r /sys/class/net/wlan0/operstate ] &&
       [ "$(cat /sys/class/net/wlan0/operstate)" = up ]; then
        saved_ps=$(iw dev wlan0 get power_save | awk '{print $NF}')
        case "$saved_ps" in on|off) ;; *) exit 1 ;; esac
        iw dev wlan0 set power_save off
        iw dev wlan0 set power_save on
        iw dev wlan0 get power_save | grep -Fxq 'Power save: on'
    fi
    iw phy phy0 wowlan enable any
    iw phy phy0 wowlan show | grep -Fq 'wake up on special any trigger'
fi
echo none > /sys/power/pm_test
case "$(cat /sys/power/pm_test)" in *'[none]'*|none) ;; *) exit 1 ;; esac
if [ "$profile" = retained-wifi ]; then
    trap - EXIT
    echo ACK_ANDROID_RETAINED_WIFI_STANDBY_ENABLED
fi
echo ACK_ANDROID_AUTOMATIC_SYSTEM_PM_ENABLED
