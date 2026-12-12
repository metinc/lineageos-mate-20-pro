#!/usr/bin/env bash
# Temporarily wire the experimental sources into ACK for a targeted build.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
acquire_lya_build_lock
kernel="$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel"
staged="$PROJECT_ROOT/work/lya-hi1103-kbuild"
out="${LYA_WIFI_BUILD_OUT:-/tmp/lya-wifi-config-check}"
link="$kernel/drivers/lya-hi1103"
private_nv="$PROJECT_ROOT/work/wifi-private-ramfs/lib/firmware/huawei/lya/hi1103-nve.bin"
nv_source="$PROJECT_ROOT/work/wifi-nv-reference/reference-nv-records.bin"
[[ -f "$staged/Kconfig" && -f "$staged/Makefile" && -f "$out/.config" ]] || {
    echo 'Stage the Kbuild inputs and a configured ACK output directory first.' >&2; exit 1;
}
[[ ! -e "$link" && ! -L "$link" ]] || { echo 'Kernel staging path already exists.' >&2; exit 1; }
case ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} in 0|1|resources|identity) ;; *) echo 'Unsupported experimental DT mode.' >&2; exit 1;; esac
device_calibration="${LYA_NVME_CALIBRATION:-0}"
embedded_calibration="${LYA_WIFI_EMBED_PRIVATE_NVE:-0}"
case "$device_calibration:$embedded_calibration" in
    0:0|0:1|1:0) ;;
    *) echo 'Select at most one WLAN calibration source.' >&2; exit 1 ;;
esac
if [[ $device_calibration == 1 && -n ${LYA_BATTERY_STATE_REPORT:-} ]]; then
    echo 'Device calibration cannot use an embedded battery capture.' >&2; exit 1
fi
if [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} != 0 ]] &&
   [[ ${LYA_WIFI_INCLUDE_DISABLED_DT:-0} != 1 || $device_calibration:$embedded_calibration == 0:0 ]]; then
    echo 'Experimental Wi-Fi requires the staged DT and a calibration source.' >&2; exit 1
fi
if [[ ${LYA_WIFI_EMBED_PRIVATE_NVE:-0} == 1 ]]; then
    [[ -f "$private_nv" && ! -L "$private_nv" && $(stat -c %a "$private_nv") == 600 ]] || {
        echo 'Private NVE snapshot is missing or not mode 0600.' >&2; exit 1;
    }
    cmp -s "$private_nv" "$nv_source" || { echo 'NVE snapshot differs from captured reference.' >&2; exit 1; }
    # The resulting vmlinux, Image and objects contain device-specific data.
    chmod 700 "$out"
    umask 077
fi
if rg -q 'drivers/lya-hi1103|CONFIG_LYA_HI1103_DIAGNOSTIC' "$kernel/drivers/Kconfig" "$kernel/drivers/Makefile"; then
    echo 'Kernel parent files already contain HI1103 integration.' >&2; exit 1
