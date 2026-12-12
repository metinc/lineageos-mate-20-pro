#!/usr/bin/env bash
# Build the real Android graphics modules only; image integration is separate.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Full source sync required.' >&2; exit 1; }
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 30 * 1024 * 1024 )) || { echo 'Less than 30 GiB free for graphics modules.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --report "$PROJECT_ROOT/reports/kernel-ack-graphics-legacy-patch-application.json"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/patches/ack-graphics/series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/reports/kernel-ack-graphics-patch-application.json"
bash "$PROJECT_ROOT/scripts/stage_device.sh"
export OUT_DIR=out/gapps SOONG_NINJA=ninja GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch lineage_lya_ack_gapps-aosp_current-userdebug
m -j"${BUILD_JOBS:-12}" libEGL_angle libGLESv1_CM_angle libGLESv2_angle \
    vulkan.pastel android.hardware.composer.hwc3-service.drm \
    android.hardware.graphics.allocator-service.minigbm mapper.minigbm
