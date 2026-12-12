#!/system/bin/sh
# Run in PID 1's mount namespace on the matched Android 17 radio profile.
set -eu
boot=$1
stage=$2
tee_hold=${3:-0}
ui_hold=${4:-0}
modem=/sys/bus/platform/devices/his_modem.0/modem_sysboot_start
manifest=/vendor/etc/vintf/manifest.xml
contexts=/vendor/etc/selinux/vendor_hwservice_contexts
trace=/sys/kernel/tracing/instances/lya_radio
scratch=
runner=
wifi=
manager_changed=0
policy_changed=0
manifest_bound=0
contexts_bound=0
radio_started=0
modem_started=0
gatekeeper_paused=0

[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(getprop ro.build.version.sdk)" = 37 ]
for attempt in $(seq 1 30); do
    if [ "$(getprop sys.boot_completed)" = 1 ] &&
        [ "$(getprop hwservicemanager.ready)" = true ]; then
        break
    fi
    sleep 1
done
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(getprop hwservicemanager.ready)" = true ]
[ "$(cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
[ "$(cat /sys/module/balong_modem/parameters/private_nv)" = 1 ]
[ "$(getenforce)" = Permissive ]
[ -z "$(pidof rild teecd tee_auth_daemon || :)" ]
[ "$(sha256sum /vendor/etc/selinux/precompiled_sepolicy | cut -d ' ' -f1)" = cdc89bcab575254d90e66ebb804390a47429d9d5928527114000a8e4dee48346 ]
for node in /sys/class/block/sd*; do
    case "${node##*/}" in sdd|sdd67) continue ;; esac
    [ "$(cat "$node/ro")" = 1 ]
done
for loop in loop0 loop1 loop3; do [ "$(cat "/sys/class/block/$loop/ro")" = 1 ]; done
(cd "$stage"; sha256sum -c sha256sums >/dev/null)

cleanup() {
    status=$?
    set +e
    if [ -n "$runner" ]; then
        for spec in 'client tee_auth_daemon' 'hal libteec@2.0-ser' 'daemon teecd'; do
            set -- $spec
            if [ -s "$stage/$1.pid" ]; then
                pid=$(cat "$stage/$1.pid")
                comm=$(cat "/proc/$pid/comm" 2>/dev/null)
                exe=$(readlink "/proc/$pid/exe" 2>/dev/null)
                case "$comm:$exe" in
                    "$2":*/tee_auth_daemon|"$2":*/teecd|*:*/vendor.huawei.hardware.libteec@2.0-service)
                        kill "$pid" 2>/dev/null ;;
                esac
            fi
        done
        kill "$runner" 2>/dev/null
        wait "$runner" 2>/dev/null
    fi
    if [ "$modem_started" = 0 ]; then
        [ "$radio_started" = 0 ] || setprop ctl.stop vendor.ril-daemon
        [ "$manager_changed" = 0 ] || stop hwservicemanager
    fi
    [ "$contexts_bound" = 0 ] || umount "$contexts" || status=1
    [ "$manifest_bound" = 0 ] || umount "$manifest" || status=1
    [ "$policy_changed" = 0 ] || load_policy "$stage/live-policy-before" || status=1
    if [ "$modem_started" = 0 ] && [ "$manager_changed" = 1 ]; then start hwservicemanager; fi
    [ "$gatekeeper_paused" = 0 ] || start gatekeeperd || status=1
    [ "$wifi" != 1 ] || svc wifi enable || status=1
    printf '0\n' > "$trace/tracing_on"
    printf '0\n' > "$trace/events/enable"
    rmdir "$trace"
    [ -z "$scratch" ] || rmdir "$scratch"
    if [ "$status" != 0 ]; then echo 'Huawei radio startup did not finish' >&2; fi
    return "$status"
}

if [ -z "$(getprop ro.config.hw_notch_size)" ]; then
    setprop ro.config.hw_notch_size 686,100,377,60
fi
[ "$(getprop ro.config.hw_notch_size)" = 686,100,377,60 ]
if [ ! -c /dev/tc_ns_client ]; then
    printf '1\n' > /sys/module/lya_trustedcore/parameters/start_after_handoff
    for attempt in 1 2 3 4 5; do
        [ ! -c /dev/tc_ns_client ] || break
        sleep 1
    done
fi
[ -c /dev/tc_ns_client ]
mkdir "$trace"
trap 'cleanup; exit $?' EXIT
scratch=$(mktemp -d /dev/lya-tee-pair.XXXXXX)

! grep -q vendor.huawei.hardware.libteec "$manifest"
awk -v fragment="$stage/facts/libteec.xml" '
    /<\/manifest>/ {
        while ((getline line < fragment) > 0) if (line !~ /^<\/?manifest/) print line
        close(fragment)
    }
    {print}