fi
backup=$(mktemp -d "$PROJECT_ROOT/work/lya-wifi-parent.XXXXXXXX")
cp "$kernel/drivers/Kconfig" "$backup/Kconfig"
cp "$kernel/drivers/Makefile" "$backup/Makefile"
dt_dir="$kernel/arch/arm64/boot/dts/hisilicon"
dt_base="$dt_dir/kirin980-lya-ufs-native.dts"
dt_identity="$dt_dir/kirin980-lya-hi1103-identity.dtsi"
dt_pcie="$dt_dir/kirin980-lya-pcie-draft.dtsi"
dt_bfgx="$dt_dir/kirin980-lya-bfgx-uart.dtsi"
dt_staged=0
bfgx_hash=
battery_backup="$backup/battery"
thermal_backup="$backup/thermal"
display_backup="$backup/display"
cellular_backup="$backup/cellular"
cellular_link="$kernel/drivers/lya-cellular"
kbase_backup="$backup/kbase"
kbase_link="$kernel/drivers/lya-kbase"
cleanup() {
    if [[ -L "$kbase_link" && $(readlink "$kbase_link") == "$kbase_backup" ]]; then
        rm "$kbase_link"
    fi
    if [[ -L "$cellular_link" && $(readlink "$cellular_link") == "$cellular_backup/driver" ]]; then
        rm "$cellular_link"
    fi
    if [[ -f "$cellular_backup/manifest.json" ]]; then
        python3 "$PROJECT_ROOT/scripts/ack_unified_cellular_overlay.py" restore "$cellular_backup" || {
            echo "Cellular overlay changed; inspect $cellular_backup" >&2
            return
        }
    fi
    if [[ -f "$display_backup/manifest.json" ]]; then
        python3 "$PROJECT_ROOT/scripts/ack_unified_display_overlay.py" restore "$display_backup" || {
            echo "Display overlay changed; inspect $display_backup" >&2
            return
        }
    fi
    if [[ -f "$thermal_backup/manifest.json" ]]; then
        python3 "$PROJECT_ROOT/scripts/ack_unified_thermal_overlay.py" restore "$thermal_backup" || {
            echo "Thermal overlay changed; inspect $thermal_backup" >&2
            return
        }
    fi
    if [[ -f "$battery_backup/manifest.json" ]]; then
        python3 "$PROJECT_ROOT/scripts/ack_unified_battery_overlay.py" restore "$battery_backup" || {
            echo "Battery overlay changed; inspect $battery_backup" >&2
            return
        }
    fi
    # Preserve unexpected concurrent changes for inspection rather than overwrite.
    if [[ -n "${kconfig_hash:-}" && $(sha256sum "$kernel/drivers/Kconfig" | cut -d ' ' -f 1) == "$kconfig_hash" &&
          -n "${makefile_hash:-}" && $(sha256sum "$kernel/drivers/Makefile" | cut -d ' ' -f 1) == "$makefile_hash" ]]; then
        cp "$backup/Kconfig" "$kernel/drivers/Kconfig"
        cp "$backup/Makefile" "$kernel/drivers/Makefile"
    else
        echo "Parent files changed; saved originals: $backup" >&2
        return
    fi
    if [[ -L "$link" && $(readlink "$link") == "$staged" ]]; then rm "$link"; fi
    if [[ $dt_staged == 1 ]]; then
        if [[ $(sha256sum "$dt_base" | cut -d ' ' -f 1) != "$dt_hash" ]] ||
           [[ $(sha256sum "$dt_identity" | cut -d ' ' -f 1) != "$identity_hash" ]] ||
           [[ $(sha256sum "$dt_pcie" | cut -d ' ' -f 1) != "$pcie_hash" ]] ||
           [[ -n "$bfgx_hash" && $(sha256sum "$dt_bfgx" | cut -d ' ' -f 1) != "$bfgx_hash" ]]; then
            echo "DT inputs changed; saved original: $backup" >&2
            return
        fi
        cp "$backup/ufs-native.dts" "$dt_base"
        rm "$dt_identity" "$dt_pcie"
        if [[ -n "$bfgx_hash" ]]; then rm "$dt_bfgx"; fi
    fi
    rm -rf "$backup"
}
trap cleanup EXIT
ln -s "$staged" "$link"
python3 - "$kernel/drivers/Kconfig" "${LYA_CELLULAR_SOURCE_PROBE:-}" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1]); text = p.read_text()
needle = '\nendmenu\n'
if not text.endswith(needle):
    raise SystemExit('Unexpected drivers/Kconfig ending')
sources = ['source "drivers/lya-hi1103/Kconfig"']
if sys.argv[2]:
    sources.append('source "drivers/lya-cellular/Kconfig"')
p.write_text(text[:-len(needle)] + '\n' + '\n'.join(sources) + '\n' + needle)
PY
printf '\nobj-$(CONFIG_LYA_HI1103_DIAGNOSTIC) += lya-hi1103/\n' >> "$kernel/drivers/Makefile"
if [[ -n ${LYA_CELLULAR_SOURCE_PROBE:-} ]]; then
    printf 'obj-$(CONFIG_HUAWEI_LYA_CELLULAR) += lya-cellular/\n' >> "$kernel/drivers/Makefile"
fi
kconfig_hash=$(sha256sum "$kernel/drivers/Kconfig" | cut -d ' ' -f 1)
makefile_hash=$(sha256sum "$kernel/drivers/Makefile" | cut -d ' ' -f 1)
if [[ -n ${LYA_KBASE_SOURCE:-} ]]; then
    [[ ! -e "$kbase_link" && ! -L "$kbase_link" &&
       ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == 1 && ${LYA_WIFI_INCLUDE_DISABLED_DT:-0} == 1 &&
       ${LYA_THERMAL_CONTROL:-0} == 1 && ${LYA_GPU_THERMAL_CONTROL:-0} == 1 ]] || {
        echo 'KBase probe requires the guarded LYA board.' >&2
        exit 1
    }
    kbase_flags=()
    if [[ -n ${LYA_GPU_MAX_MHZ:-} ]]; then
        kbase_flags+=(--max-mhz "$LYA_GPU_MAX_MHZ")
    fi
    if [[ ${LYA_KBASE_RUNTIME_PM:-0} == 1 ]]; then
        kbase_flags+=(--runtime-pm)
    fi
    python3 "$PROJECT_ROOT/scripts/ack_kbase_probe.py" stage "$LYA_KBASE_SOURCE" "$kbase_backup" "${kbase_flags[@]}"
    ln -s "$kbase_backup" "$kbase_link"
    cp "$kbase_backup/manifest.json" "$out/unified-kbase-inputs.json"
    printf 'obj-y += lya-kbase/\n' >> "$kernel/drivers/Makefile"
    makefile_hash=$(sha256sum "$kernel/drivers/Makefile" | cut -d ' ' -f 1)
