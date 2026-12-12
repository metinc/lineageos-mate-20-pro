# FCM3 restoration for LYA — 2026-11-07

The LYA product now includes an authentic framework compatibility matrix for the vendor's **FCM level3**, with its historical Android P/4.9 kernel requirements. Patch016 restores the missing HIDL definition modules that the modern matrix validator requires. All16 patches in the main series are applied and pass the idempotent application check. The device tree, including nested FCM files, is staged in `work/android/device/huawei/lya`.

This is source integration, not a completed Android build or full VINTF result. `checkvintf`, generated HIDL metadata, combined modern/historical matrix assembly and device boot have **not** been tested. A declared HAL and a matching kernel configuration do not establish that the Android17 framework still has a working client for that HAL.

The original candidate, provenance, offline audit and tests remain in `patches/legacy-fcm/`. `integration.json` records the current integrated state; `provenance.json` preserves the original candidate's source attribution. Main application evidence is `reports/legacy-patch-application.json` and `reports/legacy-patch-check.json`.

## Why restoring only a version number would fail

The captured `/vendor/etc/vintf/manifest.xml` declares `target-level="3"`. Current Lineage hardware/interfaces installs numbered framework matrices starting at7. AOSP17 still recognizes level3; the missing data can be restored without changing the VINTF implementation or the vendor's claimed level.

The inspected AOSP17 libvintf revision is [`df89ad736e14ac375f61d50fa543ae7cd746a140`](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/). Its behavior matters in three separate places:

1. `getCombinedFrameworkMatrix` / `CompatibilityMatrix::combine` can produce a matrix labelled3 even when no exact level3 file exists. Higher-level declarations are merged, so the resulting label is not evidence that the historical contract is present.
2. `checkDeprecation` explicitly looks for a matrix whose level equals the vendor level. Without level3, it reports that no matching framework matrix was found.
3. `KernelInfo::getMatchedKernelRequirements` filters by kernel major/minor and source FCM level. Modern matrices contain no4.9 entry. For an old kernel without an explicit kernel FCM level, the legacy path selects the earliest matching kernel contract; the P/4.9 entry is the appropriate one for this vendor.

There is a further build gate: [`checkvintf --check-one`](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/check_vintf.cpp) calls `checkMatrixHalsHasDefinition` for all numbered matrices. Each referenced interface must exist in generated HIDL/AIDL metadata. Copying the historical XML alone would fail this check because several old interface definitions were removed.

The current `MatrixHal` parser no longer reads the historical `optional` flag, and `HalManifest::checkCompatibility` no longer performs the former per-HAL compatibility comparison. It still checks relevant SELinux/kernel/VNDK/SystemSDK data; deprecation and metadata checks remain separate. Our offline comparison of historically mandatory HAL declarations therefore supplies useful evidence, but is explicitly not a replacement for `checkvintf` or hardware tests. See the pinned [parser](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/parse_xml.cpp) and [manifest checker](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/HalManifest.cpp).

## Product-scoped configuration

`device/huawei/lya/fcm/Android.bp` defines two uniquely named modules:

- `lya_framework_compatibility_matrix.3.xml`, installed as `/system/etc/vintf/compatibility_matrix.3.xml` only when the LYA product selects it.
- `lya_kernel_config_p_4.9`, containing the unmodified P/4.9 common, ARM, ARM64 and conditional requirements.

`common.mk` inherits `fcm/product.mk`, which selects only this matrix module. No global matrix list is replaced. No current matrix, compatibility check, vendor manifest or existing requirement is removed. Kernel4.4/4.14 and matrices4–6 are not imported because this device does not need those additional historical contracts.

The existing common device matrix continues to supply SELinux/AVB build metadata. The earlier policy restoration advertises API28; that remains necessary independently of the level3 HAL/kernel file. The `vintf_compatibility_matrix` and `kernel_config` modules use the current build rules, rather than copying a hand-assembled generated XML file.

`scripts/stage_device.sh` now recursively copies the maintained `device/huawei/lya` directory so the nested XML/configuration sources reach the Android checkout. No generated artifacts are stored in that maintained device directory. Twelve staged device files were compared byte-for-byte with their maintained originals.

## Exact historical sources

