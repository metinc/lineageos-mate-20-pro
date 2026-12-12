#!/system/bin/sh
# The supervisor independently verifies the read-only recovery hashes and
# starts the watchdog before making these opt-in platform probes possible.
set -eu
[ "$#" -ge 1 ] && [ "$#" -le 3 ]
boot_id=$1
version=${2:-v2}
backend=${3:-panfrost}
case "$version" in v2|v3) ;; *) exit 1;; esac
case "$backend" in panfrost|kbase) ;; *) exit 1;; esac
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/class/block/sdd/ro)" = 1 ]
[ "$(tb cat /sys/class/block/sdd40/ro)" = 1 ]
[ "$(tb cat /sys/class/block/sdd42/ro)" = 1 ]
[ "$(tb sha256sum /dev/sdd40)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
gate=/sys/module/lya_gpu_diag_gate/parameters/armed
[ "$(tb cat "$gate")" = N ]
if [ "$backend" = panfrost ]; then
 [ -x "/tmp/lya-gpu-diag-$version/bin/gpu-scanout-test" ]
else
 [ -x /tmp/lya-kbase-probe ]
 [ ! -e /dev/mali0 ]
fi
[ ! -e /tmp/lya-gpu-diagnostic-arm ]
[ ! -e /tmp/lya-gpu-diagnostic-arm.tmp ]
umask 077
printf 'LYA_GPU_DIAGNOSTIC_ARM\n' > /tmp/lya-gpu-diagnostic-arm.tmp
tb mv /tmp/lya-gpu-diagnostic-arm.tmp /tmp/lya-gpu-diagnostic-arm
for n in $(tb seq 1 60); do
 if [ "$(tb cat "$gate")" = Y ]; then
  # The supervisor may arm the gate before deferred probes have completed.
  # Do not start EGL until the actual GPU/render node and display are ready.
  gpu_driver=$(tb readlink /sys/bus/platform/devices/e82c0000.gpu/driver 2>/dev/null || true)
  if [ "$backend" = kbase ]; then
   if [ "$gpu_driver" = '../../../bus/platform/drivers/mali' ] && [ -c /dev/mali0 ]; then
    echo GPU_DIAG_WATCHDOG_GATE_ARMED
    exit 0
   fi
   tb sleep 1
   continue
  fi
  display_driver=$(tb readlink /sys/bus/platform/devices/e8650000.boot-display/driver 2>/dev/null || true)
  for node in /dev/dri/renderD*; do
   if [ -c "$node" ] && [ "$gpu_driver" = '../../../bus/platform/drivers/panfrost' ] &&
      [ "$display_driver" = '../../../bus/platform/drivers/lya-boot-display' ]; then
    echo GPU_DIAG_WATCHDOG_GATE_ARMED
    exit 0
   fi
  done
 fi
 tb sleep 1
done
echo GPU_DIAG_GATE_OR_PROBES_NOT_READY >&2
exit 1
