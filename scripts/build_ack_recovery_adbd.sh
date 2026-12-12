#!/usr/bin/env bash
# Build a full-service recovery adbd for the diagnostic RAM userspace.
# Reuses the existing vanilla output; no image build or device operation.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"

[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || {
    echo 'The pinned Android source sync is incomplete.' >&2; exit 1;
}
[[ -L "$ANDROID_SOURCE_DIR/out/vanilla" &&
   "$(readlink -f "$ANDROID_SOURCE_DIR/out/vanilla")" == "$PROJECT_ROOT/work/out-vanilla" ]] || {
    echo 'The existing vanilla output alias must be preserved.' >&2; exit 1;
}
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'Another Android build or sync is active.' >&2; exit 1; }
adbd_free_kib=$(df --output=avail -k "$PROJECT_ROOT" | tail -1 | tr -d ' ')
(( adbd_free_kib >= 16 * 1024 * 1024 )) || {
    echo 'Less than 16 GiB free for this incremental target.' >&2; exit 1;
}
export OUT_DIR=out/vanilla
export SOONG_NINJA=ninja
export GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch lineage_lya-aosp_current-userdebug
m -j"${BUILD_JOBS:-8}" adbd.recovery linker.recovery sh.recovery toybox_recovery
