#!/system/bin/sh
# Short native D2 debug trace; diagnostic only, never used as a release gate.
set -eu
[ "$#" = 1 ]
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ "$(tb cat /sys/class/block/sdd40/ro)" = 1 ]
[ "$(tb cat /sys/class/block/sdd42/ro)" = 1 ]
[ "$(tb sha256sum /dev/sdd40)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
[ -x /tmp/lya-gpu-diag-v3/bin/gpu-scanout-three-identity-test ]
[ "$(tb sha256sum /tmp/lya-gpu-diag-v3/bin/gpu-scanout-three-identity-test | tb cut -d ' ' -f 1)" = 1436af45a5097b93e9abe4dd9dfde0476b719750f5c27ae82680fbff8f2fc797 ]
[ -e /proc/device-tree/boot-display@e8650000/huawei,diagnostic-rdma-debug ]
trace=/tmp/lya-rdma-debug-trace
[ ! -e "$trace" ]
tb mkdir "$trace"
mounted=0
cleanup() {
 if [ "$mounted" = 1 ]; then
  echo 0 > "$trace/tracing_on" 2>/dev/null || true
  tb umount "$trace" || return 1
 fi
 tb rmdir "$trace"
}
trap cleanup EXIT
tb mount -t tracefs tracefs "$trace"
mounted=1
echo 0 > "$trace/tracing_on"
echo > "$trace/trace"
echo 1 > "$trace/tracing_on"
rc=0
LD_LIBRARY_PATH=/tmp/lya-gpu-diag-v3/lib64 /tmp/lya-gpu-diag-v3/bin/linker64 /tmp/lya-gpu-diag-v3/bin/gpu-scanout-three-identity-test --recycle-three || rc=$?
echo 0 > "$trace/tracing_on"
echo LYA_RDMA_DEBUG_TRACE_BEGIN
if ! tb grep 'lya_rdma_debug' "$trace/trace" >/dev/null; then
 echo LYA_RDMA_DEBUG_TRACE_MISSING >&2
 [ "$rc" -ne 0 ] || rc=1
fi
# Preserve the trace header and surrounding events. Filtering here loses the
# overrun counters and prevents correlating register samples with frame IRQs.
tb cat "$trace/trace"
echo LYA_RDMA_DEBUG_TRACE_END
exit "$rc"
