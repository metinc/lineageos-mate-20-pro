$(call inherit-product, device/huawei/lya/common.mk)
# Experimental: preserve the original signed Google APK outside its EROFS APEX.
# Generated inputs are prepared before lunch for both variants; see gapps/README.md.
$(call inherit-product, device/huawei/lya/gapps/product.mk)
PRODUCT_NAME := lineage_lya_gapps
PRODUCT_SYSTEM_NAME := lineage_lya_gapps
