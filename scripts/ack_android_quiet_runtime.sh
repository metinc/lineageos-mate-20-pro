#!/system/bin/sh
# Apply after Android startup. All settings last only for this boot.
set -eu
[ "$#" = 2 ]
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(sha256sum /sys/kernel/notes | cut -d' ' -f1)" = "$2" ]
[ "$(getprop ro.build.version.sdk)" = 37 ]
[ -n "$(pidof lya-android-return-watchdog)" ]

for attempt in $(seq 1 60); do
    [ "$(getprop sys.boot_completed)" != 1 ] || break
    sleep 1
done
[ "$(getprop sys.boot_completed)" = 1 ]
for service in lya_ack_bootlog traced_perf traced_probes traced; do
    if [ "$(getprop "init.svc.$service")" = running ]; then
        setprop ctl.stop "$service"
    fi
done
for attempt in $(seq 1 20); do
    [ -n "$(pidof lya_ack_bootlog traced_perf traced_probes traced || true)" ] || break
    sleep .1
done
for service in lya_ack_bootlog traced_perf traced_probes traced; do
    state=$(getprop "init.svc.$service")
    case "$state" in stopped|'') ;; *) echo "$service: $state" >&2; exit 1 ;; esac
done
[ -z "$(pidof counters simpleperf perfetto tracebox heapprofd traced traced_probes traced_perf lya_ack_bootlog || true)" ]
setprop debug.hwui.profile false
[ "$(getprop debug.hwui.profile)" = false ]

set_checked() {
    before=$(cat "$1")
    if [ "$before" != "$2" ]; then
        echo "$2" > "$1"
    fi
    [ "$(cat "$1")" = "$2" ]
    echo "$1 $before -> $2"
}
trace=/sys/kernel/tracing
for dir in "$trace" "$trace"/instances/*; do
    [ -d "$dir" ] || continue
    set_checked "$dir/tracing_on" 0
    set_checked "$dir/events/enable" 0
done
# The trace_printk option also skips argument packing before buffer reservation.
set_checked "$trace/options/trace_printk" 0
for path in /sys/power/pm_print_times /sys/power/pm_debug_messages; do
    [ ! -e "$path" ] || set_checked "$path" 0
done
set_checked /sys/module/kernel/parameters/initcall_debug N
set_checked /sys/module/printk/parameters/ignore_loglevel N
echo 4 > /proc/sys/kernel/printk
[ "$(awk '{print $1}' /proc/sys/kernel/printk)" = 4 ]

# The Huawei PCIe and HI11XX enums use 1 for warnings. The BFGX enum uses 2.
params=/sys/module/plat_1105/parameters
for key in g_hipcie_loglevel g_hi11xx_loglevel wlan_pm_loglevel pciel_loglevel pciec_loglevel hcc_loglevel hcc_bus_loglevel hi1103_board_loglevel sdio_loglevel; do
    for path in "$params/$key" "$params/${key}_hi1105"; do
        [ ! -e "$path" ] || set_checked "$path" 1
    done
done
if [ -e /sys/hi110x_ps/loglevel ]; then
    echo 2 > /sys/hi110x_ps/loglevel
    grep -Fx 'curr loglevel=2' /sys/hi110x_ps/loglevel
fi
echo ACK_ANDROID_QUIET_RUNTIME_VERIFIED
