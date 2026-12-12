#!/usr/bin/env bash
# Build an opt-in Wi-Fi vendor image; does not flash or modify the phone.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
product="$ANDROID_SOURCE_DIR/device/huawei/lya_ack/lineage_lya_ack_mali_gapps.mk"
hal="$ANDROID_SOURCE_DIR/vendor/huawei/lya_wifi_hal_bridge/wifi-hal-diagnostic.mk"
firmware="$ANDROID_SOURCE_DIR/vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk"
[[ -f "$product" && -f "$hal" && -f "$firmware" ]] || {
    echo 'Stage the product, reference firmware and Wi-Fi HAL first.' >&2; exit 1;
}
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 30 * 1024 * 1024 )) || { echo 'At least 30 GiB free required.' >&2; exit 1; }
if rg -q 'lya_wifi_(hal_bridge|reference)' "$product"; then
    echo 'Product already contains Wi-Fi integration; refusing temporary edit.' >&2; exit 1
fi
backup=$(mktemp "$PROJECT_ROOT/work/wifi-vendor-product.XXXXXXXX")
cp -- "$product" "$backup"
printf '\n# Temporary private HI1103 diagnostic inputs\n$(call inherit-product, vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk)\n$(call inherit-product, vendor/huawei/lya_wifi_hal_bridge/wifi-hal-diagnostic.mk)\n' >> "$product"
expected=$(sha256sum "$product" | cut -d ' ' -f 1)
restore_product() {
    if [[ -f "$product" && $(sha256sum "$product" | cut -d ' ' -f 1) == "$expected" ]]; then
        cp -- "$backup" "$product"
        rm -f -- "$backup"
    else
        echo "Product changed during build; original remains at $backup" >&2
    fi
}
trap restore_product EXIT
cd "$ANDROID_SOURCE_DIR"
export LINEAGE_BUILD=lya_ack_mali_gapps OUT_DIR=out/gapps
export TARGET_PRODUCT=lineage_lya_ack_mali_gapps TARGET_RELEASE=aosp_current
export TARGET_BUILD_VARIANT=userdebug SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-32GiB}"
build/soong/soong_ui.bash --make-mode -j"${BUILD_JOBS:-24}" vendorimage
