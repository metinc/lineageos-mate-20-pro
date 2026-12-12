# Private experimental HI1103 integration. The staged proprietary firmware,
# HAL and per-device calibration are required; this is not a release product.
include device/huawei/lya_ack/lineage_lya_ack_mali_gapps.mk

PRODUCT_NAME := lineage_lya_ack_mali_wifi_gapps
PRODUCT_SYSTEM_NAME := lineage_lya_ack_mali_wifi_gapps

ifeq ($(wildcard vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk),)
$(error Stage the verified private LYA Wi-Fi firmware before building this product)
endif
ifeq ($(wildcard vendor/huawei/lya_wifi_hal_bridge/wifi-hal-diagnostic.mk),)
$(error Stage the verified private LYA Wi-Fi HAL before building this product)
endif

$(call inherit-product, vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk)
$(call inherit-product, vendor/huawei/lya_wifi_hal_bridge/wifi-hal-diagnostic.mk)

# Reconnect scans with the screen off when legacy firmware PNO is unavailable.
PRODUCT_PACKAGES += LyaWifiOverlay
PRODUCT_COPY_FILES += \
    device/huawei/lya_ack/init.lya-ack-wifi-pno.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.lya-ack-wifi-pno.rc
