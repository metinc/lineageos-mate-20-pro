#!/system/bin/sh
# Runs in the isolated TrustedCore mount namespace.
set -eu
guest=$1
stock=$2
ui_hold=${3:-0}
[ "$(id -u)" = 0 ]
[ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]
[ "$(stat -f -c '%t' "$guest/data")" = 1021994 ]
[ "$(stat -f -c '%t' "$guest/sec_storage")" = ef53 ]
[ -L "$guest/system/vendor" ]
[ "$(readlink "$guest/system/vendor")" = /vendor ]
[ "$(stat -c '%d:%i' "$guest/vendor/bin")" != "$(stat -c '%d:%i' /vendor/bin)" ]
[ "$(stat -c '%d:%i' "$guest/vendor/lib64")" != "$(stat -c '%d:%i' /vendor/lib64)" ]
[ "$(getprop ro.board.platform)" = kirin980 ]
grep -q 'android.hardware.biometrics.fingerprint' /vendor/etc/vintf/manifest.xml
! lshal list --neat --types=b -i 2>/dev/null | grep -q 'android.hardware.biometrics.fingerprint@2.1::IBiometricsFingerprint/default'
(cd "$stock"; sha256sum -c sha256sums >/dev/null)

runtime="$guest/lya-tee-runtime/biometric"
if [ "$ui_hold" != 0 ]; then
    store=/data/vendor/lya-biometrics
    [ -d "$store/fpc" ] && [ ! -L "$store/fpc" ]
    [ -d /data/vendor_de ] && [ ! -L /data/vendor_de ]
    mkdir -p "$guest/data/fpc" "$guest/data/vendor_de"
    mount -o bind "$store/fpc" "$guest/data/fpc"
    mount -o bind /data/vendor_de "$guest/data/vendor_de"
fi
mkdir -p "$runtime/nodes" "$guest/data/fpc" "$guest/data/vendor/log/fingerprint"
chmod 0755 "$runtime"
# Show the stock name only for the identified BOE panel in this guest.
panel_revision="$guest/sys/class/backlight/lya-panel/panel_revision"
if ! panel=$(cat "$panel_revision") && [ "$ui_hold" != 0 ]; then
    # The first identity read needs a live DSI host. Reuse its cached result
    # once the panel has resumed.
    input keyevent KEYCODE_WAKEUP
    for attempt in 1 2 3 4 5; do
        sleep 1
        if panel=$(cat "$panel_revision"); then
            break
        fi
    done
fi
case "$panel" in
    V4|VN1|VN2) ;;
    *) echo 'Expected the BOE R66451 panel' >&2; exit 1 ;;
esac
# ACK DRM has no fbdev class. Assemble the legacy path on private tmpfs.
sysview="$runtime/sys"
mkdir -p "$sysview/class/graphics/fb0" "$sysview/devices" "$sysview/firmware"
printf "%s\n" "BOE_R66451 6.39' CMD TFT 1440 x 3120" > "$sysview/class/graphics/fb0/lcd_model"
chmod 0444 "$sysview/class/graphics/fb0/lcd_model"
mount -o bind "$guest/sys/devices" "$sysview/devices"
mount -o bind "$guest/sys/firmware" "$sysview/firmware"
mkdir "$sysview/class/backlight" "$sysview/class/power_supply"
mount -o bind "$guest/sys/class/backlight" "$sysview/class/backlight"
cp -a "$guest/sys/class/power_supply/." "$sysview/class/power_supply/"
if [ ! -e "$guest/sys/class/power_supply/Battery" ]; then
    [ -r "$guest/sys/class/power_supply/lya-battery/temp" ]
    ln -s lya-battery "$sysview/class/power_supply/Battery"
fi
charge="$sysview/class/hw_power/charger"
mkdir -p "$charge/charge_data" "$charge/direct_charger"
: > "$charge/charge_data/chargerType"
chmod 0444 "$charge/charge_data/chargerType"
chmod 0700 "$stock/launch-stock-fingerprint"
"$stock/launch-stock-fingerprint" bind-readonly \
    "$guest/sys/class/power_supply/lya-usb/emui_charge_type" "$charge/charge_data/chargerType"
