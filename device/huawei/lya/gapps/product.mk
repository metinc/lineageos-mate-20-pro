# Experimental standalone GmsCore for LYA only. Snapshot of the phone selection
# in MindTheGapps/vendor_gapps 822ff6a805533792ae43a9c3f2a159222da22a6f.
# Do not also inherit arm64-vendor.mk/common-vendor.mk: their deferred package
# inheritance would install the original APEX and its staged-installer XML.
ifeq ($(filter lineage_lya_gapps lineage_lya_ack_gapps lineage_lya_ack_mali_gapps lineage_lya_ack_mali_wifi_gapps,$(TARGET_PRODUCT)),)
$(error LYA standalone Google Apps requires an explicitly supported LYA GApps product)
endif
ifneq ($(strip $(TARGET_IS_GROUPER)),)
$(error LYA standalone Google Apps requires the complete phone package selection)
endif

PRODUCT_SOONG_NAMESPACES += \
    device/huawei/lya/gapps \
    vendor/gapps/arm64 \
    vendor/gapps/common \
    vendor/gapps/overlay

PRODUCT_PACKAGES += \
    FamilyLinkParentalControls \
    Phonesky \
    libjni_latinimegoogle \
    SetupWizard \
    SpeechServicesByGoogle \
    Velvet \
    talkback \
    AndroidAutoStub \
    GoogleCalendarSyncAdapter \
    GoogleContactsSyncAdapter \
    GoogleFeedback \
    GooglePartnerSetup \
    GoogleServicesFramework \
    PrebuiltExchange3Google \
    com.google.android.dialer.support \
    com.google.android.dialer.support.xml \
    d2d_cable_migration_feature.xml \
    default-permissions-google.xml \
    gms_fsverity_cert.der \
    google-hiddenapi-package-allowlist.xml \
    google.xml \
    privapp-permissions-google-product.xml \
    privapp-permissions-google-system_ext.xml \
    default-permissions-mtg.xml \
    gapps.rc \
    privapp-permissions-mtg.xml \
    sysconfig-mtg.xml \
    GoogleRestore \
    Wellbeing \
    wellbeing.xml \
    GmsOverlay \
    GmsSettingsOverlay \
    GmsSettingsProviderOverlay \
    GmsSetupWizardOverlay \
    LyaGmsCore

# LyaGmsCore requires the two payload XML modules. Neither the original
# com.google.android.gmssystem.prodvic APEX nor its dummy PrebuiltGmsCoreVic
# module nor allowed_apex_com.google.android.gmssystem.xml is selected.
