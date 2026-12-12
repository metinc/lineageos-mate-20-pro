#!/usr/bin/env bash
# One iterative Android 17 kernel: Wi-Fi, battery and Mali in the same image.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
if [[ $# != 2 ]]; then
    echo "Usage: $0 <fresh-battery-capture.json|release-calibration-dir|--device-calibration> <new-image-label>" >&2
    exit 2
fi
capture=
export LYA_NVME_CALIBRATION=0 LYA_NVME_SENSORS=
if [[ $1 == --device-calibration ]]; then
    export LYA_NVME_CALIBRATION=1
    unset LYA_MOTION_CALIBRATION LYA_LIGHT_CALIBRATION LYA_PROXIMITY_CALIBRATION
    unset LYA_PRESSURE_CALIBRATION LYA_MAGNETOMETER_CALIBRATION LYA_SAR_CALIBRATION
    if [[ -n ${LYA_BLUETOOTH_ADDRESS_FILE:-} ]]; then
        echo 'Device-calibrated kernels cannot embed a Bluetooth address.' >&2; exit 1
    fi
else
    capture=$(realpath "$1")
fi
label=$2
out="$PROJECT_ROOT/work/lya-wifi-private-build"
[[ $label =~ ^[a-z0-9][a-z0-9_-]{0,31}$ ]] || { echo 'Invalid image label.' >&2; exit 1; }
if [[ -d $capture ]]; then
    export LYA_MOTION_CALIBRATION="$capture/motion/capture.json"
    export LYA_LIGHT_CALIBRATION="$capture/light/capture.json"
    export LYA_PROXIMITY_CALIBRATION="$capture/proximity/capture.json"
    export LYA_PRESSURE_CALIBRATION="$capture/pressure/capture.json"
    export LYA_MAGNETOMETER_CALIBRATION="$capture/magnetometer/capture.json"
    if [[ -f $capture/sar/capture.json ]]; then
        export LYA_SAR_CALIBRATION="$capture/sar/capture.json"
    else
        unset LYA_SAR_CALIBRATION
    fi
    capture="$capture/battery/capture.json"
fi
[[ $LYA_NVME_CALIBRATION == 1 || -f "$capture" ]] || { echo 'Battery calibration capture missing.' >&2; exit 1; }
if [[ -n ${LYA_CELLULAR_SOURCE_PROBE:-} && -z ${LYA_WIFI_HANDOFF_CPIO:-} ]]; then
    echo 'The cellular build requires its matched modem storage handoff.' >&2; exit 1
fi
handoff_mode=default
handoff=
signed_system_pm=0
if [[ -n ${LYA_WIFI_HANDOFF_CPIO:-} ]]; then
    handoff=$(realpath "$LYA_WIFI_HANDOFF_CPIO")
    [[ $handoff == "$PROJECT_ROOT/work/"*.cpio && -f $handoff ]] || {
        echo 'Expected a prepared handoff cpio inside work/.' >&2; exit 1;
    }
    handoff_mode=matched
    signed_manifest="$(dirname -- "$handoff")/signed-handoff-manifest.json"
    if [[ -f $signed_manifest ]]; then
        signed_features=$(python3 - "$handoff" "$signed_manifest" <<'PY'
import hashlib
import json
import os
from pathlib import Path
import sys

archive, manifest = map(Path, sys.argv[1:])
record = json.loads(manifest.read_text())
with archive.open('rb') as stream:
    actual = hashlib.file_digest(stream, 'sha256').hexdigest()
if actual != record['archive_sha256']:
    raise SystemExit('Signed user handoff archive differs from its manifest')
device_calibration = os.environ.get('LYA_NVME_CALIBRATION') == '1'
if record.get('sensors') and not device_calibration:
    for name in ('LYA_MOTION_CALIBRATION', 'LYA_LIGHT_CALIBRATION', 'LYA_PROXIMITY_CALIBRATION'):
        if not Path(os.environ.get(name, '')).is_file():
            raise SystemExit(f'Signed user Sensors HAL requires {name}')
for sensor, setting in (('pressure', 'LYA_PRESSURE_CALIBRATION'),
                        ('magnetometer', 'LYA_MAGNETOMETER_CALIBRATION')):
    if record.get(sensor) is True and (not record.get('sensors') or
            (not device_calibration and not Path(os.environ.get(setting, '')).is_file())):
        raise SystemExit(f'Signed {sensor} trial requires the Sensors HAL and {setting}')
print(int(record.get('nfc') is True),
      int(any(record.get(name) is True for name in ('bluetooth', 'gnss'))),
      int(record.get('audio') is True),
      int(record.get('vibrator') is True),
      int(record.get('camera') is True),
      record.get('gpu_backend', 'panfrost'),
      int(record.get('system_pm') is True),
      int(record.get('retained_wifi') is True),
      ','.join(name for name in ('sensors', 'pressure', 'magnetometer') if record.get(name)))
PY
        )
        read -r signed_nfc signed_bfgx signed_audio signed_vibrator signed_camera signed_gpu signed_system_pm signed_retained_wifi signed_sensors <<< "$signed_features"
        if [[ $LYA_NVME_CALIBRATION == 1 ]]; then
            export LYA_NVME_SENSORS="$signed_sensors"
        fi
        if [[ $signed_retained_wifi == 1 && $signed_system_pm != 1 ]]; then
            echo 'Signed retained Wi-Fi requires the system PM handoff.' >&2; exit 1
        fi
        if [[ ${LYA_WIFI_ANDROID_PERMISSIVE:-0} != 0 ]]; then
            echo 'Signed user handoff requires enforcing SELinux.' >&2; exit 1
        fi
        case "$signed_gpu" in
            panfrost)
                if [[ -n ${LYA_KBASE_SOURCE:-} ]]; then
                    echo 'The signed Mesa EGL package requires the Panfrost kernel driver.' >&2; exit 1
                fi
                ;;
            kbase)
                export LYA_KBASE_SOURCE="${LYA_KBASE_SOURCE:-$PROJECT_ROOT/work/android-performance/mesa-26.3.1/kbase-feasibility/google-android16/source.tar.gz}"
                export LYA_KBASE_RUNTIME_PM=1 LYA_GPU_MAX_MHZ="${LYA_GPU_MAX_MHZ:-720}"
                ;;
            *) echo 'Unsupported signed GPU backend.' >&2; exit 1 ;;
        esac
        if [[ ! -f ${LYA_CELLULAR_SOURCE_PROBE:-} ]]; then
            echo 'Signed user handoff requires the matched TrustedCore and modem source report.' >&2
            exit 1
        fi
        handoff_mode=signed
        LYA_QUIET_BOOT=1
        LYA_POWER_KEY=1
        export LYA_USB_SOURCE_MANAGED=1 LYA_CHARGE_CONTROL=1 LYA_USB_BC12_DIAGNOSTIC=0
        export LYA_FINGERPRINT=1
        export LYA_NFC="$signed_nfc"
        export LYA_FRAMEWORK_AUDIO="$signed_audio"
        export LYA_PMIC_VIBRATOR="$signed_vibrator"
        export LYA_HISP200_RELEASE="$signed_camera"
        if [[ $signed_camera == 1 ]]; then
            export LYA_TORCH=1 LYA_HISP200_MEMORY=1 LYA_HISP200_CLOCK_TRIAL=1
            export LYA_HISP200_BOOT_TRIAL=1 LYA_HISP200_VIDEO=1
            export LYA_IMX600_POWER=1 LYA_IMX600_CLOCK_TRIAL=1 LYA_IMX600_SENSOR_TRIAL=1
        fi
        if [[ $signed_audio == 1 && ${LYA_SPEAKER:-1} != 1 ]]; then
            echo 'Signed user audio requires the LYA speaker and microphone driver.' >&2; exit 1
        fi
        if [[ $signed_bfgx == 1 ]]; then
            export LYA_BFGX_UART=1
        fi
        LYA_USB_SYSTEM_PM=$signed_system_pm
        LYA_UFS_SYSTEM_PM=$signed_system_pm
        LYA_WLAN_WOWLAN=$signed_retained_wifi
        LYA_PM_DIAGNOSTIC=0
        LYA_PSTORE_DIAGNOSTIC=0
        export LYA_WIFI_PACKET_TRACE=0
    fi
