#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
[[ -f "$ANDROID_SOURCE_DIR/build/envsetup.sh" ]] || { echo 'Sync sources first.' >&2; exit 1; }
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/device/huawei/lya_ack/patches/keymint-compat-series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/work/lya-keymint-compat-patches.json"
python3 "$PROJECT_ROOT/scripts/apply_patches.py" \
    --source-dir "$ANDROID_SOURCE_DIR" \
    --series "$PROJECT_ROOT/device/huawei/lya_ack/patches/fingerprint-framework-series.json" \
    --allow-unrelated-dirty \
    --report "$PROJECT_ROOT/work/ack-mali-system-fingerprint-patches.json"
python3 "$PROJECT_ROOT/scripts/prepare_ack_wifi_country_supplicant.py" --source-dir "$ANDROID_SOURCE_DIR"
mkdir -p "$ANDROID_SOURCE_DIR/device/huawei/lya"
# Update changed files atomically with a fresh timestamp. Preserving an older
# source timestamp can hide changed content from Ninja after a previous build.
# Leave generated local files (including the optional public ADB key) intact.
python3 - "$PROJECT_ROOT/device/huawei" "$ANDROID_SOURCE_DIR/device/huawei" <<'PY'
from pathlib import Path
import os
import shutil
import stat
import sys

source_root, destination_root = map(Path, sys.argv[1:])
changed = 0
sources = [source_root / name for name in ('lya', 'lya_ack', 'lya_ack_mali')]
for src in sorted(p for source in sources for p in source.rglob('*')):
    dst = destination_root / src.relative_to(source_root)
    if src.is_dir() and not src.is_symlink():
        dst.mkdir(parents=True, exist_ok=True)
        continue
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        if dst.is_symlink() and os.readlink(src) == os.readlink(dst):
            continue
    elif dst.is_file() and not dst.is_symlink():
        if src.read_bytes() == dst.read_bytes() and stat.S_IMODE(src.stat().st_mode) == stat.S_IMODE(dst.stat().st_mode):
            continue
    temporary = dst.with_name(dst.name + f'.staging-{os.getpid()}')
    if src.is_symlink():
        temporary.symlink_to(os.readlink(src))
    else:
        shutil.copyfile(src, temporary)
        shutil.copymode(src, temporary)
    temporary.replace(dst)
    changed += 1
print(f'Staging updated {changed} maintained files; generated local files retained.')
PY
camera="$PROJECT_ROOT/work/ack-huawei-camera/prebuilt/HuaweiCamera.apks"
if [[ ${LYA_ACK_CAMERA_ENABLED:-1} != 0 && -f "$camera" ]]; then
    target="$ANDROID_SOURCE_DIR/device/huawei/lya/ack/camera/huawei-app/proprietary/HuaweiCamera.apks"
    if ! cmp -s -- "$camera" "$target"; then
        mkdir -p -- "$(dirname -- "$target")"
        temporary=$(mktemp "${target}.XXXXXX")
        cp -- "$camera" "$temporary"
        mv -f -- "$temporary" "$target"
    fi
fi
printf 'Staged LYA reference products and the ACK graphics product.\n'
stock="$PROJECT_ROOT/work/stock-inputs"
if [[ -d "$stock" ]]; then
    stock_args=()
    if [[ ${LYA_ACK_CAMERA_ENABLED:-1} == 0 ]]; then
        stock_args+=(--without-camera)
    fi
    python3 "$PROJECT_ROOT/scripts/prepare_lya_stock.py" "${stock_args[@]}"
    python3 "$PROJECT_ROOT/scripts/stage_ack_trustedcore_prebuilts.py" --include-runtime \
        --output "$ANDROID_SOURCE_DIR/vendor/huawei/lya_auth_generated"
    python3 "$PROJECT_ROOT/scripts/stage_ack_gnss_prebuilts.py" "$stock/emui9/vendor" \
        --output "$ANDROID_SOURCE_DIR/vendor/huawei/lya_gnss_reference"
    python3 "$PROJECT_ROOT/scripts/stage_ack_wifi_vendor_firmware.py" --stock-vendor "$stock/emui9/vendor" \
        --output "$ANDROID_SOURCE_DIR/vendor/huawei/lya_wifi_reference"
    python3 "$PROJECT_ROOT/scripts/stage_ack_wifi_hal_bridge.py" --stock-lib64 "$stock/emui9/vendor/lib64" \
        --output "$ANDROID_SOURCE_DIR/vendor/huawei/lya_wifi_hal_bridge"
elif [[ -f "$PROJECT_ROOT/work/ack-fingerprint/release-integration/trustedcore-runtime/stock-auth-runtime-v2/manifest.json" ]]; then
    python3 "$PROJECT_ROOT/scripts/stage_ack_trustedcore_prebuilts.py" --include-runtime
elif [[ -f "$PROJECT_ROOT/work/ack-emui9-tee-trigger-v1/stock-services/empty-sec-storage.img" ]]; then
    python3 "$PROJECT_ROOT/scripts/stage_ack_trustedcore_prebuilts.py"
fi
