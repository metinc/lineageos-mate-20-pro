# Huawei driver references

The Android Common Kernel `android17-6.18` remains the target. Following the
user's instruction, start hardware-driver reviews with the newer official Huawei
LYA HarmonyOS 4 source release, Linux 4.14.116, available locally under
`work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/`.
This is the newest official LYA source package verified in this workspace;
it is not a claim that no newer public release exists.

Use three references with distinct purposes:

| Reference | Purpose |
| --- | --- |
| Official HarmonyOS 4 sources | Primary Huawei source reference for later initialization sequences, fixes and error handling |
| Archived EMUI 12.0.0.142, Android 10 / Linux 4.14.116 | Binary/config corroboration and candidate for an on-device reference |
| Working EMUI 9.1 device, Linux 4.9.148 | Actual board components, live resource assignments and compatibility with the installed firmware |

The HarmonyOS source is not proven to correspond exactly to the EMUI 12 binary.
Likewise, newer shared Huawei code can target other SoCs or component variants.
Select the Kirin 980 / LYA path and actual chip before treating a sequence as
applicable. Shared kernel version numbers alone do not establish equivalence.

For each port, record the relevant newer source function and file hash, compare
its behavior with the old reference and current ACK implementation, and identify
the concrete change worth carrying over. Review clocks, resets, supplies,
firmware calls, register ordering, timeouts, error recovery and suspend/resume.
Adapt those changes to current upstream interfaces. Keep build verification
separate from device evidence; a newer source sequence is not itself a proven fix.

Existing pinned evidence:

- [EMUI 12 binary/config](../reports/huawei-emui12-142-kernel-reference.json).
- [Official HarmonyOS 4 UFS sources](../reports/huawei-harmony4-ufs-reference.json).
- [USB power-policy comparison](../reports/huawei-harmony4-usb-reference.json).

`python3 scripts/check_huawei_modern_references.py` checks those pinned inputs,
including binary instructions and the selected USB power policy. It passed when
this policy was introduced. It does not test hardware functionality.

For touchscreen and battery work, additional extracted source inventories are
available in the ignored reference directory as
`touch-battery-selected-manifest.json` and `coul-selected-manifest.json`.
These are investigation inputs, not completed driver ports or device tests.

## Stock packages for local extraction

[LYA-L29 firmware downloads and URL lookup](huawei-lya-l29-firmware-urls.md)

Huawei hosts the [EMUI 9.1.0.358 C432 base ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/96/v3/6a3e3b61cc5a44fba999812b21a54cbf/full/update_full_base.zip)
for the LYA-L29. The range response reports 4,177,191,402 bytes. The first
and last 64 KiB match the local archive with SHA-256
`921a18f4421fd6dee4dcf63435cd7278420f8b35d158e2949685830d82f8dfc0`.
Its `UPDATE.APP` contains sparse System and Vendor images. After sparse
expansion, the Vendor image identifies as EROFS and our host `fsck.erofs`
rejects its directory entries. The OTA `ISP_FIRMWARE` entry is 11,587,584
bytes. Removing its 4 KiB package prefix and padding to the partition size
reproduces the tested ISP resource table, executable text and bootware.
The initialized data segment still differs in 580,130 bytes. The normalized
image has SHA-256
`c3be943b1caf8d8be7343a6ea2e8b0276bf93cb9d43979feb30004c730d04c6d`.

The stock EMUI 9 `product` image contains `/app/HwCamera2/HwCamera2.apk`,
version `9.1.0.335` (`90100335`), 49,789,745 bytes, SHA-256
`92307d9e01fee1a6e71b83ab74863c9c6e63b00edff8f918b75b1eaaf6618805`.
The EMUI 12.0.0.142 base APK is `11.1.4.335` (`100110016`), 38,035,454
bytes, and has 23 companion splits under `hw_product/app/HwCamera2`. Its
SHA-256 is `9ae24710e91203510bd9aa19caf95ff5e91ca00df853addc414fb31edfad11a8`.

