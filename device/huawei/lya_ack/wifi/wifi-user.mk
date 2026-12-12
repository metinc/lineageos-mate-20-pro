# Shared HI1103 integration for the signed Vanilla and GApps products.
ifeq ($(wildcard vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk),)
$(error Stage the verified Huawei LYA Wi-Fi reference firmware before building)
endif
include vendor/huawei/lya_wifi_reference/wifi-reference-firmware.mk

PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_wifi_hal_bridge
PRODUCT_PACKAGES += \
    android.hardware.wifi-service \
    libhwwifi-hal \
    libwifi-hal-lya-reference-bridge \
    libwifi-hal-reference \
    lya-wifi-init \
    LyaWifiVendorOverlay \
    wpa_supplicant

PRODUCT_VENDOR_PROPERTIES += wifi.interface=wlan0
PRODUCT_COPY_FILES += \
    device/huawei/lya/ack/wifi/hal/lya-reference.xml:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/vendor_hals/lya-reference.xml \
    device/huawei/lya_ack/wifi/lya-wpa-supplicant.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/lya-wpa-supplicant.rc \
    device/huawei/lya_ack/wifi/wpa_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant_overlay.conf \
    external/wpa_supplicant_8/wpa_supplicant/wpa_supplicant_template.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant.conf \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml
