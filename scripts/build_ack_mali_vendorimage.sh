#!/usr/bin/env bash
# Build and inspect a diagnostic vendor image. Never flashes the phone.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Full source sync required.' >&2; exit 1; }
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 30 * 1024 * 1024 )) || { echo 'At least 30 GiB free is required for the vendor build.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/check_ack_shared_patch_paths.py"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/reports/legacy-patch-application-with-ack-mali-product.json"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/patches/ack-graphics/series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/reports/ack-mali-graphics-patch-application.json"
bash "$PROJECT_ROOT/scripts/stage_device.sh"
python3 "$PROJECT_ROOT/scripts/stage_ack_mali_prebuilts.py"
cd "$ANDROID_SOURCE_DIR"
export LINEAGE_BUILD=lya_ack_mali_gapps OUT_DIR=out/gapps
export TARGET_PRODUCT=lineage_lya_ack_mali_gapps TARGET_RELEASE=aosp_current
export TARGET_BUILD_VARIANT=userdebug SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-32GiB}"
build/soong/soong_ui.bash --dumpvars-mode \
    --vars='TARGET_PRODUCT PRODUCT_NAME PRODUCT_SYSTEM_PROPERTIES PRODUCT_PRODUCT_PROPERTIES PRODUCT_VENDOR_PROPERTIES PRODUCT_COPY_FILES PRODUCT_PACKAGES PRODUCT_SOONG_NAMESPACES BOARD_VENDOR_SEPOLICY_DIRS PRODUCT_BUILD_VENDOR_IMAGE BUILDING_VENDOR_IMAGE BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE BOARD_VENDORIMAGE_PARTITION_SIZE' \
    > "$PROJECT_ROOT/work/ack-mali-product-dump.txt"
LINEAGE_BUILD=lya_ack_gapps TARGET_PRODUCT=lineage_lya_ack_gapps \
    build/soong/soong_ui.bash --dumpvars-mode \
    --vars='PRODUCT_NAME PRODUCT_SYSTEM_PROPERTIES PRODUCT_PRODUCT_PROPERTIES PRODUCT_VENDOR_PROPERTIES BOARD_VENDOR_SEPOLICY_DIRS' \
    > "$PROJECT_ROOT/work/ack-base-product-dump.txt"
python3 "$PROJECT_ROOT/scripts/check_ack_mali_product_config.py"
build_run=$(mktemp -d "$PROJECT_ROOT/work/ack-mali-vendor-build.XXXXXXXX")
build_name=${build_run##*/}
build/soong/soong_ui.bash --make-mode -j"${BUILD_JOBS:-4}" vendorimage \
    > "$build_run/build.log" 2>&1
python3 "$PROJECT_ROOT/scripts/check_ack_mali_vendorimage.py" \
    --log "$build_run/build.log" --work-dir "$build_run/check" \
    --report "$PROJECT_ROOT/reports/$build_name.json"
echo "Vendor build report: $PROJECT_ROOT/reports/$build_name.json"
