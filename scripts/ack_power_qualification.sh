#!/system/bin/sh
# Run detached in PID1's mount namespace on the source-managed Android trial.
# Start with the screen awake. "sleep" requests screen-off, while "observe"
# leaves the physical power key and cable transitions to the operator.
set -eu
[ "$#" = 5 ]
boot=$1
notes=$2
duration=$3
mode=$4
alarm_sha=$5
case "$duration" in 15|30) ;; *) exit 2 ;; esac
case "$mode" in sleep|observe) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(sha256sum /sys/kernel/notes | cut -d ' ' -f 1)" = "$notes" ]
[ "$(getprop ro.build.version.sdk)" = 37 ]
[ "$(getprop ro.lya.data_mode)" = persistent ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
case "$(cat /sys/power/pm_test)" in *'[none]'*|none) ;; *) exit 1 ;; esac

alarm=/data/local/tmp/lya-charge-alarm-wake
[ "$(sha256sum "$alarm" | cut -d ' ' -f 1)" = "$alarm_sha" ]
platform=/sys/bus/platform/devices
power=$platform/battery-power
source=$platform/usb2-dwc3/source_state
grep -q '^managed=1 ' "$source"
brightness=/sys/class/backlight/lya-panel/actual_brightness
if ! [ "$(cat "$brightness")" -gt 0 ]; then
 echo 'Start the observation with the display awake.' >&2
 exit 1
fi

out=$(mktemp -d "/data/local/tmp/lya-power-$boot.XXXXXX")
trace=/sys/kernel/tracing/instances/${out##*/}
echo "EVIDENCE_DIR=$out"
mkdir "$trace"
cleanup() {
 rc=$?
 trap - EXIT
 set +e
 echo 0 > "$trace/tracing_on"
 cat "$trace/trace" > "$out/trace.txt" || rc=1
 rmdir "$trace" || rc=1
 echo "$rc" > "$out/result.txt" || rc=1
 if ! sync; then
  rc=1
  echo "$rc" > "$out/result.txt"
 fi
 exit "$rc"
}
trap cleanup EXIT

snapshot() {
 for node in /proc/uptime /proc/sys/kernel/tainted /proc/interrupts \
     "$brightness" /sys/power/suspend_stats/success /sys/power/suspend_stats/fail \
     /sys/power/suspend_stats/last_failed_dev /sys/power/suspend_stats/last_failed_errno \
     /sys/power/suspend_stats/last_failed_step \
     "$source" "$platform/pmic-powerkey/vbus_state" "$power/sample" \
     "$power/charging_sleep_state" "$platform/coul-observer/sample" \
     "$platform/coul-observer/charge_anchor" \
     /sys/class/power_supply/lya-usb/usb_type \
     /sys/class/power_supply/lya-usb/uevent /sys/class/power_supply/lya-battery/uevent \
     /sys/bus/i2c/devices/1-006b/configuration; do
  printf '\n[%s]\n' "$node"
  cat "$node" || printf 'read failed (%s)\n' "$?"
 done
 printf '\n[pm_wakeup_irq]\n'
 cat /sys/power/pm_wakeup_irq || :
 printf '\n[SurfaceFlinger]\n'
 pidof surfaceflinger
}

echo 0 > "$trace/tracing_on"
echo boot > "$trace/trace_clock"
echo 'adapter_nr == 1 && addr == 0x6b && len > 1' > "$trace/events/i2c/i2c_write/filter"
for event in power/suspend_resume power/wakeup_source_activate \
    power/wakeup_source_deactivate alarmtimer/alarmtimer_suspend \
    alarmtimer/alarmtimer_fired i2c/i2c_write; do
 echo 1 > "$trace/events/$event/enable"
done
snapshot > "$out/before.txt" 2>&1
sync
echo 1 > "$trace/tracing_on"
"$alarm" "$duration" "$out/alarm-ready.txt" > "$out/alarm.txt" 2>&1 &
alarm_pid=$!
attempt=0
until [ -s "$out/alarm-ready.txt" ]; do
 attempt=$((attempt+1))
 [ "$attempt" -le 20 ]
 sleep 0.1
done
echo "LYA_POWER_QUALIFICATION_BEGIN mode=$mode" > "$trace/trace_marker"
echo "LYA_POWER_QUALIFICATION_BEGIN boot=$boot mode=$mode" > /dev/kmsg
[ "$mode" != sleep ] || input keyevent 223
wait "$alarm_pid"
echo LYA_POWER_QUALIFICATION_END > "$trace/trace_marker"
echo "LYA_POWER_QUALIFICATION_END boot=$boot mode=$mode" > /dev/kmsg
echo 0 > "$trace/tracing_on"
snapshot > "$out/after.txt" 2>&1
[ "$mode" != sleep ] || input keyevent 224
dmesg > "$out/dmesg.txt"
dumpsys battery > "$out/android-battery.txt"
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
