# LYA legacy compatibility audit — 2026-11-07

This is an experimental LineageOS 24 / Android 17 **system-only** port over the existing EMUI 9.1 vendor. Source restoration and successful patch application do not establish that it builds, boots, or restores hardware. No phone scripts were executed and no partitions were modified by this audit. The audit used a read-only reference archive.

## Device constraints supported by evidence

`evidence/device-summary.json` and `evidence/device-20261107T144108Z/` identify LYA-L29 / HWLYA, Kirin 980, EMUI `9.1.0.358(C432E10R1P16)`, ARM64 plus ARM32, system-as-root, VNDK 28 and vendor SELinux API 28.0. Vendor identity properties can say `kirin980`, so they are unsuitable as an exact LYA model selector. The custom product's `ro.mate20pro.legacy_vendor=1` marker selects LYA runtime guards; stock model `LYA-*` is a fallback.

The running kernel is 4.9.148 and `/sys/fs/selinux/policyvers` returns **30**, not 29. Current Lineage policy compilation already uses policy version 30 (`system/sepolicy/build/soong/policy.go` and `Android.bp`). Restoring the vendor API 28 mappings is distinct from changing the binary policy format. The prior system partition bound is 3,741,319,168 bytes; unprivileged live partition-size reading was denied, so the bound remains based on archived .358 evidence.

The captured vendor manifest has target FCM level 3 and these relevant HALs:

| HAL | Vendor version |
| --- | --- |
| Audio / audio effects | HIDL 4.0 |
| Graphics allocator / mapper | HIDL 2.0 |
| Graphics composer | HIDL 2.2 |
| Fingerprint | HIDL 2.1 plus Huawei extensions |
| Light / Huawei light | HIDL 2.0 |
| Vibrator / IR | HIDL 1.0 |

## Pinned sources and deliberately limited import

