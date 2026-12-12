#!/system/bin/sh
# Called in PID 1's mount namespace by the verified TrustedCore trial.
set -eu
stock=$1
seconds=$2
[ "$(id -u)" = 0 ]
[ "$(readlink /proc/self/ns/mnt)" = "$(readlink /proc/1/ns/mnt)" ]
[ "$(getprop ro.build.version.sdk)" = 37 ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ -z "$(pidof gatekeeperd || :)" ]
[ ! -e /system/etc/permissions/lya-fingerprint.xml ]
[ "$(sha256sum /system/framework/services.jar | cut -d ' ' -f1)" = 31303a6fba32b47c09f1527c8e3ef905e5b5c29cefbef73eba69060e10124785 ]
grep -q 'android.hardware.gatekeeper' /vendor/etc/vintf/manifest.xml
(cd "$stock"; sha256sum -c sha256sums >/dev/null)

backlight=/sys/class/backlight/lya-panel/fingerprint_hbm
notify_state=/sys/class/tc_ns_client/tc_ns_client/notify_state
[ "$(stat -c '%u:%g:%a' "$backlight")" = 0:0:600 ]
old_server=$(pidof system_server)
[ -n "$old_server" ]
[ "$(getprop init.svc.zygote)" = running ]
secondary=$(getprop init.svc.zygote_secondary)
scratch=$(mktemp -d /dev/lya-fingerprint-ui.XXXXXX)
mounted=
brightness_changed=0
framework_changed=0
touch_irq_affinity=
touch_irq_original=

restore_touch_irq() {
    [ -n "$touch_irq_affinity" ] || return 0
    printf '%s\n' "$touch_irq_original" > "$touch_irq_affinity" || return 1
    touch_irq_affinity=
}

route_touch_irq() {
    local irq base
    # Separate the verified LYA I2C7 hard IRQ from CPU0's secure entries.
    [ "$(cat "$2/cpu1/online")" = 1 ] || return 1
    irq=$(awk 'NF >= 4 && $(NF-3) == "GICv3" && $(NF-2) == 346 && $NF == "fdf0b000.i2c" {
        idx=$1; sub(/:$/, "", idx); count++
    } END { if (count == 1 && idx ~ /^[0-9]+$/) print idx; else exit 1 }' "$1/interrupts") || return 1
    base="$1/irq/$irq"
    touch_irq_original=$(cat "$base/smp_affinity_list") || return 1
    [ -n "$touch_irq_original" ] || return 1
    touch_irq_affinity="$base/smp_affinity_list"
    if printf '1\n' > "$touch_irq_affinity" &&
        [ "$(cat "$base/effective_affinity_list")" = 1 ]; then
        printf 'Fingerprint I2C7 IRQ %s is routed to CPU1.\n' "$irq"
        return 0
    fi
    restore_touch_irq || :
    return 1
}

stop_framework() {
    stop zygote_secondary || return 1
    stop zygote || return 1
    for attempt in $(seq 1 20); do
        if [ "$(getprop init.svc.zygote)" = stopped ] &&
            [ "$(getprop init.svc.zygote_secondary)" != running ] &&
            ! pidof system_server >/dev/null; then
            break
        fi
        sleep 1
    done
    [ "$(getprop init.svc.zygote)" = stopped ] &&
        [ "$(getprop init.svc.zygote_secondary)" != running ] &&
        ! pidof system_server >/dev/null || return 1
    stop gatekeeperd || return 1
    # ConnectivityService allocates network IDs again after the restart.
    # Release the old interface owners before the new framework uses them.
    stop netd || return 1
    for attempt in $(seq 1 20); do
        [ "$(getprop init.svc.netd)" != stopped ] || return 0
        sleep 1
    done
    return 1
}

start_framework() {
    start netd || return 1
    start gatekeeperd || return 1
    for attempt in $(seq 1 20); do
        if [ "$(getprop init.svc.netd)" = running ] &&
            service check netd | grep -Fxq 'Service netd: found' &&
            [ "$(getprop init.svc.gatekeeperd)" = running ] &&
            service check android.service.gatekeeper.IGateKeeperService |
                grep -Fxq 'Service android.service.gatekeeper.IGateKeeperService: found'; then
            start zygote || return 1
            [ "$secondary" != running ] || start zygote_secondary || return 1
            return 0
        fi
        sleep 1
    done
    echo 'Netd or Gatekeeper service unavailable before zygote startup.' >&2
    return 1
}