fi
if [[ ${LYA_WIFI_INCLUDE_DISABLED_DT:-0} == 1 ]]; then
    [[ ! -e "$dt_identity" && ! -e "$dt_pcie" && ! -e "$dt_bfgx" ]] || {
        echo 'Wi-Fi DT staging paths already exist.' >&2; exit 1;
    }
    cp "$dt_base" "$backup/ufs-native.dts"
    cp "$PROJECT_ROOT/device/huawei/lya/ack/wifi/kirin980-lya-hi1103-identity.dtsi" "$dt_identity"
    cp "$PROJECT_ROOT/device/huawei/lya/ack/wifi/kirin980-lya-pcie-draft.dtsi" "$dt_pcie"
    if [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == 1 ]]; then
        python3 - "$dt_identity" "$dt_pcie" <<'PY'
from pathlib import Path
import sys
identity, pcie = map(Path, sys.argv[1:])
for path, expected in ((identity, 12), (pcie, 2)):
    text = path.read_text()
    assert text.count('status = "disabled";') == expected
    path.write_text(text.replace('status = "disabled";', 'status = "okay";'))
text = pcie.read_text()
needle = 'compatible = "huawei,lya-kirin980-pcie-experimental";'
assert text.count(needle) == 1
pcie.write_text(text.replace(needle, needle + '\n\t\thuawei,experimental-reference-dma;'))
PY
    fi
    identity_hash=$(sha256sum "$dt_identity" | cut -d ' ' -f 1)
    pcie_hash=$(sha256sum "$dt_pcie" | cut -d ' ' -f 1)
    printf '\n/include/ "kirin980-lya-hi1103-identity.dtsi"\n/include/ "kirin980-lya-pcie-draft.dtsi"\n' >> "$dt_base"
    if [[ -n ${LYA_KBASE_SOURCE:-} ]]; then
        cat >> "$dt_base" <<'EOF'

&{/gpu@e82c0000} {
	compatible = "huawei,lya-kbase-probe";
	interrupt-names = "JOB", "MMU", "GPU";
};
EOF
    fi
    if [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == resources || ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == identity ]]; then
        cat >> "$dt_base" <<'EOF'
&lya_wifi_pmu32kb { status = "okay"; };
&lya_wifi_mux25 { status = "okay"; };
&lya_wifi_mux31_33 { status = "okay"; };
&lya_wifi_gpio_clocks { status = "okay"; };
&lya_wifi_gpio25 { status = "okay"; };
&lya_wifi_gpio31 { status = "okay"; };
&lya_wifi_gpio32 { status = "okay"; };
&lya_wifi_gpio33 { status = "okay"; };
&lya_pcie_clocks { status = "okay"; };
EOF
        if [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == identity ]]; then
            cat >> "$dt_base" <<'EOF'
&lya_hi1103_identity { status = "okay"; };
&lya_hi1103_wifi { status = "okay"; };
&lya_hi1103_bfgx { status = "okay"; };
&lya_hi1103_customization { status = "okay"; };
EOF
        fi
    elif [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} != 0 && ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} != 1 ]]; then
        echo 'Unsupported experimental DT mode.' >&2; exit 1
    fi
    if [[ ${LYA_BFGX_UART:-0} == 1 ]]; then
        if [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} != 1 ]] ||
           ! cmp -s "$staged/lya-bfgx-uart-clock.c" "$PROJECT_ROOT/device/huawei/lya/ack/wifi/lya-bfgx-uart-clock.c" ||
           ! cmp -s "$staged/Makefile" "$PROJECT_ROOT/device/huawei/lya/ack/wifi/Makefile"; then
            dt_hash=$(sha256sum "$dt_base" | cut -d ' ' -f 1)
            dt_staged=1
            echo 'BFGX UART requires enabled Wi-Fi resources and current HI1103 Kbuild inputs.' >&2
            exit 1
        fi
        cp "$PROJECT_ROOT/device/huawei/lya/ack/wifi/kirin980-lya-bfgx-uart.dtsi" "$dt_bfgx"
        bfgx_hash=$(sha256sum "$dt_bfgx" | cut -d ' ' -f 1)
        printf '\n/include/ "kirin980-lya-bfgx-uart.dtsi"\n' >> "$dt_base"
    fi
    dt_hash=$(sha256sum "$dt_base" | cut -d ' ' -f 1)
    dt_staged=1
fi
if [[ -n ${LYA_BATTERY_STATE_REPORT:-} || $device_calibration == 1 ]]; then
    [[ ${LYA_WIFI_EXPERIMENTAL_ENABLE:-0} == 1 && ${LYA_WIFI_INCLUDE_DISABLED_DT:-0} == 1 ]] || {
        echo 'Unified battery builds require the enabled Wi-Fi device tree.' >&2; exit 1;
    }
    if [[ $device_calibration == 1 ]]; then
        battery_source=(--device-calibration)
    else
        battery_source=(--capture "$LYA_BATTERY_STATE_REPORT")
    fi
    python3 "$PROJECT_ROOT/scripts/ack_unified_battery_overlay.py" stage "$battery_backup" "${battery_source[@]}"
    cp "$battery_backup/manifest.json" "$out/unified-battery-inputs.json"
    chmod 600 "$out/unified-battery-inputs.json"
    "$kernel/scripts/config" --file "$out/.config" -e POWER_SUPPLY -e HUAWEI_LYA_BATTERY_POWER
