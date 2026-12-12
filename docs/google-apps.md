# Google Apps for the Mate 20 Pro Build

Status: 7. November 2026. The target is a local, unofficial LineageOS- 24 -
/Android-17-Build for ARM64 with Google services. The selected Google APEX has now
been fully downloaded, verified and examined locally; The telephone and archive were
not changed. Its EROFS format is not compatible with the tested Huawei driver. The
tested standalone APK configuration has now been experimentally adopted into the
project; it is not yet a built or launched Android system. The first diagnostic build
may remain vanilla; the desired final configuration includes GApps.

## Verified source

The [Official LineageOS Wiki source
file](https://github.com/LineageOS/lineage_wiki/blob/main/pages/gapps.md) references
for LineageOS 24/Android 17 to MindTheGapps 17.0.0. Android 9 GApps would be the wrong
variant for the new Android 17 system, even if its Huawei vendor partition still comes
from Android 9.

| Property | Verified value |
|---|---|
| Quellrepository | `https://github.com/MindTheGapps/vendor_gapps.git` |
| Branch | `cinnamonbun` |
| Commit | `822ff6a805533792ae43a9c3f2a159222da22a6f` |
| Android version / ABI | 17 / ARM64 |
| Release | `MindTheGapps-17.0.0-arm64-20261022_132445` |
| ZIP Size | 544.284.463 Bytes |
| ZIP - SHA256 according to GitHub release metadata | `a6844eeb2613541558237e467b20feb01f8b45b2ebab0109834140ea59b6ca4d` |

[Release
page](https://github.com/MindTheGapps/17.0.0-arm64/releases/tag/MindTheGapps-17.0.0-arm64-20261022_132445)
calls the same source commit. ZIP checksum and size were read via the GitHub API, not
confirmed by downloading and checking the ZIP. The older references to GitLab or
`vendor_gapps-old` are not required for this source.

## Upstream-Integration

MindTheGapps explicitly documents a build together with Android. The repository is
synced under `vendor/gapps`, and its own GApps product inherits:

```make
$(call inherit-product, vendor/gapps/arm64/arm64-vendor.mk)
```

Source: [README on the pinned
commit](https://github.com/MindTheGapps/vendor_gapps/blob/822ff6a805533792ae43a9c3f2a159222da22a6f/README.md)
This means that we do not need a subsequent recovery ZIP installer for the
integration. Our product handles the rest of the upstream phone selection, but
replaces the GMS - APEX for the old Huawei kernel with the experimental APK
integration described below.

Important for our product definition:

- The current PHH generator can generate vanilla products. Its GApps path awaits with
  existing `vendor/gapps` However, `vendor/gapps/config.mk` from another GApps
  integration. This file does not offer MindTheGapps. Therefore, add the above
  Makefile to your own Mate 20 Pro product type and do not use the PHH GApps type
  unchanged.
- MindTheGapps installs packages in `product` and `system_ext`. With our GSI, this
  content must land within the one system image under `/system/product` and
  `/system/system_ext`. The Huawei stock partition `product` should not be
  overwritten. Output content and mount paths shall be checked before flash.
- The created makefiles use `$(LOCAL_PATH)` for soong namespaces. After product
  resolution, `vendor/gapps/arm64`, `vendor/gapps/common` and `vendor/gapps/overlay`
  must actually be included; an explicit namespace list may be necessary for your own
  product definition.
- Share Google packages and their permission lists, sysconfig files, overlays and
  signatures. Merely copying Play Store and Play Services APKs does not replace
  integration.

Evidence: [PHH
gapps.mk](https://github.com/cawilliamson/android_device_phh_treble/blob/ad694645eb591f00b3acced10b546397812435ec/gapps.mk),
[PHH
generate.sh](https://github.com/cawilliamson/android_device_phh_treble/blob/ad694645eb591f00b3acced10b546397812435ec/generate.sh),
[ARM64
product](https://github.com/MindTheGapps/vendor_gapps/blob/822ff6a805533792ae43a9c3f2a159222da22a6f/arm64/arm64-vendor.mk),
[common
product](https://github.com/MindTheGapps/vendor_gapps/blob/822ff6a805533792ae43a9c3f2a159222da22a6f/common/common-vendor.mk).

## Package size and size budget

The unchanged ARM64 set includes Play Store (`Phonesky`), Google Services Framework,
Play Services, SetupWizard, Contact /Kalendersynchronisation, and other components.
Apps such as Gmail, Maps and YouTube are not included as separate packages in the
checked Makefile and can be installed later via the Play Store.

The Git Tree metadata on the pinned commit yields for `arm64/proprietary` plus
`common/proprietary`, without the `VelvetTitan` variant selected only for Tangorpro,
** 734.740.442 bytes** of source files. The entire repository contains about 1,78 GB
of files, because other architectures and alternatives are included. Neither is a
measured final image growth.

For guidance: The already studied vanilla GSI candidate is 2.400.296.960 bytes in
size. Together with the above GApps source files, this would be computationally
3.135.037.402 bytes, about 606 MB below the known partition limit of ** 3.741.319.168
bytes**. Our own build requires additional VNDK - 28 support, patches and file system
- /AVB-Overhead; a passport guarantee does not follow.

The largest optional packages are Google Search `Velvet` (around 244 MB), Voice
Services (75 MB), TalkBack (44 MB), Family Link (31 MB), Restore (29 MB) and Digital
Wellbeing (26 MB). First, use the documented package size. If the image actually
generated is too large, create your own reduced selection with your own functional
check. No unchecked assurance that removing any packages or the foreign
`TARGET_IS_GROUPER` counter will result in a correct minimum version.

## Actually investigated Google APEX

The current ARM64 version includes Play Services as **
`com.google.android.gmssystem.prodvic.apex`** with the app `PrebuiltGmsCoreVic`. Both
Git splits have been fully downloaded and verified against size and Git blob SHA1;
they are real binary content, not Git LFS pointers. The composite file has **
146.501.632 bytes**, SHA256
`fd56d1e45eb46c9a56253129242231c0d47555e568870ae39c1317ca818efa4c`. The GitHub
repository has just moved from LFS to shared Git files, according to its import
history. The parallel Android source sync has not been changed for this.

The saved ZIP payload `apex_payload.img` is ** EROFS**, not ext4. Its features are
`sb_csum`, `mtime`, `xattr_filter` and `0padding` (`feature_compat=0x7`,
`feature_incompat=0x1`), block size 4.096. With a separately built native `fsck.erofs`
from Androids erofs-utils `abbde14092ad3abd8908b864fa9b04685820577b`, the complete
integrity check and extraction was achieved. The payload contains four files and six
directories: one manifest, one APK and two XML files; no external JARs or shared
libraries.

The specific format conflict is proven: both the APK and the Privapp XML use
**compressed EROFS inode layout 3**. The audited Huawei EMUI - 9.1 kernel source level
knows only layout 0 - 2; `fs/erofs/inode.c` rejects `data_mapping_mode >=
EROFS_INODE_LAYOUT_MAX` ( 3) with `-EIO`. That’s more than a suspected kernel version
limit. However, the Huawei public source level used is not a proven bit-accurate
source of the running LYA firmware; no EROFS test was run on the phone. Sources:
[Huawei-based
driver](https://github.com/Coconutat/android_kernel_huawei_kirin980/blob/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d/fs/erofs/inode.c),
[Layout
definitions](https://github.com/Coconutat/android_kernel_huawei_kirin980/blob/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d/fs/erofs/erofs_fs.h).
`PRODUCT_DEFAULT_APEX_PAYLOAD_TYPE := ext4` affects newly built APEX files, but does
not convert this prebuilt.

| Extracted file | Size size | SHA256 |
|---|---:|---|
| `PrebuiltGmsCoreVic.apk` | 217.107.692 | `35f23040de6362a77103edb4b23825cfed7310ab6efe4d59310f817d79e6c1c2` |
| `privapp_allowlist_com.google.android.gmssystem.xml` | 10.069 | `2bca05d3f803a362ebf95354e299654bb25ea65c4083fa516b6dd95b26b56a7f` |
| `preinstalled_packages_com.google.android.gmssystem.xml` | 490 | `f1fcd4d27845c367743ece1c5ba2252158c7c1e0a9657c78037e926c0d6113c3` |

The APK reports package `com.google.android.gms`, version `26.11.36
(260400-892401869)`, version code `261136035`, minSdk ** 35 **, targetSdk/compileSdk
** 37 **; the embedded codename field is `Baklava`. This is intended for Android 17,
not the still installed Android 9. Native libraries are available for ** arm64 - v8a
and armenabi- v7a **, `multiArch=true`, `extractNativeLibs=false`. The listed external
Java libraries are optional. This metadata alone does not result in a successful
runtime function.

The official Android `apksigner` successfully verified the APK signature: ** v3*, a
Google signer, certificate SHA256
`5f2391277b1dbd489000467e4c2fa6af802430080457dce2f618992e9dfb5402`; also verified
SourceStamp. Tool source: [Android
prebuilts/sdk](https://android.googlesource.com/platform/prebuilts/sdk/+/3af7c93524be6f51e092b87b17f009f13ee98b43/tools/linux/).
The real soong check `check_prebuilt_presigned_apk.py` consisted of `--preprocessed
--privileged --uncompress-priv-app-dex`, including ZIP alignment and uncompressed JNI
- /DEX-Dateien. The APK file was not adjusted or re-signed.

## Integrated experimental standalone configuration

After the review, `device/huawei/lya/gapps/{Android.bp,product.mk,README.md}` and
`scripts/prepare_gmscore_standalone.py` were transferred to the project and only
`lineage_lya_gapps.mk` were switched to this package selection.
`scripts/bootstrap_erofs_tools.py` builds the pinned native utilities outside the
Android source tree with a maximum of four make-jobs without installing host packages.
The original review snapshot remains under
`work/reference/gapps-standalone-candidate/`; the project files are now relevant.

Both helpers run after staging before `lunch` for **both variants** because Soong can
also check a reference to missing APK sources at Vanilla. Only
`work/android/device/huawei/lya/gapps/proprietary/` is generated, never the versioned
device tree. The existing `cp -a` when staging again does not delete these inputs.
Bootstrap and preparation ran successfully; already verified local MTG splits were
used for initial validation. After the arrival of the actual `vendor/gapps` checkout,
the preparer was successfully executed again with its files. Checkout pin, product and
blueprint hashes, APEX splits, and all previously examined GSF and configuration files match the reference.

The preparer checks the hashes of the two product selection files as well as all
splits, the APEX, the native tool and all three output files. It rejects overlapping
input and output-/Scratch-Pfade and sets a timeout of 120 seconds for the extraction.
Protocols contain source revisions, tool and output file hashes. The binaries remain
under the ignored `work/` and do not belong in Git.

The targeted review of the integrated `build.sh` confirms the order staging → native
bootstrap → APK / XML preparation → `envsetup` / `lunch` without variant condition.
Vanilla inherits neither the GApps product nor its exported namespaces; preparing
available module sources alone does not select Google packages for installation.
`LyaGmsCore` and both required XML modules are in the same Soong namespace. The
existing cache revision as well as helper and tool hashes were successfully
re-examined. The first real soong run subsequently found an error overlooked in the
static review: `a namespace must be the first module in the file`. In
`device/huawei/lya/gapps/Android.bp` `package` stood before `soong_namespace`. The
maintained file has been minimally corrected: `soong_namespace` is now the first
module, the empty license assignment follows. This change was not confirmed by another
build-up of this review; Staging and repetition take place in the main process.
Evidence: `integrated-build-path-review.json` and `actual-checkout-preparation.json`.

The script reconstructs the known APEX from the locally synchronized MTG splits,
validates all input and output hashes, and extracts exactly the original APK as well
as both XMLs. The preparation was successfully carried out. `android_app_import` with
`preprocessed: true`, `presigned: true`, `privileged: true`, `product_specific: true`
and deactivated dexpreopt takes over the APK bytes unchanged. The MTG-Android 16
source offers a current standalone import as [Primary source
template](https://github.com/MindTheGapps/vendor_gapps/blob/9336b2ae858b0a5ca05f07925220face91aadfa7/arm64/Android.bp).
An officially supported Android 17 standalone variant has not been found; the
candidate is a local experimental adaptation.

The tested soong import properties are supported by the existing `java/app_import.go`.
MindTheGapps declares the payloads in its
[LICENSE-Datei](https://github.com/MindTheGapps/vendor_gapps/blob/822ff6a805533792ae43a9c3f2a159222da22a6f/LICENSE)
as proprietary and does not define a Soong license module for it. Our package
therefore sets `default_applicable_licenses: []` without assigning Google's APK an
invented or inherited open source license. The current Soong license logic accepts an
empty list for these module types; a full build still has not been executed.

The fixed LYA phone selection removes only `com.google.android.gmssystem.prodvic` and
its `allowed_apex_com.google.android.gmssystem.xml`, supplements `LyaGmsCore` with two
required XML modules and retains the remaining MTG packages. The dummy
`PrebuiltGmsCoreVic` is not installed. A comparison with GNU Make confirms this
difference and the rejection of other product types. Snapshot selection avoids the
problem that a `filter-out` after `inherit-product` does not reliably process its
later resolved packet marker.

The APK lands logically under `/product/priv-app/LyaGmsCore`, its permission list
under `/product/etc/permissions`, the user-type configuration under
`/product/etc/sysconfig`. With our GSI, these files are physically in the system
image. Android requires Privapp lists on the same logical partition as the app; see
[AOSP authorisation
documentation](https://source.android.com/docs/core/permissions/perms-allowlist). The
payload list includes ** 136** GMS grants, the existing MTG product list** 120**; all
previous grants are included, plus 16. Both blocks contain no `deny-permission`
conflicts. Lineages [SystemConfig at Commit
7c7188f](https://github.com/LineageOS/android_frameworks_base/blob/7c7188f8585e20c035eb43fed72df5e717614b38/services/core/java/com/android/server/SystemConfig.java)
reads product XMLs and merges their package permissions. The second XML allowed GMS
unchanged for `SYSTEM`, `FULL` and `PROFILE`.

The uncompressed APK -Path increases the raw file sum compared to the APEX by
approximately ** 70,6 MB** including both XMLs, minus the small remote updater list.
The above rough total bill thus increases to about ** 3,206 GB**, remaining around **
536 MB** before further build additions and file system overhead. Only the image
actually created later can prove the partition fit.

A ext4 new build of the APEX could receive the inner APK bytes, but requires a new
outer APEX - /AVB-Signierung and matching key registration; Google-signed APEX updates
would not be automatically compatible. This more extensive path is not used for the
candidate. The normal APK signature check remains active unchanged. The specific
signature and shared UID relationship to the selected Google Services Framework has
now been statically tested, see below. Updates, SetupWizard and Play Services behavior
continue to be runtime checks.

Evidence without proprietary binaries lies in `evidence/gapps-payload-20261107/`: full
split /APEX-Hashes, EROFS superblock and inode findings, file list, signature output,
SDK - /ABI-Ausgabe, permission difference, soong preprocessed check, preparation
result and package comparison. A full Android build, `lunch` of this candidate and a
phone launch have not yet been reviewed.

## Concrete verification of shared UID, certificates and XMLs

In addition, exactly the selected `GoogleServicesFramework.apk` from the same MTG
commit was read and verified against its Git Blob ID: ** 1.124.332 Bytes**, SHA256
`a923583e561945309599a8117cad54de2896f4f93b333e50789dc7b3f2cc30eb`, Package
`com.google.android.gsf`, Version `17-15555506`, minSdk/targetSdk** 37**. The download
took place outside the running source sync. Both APKs passed the official apksig test
targeted for API 37 including their v3 rotation chains.

The current certificates are different but demonstrably part of the same signed chain:

```text
f0fd6c5b410f25cb25c3b53346c8972fae30f8ee7411df910480ad6b2d60db83
  → 7ce83c1b71f3d572fed04c8d40c5cb10ff75e6d87d9df6fbd53f0468c2905053  (GSF aktuell)
    → 5f2391277b1dbd489000467e4c2fa6af802430080457dce2f618992e9dfb5402  (GmsCore aktuell)
```

GSF’s rotation chain includes the first two entries; GmsCore contains all three. GSF’s
current signer is thus GmsCore’s immediate predecessor. The verified chain entries
each have `shared_uid=true` and `permission=true` as well as `installed_data=true`,
`auth=true`, `rollback=false`. Different current certificates are here **no proven
signature conflict**. The separately logged apksig update check is directed: GSF chain
→ GmsCore chain successful, conversely, without rollback release as expected. This
reverse check is not a shared UID check.

Both manifestos mention `com.google.uid.shared` but explicitly limit this assignment.
GmsCores `sharedUserMaxSdkVersionValue` is by default 0 and from resource qualifier
`v36` is equal to ** 35*; therefore, API 37 is chosen 35. GSF sets the same manifest
parameter to ** 36*. In the actual synced framework at commit
`1df617a1093e41562fd1f43f27de0cfb4af817e5`, shared UID migration is enabled. The
[Manifest
parsers](https://github.com/LineageOS/android_frameworks_base/blob/1df617a1093e41562fd1f43f27de0cfb4af817e5/core/java/com/android/internal/pm/pkg/parsing/ParsingPackageUtils.java)
marks both packets as leaving the shared UID; the
[Initialscan](https://github.com/LineageOS/android_frameworks_base/blob/1df617a1093e41562fd1f43f27de0cfb4af817e5/services/core/java/com/android/server/pm/InstallPackageHelper.java)
ignores their common UID in a fresh installation without existing packet data. Also
the [Signature verification for common
UIDs](https://github.com/LineageOS/android_frameworks_base/blob/1df617a1093e41562fd1f43f27de0cfb4af817e5/services/core/java/com/android/server/pm/PackageManagerServiceUtils.java)
explicitly takes into account the found predecessor certificates with shared UID
release. For the planned new Android 17 installation, there is therefore **no
statically recognizable certificate or shared UID installation blocker between these
two packages**.

The XML check includes all eleven still selected MTG configuration files and both
additional payload XMLs. GmsCore receives 136 unique Privapp grants on `product`, GSF
18 on `system_ext`; for both, there is no deny entry. No Allow and deny conflicts in the
examined selection and no contradictory user-type entries were found. The only Deny
entry concerns Google’s search app and is not altered by the GmsCore addition.

The additional XML roots are `<permissions>` for the Privapp list and `<config>` for
the User Type list. Both accepted the actual [SystemConfig
parser](https://github.com/LineageOS/android_frameworks_base/blob/1df617a1093e41562fd1f43f27de0cfb4af817e5/services/core/java/com/android/server/SystemConfig.java).
It reads `/product/etc/permissions` and `/product/etc/sysconfig`, allows Privapp
entries there and combines the permission entries of the same package. This confirms
the root elements, tags and logical placement for the standalone path. The complete
file selection of the later image and its duration remain unchecked; no certification
commitment follows from the checks.

Details: `shared-uid-review.json`, `shared-uid-signing-lineages.jsonl`,
`shared-uid-framework-sources.json`, `shared-uid-manifest-excerpts.txt`,
`standalone-xml-compatibility.json` and the two small Java test programs in the proof
directory. The APK binaries were not included in Git.

## Later decrease

The normal LineageOS manual requires GApps before the first regular system startup; a
change from an already set up vanilla test system to GApps may require data deletion
again. The diagnostic build and the later GApps build are therefore separate test
stands. The existing release for personal telephone data still applies only to the
installation attempt.

acceptance for the GApps build: Android starts; ADB remains achievable; APEX
-Activation and PackageManager show no relevant errors; SetupWizard/registration work;
Play Store loads an app; Play services, contacts and calendar work. Play-Protect
certification, Play Integrity, Wallet and banking function are not guaranteed.

## Origin of the GSI Building Foundation

The researched community maintainer [eyzner](https://github.com/eyzner/LineageOS-GSI)
references `cawilliamson/android_device_phh_treble` and RestlessOS build resources.
The Android 17 device tree is currently on `ad694645eb591f00b3acced10b546397812435ec`;
its `generate.sh lineage` generates, among other things, the product definition
`treble_arm64_bvN` for ARM64 / SAR without PHH -SU. This is a source reference and not
yet a tested build command for our own product. Do not take over RestlessOS' full
buildworkflow: It builds GrapheneOS and contains, among other things, private signing
sources.