' "$manifest" > "$stage/manifest.xml"
cat "$contexts" "$stage/facts/hwservice_contexts" > "$stage/hwservice_contexts"
if [ "$ui_hold" != 0 ]; then
    [ -f "$stage/fingerprint/session.sh" ]
    if [ "$(getprop init.svc.gatekeeperd)" = running ]; then
        gatekeeper_paused=1
        stop gatekeeperd
    fi
    for attempt in 1 2 3 4 5; do
        [ -n "$(pidof gatekeeperd || :)" ] || break
        sleep 1
    done
    [ -z "$(pidof gatekeeperd || :)" ]
    ! grep -q 'hardware.gatekeeper' "$stage/manifest.xml"
    sed '/<\/manifest>/i\
    <hal format="hidl"><name>android.hardware.gatekeeper</name><transport>hwbinder</transport><fqname>@1.0::IGatekeeper/default</fqname></hal>' \
        "$stage/manifest.xml" > "$stage/manifest.gatekeeper.xml"
    mv "$stage/manifest.gatekeeper.xml" "$stage/manifest.xml"
fi
if [ -f "$stage/fingerprint/run-hal" ]; then
    [ "$tee_hold" != 0 ]
    ! grep -q 'hardware.biometrics.fingerprint' "$stage/manifest.xml"
    sed '/<\/manifest>/i\
    <hal format="hidl"><name>android.hardware.biometrics.fingerprint</name><transport>hwbinder</transport><fqname>@2.1::IBiometricsFingerprint/default</fqname></hal>\
    <hal format="hidl"><name>vendor.huawei.hardware.biometrics.fingerprint</name><transport>hwbinder</transport><fqname>@2.1::IExtBiometricsFingerprint/default</fqname></hal>' \
        "$stage/manifest.xml" > "$stage/manifest.fingerprint.xml"
    mv "$stage/manifest.fingerprint.xml" "$stage/manifest.xml"
    printf '%s\n' 'vendor.huawei.hardware.biometrics.fingerprint::IExtBiometricsFingerprint u:object_r:hal_fingerprint_hwservice:s0' >> "$stage/hwservice_contexts"
fi
chcon "$(ls -Zd "$manifest" | awk '{print $1}')" "$stage/manifest.xml"
chcon "$(ls -Zd "$contexts" | awk '{print $1}')" "$stage/hwservice_contexts"
cat /sys/fs/selinux/policy > "$stage/live-policy-before"
load_policy "$stage/facts/policy-with-libteec"
policy_changed=1
stop hwservicemanager
manager_changed=1
for attempt in 1 2 3 4 5; do
    [ "$(getprop init.svc.hwservicemanager)" != stopped ] || break
    sleep 1
done
[ "$(getprop init.svc.hwservicemanager)" = stopped ]
mount -o bind,ro "$stage/manifest.xml" "$manifest"
manifest_bound=1
mount -o bind,ro "$stage/hwservice_contexts" "$contexts"
contexts_bound=1
setprop hwservicemanager.ready false
start hwservicemanager
for attempt in 1 2 3 4 5; do
    [ "$(getprop hwservicemanager.ready)" != true ] || break
    sleep 1
done
[ "$(getprop hwservicemanager.ready)" = true ]

printf '0\n' > "$trace/tracing_on"
printf '1\n' > "$trace/options/event-fork"
for event in sys_enter_ioctl sys_exit_ioctl; do
    printf '1\n' > "$trace/events/syscalls/$event/enable"
done
printf '1\n' > "$trace/tracing_on"
guest_script="$stage/guest.sh"
if [ "$ui_hold" != 0 ]; then
    [ "$(cat /sys/class/block/loop2/loop/backing_file)" = /unencrypted/lya-ack/userdata.img ]
    awk '$5 == "/data" {
        for (i = 6; i + 2 <= NF; ++i)
            if ($i == "-" && $(i + 1) == "ext4" && $(i + 2) == "/dev/block/loop2") mounted = 1
    } END { exit !mounted }' /proc/self/mountinfo
    store=/data/vendor/lya-biometrics
    [ ! -L "$store" ]
    mkdir -p "$store"
    chown 0:0 "$store"
    chmod 0700 "$store"
    for name in sec_storage sec_storage_data sec_storage_data_users fpc; do
        [ ! -L "$store/$name" ]
        if [ ! -d "$store/$name" ]; then
            mkdir -m 0700 "$store/$name"
        fi
    done
    chown 1000:1000 "$store/fpc"
    guest_script="$stage/guest-fingerprint-session.sh"
    awk -v store="$store" '
        index($0, "cp \"$stage/empty-sec-storage.img\" ") == 1 {
            print "mount -o bind " store "/sec_storage \"$guest/sec_storage\""
            print "mount -o bind " store "/sec_storage_data \"$guest/data/vendor/sec_storage_data\""
            print "mount -o bind " store "/sec_storage_data_users \"$guest/data/vendor/sec_storage_data_users\""
            replaced++
            next
        }
        index($0, "mount -t ext4 -o loop,nodev,nosuid,noexec ") == 1 { removed++; next }
        { print }
        END { exit !(replaced == 1 && removed == 1) }
    ' "$stage/guest.sh" > "$guest_script"