Both stock Mali ABIs identify as `r16p0-00cet5` on EMUI 9 and
`r18p0-01rel0` on EMUI 12. Their file sizes and SHA-256 digests differ.
The signed builds use the EMUI 12 R18 binaries and their matching Huawei
security library. The C432 12.0.0.132 capture matches all 28 pinned EMUI 12
files from the 12.0.0.142 reference, including the camera APKs. The official
12.0.0.170 base ZIP matches the same 28 hashes and is the current build
source. [Build inputs](build.md#extract-huawei-inputs)
The exact 12.0.0.142 Huawei download remains unresolved.
[DownloadGSM lists a 4.93 GB Sigma readback for LYA-L29 12.0.0.142(C432E3R1P2)](https://downloadgsm.com/index.php?a=downloads&b=file&id=67313).
Its download redirects to account login. Verify that it contains the vendor
partition or `super` and that the required files match the stock input hashes
before using it as a build source.

On rooted EMUI 9.1.0.358(C432E10R1P16) over Wi-Fi with both SIM slots empty,
Huawei's update response contained only C432 CUST and Preload downloads.
Both belong to coupling group G2.0, while the installed base belongs to G1.0.
The response contained no base component, so the updater offered no
installable upgrade. A Wi-Fi capture confirmed direct HTTP requests for
both `filelist.xml` paths below. Both component ZIPs matched the SHA-256
in Huawei's file lists.

After standard HiSuite pairing, the Linux client's metadata-only check on
the same LYA-L29 `hw/eu` running EMUI 9.1.0.358 offered a complete EMUI
10.0.0.180 package set. All three manifests report G2.0. The complete ZIPs
matched the sizes and SHA-256 digests in Huawei's manifests, and each
`VERSION.mbn` matched the corresponding offered version.

| Component | Huawei version ID | Huawei CDN |
| --- | --- | --- |
| LYA-LGRP2-OVS 10.0.0.180 base | 349949 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/30/v3/dc63222c80004b0fb3c50b2d94b65b48/full/update_full_base.zip) · [File list](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/30/v3/dc63222c80004b0fb3c50b2d94b65b48/full/filelist.xml) |
| LYA-L29 CUST 10.0.0.7(C432) | 349951 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/3a/v3/c0cc1a78cc8040cab79607b825a95ce7/full/update_full_cust_LYA-L29_hw_eu.zip) · [File list](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/3a/v3/c0cc1a78cc8040cab79607b825a95ce7/full/filelist.xml) |
| LYA-L29 Preload 10.0.0.5(C432R1) | 349954 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/da/v3/f7653396de7a491e8fefbd7ad472e0a9/full/update_full_preload_LYA-L29_hw_eu_R1.zip) · [File list](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/da/v3/f7653396de7a491e8fefbd7ad472e0a9/full/filelist.xml) |

The Linux HiSuite client provisioned the authorization from the live offer
through Huawei's native verifier and checked all three staged ZIP hashes on
the phone. With a Magisk-patched recovery ramdisk, HiSuite's reboot request
booted rooted EMUI 9 and left the three-package recovery command unconsumed.
Use the original `RECOVERY_RAMDISK` from the exact installed EMUI build so
the reboot enters Huawei's updater. The 9.1.0.358 recovery image used for the
retry matched the payload in Huawei's base ZIP byte for byte. The original
recovery consumed the queued update and rebooted into EMUI 10, confirmed
on the handset. The next on-device update booted
`10.1.0.270(C432E7R1P5)` with kernel `4.14.116`. ADB confirmed this build
over the Harmony cable at USB full speed (12 Mbit/s). The ordinary data
cable produced no USB device on the same host port with EMUI still running.

