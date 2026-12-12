#!/usr/bin/env bash
# Build the LYA rear capture provider against the matched Android vendor ABI.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync or build is active.' >&2; exit 1; }
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 12 * 1024 * 1024 )) || { echo 'At least 12 GiB free required.' >&2; exit 1; }

python3 "$PROJECT_ROOT/scripts/stage_ack_camera_prebuilts.py" --android-dir "$ANDROID_SOURCE_DIR" --provider-only

cd "$ANDROID_SOURCE_DIR"
export LINEAGE_BUILD=lya_ack_mali_gapps OUT_DIR=out/gapps
export TARGET_PRODUCT=lineage_lya_ack_mali_gapps TARGET_RELEASE=aosp_current
export TARGET_BUILD_VARIANT=userdebug SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-32GiB}"
build/soong/soong_ui.bash --make-mode -j24 \
    android.hardware.camera.provider-V4-lya-capture libminigbm_gralloc