fi
/system/bin/unshare -m /system/bin/sh "$guest_script" "$stage" "$scratch" "$trace" > "$stage/guest.out" 2>&1 &
runner=$!
for attempt in $(seq 1 15); do
    kill -0 "$runner"
    if [ -s "$stage/hal.pid" ] && logcat -d -b main --pid="$(cat "$stage/hal.pid")" |
        grep -q 'Registration complete for vendor.huawei.hardware.libteec@2.0::ILibteecGlobal/default'; then
        : > "$stage/start-auth"
        break
    fi
    sleep 1
done
[ -f "$stage/start-auth" ]
accepted=0
for attempt in $(seq 1 15); do
    accepted=$(awk '
        /teecd.*sys_ioctl\(/ && /cmd: 0xc0047412,/ { pending[$1]=1 }
        /teecd.*sys_ioctl ->/ && $1 in pending {
            if ($NF == "0x0") accepted++
            delete pending[$1]
        }
        END { print accepted+0 }
    ' "$trace/trace")
    [ "$accepted" -lt 3 ] || break
    sleep 1
done
[ "$accepted" = 3 ]
echo STOCK_MODEM_POLICY_ACCEPTED
if [ "$tee_hold" != 0 ]; then
    daemon=$(cat "$stage/daemon.pid")
    hal=$(cat "$stage/hal.pid")
    kill -0 "$runner" "$daemon" "$hal"
    echo STOCK_TRUSTEDCORE_READY
    if [ -f "$stage/fingerprint/check.sh" ]; then
        if [ -f "$stage/fingerprint/run-hal" ] && [ ! -c /dev/fingerprinthub_ud ]; then
            printf '1\n' > /sys/bus/platform/devices/119bf000.sensorhub-boot/start
            for attempt in 1 2 3; do
                [ ! -c /dev/fingerprinthub_ud ] || break
                sleep 1
            done
            [ -c /dev/fingerprinthub_ud ]
        fi
        /system/bin/nsenter -t "$daemon" -m -- /system/bin/sh \
            "$stage/fingerprint/check.sh" "$scratch/root" "$stage/fingerprint" "$ui_hold"
    fi
    for elapsed in $(seq 1 "$tee_hold"); do
        sleep 1
        kill -0 "$runner" "$daemon" "$hal"
    done
    exit 0
fi

if [ -e /proc/device-tree/sim-hotplug-slot2/hisilicon,sim-only ] &&
    [ "$(getprop persist.radio.multisim.config)" != dsds ]; then
    setprop persist.radio.multisim.config dsds
    [ "$(getprop persist.radio.multisim.config)" = dsds ]
fi
setprop ctl.start vendor.ril-daemon
radio_started=1
ports=0
for attempt in $(seq 1 12); do
    ril=$(pidof rild || :)
    if [ -n "$ril" ]; then
        ports=$(ls -l "/proc/$ril/fd" | grep -c ' -> /dev/appvcom' || :)
        [ "$ports" -lt 12 ] || break
    fi
    sleep 1
done
[ "$ports" -ge 12 ]

wifi=$(settings get global wifi_on)
case "$wifi" in
    1) svc wifi disable ;;
    0) ;;
    *) exit 1 ;;
esac
for attempt in $(seq 1 12); do
    if cmd wifi status | grep -qx 'Wifi is disabled'; then break; fi
    sleep 1
done
cmd wifi status | grep -qx 'Wifi is disabled'
printf '1\n' > "$modem"
modem_started=1

# Telephony can cache a missing HIDL proxy before the staged RIL registers.
lshal 2>/dev/null | grep -q 'android.hardware.radio@1.4::IRadio/slot1'
old_phone=$(pidof com.android.phone)
[ -n "$old_phone" ]
kill -TERM "$old_phone"
for attempt in $(seq 1 30); do
    phone=$(pidof com.android.phone || :)
    sim=$(getprop gsm.sim.state)
    case "$sim" in
        ''|,*|UNKNOWN*|NOT_READY*|*,UNKNOWN*|*,NOT_READY*|*,) ;;
        *)
            if [ -n "$phone" ] && [ "$phone" != "$old_phone" ]; then
                case "$(getprop persist.radio.multisim.config):$sim" in
                    dsds:*,*) break ;;
                    dsds:*) ;;
                    *) break ;;
                esac
            fi ;;
    esac
    sleep 2
done
[ -n "$phone" ] && [ "$phone" != "$old_phone" ]
case "$sim" in ''|,*|UNKNOWN*|NOT_READY*|*,UNKNOWN*|*,NOT_READY*|*,) exit 1 ;; esac
case "$(getprop persist.radio.multisim.config):$sim" in dsds:*,*) ;; dsds:*) exit 1 ;; esac
printf 'SIM state %s\n' "$sim"
dumpsys isub | grep -E 'Logical SIM slot [0-9]+: subId=|mSimState\[' || :