fi
if [[ $device_calibration == 1 ]]; then
    "$kernel/scripts/config" --file "$out/.config" -e HUAWEI_LYA_NVME_CALIBRATION
else
    "$kernel/scripts/config" --file "$out/.config" -d HUAWEI_LYA_NVME_CALIBRATION
fi
nv_driver="$PROJECT_ROOT/device/huawei/lya/ack/wifi/lya-wifi-nve.c"
if ! cmp -s "$nv_driver" "$staged/lya-wifi-nve.c"; then
    cp -- "$nv_driver" "$staged/lya-wifi-nve.c"
fi
if [[ -n ${LYA_GPU_MAX_MHZ:-} ]] &&
   [[ ${LYA_THERMAL_CONTROL:-0} != 1 || ${LYA_GPU_THERMAL_CONTROL:-0} != 1 ]]; then
    echo 'GPU frequency scaling requires GPU thermal cooling.' >&2
    exit 1
fi
case ${LYA_STOCK_IPA:-0} in
    0) ;;
    1) [[ -n ${LYA_GPU_MAX_MHZ:-} ]] || { echo 'Stock IPA requires guarded GPU OPP scaling.' >&2; exit 1; } ;;
    *) echo 'Invalid stock IPA selection.' >&2; exit 1 ;;
esac
case ${LYA_STOCK_GPU_COOLING:-0} in
    0) ;;
    1) [[ ${LYA_STOCK_IPA:-0} == 1 && ${LYA_THERMAL_DIAGNOSTIC:-0} == 0 ]] || {
        echo 'Stock GPU cooling requires stock IPA and real temperatures.' >&2; exit 1; } ;;
    *) echo 'Invalid stock GPU cooling selection.' >&2; exit 1 ;;
esac
case ${LYA_STOCK_CPU_COOLING:-0} in
    0) ;;
    1) [[ ${LYA_STOCK_GPU_COOLING:-0} == 1 ]] || {
        echo 'Stock CPU cooling requires stock GPU cooling.' >&2; exit 1; } ;;
    *) echo 'Invalid stock CPU cooling selection.' >&2; exit 1 ;;
esac
case ${LYA_STOCK_GPU_SMOOTHING:-0} in
    0) ;;
    1) [[ ${LYA_STOCK_GPU_COOLING:-0} == 1 ]] || {
        echo 'Stock GPU smoothing requires stock GPU cooling.' >&2; exit 1; } ;;
    *) echo 'Invalid stock GPU smoothing selection.' >&2; exit 1 ;;
esac
case ${LYA_GPU_SCENE_AWARE:-0} in
    0) ;;
    1) [[ -n ${LYA_GPU_MAX_MHZ:-} ]] || { echo 'Scene-aware governor requires guarded GPU OPP scaling.' >&2; exit 1; } ;;
    *) echo 'Invalid scene-aware governor selection.' >&2; exit 1 ;;
esac
case ${LYA_FOREGROUND_SCHED:-0} in
    0) if [[ -f "$out/unified-thermal-inputs.json" ]] &&
          rg -q '"foreground_sched": true' "$out/unified-thermal-inputs.json"; then
           "$kernel/scripts/config" --file "$out/.config" -d UCLAMP_TASK_GROUP -d UCLAMP_TASK
       fi ;;
    1) [[ ${LYA_THERMAL_CONTROL:-0} == 1 ]] || { echo 'Foreground scheduling requires the unified thermal guard.' >&2; exit 1; }
       "$kernel/scripts/config" --file "$out/.config" -e UCLAMP_TASK -e UCLAMP_TASK_GROUP ;;
    *) echo 'Invalid foreground scheduling selection.' >&2; exit 1 ;;
esac
case ${LYA_CORE_IDLE_TRIAL:-0} in
    0) if [[ -f "$out/unified-thermal-inputs.json" ]] &&
          rg -q '"core_idle_trial": true' "$out/unified-thermal-inputs.json"; then
           "$kernel/scripts/config" --file "$out/.config" -d CPU_IDLE -d NO_HZ_IDLE -e HZ_PERIODIC
       fi ;;
    1|2) [[ ${LYA_THERMAL_CONTROL:-0} == 1 ]] || { echo 'Core idle trial requires the unified thermal guard.' >&2; exit 1; }
       "$kernel/scripts/config" --file "$out/.config" -e CPU_IDLE -e ARM_PSCI_CPUIDLE -d ARM_PSCI_CPUIDLE_DOMAIN \
           -d HZ_PERIODIC -e NO_HZ_IDLE -d NO_HZ_FULL -e CPU_IDLE_GOV_MENU -e ARM_TIMER_SP804 ;;
    *) echo 'Invalid core idle trial selection.' >&2; exit 1 ;;
