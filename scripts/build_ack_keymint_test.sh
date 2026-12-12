#!/usr/bin/env bash
# Build only the optional SOFTWARE KeyMint trial; no image assembly or phone writes.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Full source sync required.' >&2; exit 1; }
bash "$PROJECT_ROOT/scripts/stage_device.sh"
export OUT_DIR=out/gapps SOONG_NINJA=ninja GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch lineage_lya_gapps-aosp_current-userdebug
m -j"${BUILD_JOBS:-12}" lya-ack-keymint-software-test \
    lya-ack-keymint-software-test.rc lya-ack-keymint-software-test.xml system_ext_file_contexts system_ext_sepolicy.cil precompiled_sepolicy sepolicy_neverallows
