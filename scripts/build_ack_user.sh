#!/usr/bin/env bash
# Build the shared R18 inputs or one of the two LYA user target-files packages.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"

usage() {
    echo 'Usage: bash scripts/build_ack_user.sh bootstrap|vanilla|gapps [--check]' >&2
    exit 2
}

variant=${1:-}
check=${2:-}
(( $# <= 2 )) || usage
[[ -z $check || $check == --check ]] || usage
case "$variant" in
    bootstrap)
        [[ -z $check ]] || usage
        product=lineage_lya
        build_variant=userdebug
        ;;
    vanilla) product=lineage_lya_ack_mali; build_variant=user ;;
    gapps) product=lineage_lya_ack_mali_gapps; build_variant=user ;;
    *) usage ;;
esac

[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Sync the pinned Android sources first.' >&2; exit 1; }
[[ -d "$PROJECT_ROOT/work/stock-inputs" ]] || { echo 'Prepare the EMUI inputs first.' >&2; exit 1; }
acquire_lya_build_lock
if [[ $variant != bootstrap && -z $check ]]; then
    free_kib=$(df --output=avail -k "$ANDROID_SOURCE_DIR" | tail -1 | tr -d ' ')
    (( free_kib >= 90 * 1024 * 1024 )) || { echo 'At least 90 GiB free required for target-files.' >&2; exit 1; }
fi

output_prefix=lya-user
erofs_tools="$PROJECT_ROOT/work/host-erofs"
if [[ ${LYA_USER_CONTAINER_BUILD:-0} == 1 ]]; then
    output_prefix=lya-docker
    erofs_tools="$PROJECT_ROOT/work/docker-build/host-erofs"
fi
python3 "$PROJECT_ROOT/scripts/prepare_lya_stock.py" --camera-if-available
camera_targets=()
export LYA_ACK_CAMERA_ENABLED=0
bootstrap_out="$ANDROID_SOURCE_DIR/out/$output_prefix-bootstrap"
if [[ -f "$PROJECT_ROOT/work/stock-inputs/emui9/isp_firmware.bin" ]]; then
    if [[ $variant == bootstrap ]]; then
        camera_targets=(aapt2 zipalign apksigner com.android.runtime liblog libc++
                        crtbegin_dynamic crtend_android deapexer debugfs_static fsck.erofs)
    else
        export LYA_ACK_CAMERA_ENABLED=1
    fi
elif [[ $variant != bootstrap ]]; then
    echo 'Building without camera support. Supply the verified EMUI 9 ISP partition to enable Huawei Camera.'
fi
for series in patches/legacy/series.json patches/ack-graphics/series.json patches/android-downloads/series.json \
        device/huawei/lya_ack/patches/release-build-series.json; do
    python3 "$PROJECT_ROOT/scripts/apply_patches.py" --source-dir "$ANDROID_SOURCE_DIR" \
        --series "$PROJECT_ROOT/$series" --allow-unrelated-dirty \
        --report "$PROJECT_ROOT/work/user-patch-reports/$(dirname "$series" | tr / -)-$(basename "$series")"
done
bash "$PROJECT_ROOT/scripts/check_ack_setup_patches.sh" --apply
if [[ $LYA_ACK_CAMERA_ENABLED == 1 ]]; then
    python3 "$PROJECT_ROOT/scripts/prepare_ack_release_camera.py" \
        --android-source "$ANDROID_SOURCE_DIR" --android-out "$bootstrap_out"
fi
bash "$PROJECT_ROOT/scripts/stage_device.sh"
python3 "$PROJECT_ROOT/scripts/bootstrap_erofs_tools.py" --android-source "$ANDROID_SOURCE_DIR" \
    --work-dir "$erofs_tools"
python3 "$PROJECT_ROOT/scripts/prepare_gmscore_standalone.py" --android-source "$ANDROID_SOURCE_DIR" \
    --gapps-dir "$ANDROID_SOURCE_DIR/vendor/gapps" --scratch-dir "$PROJECT_ROOT/work/gapps-extract" \
    --fsck-erofs "$erofs_tools/bin/fsck.erofs" --tool-provenance "$erofs_tools/provenance.json"

cd "$ANDROID_SOURCE_DIR"
export OUT_DIR="out/$output_prefix-$variant"
export TARGET_PRODUCT="$product" TARGET_RELEASE=aosp_current TARGET_BUILD_VARIANT="$build_variant"
export LINEAGE_BUILD="${product#lineage_}"
export SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-24GiB}" NINJA_HIGHMEM_NUM_JOBS="${NINJA_HIGHMEM_NUM_JOBS:-1}"
export GOCACHE="$PROJECT_ROOT/work/$output_prefix-go-cache"
mkdir -p "$GOCACHE"
soong=build/soong/soong_ui.bash
if [[ $variant == bootstrap ]]; then
    "$soong" --make-mode -j24 ndk libion libutilscallstack libunwindstack liblzma \
        android.hardware.graphics.common-V7-ndk crtbegin_so crtend_so "${camera_targets[@]}"
else
    export LYA_ACK_GPU_BACKEND=kbase
fi
python3 "$PROJECT_ROOT/scripts/stage_ack_signed_r18.py" --android-source "$ANDROID_SOURCE_DIR" \
    --android-out "$bootstrap_out" --stage-product

if [[ $check == --check ]]; then
    "$soong" --dumpvars-mode --vars='TARGET_PRODUCT TARGET_BUILD_VARIANT PRODUCT_SOONG_NAMESPACES PRODUCT_PACKAGES PRODUCT_COPY_FILES'
elif [[ $variant != bootstrap ]]; then
    "$soong" --make-mode -j24 target-files-package otatools
fi