The official 10.0.0.180 kernel reinstated the USB PHY initialization policy
that had reproduced this symptom before. In `mar_usb3phy_init.cfi`,
`0xffffff8008ca3b70` checks bit 7 and `0xffffff8008ca3b90` conditionally
sets VREGBYPASS in SCTRL `0x60c`. The repaired EMUI 9 kernel clears that bit
at PHY initialization and previously restored ordinary USB at 480 Mbit/s.
The 10.1.0.270 kernel's register policy was not verified.
[Proven EMUI 9 repair](kernel-port.md#preserve-the-proven-usb-repair)

On 10.1.0.270 the operator could temporarily recover USB with a long power
key restart. Replugging the cable or restarting from Android brought back
the failure. ADB confirmed a completed boot with `reboot,abnormal` on the
long-key path. Linux reported USB descriptor errors, and releasing the PC's
MTP mount did not restore a stable ADB transport. A candidate PHY repair
must pass both cable replug and Android menu restart on the same host port.
Huawei eRecovery then installed `10.1.0.288(C432E7R1P5)`. The operator
reported that Android USB data still failed after the update. Fastboot did
not enumerate over the normal cable. The Harmony cable exposed `18d1:d00d`
and the expected serial before and after a host xHCI rebind. Huawei's
`oem get-bootinfo` reported `unlocked`, and `oem get-build-number` confirmed
`LYA-L29 10.1.0.288(C432E7R1P5)`. Generic `getvar product` and
`getvar partition-size:kernel` returned `Command not allowed`. Fastboot
does not support `fetch` on this bootloader. The exact stock `.288` kernel
was unavailable during that repair attempt. A later archive lookup confirmed
the available [official `.288` base ZIP](huawei-lya-l29-firmware-urls.md#verified-c432-downloads).

The user confirmed that USB data worked again after installing official
EMUI `11.0.0.200`. The stock update resolved the reported failure without a
patched kernel. The matching `11.0.0.200(C432E4R1P4)` backup already clears
VREGBYPASS at PHY startup, consistent with the earlier EMUI 9 repair. USB
link speed, cable replug and an Android menu restart were not independently
checked on the updated handset.

The verified `12.0.0.132` and `12.0.0.142` kernels also clear VREGBYPASS and
log `clear usb vregbypass`. The mask instructions are at raw kernel offsets
`0xd28650` and `0xd31f8c`, respectively.

AppGallery 13.3.2.300 in Germany offered only the legacy Support app
10.1.12.305 for this handset. Android's package verifier rejected the
install (`INSTALL_FAILED_VERIFICATION_FAILURE`). The installed Support app
9.0.0.322 reported a server connection error. Huawei has retired that
service. [Huawei Support notice](https://consumer.huawei.com/de/support/content/de-de15986717/)

Stock EMUI 9 eRecovery completed TLS exchanges with `query.hicloud.com`
through the test hotspot. Both attempts ended at **Getting package info
failed**. The scoped capture showed no firmware CDN transfer.

The verified EMUI 12.0.0.132 and 12.0.0.142 eRecovery ramdisks have identical
`etc/erecovery.cfg` files. They define `onestopCheck.action` and a separate
`/BL/v1/CheckAndAuthorize` package query for EMUI 11 and later, absent from
the EMUI 9 control. In the `.142` AArch64 recovery binary, both query
parsers read `url` and `reserveUrl` from the server response. The standard
query path uses the response to fetch `filelist.xml`. The checked ramdisks
and vendor images contain no build-specific firmware CDN paths.
Unauthenticated HTTPS GETs returned HTTP 405 for `onestopCheck.action`
and HTTP 404 for `CheckAndAuthorize`. An empty JSON POST returned status
`-1` for both. The BL route also returned HTTP 400 and error code `2`.
Neither response supplied package metadata. A known CDN manifest
returned HTTP 200 in the same check.

The [published EMUI 9 traffic measurements](https://www.scss.tcd.ie/doug.leith/pubs/additional_material_neversleepingears.pdf#page=36)
show an installed build fingerprint, base/CUST/preload versions, device
identifiers, and key attestation in the Android `onestopCheck.action`
request. The native [HiSuite for Linux client](https://github.com/Redminote11tech/Hisuite-For-Linux/blob/main/HiSuitePort.Core/OtaUpdateCheck.cs)
implements a separate metadata-only `/sp_ard_common/v2/CheckAndAuthorize.action`
query using authorization information obtained from a paired device. Its
published hardware validation is primarily for the Nova 9. The live LYA-L29
results below distinguish the standard update and BL recovery offers.

Static analysis of the official Windows clients 10.1.0.550 and
14.0.0.380 confirmed that `HiSuite.exe` gets firmware locations from the
update response. In 14.0.0.380, `0x006b20f0` iterates
`versionPackageCheckResults[].components`, and `0x006ab6a0` reads each
component's `version`, `versionID`, and `url`. The client appends
`full/filelist.xml` to the offered base URL (`0x00648910`), reads
`files/file/spath` from the manifest, and checks the downloaded file's digest.
Both clients implement the manifest lookup. The live 10.0.0.180 offer above
matches this layout. A build-specific CDN URL for 12.0.0.142 still requires
package metadata for that release.
[Official Windows installer](https://consumer.huawei.com/en/support/hisuite/)

The [Windows OTA logger](../scripts/hisuite_ota_log.c) launches the verified
14.0.0.380 executable and observes the standard system-update parser.
It appends one line per offered component to `HiSuite-OTA-URLs.log` beside
the logger, with the version, ID and CDN address. The URL query and fragment
are discarded. Start `HiSuite-OTA-Logger.exe` beside the original
`HiSuite.exe`, or pass the path to an installed copy. Use a writable
directory for the logger and keep it open during the update check.

Build the launcher with
`i686-w64-mingw32-gcc -std=c11 -O2 -municode scripts/hisuite_ota_log.c -lbcrypt -o HiSuite-OTA-Logger.exe`.
HiSuite's integrity check rejected a direct executable patch. The signed
client opened normally under Wine with the external launcher, and a
synthetic parser test produced the expected URL records. With EMUI 12.0.0.132
installed, Linux ADB reached the handset, but HiSuite in Wine still did not
connect and the logger captured no live offers.

### EMUI 12.0.0.170 official recovery offer

On LYA-L29 `12.0.0.132(C432E3R1P2)`, the paired native Linux client obtained
an official BL recovery offer for `102.0.0.170` (`12.0.0.170` as displayed by
EMUI). The standard update check returned no components. Explicit `.132` and
`.142` update selectors also returned no components, and the `.142` recovery
selector returned the same `.170` offer. No installation was requested.

| Component | Offered version | Bytes | Huawei CDN |
| --- | --- | ---: | --- |
| Base | `LYA-LGRP2-OVS 102.0.0.170` | 4,594,887,041 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/c5/v3/tzKV1lkfQcKKybV7yWJktw/full/update_full_base.zip) · [Manifest](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/c5/v3/tzKV1lkfQcKKybV7yWJktw/full/filelist.xml) |
| CUST | `LYA-L29-CUST 102.0.0.3(C432)` | 51,733 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/87/v3/mAYohBUgQ2OkZRkbtrtHNA/full/update_full_cust_LYA-L29_hw_eu.zip) · [Manifest](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/87/v3/mAYohBUgQ2OkZRkbtrtHNA/full/filelist.xml) |
| Preload | `LYA-L29-PRELOAD 102.0.0.2(C432R1)` | 198,210,248 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/59/v3/hEw2Jt3dS2qrk7MNEJdjyg/full/update_full_preload_LYA-L29_hw_eu_R1.zip) · [Manifest](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/59/v3/hEw2Jt3dS2qrk7MNEJdjyg/full/filelist.xml) |

The three `G4.0` manifests are reachable over HTTPS. All three full ZIPs
matched their Huawei SHA-256 values and the offered versions in
`VERSION.mbn`. The `.170` base contains `PTABLE.APP` and carries `XLOADER`
and `FASTBOOT` records in `UPDATE.APP`. The effective lock state and return
to the rooted reference after a full `.170` installation remain unverified.
The live query did not recover exact download links for `.132` or `.142`.

Extraction of the `.170` base confirmed the 24 camera APKs and four other
pinned EMUI 12 files. `UPDATE.APP` contains an
11,469,952-byte `ISP_FIRMWARE` entry. Its SHA-256 is
`b9ca2395f1fa6a01f883a63016eec06ab4a5de6f7498c8cca9fc48cd7926048a`.
After removing the 4 KiB package prefix and padding to the raw partition
size, the six-entry resource table matched the `.132` readback byte for
byte. The tested EMUI 9 image additionally declares bootware and MDH
resources, which the current HISP200 port expects. The normalized `.170`
image has SHA-256
`3731343123f80f0de6dc0007ebba4e879dff3e788b38e647926e6fd7e32d423b`.
The base archive has no separate ISP boot entry.

The archived EMUI 11.0.0.139 set remains available from Huawei. For each
ZIP, the first and last 64 KiB returned HTTP 206 and matched the local
archive. Earlier device success with this set used the EMUI 11 layout.
[Base](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/59/v3/L1nZwjXfRgOzlq5IJVDYTA/LwyF-GAjSNGXIeTPs7PctQ/full/update_full_base.zip) ·
[CUST](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/ba/v3/Wm0o2bHjRTuFoCgFb3ZOzA/BnVYw-mcTyOyfrtUk67-eA/full/update_full_cust_LYA-L29_hw_eu.zip) ·
[Preload](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/fd/v3/p2iVJHT8TAexo6XmrrH1zA/jhDcmWjxTvqSI0be0b1IZQ/full/update_full_preload_LYA-L29_hw_eu_R1.zip)

Huawei also hosts an EMUI 11.0.0.141 base ZIP listed for LYA-L29 C635 in the
archive. HTTP ranges confirmed the 4,308,078,795-byte archive and its
`VERSION.mbn` value `LYA-LGRP2-OVS 11.0.0.141`. The file list gives SHA-256
`0f7738125c46fbd487ad948651ce6ba782eef33a7a6549fd8fea0dffa88170d8`.
[Base ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/87/v3/1f672eO8S0OjuoOB2rjKRA/full/update_full_base.zip) ·
[File list](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/87/v3/1f672eO8S0OjuoOB2rjKRA/full/filelist.xml)

The 8,560-byte MAR PCIe PHY firmware is identical in both stock kernels.
The EMUI 9 OTA `KERNEL` entry has its Android boot header at byte 4096.
The firmware starts at byte 36,683,480 of its decompressed kernel and
at byte 54,292,560 in the EMUI 12 kernel. Both slices have SHA-256
`4f33011baf50feb8b71eb3ba99fbb37695c493d9260a8ab44eff57e50d078e08`.
The existing helper is pinned to the EMUI 12 kernel. The EMUI 9 OTA is
also a verified source for the same firmware bytes. Use the receiving
handset's own factory calibration. See the
[component inventory](../reports/lya-proprietary-components.csv).

## EMUI 12 on-device reference

The supplied `Mate20Pro-Backup-2026-11-07-12.0.0.142/run-20261107-110349`
capture is LYA-L29 C432E3R1P2 (API 29). All 51 image sizes and SHA-256 digests
match `PARTIAL-IMAGE-INDEX.csv`, including 19 images stored in the referenced
`.132` PostOTA capture. The index records the 14 MiB ISP partition as identical
to that `.132` reference. Its SHA-256 is
`63fb685439275267b47947e9f585d5d4ce6b409d3b3abfe9621c952ff3e0f76f`.
The index covers a partial backup and excludes userdata, GPT and several
firmware partitions. The verified OEMINFO identifies base
`LYA-LGRP2-OVS 102.0.0.142`, CUST `LYA-L29-CUST 102.0.0.3(C432)` and preload
`LYA-L29-PRELOAD 102.0.0.2(C432R1)`. The [June 2022 rollout report](https://www.huaweiblog.de/news/mate-20-pro-sicherheitspatch-mai-2022/)
describes a 227 MB OTA for this build. This is the newest locally verified
C432 partition capture. The archived November 2026 HiSuite readout identifies
LYA-L29 C432 with base `102.0.0.170`. Public device metadata corroborates
`12.0.0.170(C432E3R1P2)`. This is the newest verified C432 version for
LYA-L29. The live Huawei BL query also offered its full recovery package set.
[Verified recovery URLs](#emui-1200170-official-recovery-offer)
[C432 device metadata](https://commons.wikimedia.org/wiki/File:Sch%C3%A4ufele_F%C3%BCrth_2025-02-07_1.jpg)

`lpdump` reads one metadata slot in the 7.34 GiB `super.img` with logical
`system`, `vendor`, `odm`, `cust` and `hw_product`. The recorded physical
`super` range overlaps the EMUI 9 system, vendor, ODM, cust, product, preas
and preavs partitions. The archived EMUI 12 DT fstab asks for logical AVB
mounts and separately requires AVB for `modem_driver`. The captured vendor
fstab uses encrypted physical userdata. The `.142` capture omits
`modem_driver` and `modem_fw`. Both exist in the `.132` backup and differ
from their EMUI 9 counterparts. Their suitability for `.142` remains
unverified, and the installed TrustedCore firmware also differs from `.142`.

The recorded working upgrade to `12.0.0.132(C432E3R1P2)` restored the EMUI 11
layout and matching `11.0.0.200` images in Kirin FastFlash. The phone then
downloaded and verified Huawei's `.132` OTA in the stock updater. The
post-update backup records `.132` with the EMUI 12 GPT and `super`.
The saved updater manifest identifies this as an incremental OTA. Its
`update_base.zip` is 1,897,742,896 bytes with SHA-256
`c840e966289609e3c6678a01172f620ed646f674b048024dd6ed788c78f98558`.
The live BL query later returned the separate 4,601,615,435-byte `.132` full
base ZIP and its matching CUST and preload.
[Verified downloads](huawei-lya-l29-firmware-urls.md#verified-c432-downloads)
The saved updater log and raw cache record all four local download identifiers.
Neither contains a CDN path for this update. Among 380 archived URLs, the
prefix before `/v3/` matched the low byte of Java `String.hashCode()` of the
first path identifier, written in hexadecimal. All 18 distinct first path
identifiers in a [published HarmonyOS capture](https://gist.github.com/comicchang/079251aa0b0724d8f9da74fc66a01acf)
follow the same rule and decode to UUIDv4. The known `.139` file list
returned HTTP 200 with both identifiers and HTTP 404 with only the first.
For `.132`, the four recorded identifiers returned HTTP 404 in both the
single-identifier Base64url and legacy hexadecimal forms. The inspected
`.142` OEMINFO and updater app expose the build identifiers and the
`onestopCheck.action` endpoint, with no build-specific CDN path.
The earlier HiSuite download attempt received HTTP 403 for the base, CUST
and preload packages. The `.132` files available locally are partition
images from the post-update backup. A direct raw restore from the EMUI 9
layout remains unverified. In normal Fastboot, the build query can still
report `.142` while the phone boots our Android 17 kernel. The normal
Fastboot partition-size queries returned `Command not allowed`.

Wine 11.22 did not provide a usable Kirin FastFlash session. Kirin Tool
2.4.2 stopped loading `System.Runtime.dll` with the verified .NET Desktop
8.0.34 runtime, including from the prefix's `C:` drive. Its bundled Windows
Fastboot listed no device after the Huawei WinUSB setup attempt, while
Linux listed the handset but failed the boot-state request. The original
partition table and all 47 EMUI 11 restore images matched the archive hashes.

The native Kirin Tool Linux port listed the LYA-L29 and read device
information while Fastboot reported `12.0.0.142(C432E3R1P2)` and `unlocked`.
Fastboot rejected `getvar ptable` and the `kernel` and `super` size queries.
The port uses standard Fastboot to flash individual images or an image list
from `flash.xml`. The verified `.170` Base, CUST and Preload ZIPs contain
no such manifest. The port parsed their `UPDATE.APP` files and found two
`super` records in Base. Its Linux extractor saves them separately. The
Linux port lacks HiSuite recovery, USB Update and the ability to enter
Factory Fastboot. A full `.170` flash with this port was not attempted.

Rooted EMUI 9 was the boot and recovery base for these captures. The `.142` ordinary
Android capture reports `ro.boot.flash.locked=1`, verified boot `green` and no root
(`adb-preflight.json`). The `UNLOCKED` result in `super-preflight-lock.json`
was captured in Factory Fastboot. Live rooted EMUI 9 reported
`ro.boot.flash.locked=0`, and full Fastboot and VRL readbacks matched the
USB-repaired EMUI 9 backup.

The current stock boot matches the archived `.142` Huawei display version,
the generic `10.1.0.289` Android build label and green verified boot. All
51 archived image hashes and sizes verified. ADB matched the 24 pinned
camera files in `hw_product` and four pinned `vendor` libraries to the
`.142` reference. Normal Fastboot rejected `fetch` and `dump-storage`.
Android shell lacked access to the raw partitions. Its bootloader-reported
AVB SHA-256 digest was
`bef50b013f3dc3b897fb3f3b94e9d5bf7c8edcbfaececaf3afe4346b071816a4`.
Several chained AVB images are absent from the `.142` capture. Using their
`.132` counterparts produced a different digest and leaves the full `.142`
comparison unresolved. The USB host observed normal Fastboot and Android
during this check.

The operator then reported that the hardware test-point pad had torn off.
The LYA-L29 regulatory test unit uses `HL2LAYAM`. Public `HL1LAYAM`
boardviews do not establish an equivalent pad on this handset. An LYA
replacement drawing is listed behind a login. The host subsequently saw
Huawei USB SER `12d1:3609` and created `/dev/ttyUSB0`, confirming test-point
mode. The contact used and the full recovery path remain unverified.
[LYA-L29 hardware identification](https://fcc.report/FCC-ID/QISLYA-LX9/4011068.pdf#page=5) ·
[Replacement drawing listing](https://support.halabtech.com/index.php?a=downloads&b=file&id=738291)

The archived `restore-from-12` service set targets USB-repaired EMUI
`9.1.0.358`. The partition table and all 43 firmware images matched their
archived SHA-256 values. The set retains the `.142` Xloader and remains
unverified on the handset.
The supplied partition table specifies 4 GiB of userdata. A booted restore
must be checked against the 108 GiB geometry expected by the prototype.
The restored kernel and recovery ramdisk in that set come from an earlier
reference. The later same-handset `android17-install/stock-backup` copies
match both digests required by the current Android 17 reference preflight.
[Installation preflight](ack-alpha-preview.md#reference-for-the-first-install-trial)

Across `9.1.0.358`, `12.0.0.132` and `12.0.0.142`, the manifest-verified
OEMINFO images carry the same USER unlock payload selected by the EMUI 9
reader. The seven CRC-valid NVME FBLOCK records also match in all three
captures. Stock `.132` Fastboot initializes its in-memory USER state to
locked without consulting that OEMINFO record on the normal startup path.
The effective lock state feeds Android Verified Boot, and a separate FB
service state governs general Fastboot command access. The archived
`.132`-era DFX log shows a 2022 Xloader accepting EMUI 9 Fastboot, which
reported USER unlocked before the EMUI 12 boot attempt failed at device
tree and kernel address checks. See the archive's
`emui12-lock-comparison.txt` and `xloader-fastboot-test-result.txt`.

From `.132` to `.142`, Fastboot, both VRL copies, Xloader A, TEE OS and
TrustFirmware changed. Xloader B and the main vbmeta image match. The
`.142` capture establishes the locked outcome, and the exact branch in
its Fastboot binary remains unverified. A persistent unlocked boot route
for `.142` and its compatibility with a version-matched rooted ramdisk
remain unverified. Later Windows Kirin Tool sessions ended with USB COM 1.0
timeouts or Win32 error 31 during transfer. The subsequent `.142` boot
reported the same AVB digest and locked state. A byte-for-byte comparison
of the current Fastboot image still requires a raw read.

[Huawei ended unlock-code issuance](https://consumer.huawei.com/en/community/details/topicId-147114/).
[HCU's Kirin 980 feature table](https://hcu-client.com/hcu-features-by-tp-xloader/)
lists direct bootloader unlock by test point without a firmware version.
[Its support team's Mate 20 Pro reply](https://forum.gsmhosting.com/vbb/f1004/hcu-client-v382-dc-phoenix-v170-emui-11-support-added-dc-unlocker-v1439-update-3016977/)
describes the advertised EMUI 11 access as temporary and requires a downgrade
for permanent unlock. The
[Mate 20 Pro-specific third-party service](https://ministryofsolutions.com/huawei-mate-20-pro-bootloader-unlock-service-lya-l29-lya-l09-lya-l0c-lya-al00-lya-tl00/)
lists EMUI 9 and 9.1. No reviewed public source confirms persistent unlock on
`LYA-L29 12.0.0.142(C432E3R1P2)`.

The supplied Kirin Tool source snapshot `4802805` exposes separate service
Fastboot and bootloader unlock actions. The latter invokes an OEM Fastboot
command and reports its response without checking USER lock state after a
normal reboot. Its chipset support does not establish persistent EMUI 12
unlock. A full install remains blocked on a version-matched firmware set
and evidence of a normal boot with USER unlocked and root available.

The image-backed path uses the EMUI 9 partition layout. Stage the full
`super.img` and a dedicated 4 GiB EXT4 data image with
`scripts/stage_emui12_reference.py`. It requires at least 11.84 GiB available,
streams both images into fresh inodes and verifies their full hashes and
`ENODATA` encryption policy before publishing `/data/unencrypted/lya-ack/emui12-142`. Start with
a host-formatted `lya-emui12` seed and legacy EXT4 features supported by
the 4.14 kernel. The prepared seed passed `e2fsck -fn`. All five logical images
passed `avbtool verify_image` with their archived per-partition vbmeta and
embedded keys. The data image carries unencrypted diagnostic data.

Both images are staged and verified on the phone. A temporary read-only
EROFS mount on EMUI 9 panicked during lookup of EMUI 12's `/system/bin/init`.
Ramoops recorded `unknown data mapping mode 3` and a fatal `erofs_iget` bug.
The phone returned to boot-complete rooted EMUI 9 with matching kernel and
recovery-ramdisk hashes. Both staged files still matched their host digests
after the reboot.
Use a newer EROFS driver for any further EMUI 12 mount or boot trial.
Evidence and the verified mount layout are in `work/emui12-142-persistent-v1/`.

The first 4.14 control is a temporary Fastboot image from
`scripts/prepare_emui12_ram_boot_probe.py`. The archived kernel payload and
minimal AArch64 init were verified by unpacking the generated image. Init
logs to ramoops, checks whether UFS userdata enumerates and requests a
restart. The probe mounts only procfs and sysfs. Normal Fastboot on the
installed EMUI 9 bootloader reported USER unlocked, accepted the image
download over the Harmony cable and then rejected `boot` with
`Command not allowed`. The 4.14 kernel did not run and no partitions were
flashed. After the Fastboot reboot, ADB verified boot-complete rooted EMUI 9
with matching kernel and recovery-ramdisk readback. The next trial needs a
different entry path with verified recovery.

First qualify the archived 4.14 kernel and a diagnostic ramdisk with UFS
read-only and an independent verified return to the rooted reference. The
Android 17 watchdog runs in its own 6.18 runtime. EMUI 12 requires its own
early restore path and a first-stage mount configuration for the archived
EROFS extents, verified boot dependencies and private data loop. Bring up
userspace before enabling modem services. Confirm boot completion and root ADB,
persist a marker across two EMUI 12 boots, and verify both the return to
rooted EMUI 9 and an Android 17 launch with its existing data. Verify Slot 1
LTE before using EMUI 12 as the cellular reference.