The source manifest is [LineageOS/android](https://github.com/LineageOS/android/tree/e4b71068f6ee045ff30e4865a8d82f4047eb78ea), branch `lineage-24.0`, revision `e4b71068f6ee045ff30e4865a8d82f4047eb78ea`. Its AOSP default is `android-17.0.0_r1`. The PHH device import is [cawilliamson/android_device_phh_treble](https://github.com/cawilliamson/android_device_phh_treble/tree/ad694645eb591f00b3acced10b546397812435ec), branch `android-17.0`, revision `ad694645eb591f00b3acced10b546397812435ec`.

Selected upstream patches come from [cawilliamson/treble_restlessos](https://github.com/cawilliamson/treble_restlessos/tree/a10dd1c044535e04d3743ebc21b79319a0db0cc4), revision `a10dd1c044535e04d3743ebc21b79319a0db0cc4`. That repository's manifest and personal patch collection target GrapheneOS and include unrelated customization and private signing-key repositories. They were not imported wholesale. Its restoration patches are useful sources, not proof of LYA compatibility.

The public PHH dependencies needed by the imported product are recorded in the local manifest. Relevant verified revisions are:

| Repository under `github.com/cawilliamson/` | Revision | Purpose |
| --- | --- | --- |
| `android_vendor_hardware_overlay` | `bb0bbb9e1314e5312f718ca1d3ea320137d14370` | Overlays, picker, prebuilt TrebleApp |
| `android_vendor_interfaces` | `a2271d260e226e8de5cb1e8c15a229dc90c007dd` | Huawei and other vendor HIDL interfaces |
| `android_vendor_lptools` | `c8be7de57b80eab61a6f94ec86464a01fb9056f2` | Imported `lptools` module |
| `android_vendor_magisk` | `d8056f8032a0f60f365ddfe5e9fccd7eaf3a655d` | `resetprop_phh` |
| `android_vendor_vndk-tests` | `533390a1d6bc98d86de6b9aab56825c1f03fddcb` | Legacy VNDK support/tests |
| `android_packages_apps_QcRilAm` | `dc599b67cc1e7e9a62ca15eef605e3b2546d0d42` | Module imported by generic PHH base |

The AOSP VNDK 28 snapshot is `platform/prebuilts/vndk/v28` at `204f1bad00aaf480ba33233f7b8c2ddaa03155dd`. The standalone TrebleApp source at `96acf04e74d42a08cc841688686ad3c5d8bd5790` is optional: do not duplicate the app already supplied by hardware_overlay without checking module names.

## Reviewed patch series

`patches/legacy/series.json` is authoritative for patch hashes, original sources and the exact source HEAD required. `scripts/apply_patches.py` checks those hashes and HEADs, rehearses the whole series in temporary source-file snapshots, detects already-applied patches in reverse order, and refuses unrelated edits by default. It never resets a repository or aborts another user's Git operation. `reports/legacy-patch-application.json` records actual application; `reports/legacy-patch-check.json` records validation only.

| Patch | Project | Change |
| --- | --- | --- |
| 001 | build/make | Advertise SELinux compatibility APIs 28–30 |
| 002 | system/sepolicy | Restore actual API policies and composed mappings for 28–30 |
| 003–004 | packages/modules/vndk | Restore v29 and v28 APEX modules; v29 is context/dependency of the upstream v28 restoration |
| 005 | build/make | Add old `/system/lib{,64}/vndk{,-sp}-{28,29}` paths pointing into the matching APEX |
| 006 | system/core | Read legacy vendor/ODM ueventd files on devices predating API 33 |
| 007 | device/phh/treble | Detect numeric VNDK from properties or split-policy version; recognize Kirin 980 |
| 008 | device/phh/treble | Require authenticated ADB in both inherited property sources |
| 009 | device/phh/treble | Guard LYA storage, preserve VNDK, retain service retries, omit remote-debug tunnel artifacts |
| 010 | device/phh/treble | Replace removed `shell_devpts` type with current `devpts` in two rules |
| 011 | build/release | Disable `require_gralloc4_or_newer` in cp2a for this dedicated source tree |
| 012 | hardware/interfaces | Restore only the required light2.0/vibrator1.0 HIDL definitions |
| 013 | device/phh/treble | Apply LYA library bindings after packaged APEX activation in the default mount namespace |
| 014–015 | frameworks/av, frameworks/base | Restore the HIDL4 audio client build/selection and matching Java version list |
| 016 | hardware/interfaces | Restore the missing frozen HIDL definitions referenced by the LYA FCM3 matrix |

The original seven patches were checked against isolated source snapshots, then applied against synced source HEADs. Patches 008–011 were checked/applied against the same live pinned checkouts. The application script's seven tests cover ordered dependent patches, idempotency, partial resume, hash/HEAD rejection, conflict-before-write behavior and unrelated edits. Seven additional host tests check the LYA identity selector, guarded storage/service excerpts with all mutating commands stubbed, exclusion of remote artifacts for both products, and shell syntax. They do not establish Android runtime correctness.

Patch012 adds six HIDL definition files for `light/2.0` and `vibrator/1.0`. After the required checkout arrived at `a0221f11248a924532444fc7de85d41998b9fe1e`, it was applied with the audio restoration. All 16 registered patches are now applied and the complete-series recheck reports them already applied. Current evidence is `reports/legacy-patch-application.json` and `reports/legacy-patch-check.json`. Earlier reports preserve intermediate states; their missing-source results are historical. Compilation remains unverified.

## Additional build prerequisites and remaining runtime gaps

**Legacy module generation still exists.** Lineage's `build/soong/cc/vndk_prebuilt.go` still registers `vndk_prebuilt_shared`. Make forwards `PRODUCT_EXTRA_VNDK_VERSIONS` into Soong and installs the named VNDK APEXes. Therefore no broad Soong rollback is justified by the current source inspection. `PRODUCT_EXTRA_VNDK_VERSIONS := 28` must be set after GSI inheritance, which otherwise overwrites it. Merely setting that variable without restoring the removed APEX module was insufficient.

**Missing HIDL definitions have been restored as source.** At [Lineage hardware/interfaces revision `a0221f…`](https://github.com/LineageOS/android_hardware_interfaces/tree/a0221f11248a924532444fc7de85d41998b9fe1e), light 2.0, vibrator 1.0 and other historical definition paths are absent. Patch012 restores the concrete PHH light/vibrator build dependencies. Patch016 restores eleven additional module versions required by the complete FCM3 matrix, including IR1.0, with frozen hashes. It adds definitions, not legacy service implementations or framework clients. Generated metadata and compilation remain unverified.

**Audio4 client source restoration is implemented, not yet compiled.** The hardware repository retains the required HIDL4 definitions/utilities, and the current framework implementation retains version4 branches. Patches014–015 restore `libaudiohal@4.0`, its installation and native selection, and the matching Java version list. They do not substitute the unrelated HIDL5 restoration. Static verification checks pinned source hashes, dependency definitions and method-name coverage; C++ signatures, audio policy, Huawei effects, routing and telephony require actual build/device validation. See [audio-port.md](audio-port.md).

**Graphics fallback is available, with a qualification.** The source still has mapper 2/3 definitions. [Lineage's GraphicBufferMapper.cpp](https://github.com/LineageOS/android_frameworks_native/blob/a96adf2c6e62dbb22299cd83bbb9ea4bc569e985/libs/ui/GraphicBufferMapper.cpp) tries mapper 5 then 4, and allows 3/2 if `requireMapper4()` is false. That function checks both device API >=36 and the release flag, and can also be disabled by Lineage's `libui` `legacy_gralloc` Soong configuration. Thus an accurately reported API28 device should retain fallback even without patch 011. The dedicated-tree flag change also keeps fallback when early API detection is wrong. This is a runtime concern, not a compilation failure. `aosp_current` currently aliases cp2a.

**FCM3 data is integrated; full VINTF validation remains pending.** The LYA product now selects the unchanged historical level3 matrix and P/4.9 kernel requirements through device-local modules. All applicable historical kernel requirements and seven historically mandatory HAL entries match the captured evidence; the XML passes the Android17 schema. Patch016 supplies the missing definitions needed by the current matrix validator. Eleven offline tests pass. Neither the vendor's target level nor compatibility checks were changed. Actual generated metadata, matrix merging, full framework/vendor VINTF checks and runtime clients remain unproven. See [fcm-compatibility.md](fcm-compatibility.md).

**Policy 28 mappings do not prove the combined policy loads.** Binary policy version 30 matches the observed kernel. The restored compatibility maps still need to be compiled with the captured vendor CIL and tested for unsupported classes, permissions/capabilities and meaningful denials. Do not strip all xperms or force global permissive mode. The rejected broad RestlessOS libprocessgroup/init patch assumes all pre-5.4 kernels lack xperms and caps policy to29, contrary to this phone's evidence.

**Linker configuration already retains versioned VNDK namespaces.** The inspected Android17 linkerconfig code uses `ro.vndk.version` and `/apex/com.android.vndk.v<version>`. No broad linkerconfig replacement is justified yet. Vendor symbols, removed system services, APEX activation on kernel4.9, networking/eBPF, storage/encryption, fingerprint, camera, telephony and suspend remain runtime validation work.

The generic PHH hardware_overlay product includes many unrelated device overlays and helper apps, with no LYA-specific overlay identified during this audit. Size should be measured and product dependencies narrowed deliberately before adding GApps to the fixed approximately3.48GiB partition. Neither authenticated ADB nor property spoofing provides Play certification or a guarantee of Google app compatibility.

## Passive boot-script review

The upstream `vndk.rc` runs `vndk-detect` and then `rw-system.sh` synchronously at post-fs. `phh-on-boot.sh` runs at boot completion. Their effects are therefore part of the image's behavior without a user manually invoking them.

Patch 009 addresses the following concrete findings:

- Generic `rw-system.sh` tried remounting and `resize2fs` on every non-Samsung system, including LYA. The LYA guard skips that block entirely; filesystem sizing belongs to image generation.
- The Huawei `/dev/dsm` block recursively changed `/sec_storage` ownership, SELinux labels and mode to0660, including directories. Removing execute bits can make existing secure storage inaccessible. On LYA the generic storage creation/relabel/permission/mount block is skipped, while `/dev/dsm` node permissions remain. Any required TEE provisioning must be derived from device evidence.
- A `for vndk in 26 27 28 29` loop overwrote the detected VNDK value before assigning first API level. It now uses a separate `compat_vndk` variable.
- The post-boot script waited and then stopped every service in `restarting` state. On LYA it exits before that block, preserving init retries and diagnostics.
- Generic remote-debugging artifacts provided TCP ADB5555 plus a reverse SSH tunnel to `android-remote.phh.me`, accepting an unknown SSH host key. The two LYA products no longer copy the tunnel client, script or init file.

Other inherited behavior remains explicitly unaudited for successful operation:

- Patch013 moves the LYA minijail/stagefright bindings to active `/apex/...` paths after APEX readiness in the default namespace. Five host fixture tests pass; binary compatibility, SELinux permissions and real boot ordering remain unverified. See [apex-bindings.md](apex-bindings.md).
- `fixSPL` reads kernel/vbmeta data and bind-mounts edited copies of selected libraries from temporary storage. It does not flash those partitions. Some OEM-specific code still writes persistent properties or creates directories under device predicates.
- A `/cache/phh-adb` sentinel can activate the inherited USB configfs fallback; the LYA guard does not rewrite this separate debugging facility. It must remain absent unless intentionally tested with the restored USB kernel.
- Optional `phh/secure` sentinels cause property spoofing of locked/green boot state; this is not a real relock or verified-boot guarantee. None was created by this audit.
- Inherited PHH policy includes permissive domains (`ueventd`, `phhsu_daemon`, `tkcore`) and sets `SELINUX_IGNORE_NEVERALLOWS`. Those existing allowances were not broadened into global permissive policy by this series. They require review before treating the build as secure.
- Unconditional inherited `ro.control_privapp_permissions=log`, broad helper privileges and several sysfs writes remain review items. The narrow storage guards are not a claim that the complete generic script is safe for deployment.

## Reuse and next checks

The readonly directory's prior Android17 candidate/preflight results are diagnosis, not a device-ready image. Reuse the captured .358 vendor manifests/CIL, old VNDK linker configuration, known partition bound and the already-restored USB kernel workflow. Preserve the existing backups and partition identity. No additional backup or flashing was performed here.

After source sync: resolve actual Soong/policy errors, compile the small legacy modules and combined vendor policy before building the full image. Then audit the generated system layout, VNDK28 APEX and mappings, VINTF level3 support, first API level, ext4 size, ADB authentication and the LYA product marker. A full build and a controlled device boot test are separate subsequent phases.
