#!/usr/bin/env bash
# Build the real optional-provider lookup; no image assembly or phone writes.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/patches/ack-keymint-test/series.json" \
    --report "$PROJECT_ROOT/reports/kernel-ack-keymint-optional-patch-application.json"
export OUT_DIR=out/gapps SOONG_NINJA=ninja GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch lineage_lya_gapps-aosp_current-userdebug
m -j"${BUILD_JOBS:-12}" libkm_compat
