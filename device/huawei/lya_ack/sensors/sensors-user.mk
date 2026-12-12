PRODUCT_PACKAGES += android.hardware.sensors-service.lya LyaAmbientLightOverlay

PRODUCT_COPY_FILES += \
    device/huawei/lya/ack/motion/lya-motion-features.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/lya-motion-features.xml \
    device/huawei/lya/ack/motion/lya-light-feature.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/lya-light-feature.xml \
    device/huawei/lya/ack/motion/lya-proximity-feature.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/lya-proximity-feature.xml
