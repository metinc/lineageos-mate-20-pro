# LYA product definition review

On November 7, 2026, the local files under `device/huawei/lya` were reviewed
against the synchronized build code and pinned MindTheGapps definitions.
The full source sync was still in progress. Lunch, Soong resolution,
compilation and device boot still needed verification.

## Reviewed source revisions

| Repository | Commit |
|---|---|
| `build/make` / LineageOS `android_build` | `90d006387398ae6899145e6531a304500cfa0f70` |
| `vendor/lineage` / LineageOS `android_vendor_lineage` | `64dc805d0cdc77519b80cb93eb3e2d0a0c801a5c` |
| `device/phh/treble` | `ad694645eb591f00b3acced10b546397812435ec` |
| MindTheGapps `vendor_gapps` | `822ff6a805533792ae43a9c3f2a159222da22a6f` |

## Review fixes

1. **Move A/B configuration into BoardConfig.** `AB_OTA_UPDATER` is a global value outside the product variables managed by `inherit-product`. A later import of `aosp_arm64.mk` resets it to `true`. `BoardConfig.mk` now sets it to `false` after the generic includes and clears the inherited `AB_OTA_PARTITIONS`. Otherwise, `build/make/core/Makefile` fails with `AB_OTA_UPDATER must be true when defining AB_OTA_PARTITIONS`. LYA has no A/B slots.
2. **Set the system identity explicitly.** `generic_system.mk` sets `PRODUCT_SYSTEM_BRAND`, `PRODUCT_SYSTEM_MANUFACTURER`, `PRODUCT_SYSTEM_MODEL` and `PRODUCT_SYSTEM_DEVICE` to generic Android defaults independently of `PRODUCT_*`. The custom products now use HUAWEI/Mate 20 Pro/lya. The product names remain `lineage_lya` and `lineage_lya_gapps`, and the bootloader and vendor identities retain their original values.
3. **Select the Make system image.** `USE_SOONG_DEFINED_SYSTEM_IMAGE := false` follows `vendor/lineage/build/target/product/lineage_generic_target.mk` so the configured Make system image includes the selected PHH, VNDK and GApps packages.
4. **Preserve userdebug diagnostics.** LineageOS `config/common.mk` normally sets `PRODUCT_NOT_DEBUGGABLE_IN_USERDEBUG := true`. The custom product clears the value and its inheritance marker. Setting the string `false` would enable the flag because `soong_extra_config.mk` uses `add_json_bool` and serializes every nonempty value as `true`. The inherited USB ADB authentication setting `ro.adb.secure=1` stays active.

## MindTheGapps integration

`lineage_lya_gapps.mk` inherits the shared LYA product, then imports
`vendor/gapps/arm64/arm64-vendor.mk`. It selects the complete standard package
set and omits `TARGET_IS_GROUPER` and external PHH GApps Makefiles.

The generated MindTheGapps Makefiles can use `$(LOCAL_PATH)` here because
`build/make/core/node_fns.mk::_import-node` sets `LOCAL_PATH` to the directory
of each imported product file. The custom product's additional explicit
Soong namespace paths are redundant and harmless.

The ARM64 Soong namespace imports `vendor/gapps/common`.
`com.google.android.gmssystem.prodvic` references `PrebuiltGmsCoreVic`, whose
dummy module is defined in `dummy-apps/Android.bp` in the same repository and
belongs to the global namespace. The four `Gms*Overlay` modules also belong to
the global namespace. The upstream Makefile's `vendor/gapps/overlay` export
entry therefore creates no additional namespace. The current Soong export
filter tolerates the unused entry. Soong must scan the complete repository.

LineageOS `partner_gms.mk` uses `WITH_GMS` for other partner repositories.
This integration uses the MindTheGapps product directly and keeps its
`preprocessed` and `presigned` app definitions, APEX definition, allowlists,
sysconfig and overlays together.

## Partitions and remaining checks

The local BoardConfig inherits the GSI configuration, which already places
`product` and `system_ext` in `system/product` and `system/system_ext`. It
sets these paths explicitly, selects EXT4 and uses the documented
**3.741.319.168 bytes** limit. The custom product variables suppress
additional `product`, `system_ext`, `vendor`, boot, recovery and super images.

After the source sync, verify the following.

- Print the resolved variables for both products. Include `PRODUCT_DEVICE`, system identity, `PRODUCT_SOONG_NAMESPACES`, `PRODUCT_EXTRA_VNDK_VERSIONS`, `AB_OTA_UPDATER`, `AB_OTA_PARTITIONS`, both copy-out paths, `PRODUCT_BUILD_*`, system size and the debuggable flag.
- Confirm that Soong resolves all selected MindTheGapps modules and references with `ALLOW_MISSING_DEPENDENCIES` disabled.
- Inspect the finished GApps system image for the packages, permissions, sysconfig, overlays and GmsCore APEX at the intended paths. Check the actual image size including AVB.
- Qualify VNDK28, SELinux28.0, legacy Huawei vendor and kernel behavior, and APEX activation separately. Successful product parsing leaves device boot unverified.

Use `scripts/stage_device.sh` to copy the local product files into the
Android source tree before the next build.