fi
if [[ $LYA_NVME_CALIBRATION == 1 && $handoff_mode != signed ]]; then
    echo 'Device calibration requires a matched signed user handoff.' >&2; exit 1
fi
acquire_lya_build_lock
export LYA_SP805_WATCHDOG="${LYA_SP805_WATCHDOG:-1}"
[[ ! -e "$out/kernel-wifi-full-$label.img" && ! -e "$out/$label-manifest.json" ]] || {
    echo 'Image label already exists.' >&2; exit 1;
}
if [[ -n $handoff ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" --set-str INITRAMFS_SOURCE "$handoff"
fi
kernel_localversion=-lya-early
if [[ $handoff_mode == signed ]]; then
    # VINTF derives the FCM of the Android 17 ACK from its release string.
    kernel_localversion=-android17-0-lya-early
    if [[ $signed_gpu == panfrost ]]; then
        "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
            --file "$out/.config" -e DRM_PANFROST
    fi
    wake_locks=-d
    [[ $signed_system_pm == 0 ]] || wake_locks=-e
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" "$wake_locks" PM_WAKELOCKS
fi
# The existing Huawei userdata filesystem has quota inodes. F2FS rejects RW
# mounting it without quota support, even when /data itself is a loop image.
"$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
    --file "$out/.config" --set-str LOCALVERSION "$kernel_localversion" \
    -e QUOTA -e QFMT_V2 -e BACKLIGHT_CLASS_DEVICE \
    -e ANDROID_USB_CONFIGFS_UEVENT -e INPUT_KEYBOARD -e KEYBOARD_GPIO
if [[ ${LYA_TORCH:-0} == 1 ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" -e NEW_LEDS -e LEDS_CLASS
fi
if [[ ${LYA_PMIC_VIBRATOR:-0} == 1 ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" -e HUAWEI_LYA_PMIC_VIBRATOR
fi
if [[ ${LYA_FINGERPRINT:-0} == 1 || -n ${LYA_MOTION_CALIBRATION:-} || -n $LYA_NVME_SENSORS ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" -e MAILBOX
fi
case ${LYA_HISP200_MEMORY:-0} in
    0|1) ;;
    *) echo 'Invalid HISP200 memory selection.' >&2; exit 1 ;;
esac
if [[ ${LYA_HISP200_VIDEO:-0} == 1 ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" -e MEDIA_SUPPORT -e MEDIA_SUPPORT_FILTER -e MEDIA_CAMERA_SUPPORT
fi
if [[ ${LYA_UFS_SYSTEM_PM:-0} == 1 && ${LYA_USB_SYSTEM_PM:-0} != 1 ]]; then
    echo 'UFS system PM trials require LYA_USB_SYSTEM_PM=1.' >&2
    exit 1
fi
# The startup guard comes from the signed handoff or the diagnostic freezer.
if [[ ${LYA_USB_SYSTEM_PM:-0} == 1 && ${LYA_PM_DIAGNOSTIC:-0} != 1 && $signed_system_pm != 1 ]]; then
    echo 'USB system PM requires a matched startup wake lock or the diagnostic freezer.' >&2
    exit 1
fi
# Optional staged suspend diagnostics; ordinary builds do not carry PM_DEBUG.
case "${LYA_POWER_KEY:-0}" in
    0) ;;
    1) ;;
    *) echo 'Invalid power key selection.' >&2; exit 1 ;;
esac
case "${LYA_PM_DIAGNOSTIC:-0}" in
    0) "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" --file "$out/.config" -d PM_DEBUG ;;
    1) "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" --file "$out/.config" -e PM_DEBUG ;;
    *) echo 'Invalid PM diagnostic selection.' >&2; exit 1 ;;
esac
case "${LYA_PSTORE_DIAGNOSTIC:-0}" in
    0) "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" --file "$out/.config" -d PSTORE_CONSOLE -d PSTORE_PMSG ;;
    1) "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" --file "$out/.config" -e PSTORE_CONSOLE -e PSTORE_PMSG ;;
    *) echo 'Invalid pstore diagnostic selection.' >&2; exit 1 ;;
