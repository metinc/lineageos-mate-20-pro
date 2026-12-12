#!/system/bin/sh
# Temporary comparison only, in the running Android PID1 mount namespace.
# SurfaceFlinger transaction 1008 is the documented debug switch in this
# pinned Android source. It still sends the rendered client target to the HWC.
set -eu
[ "$#" = 1 ]
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(getprop ro.build.version.sdk)" = 37 ]
setenforce 0
tries=0
while [ "$tries" -lt 120 ]; do
    if service check SurfaceFlinger 2>/dev/null | grep -q '^Service SurfaceFlinger: found'; then
        service call SurfaceFlinger 1008 i32 1
        echo ACK_FORCED_CLIENT_COMPOSITION_REQUESTED
        exit 0
    fi
    tries=$((tries + 1))
    sleep 1
done
echo ACK_SURFACEFLINGER_NOT_AVAILABLE >&2
exit 1