esac
case ${LYA_THERMAL_CONTROL:-0} in
    0)
        [[ ${LYA_GPU_THERMAL_CONTROL:-0} == 0 ]] || { echo 'GPU cooling requires thermal control.' >&2; exit 1; }
        "$kernel/scripts/config" --file "$out/.config" -d HUAWEI_LYA_THERMAL -d HUAWEI_LYA_GPU_THERMAL -d THERMAL -d THERMAL_EMULATION ;;
    1)
        [[ -n ${LYA_BATTERY_STATE_REPORT:-} || $device_calibration == 1 ]] || {
            echo 'Thermal zones require the unified battery provider.' >&2; exit 1;
        }
        thermal_options=()
        case ${LYA_GPU_THERMAL_CONTROL:-0} in
            0) "$kernel/scripts/config" --file "$out/.config" -d HUAWEI_LYA_GPU_THERMAL ;;
            1) thermal_options+=(--gpu); "$kernel/scripts/config" --file "$out/.config" -e HUAWEI_LYA_GPU_THERMAL -d HUAWEI_LYA_GPU_208_DIAG ;;
            *) echo 'Invalid GPU thermal selection.' >&2; exit 1 ;;
        esac
        if [[ -n ${LYA_GPU_MAX_MHZ:-} ]]; then
            thermal_options+=(--gpu-max-mhz "$LYA_GPU_MAX_MHZ")
            "$kernel/scripts/config" --file "$out/.config" -e PM_OPP -e PM_DEVFREQ -e DEVFREQ_GOV_SIMPLE_ONDEMAND
        fi
        if [[ ${LYA_GPU_SCENE_AWARE:-0} == 1 ]]; then
            thermal_options+=(--scene-aware)
        fi
        if [[ ${LYA_CORE_IDLE_TRIAL:-0} != 0 ]]; then
            thermal_options+=(--core-idle)
        fi
        if [[ ${LYA_CORE_IDLE_TRIAL:-0} == 2 ]]; then
            thermal_options+=(--cluster-idle)
        fi
        if [[ ${LYA_STOCK_IPA:-0} == 1 ]]; then
            thermal_options+=(--stock-ipa)
        elif [[ -f "$out/unified-thermal-inputs.json" ]] &&
             rg -q '"stock_foreground_ipa": true' "$out/unified-thermal-inputs.json"; then
            "$kernel/scripts/config" --file "$out/.config" -d ENERGY_MODEL -d THERMAL_GOV_POWER_ALLOCATOR -d DEVFREQ_THERMAL
        fi
        if [[ ${LYA_STOCK_GPU_COOLING:-0} == 1 ]]; then
            thermal_options+=(--stock-gpu-cooling)
        fi
        if [[ ${LYA_STOCK_GPU_SMOOTHING:-0} == 1 ]]; then
            thermal_options+=(--stock-gpu-smoothing)
        fi
        if [[ ${LYA_STOCK_CPU_COOLING:-0} == 1 ]]; then
            thermal_options+=(--stock-cpu-cooling)
        fi
        if [[ ${LYA_FOREGROUND_SCHED:-0} == 1 ]]; then
            thermal_options+=(--foreground-sched)
        fi
        case ${LYA_THERMAL_DIAGNOSTIC:-0} in
            0) "$kernel/scripts/config" --file "$out/.config" -d THERMAL_EMULATION ;;
            1) thermal_options+=(--diagnostic); "$kernel/scripts/config" --file "$out/.config" -e THERMAL_EMULATION ;;
            *) echo 'Invalid thermal diagnostic selection.' >&2; exit 1 ;;
        esac
        python3 "$PROJECT_ROOT/scripts/ack_unified_thermal_overlay.py" stage "$thermal_backup" "${thermal_options[@]}"
        cp "$thermal_backup/manifest.json" "$out/unified-thermal-inputs.json"
        chmod 600 "$out/unified-thermal-inputs.json"
        if [[ ${LYA_STOCK_IPA:-0} == 1 ]]; then
            "$kernel/scripts/config" --file "$out/.config" -e ENERGY_MODEL -e THERMAL_GOV_POWER_ALLOCATOR -e DEVFREQ_THERMAL
        fi
        "$kernel/scripts/config" --file "$out/.config" -e THERMAL -e THERMAL_OF -e CPU_THERMAL \
            -e THERMAL_GOV_STEP_WISE -e THERMAL_DEFAULT_GOV_STEP_WISE -e HUAWEI_LYA_THERMAL
        ;;
    *) echo 'Invalid thermal control selection.' >&2; exit 1 ;;
