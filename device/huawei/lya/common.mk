# Experimental ARM64 + ARM32 SAR system image for the EMUI 9.1 vendor.
# Source definitions are not evidence that the kernel or hardware can boot it.
$(call inherit-product, $(SRC_TARGET_DIR)/product/aosp_arm64.mk)
$(call inherit-product, device/phh/treble/base.mk)
$(call inherit-product, device/phh/treble/lineage.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/gsi_release.mk)
$(call inherit-product, device/huawei/lya/fcm/product.mk)

# gsi_release.mk detects Lineage only by the lineage_gsi_* name prefix.
# Our named device product uses the same Lineage system-image path.
BUILDING_LINEAGE_GSI := true

# gsi_release.mk resets the list to modern versions. Set this afterwards.
PRODUCT_EXTRA_VNDK_VERSIONS := 28

# LYA's EMUI 9 layout has a fixed system partition, no super/A-B slots.
PRODUCT_USE_DYNAMIC_PARTITIONS := false
PRODUCT_USE_DYNAMIC_PARTITION_SIZE := false
PRODUCT_BUILD_SUPER_PARTITION := false
PRODUCT_BUILD_SUPER_EMPTY_IMAGE := false
PRODUCT_BUILD_BOOT_IMAGE := false
PRODUCT_BUILD_VENDOR_BOOT_IMAGE := false
PRODUCT_BUILD_RECOVERY_IMAGE := false
PRODUCT_BUILD_VENDOR_IMAGE := false
PRODUCT_BUILD_PRODUCT_IMAGE := false
PRODUCT_BUILD_SYSTEM_EXT_IMAGE := false
PRODUCT_BUILD_SYSTEM_DLKM_IMAGE := false
PRODUCT_BUILD_PVMFW_IMAGE := false
PRODUCT_BUILD_USERDATA_IMAGE := false
PRODUCT_BUILD_CACHE_IMAGE := false
PRODUCT_EXPORT_BOOT_IMAGE_TO_DIST := false
PRODUCT_MAX_PAGE_SIZE_SUPPORTED := 4096
# Huawei's old EROFS driver does not establish support for modern APEX
# payload features. Keep source-built APEX payloads on ext4 explicitly.
PRODUCT_DEFAULT_APEX_PAYLOAD_TYPE := ext4
WITH_DEXPREOPT_BOOT_IMG_AND_SYSTEM_SERVER_ONLY := true
# Match Lineage's generic product: the Make image must contain our added
# PHH, legacy-VNDK and (optionally) GApps modules.
USE_SOONG_DEFINED_SYSTEM_IMAGE := false

# Lineage's common product otherwise makes userdebug non-debuggable.
# Clear its inheritance marker as well as its value. The string "false"
# would still be truthy in ProductNotDebuggableInUserdebug's JSON conversion.
# USB ADB authentication remains enabled by the inherited product settings.
PRODUCT_NOT_DEBUGGABLE_IN_USERDEBUG :=

PRODUCT_DEVICE := lya
PRODUCT_BRAND := HUAWEI
PRODUCT_MANUFACTURER := HUAWEI
PRODUCT_MODEL := Mate 20 Pro
PRODUCT_CHARACTERISTICS := phone
# generic_system.mk explicitly sets these independently of PRODUCT_*.
PRODUCT_SYSTEM_DEVICE := lya
PRODUCT_SYSTEM_BRAND := HUAWEI
PRODUCT_SYSTEM_MANUFACTURER := HUAWEI
PRODUCT_SYSTEM_MODEL := Mate 20 Pro

# Explicit opt-in for narrow LYA guards in inherited Treble startup scripts.
# Vendor model/device properties are only "kirin980" on the observed firmware.
PRODUCT_SYSTEM_PROPERTIES += ro.mate20pro.legacy_vendor=1

# Dormant under the stock kernel; ACK selects its explicit init entry point.
PRODUCT_PACKAGES += lya_ack_init.rc lya_ack_platform.rc lya_ack_fstab

# The prepared EMUI 12 port includes the base APK and its feature splits.
ifneq ($(LYA_ACK_CAMERA_ENABLED),0)
PRODUCT_PACKAGES += HuaweiCamera
else
$(call soong_config_set_bool,lya_ack,defer_camera,true)
endif

ifneq (,$(filter eng userdebug,$(TARGET_BUILD_VARIANT)))
PRODUCT_PACKAGES += lya_ack_bootlog.rc lya_ack_usb.rc com.android.adbd.lya_early
# Optional local public key, explicitly prepared outside the maintained tree.
# The standard Android mechanism keeps /adb_keys and ADB authentication intact.
ifneq (,$(wildcard device/huawei/lya/ack/android-init/adb_keys.local.pub))
PRODUCT_ADB_KEYS := device/huawei/lya/ack/android-init/adb_keys.local.pub
endif
endif