esac
# The fingerprint and Gatekeeper profile needs this space in the stock boot slot.
if [[ ${LYA_FINGERPRINT:-0} == 1 && ${LYA_PSTORE_DIAGNOSTIC:-0} == 0 ]]; then
    "$PROJECT_ROOT/work/kernel-ack-6.18/keymint-kernel/scripts/config" \
        --file "$out/.config" -d SLUB_DEBUG
fi
case "${LYA_BFGX_UART:-0}" in
    0|1) ;;
    *) echo 'Invalid BFGX UART selection.' >&2; exit 1 ;;
esac
case "${LYA_WLAN_WOWLAN:-0}" in
    0) ;;
    1) [[ ${LYA_USB_SYSTEM_PM:-0} == 1 && ${LYA_UFS_SYSTEM_PM:-0} == 1 ]] || {
        echo 'The WoWLAN trial requires the guarded USB and UFS system-PM profile.' >&2
        exit 1
    } ;;
    *) echo 'Invalid WoWLAN trial selection.' >&2; exit 1 ;;
esac
case "${LYA_QUIET_BOOT:-0}" in
    0|1) ;;
    *) echo 'Invalid boot logging selection.' >&2; exit 1 ;;
esac
python3 - "$out/.config" "${LYA_PSTORE_DIAGNOSTIC:-0}" "${LYA_BFGX_UART:-0}" "${LYA_WLAN_WOWLAN:-0}" "${LYA_QUIET_BOOT:-0}" "$handoff_mode" "${LYA_HISP200_RELEASE:-0}" "${signed_gpu:-}" "$signed_system_pm" "$PROJECT_ROOT" <<'PY'
import os
from pathlib import Path
import re
import sys
p = Path(sys.argv[1]); lines = p.read_text().splitlines(keepends=True)
indices = [i for i, line in enumerate(lines) if line.startswith('CONFIG_CMDLINE=')]
assert len(indices) == 1
i = indices[0]; line = lines[i].rstrip('\n')
assert line.startswith('CONFIG_CMDLINE="') and line.endswith('"')
args = [x for x in line[len('CONFIG_CMDLINE="'):-1].split()
        if not x.startswith(('ramoops.', 'androidboot.odm.conn.schiptype=',
                             'lya_pcie_host.wowlan=', 'lya_pcie_host.station_pm=',
                             'lya_boot_display.overlap_retirement=',
                             'androidboot.lya_system_pm=', 'androidboot.btmacaddr='))
        and x != 'firmware_class.path=/vendor/firmware']