esac
if [[ ${LYA_UNIFIED_DISPLAY:-0} == 1 ]]; then
    display_options=()
    case ${LYA_DSS_BUS_DRAIN:-0} in
        0) ;;
        1) display_options+=(--bus-drain) ;;
        *) echo 'Invalid DSS bus drain selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_SLEEP:-0} in
        0) ;;
        1) display_options+=(--panel-sleep) ;;
        *) echo 'Invalid BOE sleep selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_ULPS:-0} in
        0) ;;
        1) display_options+=(--panel-ulps) ;;
        *) echo 'Invalid BOE ULPS selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_POWER:-0} in
        0) ;;
        1) display_options+=(--panel-power) ;;
        *) echo 'Invalid BOE power selection.' >&2; exit 1 ;;
    esac
    case ${LYA_USB_SOURCE_MANAGED:-0} in
        0) ;;
        1)
            test "${LYA_CHARGE_CONTROL:-0}" = 1 || { echo "USB source management requires charge control." >&2; exit 1; }
            display_options+=(--usb-source-managed) ;;
        *) echo 'Invalid USB source manager selection.' >&2; exit 1 ;;
    esac
    case ${LYA_USB_BC12_DIAGNOSTIC:-0} in
        0) ;;
        1) display_options+=(--usb-bc12-diagnostic) ;;
        *) echo 'Invalid USB BC1.2 diagnostic selection.' >&2; exit 1 ;;
    esac
    case ${LYA_USB_SYSTEM_PM:-0} in
        0) ;;
        1) display_options+=(--usb-system-pm) ;;
        *) echo 'Invalid USB system PM selection.' >&2; exit 1 ;;
    esac
    case ${LYA_UFS_SYSTEM_PM:-0} in
        0) ;;
        1) display_options+=(--ufs-system-pm) ;;
        *) echo 'Invalid UFS system PM selection.' >&2; exit 1 ;;
    esac
    case ${LYA_RTC_WAKE:-0} in
        0) ;;
        1) display_options+=(--rtc-wake) ;;
        *) echo 'Invalid RTC wake selection.' >&2; exit 1 ;;
    esac
    case ${LYA_POWER_KEY:-0} in
        0) ;;
        1) display_options+=(--power-key) ;;
        *) echo 'Invalid power key selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_DSC:-0} in
        0) ;;
        1) display_options+=(--boe-dsc) ;;
        *) echo 'Invalid BOE DSC selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_DPHY:-0} in
        0) ;;
        1) display_options+=(--boe-dphy) ;;
        *) echo 'Invalid BOE DPHY selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_DSI_HOST:-0} in
        0) ;;
        1) display_options+=(--boe-dsi-host) ;;
        *) echo 'Invalid BOE DSI host selection.' >&2; exit 1 ;;
    esac
    case ${LYA_BOE_LDI:-0} in
        0) ;;
        1) display_options+=(--boe-ldi) ;;
        *) echo 'Invalid BOE LDI selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DSI_PCTRL:-0} in
        0) ;;
        1) display_options+=(--dsi-pctrl) ;;
        *) echo 'Invalid DSI PCTRL selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DSI_RESOURCES:-0} in
        0) ;;
        1) display_options+=(--dsi-resources) ;;
        *) echo 'Invalid DSI resources selection.' >&2; exit 1 ;;
    esac
    case ${LYA_LATCH_PRESENT:-0} in
        0) ;;
        1) display_options+=(--latch-present) ;;
        *) echo 'LYA_LATCH_PRESENT must be 0 or 1' >&2; exit 2 ;;
    esac
    case ${LYA_STOPPED_HANDOFF:-0} in
        0) ;;
        1) display_options+=(--stopped-handoff) ;;
        *) echo 'LYA_STOPPED_HANDOFF must be 0 or 1' >&2; exit 2 ;;
    esac
    case ${LYA_PORCH_WINDOW:-0} in
        0) ;;
        1) display_options+=(--porch-window) ;;
        *) echo 'LYA_PORCH_WINDOW must be 0 or 1' >&2; exit 2 ;;
    esac
    case ${LYA_CHANNEL_RESET:-0} in
        0) ;;
        1) display_options+=(--channel-reset) ;;
        *) echo 'LYA_CHANNEL_RESET must be 0 or 1' >&2; exit 2 ;;
    esac
    case ${LYA_AIF:-0} in
        0) ;;
        1) display_options+=(--aif) ;;
        *) echo 'LYA_AIF must be 0 or 1' >&2; exit 2 ;;
    esac
    case ${LYA_MIF:-0} in
        0) ;;
        1) display_options+=(--mif) ;;
        *) echo 'Invalid MIF selection.' >&2; exit 1 ;;
    esac
    case ${LYA_RDMA:-0} in
        0) ;;
        1) display_options+=(--rdma) ;;
        *) echo 'Invalid RDMA selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DFC:-0} in
        0) ;;
        1) display_options+=(--dfc) ;;
        *) echo 'Invalid DFC selection.' >&2; exit 1 ;;
    esac
    case ${LYA_OVL:-0} in
        0) ;;
        1) display_options+=(--ovl) ;;
        *) echo 'Invalid OVL selection.' >&2; exit 1 ;;
    esac
    case ${LYA_MCTL_ROUTE:-0} in
        0) ;;
        1) display_options+=(--mctl-route) ;;
        *) echo 'Invalid MCTL route selection.' >&2; exit 1 ;;
    esac
    case ${LYA_HIACE:-0} in
        0) ;;
        1) display_options+=(--hiace) ;;
        *) echo 'Invalid HIACE selection.' >&2; exit 1 ;;
    esac
    case ${LYA_COLOR_LUT:-0} in
        0) ;;
        1) display_options+=(--color-lut) ;;
        *) echo 'Invalid color LUT selection.' >&2; exit 1 ;;
    esac
    case ${LYA_FHD_SCANOUT:-0} in
        0) ;;
        1) display_options+=(--fhd-scanout) ;;
        *) echo 'Invalid FHD scanout selection.' >&2; exit 1 ;;
    esac
    case ${LYA_POST_SCF:-0} in
        0) ;;
        1) display_options+=(--post-scf) ;;
        *) echo 'Invalid post-scaler selection.' >&2; exit 1 ;;
    esac
    case ${LYA_POST_COLOR:-0} in
        0) ;;
        1) display_options+=(--post-color) ;;
        *) echo 'Invalid CSC/dither selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DSS_LP_POLICY:-0} in
        0) ;;
        1) display_options+=(--lp-policy) ;;
        *) echo 'Invalid DSS LP policy selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DPP_DBUF:-0} in
        0) ;;
        1) display_options+=(--dpp-dbuf) ;;
        *) echo 'Invalid DPP/DBUF selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DSS_CLOCKS:-0} in
        0) ;;
        1) display_options+=(--dss-clocks) ;;
        *) echo 'Invalid DSS clocks selection.' >&2; exit 1 ;;
    esac
    case ${LYA_DSS_POWER:-0} in
        0) ;;
        1) display_options+=(--dss-power) ;;
        *) echo 'Invalid DSS power selection.' >&2; exit 1 ;;
    esac
    case ${LYA_VIVOBUS_DVFS:-0} in
        0) ;;
        1) display_options+=(--vivobus-dvfs) ;;
        *) echo 'Invalid VIVOBUS DVFS selection.' >&2; exit 1 ;;
    esac
    python3 "$PROJECT_ROOT/scripts/ack_unified_display_overlay.py" stage "$display_backup" "${display_options[@]}"
    if [[ ${LYA_POWER_KEY:-0} == 1 ]]; then
        "$kernel/scripts/config" --file "$out/.config" -e INPUT_MISC -e HUAWEI_LYA_PMIC_POWERKEY
    fi
    case ${LYA_SP805_WATCHDOG:-0} in
        0) ;;
        1) "$kernel/scripts/config" --file "$out/.config" -e WATCHDOG -e ARM_SP805_WATCHDOG \
               -e WATCHDOG_HANDLE_BOOT_ENABLED -e WATCHDOG_SYSFS ;;
        *) echo 'Invalid SP805 watchdog selection.' >&2; exit 1 ;;
    esac
    cp "$display_backup/manifest.json" "$out/unified-display-inputs.json"
    chmod 600 "$out/unified-display-inputs.json"