cleanup() {
    status=$?
    trap - EXIT
    trap '' HUP INT TERM PIPE
    set +e
    if [ -r "$notify_state" ]; then
        printf 'TrustedCore notifications at session end: '
        cat "$notify_state"
    fi
    if [ "$framework_changed" = 1 ]; then
        if ! stop_framework; then
            echo 'Android services did not stop for fingerprint cleanup.' >&2
            exit 1
        fi
    fi
    for target in $mounted; do
        umount "$target" || umount -l "$target" || status=1
    done
    if [ "$brightness_changed" = 1 ]; then
        printf '0\n' > "$backlight"
        chmod 0600 "$backlight"
        chown 0:0 "$backlight"
    fi
    restore_touch_irq || status=1
    rm -rf "$scratch"
    [ "$framework_changed" = 0 ] || start_framework || status=1
    exit "$status"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

bind_readonly() {
    source=$1
    target=$(readlink -f "$2")
    "$stock/launch-stock-fingerprint" bind-readonly "$source" "$target"
    mounted="$target $mounted"
    awk -v target="$target" '$5 == target && $6 ~ /^ro(,|$)/ { readonly = 1 }
        END { exit !readonly }' /proc/self/mountinfo
}
copy_context() {
    chcon "$(ls -Zd "$1" | awk '{print $1}')" "$2"
}

chmod 0700 "$stock/launch-stock-fingerprint"
cp "$stock/services.jar" "$scratch/services.jar"
chmod 0644 "$scratch/services.jar"
copy_context /system/framework/services.jar "$scratch/services.jar"
cp "$stock/gatekeeperd" "$scratch/gatekeeperd"
chmod 0755 "$scratch/gatekeeperd"
copy_context /system/bin/gatekeeperd "$scratch/gatekeeperd"
if [ -f "$stock/libhwui.so" ]; then
    [ "$(sha256sum /system/lib64/libhwui.so | cut -d ' ' -f1)" = 28e965929a0d4ac0ca69acc095cb44ffad8d2fc86bb8122858db6aee6c0c19e9 ]
    cp "$stock/libhwui.so" "$scratch/libhwui.so"
    chmod 0644 "$scratch/libhwui.so"
    copy_context /system/lib64/libhwui.so "$scratch/libhwui.so"
fi
mkdir "$scratch/permissions" "$scratch/overlay"
cp -a /system/etc/permissions/. "$scratch/permissions/"
cp -a /product/overlay/. "$scratch/overlay/"
cp "$stock/lya-fingerprint.xml" "$scratch/permissions/"
cp "$stock/LyaFingerprintOverlay.apk" "$scratch/overlay/"
chmod 0644 "$scratch/permissions/lya-fingerprint.xml" "$scratch/overlay/LyaFingerprintOverlay.apk"
copy_context /system/etc/permissions "$scratch/permissions"
copy_context /product/overlay "$scratch/overlay"
copy_context /system/etc/permissions/platform.xml "$scratch/permissions/lya-fingerprint.xml"
exemplar=$(find /product/overlay -maxdepth 1 -type f -name '*.apk' | head -1)
copy_context "$exemplar" "$scratch/overlay/LyaFingerprintOverlay.apk"

framework_changed=1
stop_framework
bind_readonly "$scratch/overlay" /product/overlay
bind_readonly "$scratch/permissions" /system/etc/permissions
bind_readonly "$scratch/gatekeeperd" /system/bin/gatekeeperd
bind_readonly "$scratch/services.jar" /system/framework/services.jar
[ "$(sha256sum /system/framework/services.jar | cut -d ' ' -f1)" = "$(sha256sum "$stock/services.jar" | cut -d ' ' -f1)" ]
if [ -f "$scratch/libhwui.so" ]; then
    bind_readonly "$scratch/libhwui.so" /system/lib64/libhwui.so
    [ "$(sha256sum /system/lib64/libhwui.so | cut -d ' ' -f1)" = "$(sha256sum "$stock/libhwui.so" | cut -d ' ' -f1)" ]
fi
brightness_changed=1
chown 0:1000 "$backlight"
chmod 0660 "$backlight"
start_framework

for i in $(seq 1 45); do
    new_server=$(pidof system_server || :)
    if [ -n "$new_server" ] && [ "$old_server" != "$new_server" ] &&
        [ "$(getprop init.svc.gatekeeperd)" = running ] &&
        service check fingerprint | grep -qx 'Service fingerprint: found' &&
        dumpsys fingerprint 2>/dev/null | grep -Fq 'FingerprintProvider\/defaultHIDL' &&
        pm list features 2>/dev/null | grep -qx 'feature:android.hardware.fingerprint'; then
        break
    fi
    sleep 2
done
[ -n "$new_server" ] && [ "$old_server" != "$new_server" ]
pm list features | grep -x 'feature:android.hardware.fingerprint'
cmd overlay list android | grep -Fx '[x] org.lineageos.overlay.lya.fingerprint'
service check fingerprint | grep -Fx 'Service fingerprint: found'
service check android.service.gatekeeper.IGateKeeperService |
    grep -Fx 'Service android.service.gatekeeper.IGateKeeperService: found'
dumpsys fingerprint | grep -Fq 'FingerprintProvider\/defaultHIDL'
lshal list --neat --types=b -i | grep -E 'biometrics.fingerprint@2.1::IBiometricsFingerprint/default|gatekeeper@1.0::IGatekeeper/default'
dumpsys fingerprint | head -80

# The HALs can register while the restarted framework is still drawing.
input keyevent KEYCODE_WAKEUP
frame_ready=0
for attempt in $(seq 1 35); do
    if [ "$(getprop init.svc.bootanim)" = stopped ] &&
        dumpsys -t 2 window displays | grep -q 'mWindowManagerDrawComplete=true' &&
        timeout 5 screencap -p > "$scratch/readiness.png" &&
        [ -s "$scratch/readiness.png" ]; then
        frame_ready=1
        break
    fi
    sleep 1
done
rm -f "$scratch/readiness.png"
if [ "$frame_ready" = 0 ]; then
    echo 'Fingerprint test stopped because the restarted Android display did not become ready.' >&2
    exit 1
fi
quiet_session=0
if [ -f "$stock/quiet-session" ]; then
    quiet_session=1
else
    route_touch_irq /proc /sys/devices/system/cpu ||
        echo 'Fingerprint I2C7 IRQ affinity could not be verified.' >&2
    if [ -r "$notify_state" ]; then
        printf 'TrustedCore notifications at session start: '
        cat "$notify_state" || :
    fi
fi
last_hardware_state=
wait_for_fingerprint_test() {
    remaining=$1
    while [ "$remaining" -gt 0 ] && [ ! -e "$stock/stop-session" ]; do
        interval=5
        if [ "$quiet_session" = 0 ] && [ -r "$notify_state" ]; then
            interval=1
            if IFS= read -r notify < "$notify_state" &&
                IFS= read -r hbm < "$backlight" &&
                irqs=$(awk '
                    $NF ~ /^(tc_ns_client|rmi4_i2c|fdf0b000\.i2c|lya-iomcu-mailbox)$/ {
                        count = 0
                        for (i = 2; i <= NF && $i ~ /^[0-9]+$/; i++)
                            count += $i
                        printf " %s=%.0f", $NF, count
                    }
                ' /proc/interrupts); then
                hardware_state="hbm=$hbm $notify$irqs"
                if [ "$hardware_state" != "$last_hardware_state" ] &&
                    read -r uptime _ < /proc/uptime; then
                    printf 'Fingerprint hardware at %s s: %s\n' "$uptime" "$hardware_state"
                    last_hardware_state=$hardware_state
                fi
            fi
        fi
        [ "$remaining" -ge "$interval" ] || interval=$remaining
        sleep "$interval"
        remaining=$((remaining - interval))
    done
}

echo ACK_FRAMEWORK_FINGERPRINT_SESSION_READY
echo "Fingerprint test window: $seconds seconds. Expiry restarts Android services."
echo 'While this session is active, enter your Android 17 pattern or PIN once, then lock and wake the phone to test fingerprint unlock.'
wait_for_fingerprint_test "$seconds"

# Settings hosts credential confirmation as well as the locked user's FallbackHome.
for attempt in $(seq 1 12); do
    [ ! -e "$stock/stop-session" ] || break
    dumpsys -t 2 window displays | awk '
        /(mCurrentFocus|mFocusedApp)=.* com\.android\.settings\// &&
        !/ com\.android\.settings\/(\.|com\.android\.settings\.)FallbackHome([[:space:]}]|$)/ {
            settings = 1
        }
        END { exit !settings }
    ' || break
    if [ "$attempt" = 1 ]; then
        echo 'Settings is in the foreground. Keeping the test open for up to two more minutes.'
    fi
    wait_for_fingerprint_test 10
done
echo 'Fingerprint test is closing. Restarting Android services.'