if sys.argv[6] == 'signed':
    args = [x for x in args if not x.startswith(('androidboot.lya_keymint_test=',
                                                'androidboot.apex.early_adbd='))]
    if sys.argv[8] == 'kbase':
        # The display driver still checks the latch and drain conditions.
        args.append('lya_boot_display.overlap_retirement=1')
    if sys.argv[9] == '1':
        args.append('androidboot.lya_system_pm=1')
    if sys.argv[4] == '1':
        args.append('lya_pcie_host.station_pm=1')
elif sys.argv[6] == 'matched':
    # Restore the diagnostic arguments when reusing the unified kernel output.
    for argument in ('androidboot.lya_keymint_test=1', 'androidboot.apex.early_adbd=1'):
        if not any(x.startswith(argument.split('=', 1)[0] + '=') for x in args):
            args.append(argument)
quiet = ['loglevel=4', 'trace_options=notrace_printk', 'traceoff_after_boot']
verbose = ['loglevel=8', 'ignore_loglevel', 'initcall_debug', 'keep_bootcon']
if sys.argv[5] == '1' or all(option in args for option in quiet):
    args = [x for x in args if x not in quiet + verbose and not x.startswith('loglevel=')]
    args += quiet if sys.argv[5] == '1' else verbose
if sys.argv[4] == '1':
    args.append('lya_pcie_host.wowlan=1')
if sys.argv[3] == '1':
    args.append('androidboot.odm.conn.schiptype=hi1103')
