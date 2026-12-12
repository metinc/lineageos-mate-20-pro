# System-only port on the existing EMUI 9 kernel/vendor. Not a complete BSP.
include build/make/target/board/generic_arm64/BoardConfig.mk
include device/phh/treble/board-base.mk

# aosp_arm64.mk sets this global after product inheritance. Override here,
# after product import: LYA's existing boot chain has no A/B update slots.
AB_OTA_UPDATER := false
AB_OTA_PARTITIONS :=
TARGET_NO_KERNEL := true
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_SYSTEMIMAGE_PARTITION_RESERVED_SIZE :=
BOARD_SYSTEMIMAGE_PARTITION_SIZE := 3741319168
TARGET_USERIMAGES_SPARSE_EXT_DISABLED := true
TARGET_COPY_OUT_PRODUCT := system/product
TARGET_COPY_OUT_SYSTEM_EXT := system/system_ext
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE :=
BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE :=
BOARD_AVB_SYSTEM_ROLLBACK_INDEX := 0

# Preserve the firmware's vendor extension declarations and SELinux ABI.
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += device/huawei/lya/fcm/huawei-vendor-compatibility.xml
BOARD_SEPOLICY_M4DEFS += target_huawei_legacy_vendor=true

# Narrow userdebug-only console logging for the explicit ACK core boot trial.
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += device/huawei/lya/ack/android-init/sepolicy
