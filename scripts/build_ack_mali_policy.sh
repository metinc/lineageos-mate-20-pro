#!/usr/bin/env bash
# Build experimental Mali policy in existing Android output. Restores staged
# BoardConfig on exit; does not change the maintained base product or phone.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
android="$root/work/android"
candidate=${ACK_MALI_POLICY_CANDIDATE:-"$root/work/ack-mali-vendor-candidate"}
board="$android/device/huawei/lya_ack/BoardConfig.mk"
overlay="$android/device/huawei/lya_ack_mali"
exec 9>"$root/work/sync.lock"
flock -n 9 || { echo 'An Android build is active.' >&2; exit 1; }
[[ -d "$candidate/vendor" && ! -e "$candidate/compiled-policy" ]]
cmp "$board" "$root/device/huawei/lya_ack/BoardConfig.mk"
mkdir -p "$overlay/sepolicy/vendor"
cp -a "$root/device/huawei/lya_ack_mali/sepolicy/vendor/." "$overlay/sepolicy/vendor/"
backup=$(mktemp "$root/work/lya-boardconfig.XXXXXXXX")
cp -p "$board" "$backup"
restore() { cp -p "$backup" "$board"; rm -f "$backup"; }
trap restore EXIT
printf '\nBOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack_mali/sepolicy/vendor\n' >> "$board"
export OUT_DIR=out/gapps SOONG_NINJA=ninja GOMEMLIMIT=32GiB
cd "$android"
source build/envsetup.sh
lunch lineage_lya_ack_gapps-aosp_current-userdebug
m -j"${BUILD_JOBS:-24}" vendor_sepolicy.cil vendor_file_contexts precompiled_sepolicy sepolicy_neverallows
mkdir "$candidate/compiled-policy"
cp -a out/gapps/target/product/lya_ack/vendor/etc/selinux/vendor_sepolicy.cil \
      out/gapps/target/product/lya_ack/vendor/etc/selinux/vendor_file_contexts \
      out/gapps/target/product/lya_ack/vendor/etc/selinux/precompiled_sepolicy \
      "$candidate/compiled-policy/"
printf 'ACK_MALI_POLICY_BUILD_SUCCESS\n'
