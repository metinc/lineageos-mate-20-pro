#!/usr/bin/env bash
# Build the experimental bridge and its reference HALs in a temporary namespace.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
product="$ANDROID_SOURCE_DIR/device/huawei/lya_ack/lineage_lya_ack_mali_gapps.mk"
namespace="$ANDROID_SOURCE_DIR/vendor/huawei/lya_wifi_hal_bridge/Android.bp"
[[ -f "$product" && -f "$namespace" ]] || { echo 'Stage the ACK product and Wi-Fi bridge first.' >&2; exit 1; }
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 12 * 1024 * 1024 )) || { echo 'At least 12 GiB free required.' >&2; exit 1; }
backup=$(mktemp "$PROJECT_ROOT/work/wifi-hal-product.XXXXXXXX")
cp -- "$product" "$backup"
marker='PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_wifi_hal_bridge'
if rg -Fq "$marker" "$product"; then
    rm -f -- "$backup"
    echo 'Product already contains the experimental namespace; refusing to alter it.' >&2
    exit 1
fi
printf '\n# Temporary targeted HI1103 HAL build\n%s\n' "$marker" >> "$product"
expected=$(sha256sum "$product" | cut -d ' ' -f 1)
restore_product() {
    if [[ -f "$product" ]] && [[ $(sha256sum "$product" | cut -d ' ' -f 1) == "$expected" ]]; then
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
build/soong/soong_ui.bash --make-mode -j"${BUILD_JOBS:-24}" \
    libwifi-hal-lya-reference-bridge libwifi-hal-reference libhwwifi-hal