# The ACK charger supports BC1.2 only. EMUI reports 2 when direct charge is inactive.
printf '2\n' > "$charge/direct_charger/direct_charge_succ"
chmod 0444 "$charge/direct_charger/direct_charge_succ"
mount -o rbind "$sysview" "$guest/sys"
awk -v dir="$guest/sys" '$5 == dir && / shared:/ { bad = 1 } END { exit bad }' /proc/self/mountinfo
chown 1000:1000 "$guest/data/fpc" "$guest/data/vendor/log/fingerprint"
cp "$stock/launch-stock-fingerprint" "$runtime/"
if [ "$ui_hold" != 0 ]; then
    cp "$stock/vendor/bin/hw/android.hardware.gatekeeper@1.0-service" "$guest/vendor/bin/hw/"
    chmod 0755 "$guest/vendor/bin/hw/android.hardware.gatekeeper@1.0-service"
    chcon u:object_r:hal_gatekeeper_default_exec:s0 "$guest/vendor/bin/hw/android.hardware.gatekeeper@1.0-service"
    for elf in gatekeeper.kirin980.so android.hardware.gatekeeper@1.0-impl.so; do
        cp "$stock/vendor/lib64/hw/$elf" "$guest/vendor/lib64/hw/"
        chmod 0644 "$guest/vendor/lib64/hw/$elf"
        chcon u:object_r:vendor_file:s0 "$guest/vendor/lib64/hw/$elf"
    done
fi
chmod 0755 "$runtime/launch-stock-fingerprint"
cp -R "$stock/legacy-vendor" "$runtime/"
chmod 0755 "$runtime/legacy-vendor"
chmod 0644 "$runtime"/legacy-vendor/*.so

service=vendor.huawei.hardware.biometrics.fingerprint@2.1-service
cp "$stock/vendor/bin/hw/$service" "$guest/vendor/bin/hw/"
chmod 0755 "$guest/vendor/bin/hw/$service"
chcon u:object_r:hal_fingerprint_default_exec:s0 "$guest/vendor/bin/hw/$service"
cp "$stock/vendor/lib64/hw/udfingerprint.kirin980.so" "$guest/vendor/lib64/hw/"
chmod 0644 "$guest/vendor/lib64/hw/udfingerprint.kirin980.so"
chcon u:object_r:vendor_file:s0 "$guest/vendor/lib64/hw/udfingerprint.kirin980.so"
cp "$stock/vendor/lib64/"*.so "$guest/vendor/lib64/"
for library in "$stock/vendor/lib64/"*.so; do
    dest="$guest/vendor/lib64/${library##*/}"
    chmod 0644 "$dest"
    chcon u:object_r:vendor_file:s0 "$dest"
done
for app in "$stock/vendor/bin/"*.sec; do
    dest="$guest/vendor/bin/${app##*/}"
    cp "$app" "$dest"
    chmod 0644 "$dest"
    chcon u:object_r:vendor_file:s0 "$dest"
done

config="$guest/linkerconfig/ld.config.txt"
{
    printf '%s\n' 'dir.lya-biometric-probe = /lya-tee-runtime/biometric'
    awk '/^\[lya-teec-hal\]$/ {hal=1}
        hal && /^namespace.default.search.paths =/ {
            print $0 ":/lya-tee-runtime/biometric/legacy-vendor:/vendor/${LIB}"
            hal=0
            next
        }
        {print}' "$config"
    printf '\n%s\n%s\n' '[lya-biometric-probe]' 'namespace.default.isolated = false'
    printf '%s\n' 'namespace.default.search.paths = /apex/com.android.runtime/${LIB}/bionic'
} > "$config.next"
chmod 0644 "$config.next"
mv "$config.next" "$config"

# Give only the guest's stock system UID the stock device access.
mount -t tmpfs -o private tmpfs "$guest/dev"
awk -v dev="$guest/dev" '$5 == dev && / shared:/ { bad = 1 } END { exit bad }' /proc/self/mountinfo
mount -t tmpfs -o mode=0755,dev,nosuid,noexec tmpfs "$runtime/nodes"
for node in fingerprint fingerprinthub_ud; do
    original="$guest/dev/$node"
    [ -c "$original" ]
    mknod "$runtime/nodes/$node" c \
        "$(printf '%d' "0x$(stat -c '%t' "$original")")" \
        "$(printf '%d' "0x$(stat -c '%T' "$original")")"
    chown 1000:1000 "$runtime/nodes/$node"
    chmod 0660 "$runtime/nodes/$node"
    "$runtime/launch-stock-fingerprint" bind-device "$runtime/nodes/$node" "$original"