if address_file := os.environ.get('LYA_BLUETOOTH_ADDRESS_FILE'):
    path = Path(address_file).resolve()
    if sys.argv[3] != '1' or not path.is_relative_to(Path(sys.argv[10]) / 'work'):
        raise SystemExit('Bluetooth address provisioning requires BFGX UART and a private capture under work/')
    address = path.read_text().strip().lower()
    if (not re.fullmatch(r'(?:[\da-f]{2}:){5}[\da-f]{2}', address, flags=re.ASCII) or
            address == '00:00:00:00:00:00' or int(address[:2], 16) & 1):
        raise SystemExit('Invalid factory Bluetooth address')
    args.append('androidboot.btmacaddr=' + address)
if sys.argv[7] == '1':
    args = [x for x in args if not x.startswith('firmware_class.path=')]
    args.append('firmware_class.path=/vendor/firmware')
if sys.argv[2] == '1':
    # Reference early console overwrites its console zone before ramoops probes.
    # Put the ACK console in the reference's final 128-KiB pmsg zone instead.
    args += ['ramoops.mem_address=0x2f800000', 'ramoops.mem_size=0x100000',
             'ramoops.record_size=0x20000', 'ramoops.console_size=0x20000',
             'ramoops.pmsg_size=0', 'ramoops.ftrace_size=0', 'ramoops.ecc=0']
lines[i] = 'CONFIG_CMDLINE="' + ' '.join(args) + '"\n'
p.write_text(''.join(lines))
PY
LYA_BATTERY_STATE_REPORT="$capture" LYA_WIFI_BUILD_OUT="$out" LYA_UNIFIED_DISPLAY=1 \
LYA_QUIET_BOOT="${LYA_QUIET_BOOT:-0}" \
LYA_DSS_BUS_DRAIN="${LYA_DSS_BUS_DRAIN:-1}" \
LYA_BOE_SLEEP="${LYA_BOE_SLEEP:-${LYA_DSS_BUS_DRAIN:-1}}" \
LYA_BOE_ULPS="${LYA_BOE_ULPS:-${LYA_BOE_SLEEP:-${LYA_DSS_BUS_DRAIN:-1}}}" \
LYA_BOE_POWER="${LYA_BOE_POWER:-${LYA_BOE_ULPS:-${LYA_BOE_SLEEP:-${LYA_DSS_BUS_DRAIN:-1}}}}" \
LYA_USB_SYSTEM_PM="${LYA_USB_SYSTEM_PM:-0}" \
LYA_UFS_SYSTEM_PM="${LYA_UFS_SYSTEM_PM:-0}" \
LYA_RTC_WAKE="${LYA_RTC_WAKE:-1}" \
LYA_POWER_KEY="${LYA_POWER_KEY:-1}" \
LYA_BOE_DSC="${LYA_BOE_DSC:-1}" \
LYA_BOE_DPHY="${LYA_BOE_DPHY:-1}" \
LYA_BOE_DSI_HOST="${LYA_BOE_DSI_HOST:-1}" \
LYA_BOE_LDI="${LYA_BOE_LDI:-1}" \
LYA_DSS_POWER="${LYA_DSS_POWER:-1}" \
LYA_DSS_CLOCKS="${LYA_DSS_CLOCKS:-1}" \
LYA_DPP_DBUF="${LYA_DPP_DBUF:-1}" \
LYA_LATCH_PRESENT="${LYA_LATCH_PRESENT:-${LYA_STOPPED_HANDOFF:-1}}" \
LYA_STOPPED_HANDOFF="${LYA_STOPPED_HANDOFF:-1}" \
LYA_PORCH_WINDOW="${LYA_PORCH_WINDOW:-0}" \
LYA_CHANNEL_RESET="${LYA_CHANNEL_RESET:-${LYA_AIF:-${LYA_MIF:-${LYA_RDMA:-${LYA_DFC:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}}}}}" \
LYA_AIF="${LYA_AIF:-${LYA_MIF:-${LYA_RDMA:-${LYA_DFC:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}}}}" \
LYA_MIF="${LYA_MIF:-${LYA_RDMA:-${LYA_DFC:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}}}" \
LYA_RDMA="${LYA_RDMA:-${LYA_DFC:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}}" \
LYA_DFC="${LYA_DFC:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}" \
LYA_OVL="${LYA_OVL:-${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}}" \
LYA_MCTL_ROUTE="${LYA_MCTL_ROUTE:-${LYA_DPP_DBUF:-1}}" \
LYA_HIACE="${LYA_HIACE:-${LYA_DPP_DBUF:-1}}" \
LYA_COLOR_LUT="${LYA_COLOR_LUT:-${LYA_DPP_DBUF:-1}}" \
LYA_POST_SCF="${LYA_POST_SCF:-${LYA_DPP_DBUF:-1}}" \
LYA_POST_COLOR="${LYA_POST_COLOR:-${LYA_DPP_DBUF:-1}}" \
LYA_DSS_LP_POLICY="${LYA_DSS_LP_POLICY:-${LYA_DPP_DBUF:-1}}" \
LYA_DSI_RESOURCES="${LYA_DSI_RESOURCES:-1}" \
LYA_DSI_PCTRL="${LYA_DSI_PCTRL:-1}" \
LYA_WIFI_BUILD_GOAL=Image LYA_WIFI_INCLUDE_DISABLED_DT=1 \
LYA_WIFI_EXPERIMENTAL_ENABLE=1 LYA_WIFI_EMBED_PRIVATE_NVE="$((1 - LYA_NVME_CALIBRATION))" \
LYA_WIFI_ANDROID_PERMISSIVE="${LYA_WIFI_ANDROID_PERMISSIVE:-0}" \
    bash "$PROJECT_ROOT/scripts/build_ack_wifi_kbuild_check.sh"