fi
if [[ -n ${LYA_CELLULAR_SOURCE_PROBE:-} ]]; then
    [[ ${LYA_POWER_KEY:-0} == 1 && ${LYA_UNIFIED_DISPLAY:-0} == 1 &&
       ! -e "$cellular_link" && ! -L "$cellular_link" ]] || {
        echo 'Cellular staging requires the unified display and PMIC providers and an empty staging path.' >&2; exit 1;
    }
    python3 "$PROJECT_ROOT/scripts/ack_unified_cellular_overlay.py" stage "$cellular_backup" \
        --source-probe "$LYA_CELLULAR_SOURCE_PROBE"
    ln -s "$cellular_backup/driver" "$cellular_link"
    cp "$cellular_backup/manifest.json" "$out/unified-cellular-inputs.json"
    "$kernel/scripts/config" --file "$out/.config" -e HUAWEI_LYA_CELLULAR
fi
"$kernel/scripts/config" --file "$out/.config" -e LYA_HI1103_DIAGNOSTIC -e PACKET -e NETDEVICES
case ${LYA_WIFI_PACKET_TRACE:-0} in
    0) "$kernel/scripts/config" --file "$out/.config" -d LYA_HI1103_PACKET_TRACE ;;
    1) "$kernel/scripts/config" --file "$out/.config" -e LYA_HI1103_PACKET_TRACE ;;
    *) echo 'Invalid HI1103 packet trace selection.' >&2; exit 1 ;;
esac
case ${LYA_WIFI_ANDROID_PERMISSIVE:-0} in 0|1) ;; *) echo 'Invalid SELinux boot mode.' >&2; exit 1;; esac
python3 - "$out/.config" "${LYA_WIFI_ANDROID_PERMISSIVE:-0}" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
lines = p.read_text().splitlines(keepends=True)
indices = [i for i, line in enumerate(lines) if line.startswith('CONFIG_CMDLINE=')]
assert len(indices) == 1
i = indices[0]
line = lines[i].rstrip('\n')
assert line.startswith('CONFIG_CMDLINE="') and line.endswith('"')
args = line[len('CONFIG_CMDLINE="'):-1].split()
existing = [arg for arg in args if arg.startswith('androidboot.selinux=')]
assert existing in ([], ['androidboot.selinux=permissive']), existing
if sys.argv[2] == '1' and not existing:
    args.append('androidboot.selinux=permissive')