done

out="$runtime/service.log"
service_pid=
gatekeeper_pid=
changed_attrs=
cleanup() {
    if [ -n "$gatekeeper_pid" ]; then
        kill "$gatekeeper_pid" 2>/dev/null || :
        wait "$gatekeeper_pid" 2>/dev/null || :
    fi
    if [ -n "$service_pid" ]; then
        kill "$service_pid" 2>/dev/null || :
        wait "$service_pid" 2>/dev/null || :
    fi
    for attr in $changed_attrs; do
        chmod 0400 "$attr"
        chown 0:0 "$attr"
    done
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
for name in irq ud_fingerprint_chip_info; do
    attr="$guest/sys/devices/platform/fingerprint/$name"
    [ "$(stat -c '%u:%g:%a' "$attr")" = 0:0:400 ]
    changed_attrs="$changed_attrs $attr"
    chown 0:1000 "$attr"
    chmod 0440 "$attr"
done

firmware_log=/sys/class/tc_ns_client/tc_ns_client/firmware_log
# Registration persists until reboot. Leave it untouched in quiet sessions.
if [ ! -f "$stock/quiet-session" ] && [ -e "$firmware_log" ]; then
    if head -c 1 "$firmware_log" >/dev/null 2>&1 ||
        (printf '1\n' > "$firmware_log") 2>/dev/null; then
        echo 'TrustedCore firmware capture is active.'
    else
        echo 'TrustedCore firmware capture is unavailable.' >&2
    fi
fi
# Keep secure entries in the fingerprint caller's own context during the UI trial.
set --
[ "$ui_hold" = 0 ] || set -- fingerprint-cpu0
chroot "$guest" /lya-tee-runtime/biometric/launch-stock-fingerprint "$@" > "$out" 2>&1 &
service_pid=$!
for attempt in $(seq 1 10); do
    if ! kill -0 "$service_pid" 2>/dev/null; then break; fi
    sleep 1
done
[ -r "/proc/$service_pid/status" ]
sed -n '1,30p' "$out"
logcat -d -b main -b crash --pid="$service_pid" -t 160 | tail -120
kill -0 "$service_pid"
if [ "$ui_hold" != 0 ]; then
    awk '/^Cpus_allowed_list:/ { threads++; if ($2 != "0") unpinned++ }
        END { printf "Fingerprint HAL CPU0 affinity: %d/%d threads\n", threads - unpinned, threads
            exit !(threads && !unpinned) }' /proc/"$service_pid"/task/*/status
fi
for node in fingerprint fingerprinthub_ud tc_ns_client; do
    find /proc/"$service_pid"/fd -maxdepth 1 -type l -exec readlink {} ';' |
        grep -x "$guest/dev/$node"
done
lshal list --neat --types=b -i | awk '
    $1 == "android.hardware.biometrics.fingerprint@2.1::IBiometricsFingerprint/default" { base = 1; print }
    $1 == "vendor.huawei.hardware.biometrics.fingerprint@2.1::IExtBiometricsFingerprint/default" { extension = 1; print }
    END { exit !(base && extension) }
'
echo STOCK_FINGERPRINT_HIDL_REGISTERED
[ "$ui_hold" != 0 ] || exit 0
[ -z "$(pidof gatekeeperd || :)" ]
[ "$(stat -f -c '%t' "$guest/sec_storage")" = ef53 ]
chroot "$guest" /lya-tee-runtime/biometric/launch-stock-fingerprint gatekeeper > "$runtime/gatekeeper.log" 2>&1 &
gatekeeper_pid=$!
for attempt in 1 2 3 4 5; do
    if ! kill -0 "$gatekeeper_pid" 2>/dev/null; then break; fi
    if lshal list --neat --types=b -i 2>/dev/null | grep -q 'android.hardware.gatekeeper@1.0::IGatekeeper/default'; then break; fi
    sleep 1
done
sed -n '1,30p' "$runtime/gatekeeper.log"
kill -0 "$gatekeeper_pid"
lshal list --neat --types=b -i | grep -x 'android.hardware.gatekeeper@1.0::IGatekeeper/default'
/system/bin/nsenter -t 1 -m -- /system/bin/sh "$stock/session.sh" "$stock" "$ui_hold"
