#!/usr/bin/env bash
# Build the private experimental Wi-Fi product's vendor image; never flash it.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
for input in \
    device/huawei/lya_ack/lineage_lya_ack_mali_wifi_gapps.mk \
    vendor/huawei/lya_wifi_hal_bridge/wifi-hal-diagnostic.mk \
    vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk; do
    [[ -f "$ANDROID_SOURCE_DIR/$input" ]] || {
        echo "Missing staged input: $input" >&2; exit 1;
    }
done
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 30 * 1024 * 1024 )) || { echo 'At least 30 GiB free required.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/prepare_ack_wifi_country_supplicant.py"
python3 "$PROJECT_ROOT/scripts/prepare_ack_wifi_product_guards.py"
cd "$ANDROID_SOURCE_DIR"
export LINEAGE_BUILD=lya_ack_mali_wifi_gapps OUT_DIR=out/gapps
export TARGET_PRODUCT=lineage_lya_ack_mali_wifi_gapps TARGET_RELEASE=aosp_current
export TARGET_BUILD_VARIANT=userdebug SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-32GiB}"
build/soong/soong_ui.bash --make-mode -j"${BUILD_JOBS:-24}" vendorimage
