#!/usr/bin/env bash
# Build the product system image with a free-space floor; never touches the phone.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Full source sync required.' >&2; exit 1; }
bash "$PROJECT_ROOT/scripts/check_ack_setup_patches.sh"
free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( free_kib >= 90 * 1024 * 1024 )) || { echo 'At least 90 GiB free is required to start.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/check_ack_shared_patch_paths.py"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/patches/ack-graphics/series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/work/ack-mali-system-graphics-patches.json"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/patches/android-downloads/series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/work/ack-mali-system-download-patches.json"
# Product and device sources are staged copies, not links to the maintained
# tree. Refresh them before Soong evaluates the product and its board config.
bash "$PROJECT_ROOT/scripts/stage_device.sh"
cd "$ANDROID_SOURCE_DIR"
export LINEAGE_BUILD=lya_ack_mali_gapps OUT_DIR=out/gapps
export TARGET_PRODUCT=lineage_lya_ack_mali_gapps TARGET_RELEASE=aosp_current
export TARGET_BUILD_VARIANT=userdebug SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
export GOMEMLIMIT="${GOMEMLIMIT:-32GiB}"
log="$PROJECT_ROOT/work/ack-mali-systemimage-build.log"
status="$PROJECT_ROOT/work/ack-mali-systemimage-build.status"
[[ ! -e "$status" ]] || { echo 'Inspect the previous system build status first.' >&2; exit 1; }
printf 'starting\n' > "$status"
setsid build/soong/soong_ui.bash --make-mode -j"${BUILD_JOBS:-24}" systemimage > "$log" 2>&1 &
build_pid=$!
printf 'running pid=%s\n' "$build_pid" > "$status"
cleanup() {
    if kill -0 "$build_pid" 2>/dev/null; then
        kill -TERM -- "-$build_pid" 2>/dev/null || true
    fi
}
trap cleanup INT TERM EXIT
space_stopped=0
while kill -0 "$build_pid" 2>/dev/null; do
    free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
    if (( free_kib < 40 * 1024 * 1024 )); then
        printf 'stopped_low_space free_kib=%s pid=%s\n' "$free_kib" "$build_pid" > "$status"
        space_stopped=1
        kill -TERM -- "-$build_pid" 2>/dev/null || true
        break
    fi
    sleep 15
done
if wait "$build_pid"; then
    if (( space_stopped )); then exit 1; fi
    printf 'build_exited_successfully_not_yet_image_verified\n' > "$status"
    echo 'ACK_MALI_SYSTEMIMAGE_BUILD_EXITED_SUCCESSFULLY'
else
    result=$?
    if (( ! space_stopped )); then printf 'build_failed exit=%s\n' "$result" > "$status"; fi
    exit "$result"
fi
