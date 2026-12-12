#!/usr/bin/env bash
# Verify or apply the setup fixes in the pinned Android source.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
mode=${1:-}
if (( $# > 1 )) || [[ -n $mode && $mode != --apply ]]; then
    echo 'Usage: bash scripts/check_ack_setup_patches.sh [--apply]' >&2
    exit 2
fi

check_patch() {
    local checkout="$1" patch="$2"
    local path="$PROJECT_ROOT/device/huawei/lya_ack/patches/$patch"
    if git -C "$ANDROID_SOURCE_DIR/$checkout" apply --reverse --check "$path" 2>/dev/null; then
        return
    fi
    if [[ $mode == --apply ]]; then
        git -C "$ANDROID_SOURCE_DIR/$checkout" apply "$path"
    else
        printf 'Required setup patch is missing or differs: %s (%s)\n' "$patch" "$checkout" >&2
        exit 1
    fi
}

check_patch system/core 0001-libcutils-sandboxed-memfd.patch
check_patch device/phh/treble 0002-phh-disable-unavailable-fingerprint.patch
check_patch packages/apps/AudioFX 0003-audiofx-unavailable-backend.patch
check_patch frameworks/base 0004-settingslib-media-without-bluetooth.patch
check_patch packages/apps/Settings 0005-settings-unavailable-media-output.patch
check_patch packages/apps/Settings 0026-settings-handle-unavailable-wifi-service.patch
check_patch packages/apps/Settings 0027-settings-track-connectivity-without-wifi.patch
echo 'ACK_SETUP_PATCHES_PRESENT'
