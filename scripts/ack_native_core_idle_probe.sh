#!/system/bin/sh
# Qualify the stock idle states with the restored recovery and live watchdog.
set -eu
[ "$#" = 2 ]
case "$2" in
    core) cluster_cpus= ;;
    cluster) cluster_cpus='6 7' ;;
    *) exit 2 ;;
esac
core_cpus='0 1 2 3 4 5'
tb() { /system/bin/toybox "$@"; }
state() { echo "/sys/devices/system/cpu/cpu$1/cpuidle/state1"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ -n "$(tb pidof lya-android-return-watchdog)" ]
for block in sdd sdd40 sdd42; do
    [ "$(tb cat "/sys/class/block/$block/ro")" = 1 ]
done
[ "$(tb sha256sum /dev/sdd40 | tb cut -d ' ' -f1)" = 8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689 ]
[ "$(tb sha256sum /dev/sdd42 | tb cut -d ' ' -f1)" = 47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25 ]
[ "$(tb cat /sys/devices/system/cpu/online)" = 0-7 ]
broadcast=$(tb cat /sys/devices/system/clockevents/broadcast/current_device)
governor=$(tb cat /sys/devices/system/cpu/cpuidle/current_governor_ro)
printf 'broadcast=%s governor=%s\n' "$broadcast" "$governor"
[ "$broadcast" = arm,sp804 ]
[ "$governor" = menu ]
tb grep -q '^IPI3:.*Timer broadcast interrupts$' /proc/interrupts
check_disabled_state() {
    node=$(state "$1")
    [ "$(tb cat "$node/name")" = "$2" ]
    [ "$(tb cat "$node/latency")" = "$3" ]
    [ "$(tb cat "$node/residency")" = "$4" ]
    [ "$(tb cat "$node/default_status")" = disabled ]
    [ "$(tb cat "$node/disable")" = 1 ]
    [ "$(tb cat "$node/usage")" = 0 ]
    [ "$(tb cat "$node/rejected")" = 0 ]
}
for cpu in $core_cpus; do
    check_disabled_state "$cpu" cpu-sleep-0 110 3000
done
if [ -n "$cluster_cpus" ]; then
    for cpu in $cluster_cpus; do
        [ "$(tb cat "/sys/devices/system/cpu/cpu$cpu/topology/cluster_cpus_list")" = 6-7 ]
        check_disabled_state "$cpu" cluster-sleep-2 6000 20000
    done
else
    [ ! -d "$(state 6)" ]
    [ ! -d "$(state 7)" ]
fi

restore() {
    for checked in $core_cpus $cluster_cpus; do
        echo 1 > "$(state "$checked")/disable"
    done
}
unqualified() {
    restore
    [ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
    [ "$(tb cat /sys/devices/system/cpu/online)" = 0-7 ]
    for checked in $core_cpus $cluster_cpus; do
        [ "$(tb cat "$(state "$checked")/disable")" = 1 ]
    done
    tb dmesg | tb grep 'LYA .*sleep\|LYA idle state' || true
    echo LYA_NATIVE_CORE_IDLE_UNQUALIFIED_AND_DISABLED
    exit 3
}
parallel_timers() {
    duration=$1
    shift
    tasks=
    for timer_cpu do
        mask=$(printf '%x' "$((1 << timer_cpu))")
        tb timeout 3 /system/bin/toybox taskset "$mask" /system/bin/toybox sleep "$duration" &
        tasks="$tasks $!"
    done
    for task in $tasks; do
        wait "$task"
    done
}
trap restore EXIT
trap 'exit 1' HUP TERM INT
for cpu in 4 5 1 2 3 0; do
    active=$(state "$cpu")
    printf 'qualifying cpu%s\n' "$cpu"
    echo 0 > "$active/disable"
    [ "$(tb cat "$active/disable")" = 0 ]
    mask=$(printf '%x' "$((1 << cpu))")
    for attempt in 1 2 3 4; do
        # A pinned timer makes each checked CPU run again after entering idle.
        tb timeout 3 /system/bin/toybox taskset "$mask" /system/bin/toybox sleep 0.03
        usage=$(tb cat "$active/usage")
        rejected=$(tb cat "$active/rejected")
        if [ "$usage" -gt 0 ] || [ "$rejected" -gt 0 ]; then break; fi
    done
    echo 1 > "$active/disable"
    [ "$(tb cat "$active/disable")" = 1 ]
    time=$(tb cat "$active/time")
    rejected=$(tb cat "$active/rejected")
    printf 'cpu%s usage=%s time_us=%s rejected=%s\n' "$cpu" "$usage" "$time" "$rejected"
    if [ "$usage" = 0 ] || [ "$time" = 0 ] || [ "$rejected" != 0 ]; then
        unqualified
    fi
done

# Exercise concurrent wakeups while the storage is still read-only.
echo 'qualifying simultaneous wakeups on CPUs 0-5'
for cpu in $core_cpus; do
    echo 0 > "$(state "$cpu")/disable"
done
parallel_timers 0.03 $core_cpus
if [ -n "$cluster_cpus" ]; then
    echo 'qualifying coupled wakeups on CPUs 6-7'
    for cpu in $cluster_cpus; do
        echo 0 > "$(state "$cpu")/disable"
    done
    for attempt in 1 2 3; do
        parallel_timers 0.28 $cluster_cpus
        if [ "$(tb cat "$(state 6)/usage")" -gt 0 ] &&
           [ "$(tb cat "$(state 7)/usage")" -gt 0 ]; then
            break
        fi
    done
    for cpu in $cluster_cpus; do
        node=$(state "$cpu")
        usage=$(tb cat "$node/usage")
        time=$(tb cat "$node/time")
        rejected=$(tb cat "$node/rejected")
        printf 'cpu%s usage=%s time_us=%s rejected=%s\n' "$cpu" "$usage" "$time" "$rejected"
        if [ "$usage" = 0 ] || [ "$time" = 0 ] || [ "$rejected" != 0 ]; then
            unqualified
        fi
    done
fi
restore
for cpu in $core_cpus $cluster_cpus; do
    node=$(state "$cpu")
    [ "$(tb cat "$node/disable")" = 1 ]
    [ "$(tb cat "$node/rejected")" = 0 ]
done
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /sys/devices/system/cpu/online)" = 0-7 ]
echo LYA_NATIVE_CORE_IDLE_VERIFIED_AND_DISABLED