| Data | Primary repository and pinned revision | Treatment |
| --- | --- | --- |
| Complete `compatibility_matrix.3.xml` | [AOSP hardware/interfaces](https://android.googlesource.com/platform/hardware/interfaces/+/ad2871f7d266307f583f900b022ea45dbafba54f/compatibility_matrices/compatibility_matrix.3.xml), `ad2871f7d266307f583f900b022ea45dbafba54f` | Byte-for-byte copy |
| P/4.9 base, ARM, ARM64 and conditional configuration | [AOSP kernel/configs](https://android.googlesource.com/kernel/configs/+/d5ae8157dad45978607876c426640dd85a32f41e/p/android-4.9/), `d5ae8157dad45978607876c426640dd85a32f41e` | Byte-for-byte copies; no weakened requirements |
| Historical missing HIDL definitions and frozen hashes | Same hardware/interfaces revision above | All `.hal` files unchanged; narrowly adapted Blueprint syntax |
| Current XML schema | [AOSP libvintf schema](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/xsd/compatibilityMatrix/compatibility_matrix.xsd) | Used for local XML validation |

The historical source tag is `android-13.0.0_r1`. Official Android14/15/16 first-release tags no longer contain the level3 matrix; those exact lookup results are saved in `reference/matrix3-removal-history.json`.

The live hardware/interfaces HEAD is `a0221f11248a924532444fc7de85d41998b9fe1e`; kernel/configs is `200b3987b78fc25015bf826b281f0c3851daf146`. The latter no longer has the P/4.9 module. Current build rules were inspected at those revisions. At audit time libvintf and system/tools/hidl had not yet checked out, so their exact AOSP17 tag contents were inspected through primary-source snapshots. HIDL tooling revision: `5d0e05e6535fea94a674a359102bdd42944714f4`.

## Patch016: metadata dependencies, not service implementations

After patch012 restored light2.0/vibrator1.0, the unchanged level3 matrix still referenced eleven absent HIDL module versions:

| Package | Versions |
| --- | --- |
| `android.hardware.automotive.audiocontrol` | 1.0 |
| `android.hardware.bluetooth.a2dp` | 1.0 |
| `android.hardware.configstore` | 1.0,1.1 |
| `android.hardware.dumpstate` | 1.0 |
| `android.hardware.ir` | 1.0 |
| `android.hardware.memtrack` | 1.0 |
| `android.hardware.vibrator` | 1.1,1.2 |
| `android.hardware.vr` | 1.0 |
| `android.hardware.wifi.offload` | 1.0 |

Patch016 adds33 files: eleven Blueprint definitions and22 `.hal` files. It also restores20 missing historical `current.txt` hash records, including vibrator1.0 as a dependency. Existing hash records are preserved. Without the restored hashes, the current HIDL generator treats the reintroduced interfaces as unfrozen and clears their runtime hash; it also rejects them in contexts requiring frozen interfaces.

The only Blueprint adaptations are removal of three obsolete `vndk` property blocks, unsupported by the current `hidl_interface` properties, and removal of two old APEX opt-ins, leaving ordinary platform availability. No default HAL service, VTS implementation or product package for these old services is installed. Two historical trailing blank lines in `.hal` files are intentionally preserved to keep their source bytes unchanged.

Tests applied this patch to a temporary overlay and verified all82 unique interface references from the complete historical matrix have source files and defining modules, that imported dependencies resolve, and that new `.hal` files retain their historical bytes and frozen hashes. This is stronger than simply renaming or pruning the matrix, but generated metadata and compilation still need validation.

## Results against captured LYA evidence

`captured-contract-audit.json` contains a reproducible offline comparison with `evidence/device-20261107T144108Z/`. It does not contact the phone.

- All seven historically mandatory HAL entries have matching captured declarations: audio4.0, effects4.0, DRM1.1, gatekeeper1.0, composer2.1–2.2, mapper2.0–2.1 and media OMX1.0. DRM1.1 appears in `fqname` entries despite the same HAL block retaining a legacy `<version>1.0</version>` tag; checking only the latter would give a false failure.
- All185 common kernel requirements match, including seven explicitly disabled options. All four applicable ARM64 requirements match. The ARM-only group is inactive.
- The active networking conditional is satisfied by `CONFIG_NETFILTER_XT_MATCH_QTAGUID=y`. The alternate owner/BPF conditional is retained unchanged. This says nothing about whether Android17 networking can use that old mechanism.
- The contract's minimum is4.9.84; the captured kernel is4.9.148.
- The historical XML passes the current Android17 compatibility-matrix XSD.
- Eleven host tests pass, including negative cases for a missing audio declaration, missing DRM1.1 fqnames, a forbidden kernel option, an ARM64 violation, failed networking alternatives and a kernel below the required minimum.

Run the independent audit/tests with:

```sh
python3 patches/legacy-fcm/audit_captured_vendor.py
python3 -m unittest discover -s patches/legacy-fcm/tests -v
```

## What remains unproven

After the source tree is complete, build `lya_framework_compatibility_matrix.3.xml`, `assemble_vintf` and `checkvintf`. The generated matrix must retain level3, the4.9.84 kernel contract and all conditional requirements. Run the ordinary system-only metadata check, then the full framework/vendor compatibility check using the generated system files and captured vendor/ODM manifests plus kernel configuration. A check run with runtime information disabled does not validate the kernel requirements.

The full check must also include the framework manifest and the captured device compatibility matrix. That reverse direction requests framework services such as displayservice, schedulerservice, sensorservice, HIDL allocator/manager/memory/token and Wi-Fi keystore. Some are supplied through per-service fragments rather than the base manifest. Their final presence cannot be concluded from this FCM file or the base framework manifest alone.

There may still be merge conflicts with modern matrix fragments, generated metadata or actual framework clients. The complete HIDL source closure reduces one concrete build obstacle; it does not restore Java/native service behavior for light, vibrator, IR, memtrack, Bluetooth offload or other removed clients. Audio restoration is tracked separately by patches014/015. Kernel4.9 versus current Android runtime requirements, combined policy loading and boot behavior remain separate checks. No phone writes or flashing occurred during this work.