for option in HUAWEI_LYA_BATTERY_POWER LYA_HI1103_DIAGNOSTIC HUAWEI_LYA_GPU_DIAG_GATE BACKLIGHT_CLASS_DEVICE RTC_CLASS ANDROID_USB_CONFIGFS_UEVENT KEYBOARD_GPIO; do
    grep -qx "CONFIG_${option}=y" "$out/.config" || { echo "Missing $option" >&2; exit 1; }
done
if [[ ${LYA_PM_DIAGNOSTIC:-0} == 1 ]]; then
    grep -qx 'CONFIG_PM_DEBUG=y' "$out/.config" || { echo 'PM diagnostics unavailable.' >&2; exit 1; }
fi
if [[ ${LYA_PSTORE_DIAGNOSTIC:-0} == 1 ]]; then
    for option in PSTORE_CONSOLE PSTORE_PMSG PSTORE_RAM; do
        grep -qx "CONFIG_${option}=y" "$out/.config" || { echo "Missing $option" >&2; exit 1; }
    done
fi
for symbol in lya_battery_power_probe kirin_pcie_diag_snapshot; do
    grep -Eq "^[[:xdigit:]]+ [[:alpha:]] ${symbol}$" "$out/System.map" || {
        echo "Missing $symbol" >&2; exit 1;
    }
done
if [[ ${LYA_TORCH:-0} == 1 ]]; then
    rg -q '^[[:xdigit:]]+ [[:alpha:]] lya_torch_probe$' "$out/System.map" || {
        echo 'Missing MP3331 torch driver' >&2; exit 1;
    }
fi
if [[ ${LYA_NFC:-0} == 1 ]]; then
    rg -q '^[[:xdigit:]]+ [[:alpha:]] lya_nfc_probe$' "$out/System.map" || {
        echo 'Missing PN80T NFC driver' >&2; exit 1;
    }
fi
if [[ ${LYA_PMIC_VIBRATOR:-0} == 1 ]]; then
    rg -q '^[[:xdigit:]]+ [[:alpha:]] lya_vibrator_probe$' "$out/System.map" || {
        echo 'Missing HI6421v700/RT5112 vibrator driver' >&2; exit 1;
    }
fi
if [[ ${LYA_BFGX_UART:-0} == 1 ]]; then
    for symbol in lya_bfgx_clock_probe lya_gnss_ext_rtc_show; do
        rg -q "^[[:xdigit:]]+ [[:alpha:]] ${symbol}$" "$out/System.map" || {
            echo "Missing BFGX kernel symbol: $symbol" >&2; exit 1;
        }
    done