elif sys.argv[2] == '0':
    args = [arg for arg in args if arg != 'androidboot.selinux=permissive']
lines[i] = 'CONFIG_CMDLINE="' + ' '.join(args) + '"\n'
p.write_text(''.join(lines))
PY
if [[ ${LYA_WIFI_EMBED_PRIVATE_NVE:-0} == 1 ]]; then
    "$kernel/scripts/config" --file "$out/.config" \
        --set-str EXTRA_FIRMWARE huawei/lya/hi1103-nve.bin \
        --set-str EXTRA_FIRMWARE_DIR "$PROJECT_ROOT/work/wifi-private-ramfs/lib/firmware"
else
    "$kernel/scripts/config" --file "$out/.config" --set-str EXTRA_FIRMWARE ''
fi
if [[ -n ${LYA_KBASE_SOURCE:-} ]]; then
    # The KBase DT cannot bind Panfrost. Drop the unused renderer and
    # non-text kallsyms so the Android trial fits the stock gzip payload.
    "$kernel/scripts/config" --file "$out/.config" -d DRM_PANFROST -d KALLSYMS_ALL
fi
# Keep the ACK-provided bc available after /tmp cleanup (timeconst.h uses it).
# Preserve normal host tools first; do not depend on a prior shell's aliases.
export PATH="$PATH:$PROJECT_ROOT/work/kernel-ack-6.18/prebuilts/build-tools/path/linux-x86"
clang="$PROJECT_ROOT/work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/"
make -C "$kernel" O="$out" ARCH=arm64 LLVM="$clang" olddefconfig
if [[ ${LYA_FOREGROUND_SCHED:-0} == 1 ]]; then
    for option in UCLAMP_TASK UCLAMP_TASK_GROUP; do
        rg -qx "CONFIG_${option}=y" "$out/.config" || {
            echo "Foreground scheduling requires $option." >&2; exit 1;
        }
    done
fi
if [[ ${LYA_CORE_IDLE_TRIAL:-0} != 0 ]]; then
    for option in CPU_IDLE ARM_PSCI_CPUIDLE NO_HZ_IDLE CPU_IDLE_GOV_MENU ARM_TIMER_SP804; do
        rg -qx "CONFIG_${option}=y" "$out/.config" || {
            echo "Core idle trial requires $option." >&2; exit 1;
        }
    done
fi
if [[ ${LYA_CORE_IDLE_TRIAL:-0} == 2 ]]; then
    rg -qx 'CONFIG_ARCH_NEEDS_CPU_IDLE_COUPLED=y' "$out/.config" || {
        echo 'Big cluster idle requires coupled cpuidle.' >&2; exit 1;
    }
fi
if [[ -n ${LYA_CELLULAR_SOURCE_PROBE:-} ]]; then
    for option in HUAWEI_LYA_CELLULAR HUAWEI_LYA_TC_CFC HUAWEI_LYA_TC_BOOTSTRAP; do
        rg -qx "CONFIG_${option}=y" "$out/.config" || {
            echo "Cellular requires $option." >&2; exit 1;
        }
    done
fi
if [[ ${LYA_POWER_KEY:-0} == 1 ]]; then
    for option in INPUT_MISC HUAWEI_LYA_PMIC_POWERKEY REGMAP_IRQ; do
        rg -q "^CONFIG_${option}=y$" "$out/.config" || {
            echo "Native power key requires $option." >&2; exit 1;
        }
    done
fi
if [[ ${LYA_WIFI_ANDROID_PERMISSIVE:-0} == 1 ]]; then
    rg -q '^CONFIG_CMDLINE=".*(^| )androidboot\.selinux=permissive( |")' "$out/.config" || {
        echo 'Permissive Android boot argument missing from final config.' >&2; exit 1;
    }
fi
if [[ -n ${LYA_BATTERY_STATE_REPORT:-} ]]; then
    rg -q '^CONFIG_HUAWEI_LYA_BATTERY_POWER=y$' "$out/.config" || {
        echo 'Battery consumer dependencies were not enabled.' >&2; exit 1;
    }
fi
rg -q '^CONFIG_LYA_HI1103_DIAGNOSTIC=y$' "$out/.config" || {
    echo 'Kconfig did not enable the experimental target.' >&2; exit 1;
}
rg -q '^CONFIG_PACKET=y$' "$out/.config" || {
    echo 'WLAN supplicant requires CONFIG_PACKET.' >&2; exit 1;
}
rg -q '^CONFIG_NETDEVICES=y$' "$out/.config" || {
    echo 'Android DHCP requires CONFIG_NETDEVICES for SO_BINDTODEVICE.' >&2; exit 1;
}
goal="${LYA_WIFI_BUILD_GOAL:-drivers/lya-hi1103/}"
[[ "$goal" == drivers/lya-hi1103/ || "$goal" == Image ]] || {
    echo 'Unsupported Wi-Fi build goal.' >&2; exit 1;
}
make -C "$kernel" O="$out" ARCH=arm64 LLVM="$clang" -j"${BUILD_JOBS:-24}" "$goal"
