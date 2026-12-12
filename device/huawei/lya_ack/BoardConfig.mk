# Share the established ARM64/ARM32 userspace baseline for the ACK bring-up.
# HAL module builds do not yet establish a complete vendor image or BSP.
include device/huawei/lya/BoardConfig.mk

# The ACK vendor does not use these legacy PHH mount points, whose labels are
# supplied only by the PHH policy removed below. Retain them in the EMUI build.
BOARD_ROOT_EXTRA_FOLDERS := $(filter-out bt_firmware sec_storage,$(BOARD_ROOT_EXTRA_FOLDERS))

# ACK supplies its own vendor instead of loading EMUI's legacy policy. PHH's
# generic superuser policy violates current AOSP neverallows and is unnecessary
# for this device; userdebug ADB remains available through the standard policy.
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS := $(filter-out device/phh/treble/sepolicy,$(SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS))
BOARD_SEPOLICY_M4DEFS := $(filter-out target_huawei_legacy_vendor=true,$(BOARD_SEPOLICY_M4DEFS))
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE := $(filter-out device/huawei/lya/fcm/huawei-vendor-compatibility.xml,$(DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE))
SELINUX_IGNORE_NEVERALLOWS := false

BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/sepolicy/vendor
ifneq ($(filter lineage_lya_ack_mali lineage_lya_ack_mali_gapps lineage_lya_ack_mali_wifi_gapps,$(TARGET_PRODUCT)),)
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack_mali/sepolicy/vendor
DEVICE_MANIFEST_FILE := device/huawei/lya_ack_mali/manifest.xml
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += device/huawei/lya_ack/authentication/trustedcore/compatibility_matrix.xml
ifeq ($(TARGET_BUILD_VARIANT),user)
DEVICE_MANIFEST_FILE := device/huawei/lya_ack_mali/manifest-user.xml
BOARD_ROOT_EXTRA_FOLDERS += sec_storage
BOARD_ROOT_EXTRA_SYMLINKS += /vendor/etc/lya-trustedcore/res-native_packages.xml:/res/native_packages.xml
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += device/huawei/lya_ack/authentication/trustedcore/sepolicy
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS += device/huawei/lya_ack/authentication/trustedcore/sepolicy-public
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/authentication/trustedcore/sepolicy-vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/wifi/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/sensors/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/nfc/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/bluetooth/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/gnss/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/audio/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/vibrator/sepolicy/vendor
BOARD_VENDOR_SEPOLICY_DIRS += device/huawei/lya_ack/camera/sepolicy/vendor
endif
# Observed LYA vendor partition size; the initial generated image is tested
# only as a read-only loop image, not flashed over the Huawei vendor partition.
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_VENDORIMAGE_PARTITION_SIZE := 1115684864
endif

TARGET_BOARD_PLATFORM := kirin980
TARGET_BOOTLOADER_BOARD_NAME := lya
TARGET_USES_VULKAN := false
VENDOR_SECURITY_PATCH := $(PLATFORM_SECURITY_PATCH)