fi
if [[ ${LYA_FRAMEWORK_AUDIO:-0} == 1 ]]; then
    rg -q '^[[:xdigit:]]+ [[:alpha:]] speaker_probe$' "$out/System.map" || {
        echo 'Missing HI6403 speaker and microphone driver' >&2; exit 1;
    }
fi
if [[ ${LYA_FINGERPRINT:-0} == 1 ]]; then
    for symbol in lya_fp_probe lya_iomcu_mbox_probe lya_iomcu_boot_probe; do
        rg -q "^[[:xdigit:]]+ [[:alpha:]] ${symbol}$" "$out/System.map" || {
            echo "Missing fingerprint kernel symbol: $symbol" >&2; exit 1;
        }
    done
fi
if [[ ${LYA_HISP200_MEMORY:-0} == 1 ]]; then
    for symbol in lya_hisp200_memory_prepare lya_hisp200_memory_poll_ready lya_hisp200_memory_free; do
        rg -q "^[[:xdigit:]]+ [[:alpha:]] ${symbol}$" "$out/System.map" || {
            echo "Missing HISP200 memory symbol: $symbol" >&2; exit 1;
        }
    done
fi
if [[ ${LYA_HISP200_VIDEO:-0} == 1 ]]; then
    for option in VIDEO_DEV VIDEOBUF2_V4L2 VIDEOBUF2_VMALLOC HUAWEI_LYA_HISP200_VIDEO; do
        rg -qx "CONFIG_${option}=y" "$out/.config" || { echo "Missing $option" >&2; exit 1; }
    done
fi
if [[ -n ${LYA_CELLULAR_SOURCE_PROBE:-} ]]; then
    for symbol in tc_init __cfc_rules_start __cfc_rules_stop nv_handoff_ops lya_modem_mailbox_xfer APP_VCOM_Init rnic_init; do
        rg -q "^[[:xdigit:]]+ [[:alpha:]] ${symbol}$" "$out/System.map" || {
            echo "Missing cellular kernel symbol: $symbol" >&2; exit 1;
        }
    done
fi
if [[ ${LYA_THERMAL_CONTROL:-0} == 1 ]]; then
    for option in THERMAL THERMAL_OF CPU_THERMAL HUAWEI_LYA_THERMAL; do
        grep -qx "CONFIG_${option}=y" "$out/.config" || { echo "Missing $option" >&2; exit 1; }
    done
    grep -Eq '^[[:xdigit:]]+ [[:alpha:]] lya_thermal_probe$' "$out/System.map" || {
        echo 'Missing thermal provider' >&2; exit 1;
    }
fi
if [[ ${LYA_GPU_THERMAL_CONTROL:-0} == 1 ]]; then
    grep -qx 'CONFIG_HUAWEI_LYA_GPU_THERMAL=y' "$out/.config" || {
        echo 'Missing GPU frequency cooling configuration' >&2; exit 1;
    }
    grep -Eq '^[[:xdigit:]]+ [[:alpha:]] lya_gpu_cooling_set$' "$out/System.map" || {
        echo 'Missing GPU frequency cooling callback' >&2; exit 1;
    }
fi
if [[ -n ${LYA_KBASE_SOURCE:-} ]]; then
    grep -qx '# CONFIG_DRM_PANFROST is not set' "$out/.config"
    grep -qx '# CONFIG_KALLSYMS_ALL is not set' "$out/.config"
    grep -Eq '^[[:xdigit:]]+ [[:alpha:]] kbase_platform_device_probe$' "$out/System.map"
    kbase_flags=()
    if [[ -n ${LYA_GPU_MAX_MHZ:-} ]]; then
        kbase_flags+=(--max-mhz "$LYA_GPU_MAX_MHZ")
    fi
    python3 "$PROJECT_ROOT/scripts/ack_kbase_probe.py" verify-dtb \
        "$out/arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dtb" "${kbase_flags[@]}"
else
    grep -qx 'CONFIG_DRM_PANFROST=y' "$out/.config"
    grep -Eq '^[[:xdigit:]]+ [[:alpha:]] panfrost_probe$' "$out/System.map"
fi
python3 "$PROJECT_ROOT/scripts/package_ack_wifi_image.py" "$label" --unified --build-lock-fd 9
echo 'Kernel packaged; runtime validation remains required.'
