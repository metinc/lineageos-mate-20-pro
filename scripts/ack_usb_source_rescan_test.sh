#!/system/bin/sh
set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(sha256sum /sys/kernel/notes | cut -d' ' -f1)" = "$2" ]
out=/data/local/tmp/lya-source-rescan-$1-$$
echo EVIDENCE_DIR=$out
mkdir "$out"
cleanup() {
 rc=$?
 trap - EXIT
 set +e
 cmd power set-wakelock release PARTIAL_WAKE_LOCK > "$out/wakelock-release.txt" 2>&1
 cmd power set-wakelock list >> "$out/wakelock-release.txt" 2>&1
 grep -q 'held=false, refCount=0' "$out/wakelock-release.txt" || rc=1
 dmesg > "$out/dmesg.txt"
 echo "$rc" > "$out/result.txt"
 echo RESCAN_RESULT=$rc
 exit "$rc"
}
trap cleanup EXIT
cmd power set-wakelock acquire PARTIAL_WAKE_LOCK
cat /sys/bus/platform/devices/usb2-dwc3/source_state > "$out/before.txt"
cat /sys/bus/platform/devices/battery-power/sample >> "$out/before.txt"
cat /sys/bus/i2c/devices/1-006b/configuration >> "$out/before.txt"
cat /sys/class/udc/ff100000.dwc3/rebind_after_suspend >> "$out/before.txt"
generation=$(sed -n 's/.* generation=\([0-9]*\).*/\1/p' "$out/before.txt")
[ -n "$generation" ]
echo RESCAN_REQUEST_UPTIME=$(cut -d' ' -f1 /proc/uptime)
echo rescan > /sys/bus/platform/devices/usb2-dwc3/source_rescan
for n in $(seq 1 20); do
 sleep 1
 cat /proc/uptime >> "$out/progress.txt"
 cat /sys/bus/platform/devices/usb2-dwc3/source_state >> "$out/progress.txt"
 current_generation=$(cat /sys/bus/platform/devices/usb2-dwc3/source_state | sed -n 's/.* generation=\([0-9]*\).*/\1/p')
 if [ "$current_generation" -gt "$generation" ] && [ -e /sys/class/udc/ff100000.dwc3/state ] && [ "$(cat /sys/class/udc/ff100000.dwc3/state)" = configured ]; then
  sleep 6
  cat /sys/bus/platform/devices/usb2-dwc3/source_state > "$out/after.txt"
  cat /sys/bus/platform/devices/battery-power/sample >> "$out/after.txt"
  cat /sys/bus/i2c/devices/1-006b/configuration >> "$out/after.txt"
  cat /sys/class/power_supply/lya-usb/usb_type >> "$out/after.txt"
  cat /sys/class/udc/ff100000.dwc3/rebind_after_suspend >> "$out/after.txt"
  cat /proc/sys/kernel/tainted >> "$out/after.txt"
  [ "$(cat /sys/class/udc/ff100000.dwc3/rebind_after_suspend)" = 1 ]
  echo RESCAN_RECOVERED_UPTIME=$(cut -d' ' -f1 /proc/uptime)
  exit 0
 fi
done
exit 1
