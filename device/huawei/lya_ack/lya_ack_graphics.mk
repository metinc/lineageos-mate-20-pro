# ACK graphics foundation: real Android services with CPU-rendered GLES/Vulkan.
$(call inherit-product, frameworks/native/build/phone-xhdpi-4096-dalvik-heap.mk)

PRODUCT_DEVICE := lya_ack
PRODUCT_SYSTEM_DEVICE := lya_ack
PRODUCT_SHIPPING_API_LEVEL := 28

# The EMUI 12 radio uses VNDK 29. Keep VNDK 28 for the existing Huawei stack.
PRODUCT_EXTRA_VNDK_VERSIONS += 29

# Avoid decompression into volatile /data on every subsequent ACK test boot.
PRODUCT_COMPRESSED_APEX := false

# The inherited base product contains a virtual fingerprint example service.
# No real Huawei fingerprint HAL is available in this bring-up profile yet.
$(call soong_config_set_bool,fingerprint_virtual,inactive,true)

# This bring-up profile uses SwiftShader's shader JIT, as does AOSP Cuttlefish.
# The user explicitly approved execmem for the four core rendering domains.
PRODUCT_REQUIRES_INSECURE_EXECMEM_FOR_SWIFTSHADER := true

PRODUCT_PACKAGES += \
    libEGL_angle \
    libGLESv1_CM_angle \
    libGLESv2_angle \
    vulkan.pastel \
    android.hardware.composer.hwc3-service.drm \
    android.hardware.graphics.allocator-service.minigbm \
    mapper.minigbm \
    android.hardware.health-service.example \
    android.hardware.power-service.example \
    com.android.hardware.audio \
    device_google_cuttlefish_shared_config_audio_policy

# Reference audio HAL and policy used by the diagnostic images.
$(call soong_config_set_bool,cuttlefish_config,use_audio_policy,true)
$(call inherit-product, hardware/interfaces/audio/aidl/default/audio_effects.mk)

# Android's EGL loader explicitly loads the "angle" suffix from /system/lib*.
PRODUCT_SYSTEM_PROPERTIES += \
    ro.hardware.egl=angle \
    ro.hardware.vulkan=pastel \
    media.c2.hal.selection=aidl \
    sys.use_memfd=true \
    ro.surface_flinger.max_frame_buffer_acquired_buffers=3 \
    ro.sf.lcd_density=480

PRODUCT_VENDOR_PROPERTIES += \
    ro.hw_timeout_multiplier=5 \
    vendor.hwc.drm.device=/dev/dri/card0 \
    ro.vendor.hwc.use_overlay_planes=false

PRODUCT_COPY_FILES += \
    device/huawei/lya_ack/permissions/lya-unavailable-features.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/lya-unavailable-features.xml \
    device/huawei/lya_ack/authentication/fingerprint/ueventd.lya-fingerprint.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.lya-fingerprint.rc \
    device/huawei/lya_ack/ueventd.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc \
    device/huawei/lya_ack/init.lya-ack-graphics.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.lya-ack-graphics.rc \
    frameworks/av/services/audiopolicy/config/r_submix_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/r_submix_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/bluetooth_with_le_audio_policy_configuration_7_0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/bluetooth_with_le_audio_policy_configuration_7_0.xml \
    frameworks/av/services/audiopolicy/config/audio_policy_volumes.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_volumes.xml \
    frameworks/av/services/audiopolicy/config/default_volume_tables.xml:$(TARGET_COPY_OUT_VENDOR)/etc/default_volume_tables.xml
