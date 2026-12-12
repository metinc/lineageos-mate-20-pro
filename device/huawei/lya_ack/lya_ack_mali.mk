# Shared ACK Mali hardware profile for both signed user builds.
# The base GSI is system-only. This variant needs a separately built vendor
# image for the graphics stack, composer, allocator and policy integration.
PRODUCT_BUILD_VENDOR_IMAGE := true

LYA_ACK_GPU_BACKEND ?= panfrost
$(call soong_config_set_bool,lya_ack,mali_diagnostic,true)
# Requires the paired native handoff with writable userdata.img on loop2.
$(call soong_config_set_bool,lya_ack,persistent_data,true)
PRODUCT_PACKAGES += \
    android.hardware.thermal-service.lya \
    gralloc.minigbm

ifeq ($(LYA_ACK_GPU_BACKEND),panfrost)
PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_mesa_generated
PRODUCT_PACKAGES += \
    libgallium_dri_lya \
    libEGL_mesa_lya \
    libGLESv1_CM_mesa_lya \
    libGLESv2_mesa_lya
PRODUCT_SYSTEM_PROPERTIES += drm.gpu.vendor_name=panfrost
else ifeq ($(LYA_ACK_GPU_BACKEND),kbase)
ifneq ($(TARGET_BUILD_VARIANT),user)
$(error The signed R18 profile requires an LYA user product)
endif
ifeq ($(wildcard vendor/huawei/lya_r18_generated/Android.bp),)
$(error Stage the verified Huawei R18 EGL runtime before building this profile)
endif
PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_r18_generated
PRODUCT_PACKAGES += lya_r18_libGLES_mesa
# Match the boot-time compositor configuration of the rooted R18 reference.
PRODUCT_SYSTEM_PROPERTIES += \
    drm.gpu.vendor_name=mali \
    debug.hwui.use_partial_updates=false \
    debug.sf.disable_transparent_region_hint=false \
    debug.sf.use_phase_offsets_as_durations=false \
    ro.surface_flinger.min_acquired_buffers=2 \
    ro.surface_flinger.vsync_event_phase_offset_ns=2000000 \
    ro.surface_flinger.vsync_sf_event_phase_offset_ns=2000000
else
$(error Unknown LYA_ACK_GPU_BACKEND: $(LYA_ACK_GPU_BACKEND))
endif

PRODUCT_PACKAGES_DEBUG += \
    lya-ack-keymint-software-test \
    lya-ack-keymint-software-test.rc \
    lya-ack-keymint-software-test.xml

PRODUCT_SYSTEM_PROPERTIES := $(filter-out \
    ro.hardware.egl=angle \
    ro.surface_flinger.max_frame_buffer_acquired_buffers=3, \
    $(PRODUCT_SYSTEM_PROPERTIES))
PRODUCT_SYSTEM_PROPERTIES += \
    ro.hardware.egl=mesa \
    ro.surface_flinger.max_frame_buffer_acquired_buffers=4 \
    debug.renderengine.backend=skiaglthreaded

# The LYA media stack uses the framework encoder input surface.
PRODUCT_SYSTEM_PROPERTIES += debug.stagefright.c2inputsurface=-1

# This kernel does not provide the AVF vsock relay.
PRODUCT_PRODUCT_PROPERTIES += traced.relay_producer_port=
ifeq ($(TARGET_BUILD_VARIANT),user)
PRODUCT_COPY_FILES += \
    device/huawei/lya_ack/init.lya-system-pm.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/init.lya-system-pm.rc
include device/huawei/lya_ack/wifi/wifi-user.mk
include device/huawei/lya_ack/sensors/sensors-user.mk
ifeq ($(wildcard vendor/huawei/lya_gnss_reference/runtime.mk),)
$(error Stage the verified Huawei LYA GNSS reference runtime before building)
endif
PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_gnss_reference
include vendor/huawei/lya_gnss_reference/runtime.mk
PRODUCT_PACKAGES += android.hardware.gnss-service.lya
PRODUCT_PACKAGES += lya-speaker-broker
PRODUCT_PACKAGES += android.hardware.vibrator-service.lya
ifneq ($(LYA_ACK_CAMERA_ENABLED),0)
ifeq ($(wildcard vendor/huawei/lya_camera_capture/firmware.mk),)
$(error Stage the verified Huawei LYA camera provider and firmware before building)
endif
include vendor/huawei/lya_camera_capture/firmware.mk
PRODUCT_PACKAGES += android.hardware.camera.provider-V4-lya-capture
PRODUCT_COPY_FILES += \
    device/huawei/lya/ack/camera/android.hardware.camera.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.xml \
    device/huawei/lya/ack/camera/android.hardware.camera.flash.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.flash.xml \
    device/huawei/lya/ack/camera/media_profiles_V1_0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_profiles_V1_0.xml
endif
# Android's Developer Options control USB debugging in the installed builds.
PRODUCT_SYSTEM_DEFAULT_PROPERTIES += persist.sys.usb.config=none
$(call soong_config_set_bool,lya_ack,user_usb_configfs,true)
PRODUCT_PACKAGES += android.hardware.usb-service.lya
PRODUCT_PACKAGES += android.hardware.nfc-service.lya
PRODUCT_PACKAGES += android.hardware.bluetooth-service.lya
PRODUCT_COPY_FILES := $(filter-out \
    device/huawei/lya_ack/permissions/lya-unavailable-features.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/lya-unavailable-features.xml, \
    $(PRODUCT_COPY_FILES))
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.location.gps.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.location.gps.xml \
    frameworks/native/data/etc/android.hardware.nfc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.xml \
    frameworks/native/data/etc/android.hardware.nfc.hce.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hce.xml \
    frameworks/native/data/etc/android.hardware.nfc.hcef.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hcef.xml \
    device/huawei/lya/ack/nfc/libnfc-nci.conf:$(TARGET_COPY_OUT_VENDOR)/etc/libnfc-nci.conf \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml
# Match the quiet preview on a fresh userdata partition.
PRODUCT_PRODUCT_PROPERTIES += persist.traced.enable=0
$(call soong_config_set_bool,lya_ack,trustedcore,true)
# The stock TrustedCore authorization daemon still calls Huawei's HIDL libteec.
PRODUCT_HIDL_ENABLED := true
PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_auth_generated
include vendor/huawei/lya_auth_generated/runtime.mk
PRODUCT_PACKAGES += \
    hwservicemanager \
    lya_trustedcore_storage \
    lya_trustedcore_empty_store \
    manifest-stock-gatekeeper.xml \
    android.hardware.security.keymint-service.lya \
    android.hardware.biometrics.fingerprint-service.lya
PRODUCT_SYSTEM_PROPERTIES += ro.keystore.boot_level_key.strategy=TRUSTED_ENVIRONMENT:MAX_USES_PER_BOOT
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.fingerprint.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.fingerprint.xml
PRODUCT_VENDOR_PROPERTIES += \
    ro.hardware.gatekeeper=kirin980 \
    ro.hardware.keystore=kirin980
endif

PRODUCT_VENDOR_PROPERTIES := $(filter-out \
    vendor.hwc.drm.device=/dev/dri/card0, \
    $(PRODUCT_VENDOR_PROPERTIES))
PRODUCT_VENDOR_PROPERTIES += \
    vendor.hwc.drm.device=/dev/dri/card% \
    vendor.hwc.drm.driver=lya-boot-display \
    vendor.hwc.drm.force_client_composition=1 \
    vendor.hwc.drm.lya_release_sync=1 \
    ro.hardware.gralloc=minigbm \
    vendor.minigbm.drm_driver=lya-boot-display

PRODUCT_COPY_FILES := $(filter-out \
    device/huawei/lya_ack/ueventd.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc \
    device/huawei/lya_ack/init.lya-ack-graphics.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.lya-ack-graphics.rc, \
    $(PRODUCT_COPY_FILES))
PRODUCT_COPY_FILES += \
    device/huawei/lya_ack_mali/ueventd.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc \
    device/huawei/lya_ack_mali/init.lya-ack-graphics.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.lya-ack-graphics.rc
