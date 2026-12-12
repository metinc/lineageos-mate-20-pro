#!/usr/bin/env bash
# Compile system.img only. No flashing, format, kernel replacement, or device reboot.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"
variant="${1:-vanilla}"
case "$variant" in
    vanilla) product=lineage_lya ;;
    gapps) product=lineage_lya_gapps ;;
    *) echo 'Usage: bash scripts/build.sh [vanilla|gapps]' >&2; exit 2 ;;
esac
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'A source sync or build is still active.' >&2; exit 1; }
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Full source sync has not completed.' >&2; exit 1; }
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 160 * 1024 * 1024 )) || { echo 'Less than 160 GiB free for build output.' >&2; exit 1; }
mkdir -p "$PROJECT_ROOT/logs"
log="$PROJECT_ROOT/logs/build-$variant-$(date -u +%Y%m%dT%H%M%SZ).log"
exec > >(tee "$log") 2>&1
python3 "$PROJECT_ROOT/scripts/apply_patches.py" --source-dir "$ANDROID_SOURCE_DIR"
bash "$PROJECT_ROOT/scripts/stage_device.sh"
# Soong can validate declared APK inputs even when the module is not selected.
# Prepare the unchanged Google inputs for both products; only the GApps
# product installs them into its image.
python3 "$PROJECT_ROOT/scripts/bootstrap_erofs_tools.py" \
    --android-source "$ANDROID_SOURCE_DIR" --work-dir "$PROJECT_ROOT/work/host-erofs"
python3 "$PROJECT_ROOT/scripts/prepare_gmscore_standalone.py" \
    --android-source "$ANDROID_SOURCE_DIR" --gapps-dir "$ANDROID_SOURCE_DIR/vendor/gapps" \
    --scratch-dir "$PROJECT_ROOT/work/gapps-extract" \
    --fsck-erofs "$PROJECT_ROOT/work/host-erofs/bin/fsck.erofs" \
    --tool-provenance "$PROJECT_ROOT/work/host-erofs/provenance.json"
canonical_out="$PROJECT_ROOT/work/out-$variant"
out_alias="$ANDROID_SOURCE_DIR/out/$variant"
mkdir -p "$canonical_out" "$ANDROID_SOURCE_DIR/out"
if [[ -L "$out_alias" ]]; then
    [[ "$(readlink -f "$out_alias")" == "$canonical_out" ]] || {
        echo "Output alias points elsewhere: $out_alias" >&2; exit 1;
    }
elif [[ -e "$out_alias" ]]; then
    echo "Refusing to replace existing output path: $out_alias" >&2; exit 1
else
    ln -s "$canonical_out" "$out_alias"
fi
# Android's test_package code classifies generated inputs by the "out" prefix.
# Use a source-relative name while retaining the established artifact location.
export OUT_DIR="out/$variant"
export CCACHE_DIR="$PROJECT_ROOT/work/ccache"
export GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
[[ "$GOMEMLIMIT" =~ ^([0-9]+(B|KiB|MiB|GiB|TiB)?|off)$ ]] || {
    echo 'GOMEMLIMIT must be a Go memory size, for example 44GiB, or off.' >&2; exit 2;
}
# The default Siso bootstrap cannot locate its generated main.star with
# this separate OUT_DIR. Use the source-supported local Ninja executor.
export SOONG_NINJA="${SOONG_NINJA:-ninja}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch "$product-aosp_current-userdebug"
get_build_var TARGET_COPY_OUT_PRODUCT
get_build_var TARGET_COPY_OUT_SYSTEM_EXT
get_build_var PRODUCT_EXTRA_VNDK_VERSIONS
get_build_var PRODUCT_DEFAULT_APEX_PAYLOAD_TYPE
m -j"${BUILD_JOBS:-16}" systemimage checkvintf apexd_host secilc
printf 'Compilation finished. Offline image and kernel compatibility checks are still required.\n'
