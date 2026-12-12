#!/usr/bin/env bash
# Compile the standard vendor policy and full linked policy for ACK graphics.
set -eo pipefail
source "$(dirname -- "$0")/common.sh"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'An Android sync/build is active.' >&2; exit 1; }
bash "$PROJECT_ROOT/scripts/stage_device.sh"
export OUT_DIR=out/gapps SOONG_NINJA=ninja GOMEMLIMIT="${GOMEMLIMIT:-44GiB}"
cd "$ANDROID_SOURCE_DIR"
source build/envsetup.sh
lunch lineage_lya_ack_gapps-aosp_current-userdebug
m -j"${BUILD_JOBS:-12}" vendor_sepolicy.cil vendor_file_contexts \
    vendor_property_contexts vendor_service_contexts vendor_hwservice_contexts \
    vendor_seapp_contexts vendor_keystore2_key_contexts \
    plat_pub_versioned.cil plat_sepolicy_vers.txt precompiled_sepolicy \
    sepolicy_neverallows checkfc secilc \
    selinux_policy_system selinux_policy_system_ext selinux_policy_product \
    out/gapps/target/product/lya_ack/vendor/build.prop \
    out/gapps/target/product/lya_ack/vendor/etc/ueventd.rc \
    out/gapps/target/product/lya_ack/vendor/etc/init/init.lya-ack-graphics.rc \
    libEGL_angle libGLESv1_CM_angle libGLESv2_angle vulkan.pastel \
    android.hardware.composer.hwc3-service.drm \
    android.hardware.graphics.allocator-service.minigbm mapper.minigbm \
    android.hardware.health-service.example android.hardware.power-service.example \
    com.android.hardware.audio device_google_cuttlefish_shared_config_audio_policy \
    audio_effects_config.xml \
    out/gapps/target/product/lya_ack/vendor/etc/r_submix_audio_policy_configuration.xml \
    out/gapps/target/product/lya_ack/vendor/etc/bluetooth_with_le_audio_policy_configuration_7_0.xml \
    out/gapps/target/product/lya_ack/vendor/etc/audio_policy_volumes.xml \
    out/gapps/target/product/lya_ack/vendor/etc/default_volume_tables.xml
python3 "$PROJECT_ROOT/scripts/check_ack_graphics_policy.py"
