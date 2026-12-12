#!/system/bin/sh
# Diagnostic helper for the matching private HI1103 kernel and vendor image.
set -eu

root=/sys/hisys/boot

# Huawei's compatible-node search can see disabled nodes. Refuse to trigger
# the one-shot init unless every relevant device-tree node is explicitly on.
for node in /hi110x /hisi_wifi /hisi_bfgx /hisi_cust_cfg /pcie@f4000000 \
            /lya-pcie-clocks /wifi-pmu32kb /wifi-gpio-clocks \
            /gpio@fff0e000 /gpio@fff00000 /gpio@fff01000 /gpio@fff02000 \
            /pinctrl@fff11050 /pinctrl@fff110d4; do
    status_file="/proc/device-tree${node}/status"
    if [ ! -r "$status_file" ]; then
        echo "Wi-Fi device-tree status unavailable: $node" >&2
        exit 1
    fi
    state=$(tr -d '\000' < "$status_file")
    case "$state" in
        ok|okay) ;;
        *) echo "Wi-Fi device-tree node is not enabled: $node ($state)" >&2; exit 1 ;;
    esac
done

# Both vendor initializers are one-shot. Check the inputs required by this
# diagnostic profile before triggering either of them. Run in the namespace
# in which Android init has mounted vendor and the private firmware overlay.
case "${LYA_WIFI_NVE_BUILTIN:-0}" in
    0) [ -r /lib/firmware/huawei/lya/hi1103-nve.bin ] || {
        echo "Wi-Fi diagnostic NVE snapshot unavailable" >&2; exit 1;
    } ;;
    1) ;; # Caller must first verify the running private kernel identity.
    *) echo "Invalid LYA_WIFI_NVE_BUILTIN setting" >&2; exit 1 ;;
esac
for input in \
    /vendor/etc/cfg_laya_lx9_vb.ini \
    /vendor/firmware/hi1103/pilot/wifi_cfg \
    /vendor/firmware/hi1103/pilot/bfgx_and_wifi_cfg \
    /vendor/firmware/hi1103/pilot/bfgx_cfg \
    /vendor/firmware/hi1103/pilot/WL_ITCM.bin \
    /vendor/firmware/hi1103/pilot/PLAT_RAM_EXCEPTION.bin \
    /vendor/firmware/hi1103/pilot/VECTORS.bin \
    /vendor/firmware/hi1103/pilot/RAM_VECTOR.bin; do
    if [ ! -r "$input" ]; then
        echo "Wi-Fi diagnostic input unavailable: $input" >&2
        exit 1
    fi
done

start_one() {
    path="$root/$1"
    if [ ! -r "$path" ] || [ ! -w "$path" ]; then
        echo "Wi-Fi initialization endpoint unavailable: $path" >&2
        return 1
    fi
    state=$(cat "$path")
    case "$state" in
        running) return 0 ;;
        uninit) printf '%s\n' init > "$path" ;;
        *) echo "Wi-Fi initialization $1: $state" >&2; return 1 ;;
    esac
    state=$(cat "$path")
    if [ "$state" != running ]; then
        echo "Wi-Fi initialization $1: $state" >&2
        return 1
    fi
}

# The Wi-Fi half relies on platform resources and its return status.
start_one plat
start_one wifi

# Huawei's reference HAL waits for this specific pre-existing interface.
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if [ -d /sys/class/net/wlan0 ]; then
        # An earlier attempt with ASPM disabled before calibration timed out.
        # The opt-in experiment disables it only after initialization.
        case "${LYA_WIFI_DISABLE_PCIE_ASPM:-0}" in
            0) ;;
            1)
                for control in l0s_aspm l1_aspm; do
                    path="/sys/bus/pci/devices/0000:01:00.0/link/$control"
                    [ -w "$path" ] || { echo "Missing PCIe control: $path" >&2; exit 1; }
                    printf '0\n' > "$path"
                    [ "$(cat "$path")" = 0 ] || { echo "PCIe control did not clear: $path" >&2; exit 1; }
                done
                ;;
            *) echo 'Invalid LYA_WIFI_DISABLE_PCIE_ASPM setting' >&2; exit 1 ;;
        esac
        exit 0
    fi
    sleep 1
done
echo "Wi-Fi initialization completed but wlan0 did not appear" >&2
exit 1
