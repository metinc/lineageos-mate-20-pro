#!/system/bin/sh
# One detached diagnostic RTC cycle; preserve evidence across USB disconnect.
# Run in PID1's mount namespace on an explicitly verified PM-enabled build.
set -eu
[ "$#" = 2 ] || [ "$#" = 3 ]
boot=$1
notes=$2
mode=${3:-closed}
case "$mode" in closed|connected) ;; *) exit 2 ;; esac
case "$boot" in *[!0-9a-f-]*|'') exit 2 ;; esac
case "$notes" in *[!0-9a-f]*|'') exit 2 ;; esac
[ "${#boot}" = 36 ] && [ "${#notes}" = 64 ]
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(sha256sum /sys/kernel/notes | cut -d ' ' -f 1)" = "$notes" ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
case "$(cat /sys/power/pm_test)" in *'[freezer]'*) ;; *) exit 1 ;; esac
[ "$(cat /sys/kernel/tracing/current_tracer)" = nop ]
[ "$(cat /sys/kernel/tracing/events/enable)" = 0 ]
out=/data/local/tmp/lya-integrated-resume-$boot-$$
[ ! -e "$out" ]
mkdir "$out"
echo EVIDENCE_DIR=$out MODE=$mode
sf=$(pidof surfaceflinger)
[ -n "$sf" ]
held=0
cleanup() {
 rc=$?
 trap - EXIT
 set +e
 echo freezer > /sys/power/pm_test
 echo 0 > /sys/class/rtc/rtc0/wakealarm
 echo 0 > /sys/kernel/tracing/tracing_on
 cat /sys/kernel/tracing/trace > "$out/trace.txt"
 echo 0 > /sys/kernel/tracing/events/power/suspend_resume/enable
 [ ! -e /sys/kernel/tracing/events/dwc3/enable ] || echo 0 > /sys/kernel/tracing/events/dwc3/enable
 echo local > /sys/kernel/tracing/trace_clock
 dmesg > "$out/dmesg.txt"
 logcat -b all -d -v monotonic > "$out/logcat.txt"
 cmd wifi status > "$out/wifi-status.txt"
 dumpsys wifi > "$out/wifi-dump.txt"
 ip -4 addr show wlan0 > "$out/ip.txt"
 input keyevent 224
 [ "$held" = 0 ] || cmd power set-wakelock release PARTIAL_WAKE_LOCK
 echo RESULT_RC=$rc UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
 echo "$rc" > "$out/result-rc"
 exit "$rc"
}
trap cleanup EXIT
cmd power set-wakelock acquire PARTIAL_WAKE_LOCK
held=1
settings put system screen_off_timeout 600000
input keyevent 224
wm dismiss-keyguard
am start -a android.settings.SETTINGS
cmd wifi status
ip_before=$(ip -4 addr show wlan0 | awk '/inet / {print $2}')
[ -n "$ip_before" ]
echo WIFI_IPV4_BEFORE=$ip_before
ping -I wlan0 -c 1 -W 3 1.1.1.1
# The same reference block must survive controller suspend/resume intact.
[ "$(sha256sum /data/local/tmp/lya-ufs-direct-read-test | cut -d ' ' -f 1)" = 5333a7f0c6292c498d6c5804e0776bec9c56787a9fba5e9682d53af3568ddf91 ]
direct_read() {
 sample=$(/data/local/tmp/lya-ufs-direct-read-test)
 echo "$sample"
 [ "$sample" = 'ACK_UFS_DIRECT_READ_PASS bytes=65536 block=4096 crc32=15d59234' ]
}
direct_read
echo LYA_INTEGRATED_RESUME_BEGIN > /dev/kmsg
if [ "$mode" = closed ]; then
 echo LYA_INTEGRATED_RESUME_CLOSE_BEGIN > /dev/kmsg
 cmd wifi set-wifi-enabled disabled
 closed=0
 for attempt in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
  if dmesg | awk '/LYA_INTEGRATED_RESUME_CLOSE_BEGIN/ {start=1} start && /wlan_pm_close succ/ {ok=1} END {exit !ok}'; then closed=1; break; fi
  sleep 1
 done
 [ "$closed" = 1 ]
 echo WLAN_CLOSED_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
else
 [ "$(cat /sys/module/lya_pcie_host/parameters/host_pm)" = Y ]
 echo WLAN_KEPT_CONNECTED_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
fi
echo 0 > /sys/kernel/tracing/tracing_on
echo boot > /sys/kernel/tracing/trace_clock
echo > /sys/kernel/tracing/trace
echo 1 > /sys/kernel/tracing/events/power/suspend_resume/enable
[ ! -e /sys/kernel/tracing/events/dwc3/enable ] || echo 1 > /sys/kernel/tracing/events/dwc3/enable
echo 1 > /sys/kernel/tracing/tracing_on
input keyevent 223
sleep 2
[ "$(cat /sys/class/backlight/lya-panel/actual_brightness)" = 0 ]
echo 0 > /sys/class/rtc/rtc0/wakealarm
echo +8 > /sys/class/rtc/rtc0/wakealarm
echo RTC_TARGET=$(cat /sys/class/rtc/rtc0/wakealarm)
echo none > /sys/power/pm_test
echo SUSPEND_BEGIN_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
if echo freeze > /sys/power/state; then rc=0; else rc=$?; fi
echo freezer > /sys/power/pm_test
echo RESUME_RC=$rc UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
echo 0 > /sys/class/rtc/rtc0/wakealarm
cat /sys/power/pm_wakeup_irq
[ "$rc" = 0 ]
direct_read
echo UFS_DIRECT_BLOCK_MATCH=15d59234
input keyevent 224
wm dismiss-keyguard
am start -a android.settings.SETTINGS
# No USB/controller reset or configfs rebind: observe natural recovery only.
configured=0
attempt=0
while [ "$attempt" -lt 60 ]; do
 for state in /sys/class/udc/*/state; do
  value=$(cat "$state")
  echo USB_UPTIME=$(cut -d ' ' -f 1 /proc/uptime) STATE=$value
  [ "$value" != configured ] || configured=1
 done
 [ "$configured" = 0 ] || break
 attempt=$((attempt+1))
 sleep 1
done
echo USB_CONFIGURED=$configured
[ "$mode" != closed ] || cmd wifi set-wifi-enabled enabled
attempt=0
while ! ip -4 addr show wlan0 | grep -q 'inet '; do
 [ "$attempt" -lt 30 ] || exit 3
 attempt=$((attempt+1))
 sleep 1
done
if [ "$mode" = connected ]; then
 [ "$(ip -4 addr show wlan0 | awk '/inet / {print $2}')" = "$ip_before" ]
fi
echo WIFI_IPV4_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
cmd wifi status
ip -4 addr show wlan0
ping -I wlan0 -c 2 -W 3 1.1.1.1
input swipe 700 2400 700 700 350
[ "$(pidof surfaceflinger)" = "$sf" ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(cat /sys/class/backlight/lya-panel/actual_brightness)" -gt 0 ]
echo UI_RECOVERED_SF=$sf
[ "$configured" = 1 ]
echo INTEGRATED_RESUME_TEST_PASS
