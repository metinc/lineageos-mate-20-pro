# Huawei Mate 20 Pro LYA-L29 firmware URLs

The [firmware catalogue](../reports/huawei-lya-l29-firmware-urls.csv) contains
732 model, CUST, vendor and package entries across 28 CUST codes and 29
CUST/vendor combinations. On 2026-12-11, 496 distinct Huawei CDN manifests
returned a ZIP entry over HTTPS. Two historical TDS paths returned HTTP 404.
Each row retains its source, release label, package identifier when available,
manifest URL and ZIP metadata. A shared base package can appear under several
CUST codes. The SHA-256 column is blank for older manifests that give only
MD5. The catalogue-wide check fetched manifests only.

The catalogue includes European C432 and C431, C636 (`hw-spcseas`), Japanese
C635, C185 (`hw-meafnaf`), Latin American C605, Russian C10, Indian C675 and
operator and other customizations. It contains exact `LYA-L29` catalogue
rows, so builds for `LYA-L09` and Chinese model variants are outside its scope.
The public snapshots match the local copies byte for byte and provide
LYA-L29 base versions from 9.0.0.122 through 11.0.0.141. Live Huawei offers
provide the later versions in the table. [Firm Finder](https://professorjtj.github.io/) ·
[Base Firmware Archive](https://professorjtj.github.io/BaseArchive/) ·
[Downgrade Firmware Archive](https://professorjtj.github.io/Downgrade/)

## Verified C432 downloads

| EMUI | Base | CUST | Preload |
| --- | --- | --- | --- |
| 9.1.0.358 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/96/v3/6a3e3b61cc5a44fba999812b21a54cbf/full/update_full_base.zip) | | |
| 10.1.0.270 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/79/v3/72f23896f24f4c75a4a46f735491e22a/full/update_full_base.zip) | | |
| 10.1.0.288 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/e3/v3/941141f2ffc44235a689d6b1420de6d8/full/update_full_base.zip) | | |
| 10.1.0.318 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/2b/v3/8dc417b6b4074eae82b7eeb3a73790a6/full/update_full_base.zip) | | |
| 11.0.0.200 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/24/v3/Jh57-JQfR-CbCzT1Tn8Kpg/full/update_full_base.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/50/v3/CNUdTbTxTz-9-ppNQ3synw/full/update_full_cust_LYA-L29_hw_eu.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/42/v3/HdMQqbOXRFqZwKfAglo7bQ/full/update_full_preload_LYA-L29_hw_eu_R1.zip) |
| 12.0.0.132 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/45/v3/MJIqFaHAQ6WjoACLApT6Ow/full/update_full_base.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/33/v3/17IV2oQfT2a8I8aIpLJARA/full/update_full_cust_LYA-L29_hw_eu.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/56/v3/xLx5KfWyRaGP_1GP12XCNw/full/update_full_preload_LYA-L29_hw_eu_R1.zip) |
| 12.0.0.170 | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/c5/v3/tzKV1lkfQcKKybV7yWJktw/full/update_full_base.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/87/v3/mAYohBUgQ2OkZRkbtrtHNA/full/update_full_cust_LYA-L29_hw_eu.zip) | [ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/59/v3/hEw2Jt3dS2qrk7MNEJdjyg/full/update_full_preload_LYA-L29_hw_eu_R1.zip) |

HTTPS ranges retrieved and validated the embedded `VERSION.mbn` for the
three EMUI 10 base ZIPs and all six ZIPs in the 11.0.0.200 and 12.0.0.132
sets. The complete CUST ZIPs of those two sets also matched their Huawei
SHA-256 values. The 12.0.0.132 base is the 4,601,615,435-byte full package.
The earlier 1,897,742,896-byte incremental OTA is a separate file.
[Earlier package verification](huawei-driver-reference-policy.md#stock-packages-for-local-extraction)

The [AndroidFileHost 9.1.0.301 C432 archive](https://androidfilehost.com/?fid=6006931924117911305)
matched its published MD5. 7-Zip extracted the ZIP64 archive and verified all
three `dload` ZIPs. Their SD update tags identify the base, CUST and preload
components. The CUST image reports `LYA-L29-CUST 9.0.0.10(C432)`, and each
ZIP fits FAT32. The operator reported that eRecovery on `12.0.0.142`
rejected the USB package with `Incompatibility with the current version`.

## Query older releases

The table records metadata-only requests made with the native HiSuite
client on the paired C432 handset running 12.0.0.132.

| HiSuite command or release selector | Observed server offer |
| --- | --- |
| `ota-check` | No package components |
| `ota-rollback-current` | Full 11.0.0.200 base plus its CUST and preload |
| `ota-recovery-current` | Full 12.0.0.170 base plus its CUST and preload |
| `ota-recovery-check` with the 11.0.0.200 selectors below | Full 12.0.0.132 base plus its CUST and preload |
| `ota-recovery-check` with 12.0.0.142 selectors | Same 12.0.0.170 offer as the current-build recovery query |

A later native HiSuite query on the handset actually running
`12.0.0.142(C432E3R1P2)` also returned the full `11.0.0.200` rollback set.
It offered base `11.0.0.200`, CUST `11.0.0.4(C432)` and preload
`11.0.0.4(C432R1)`, using the three CDN roots listed above. Windows HiSuite
downloaded all three components, and their sizes, SHA-256 digests and
embedded versions matched the Huawei manifests and offer. The last update
log entry was `UpZipUpdateFile module == nullptr` after archive verification.
ADB still reported a boot-complete `12.0.0.142` after the Windows attempts.
The Linux client obtained fresh Huawei authorization, staged all three
matched ZIPs and verified their hashes on the handset. The Huawei updater
accepted the request to reboot into recovery. The handset reached the Huawei
setup wizard, and ADB then confirmed boot-complete
`11.0.0.200(C432E4R1P4)` with verified boot green and the bootloader locked.
A fresh HiSuite rollback query on `11.0.0.200` returned status `1` with zero
package entries and no authorization. The Huawei service offered no further
rollback for that installed build.

Supply the exact base, CUST and preload versions from an archive or captured
device. In the native client, `ota-recovery-check <selectors.json>` uses
those versions as server selectors for the paired model and region.
`ota-recovery-export <output.json>` saves the returned `versionList` with its
CDN roots. The upload of firmware and the device's installation checks are
separate operations. [Native HiSuite client](https://github.com/Redminote11tech/Hisuite-For-Linux)

```json
{
  "DeviceName": "LYA-L29",
  "VendorCountry": "hw-eu",
  "CustC": "C432",
  "Versions": {
    "Base": "LYA-LGRP2-OVS 11.0.0.200",
    "Cust": "LYA-L29-CUST 11.0.0.4(C432)",
    "Preload": "LYA-L29-PRELOAD 11.0.0.4(C432R1)"
  }
}
```

For builds with a known archive entry, read its public manifest directly.
Firm Finder v2 supplies historical build combinations that can inform a
HiSuite query. The LYA-L29 v2 entries supply build names and compatibility
tuples. An exact Huawei CDN root for 12.0.0.142 remains
unresolved. [Firm Finder v2](https://professorjtj.github.io/v2/) ·
[Third-party 12.0.0.142 readback listing](https://downloadgsm.com/index.php?a=downloads&b=file&id=67313)

## CDN URL generation

The package root is stable for the observed offers. Huawei selects which
root to return for each query, and serving a historical path depends on the
CDN. The manifest URL uses the returned identifiers in this path.

```text
https://update.dbankcdn.com/download/data/<publication>/<family>/<shard>/v3/<id1>[/<id2>]/full/filelist.xml
```

- The observed publications are `pub_13` and `pub_1`. The observed families
  are `HWHOTA_hota_900_9` and `HWHOTA_hotaMigrate_900_9`.
- The shard equals `String.hashCode(id1) & 0xff` rendered in lowercase hex.
  The archive contains both one-digit and zero-padded spellings.
- Every first identifier examined decodes to a UUIDv4, represented as 32
  lowercase hexadecimal characters or 22 unpadded Base64url characters.
  The spelling used in the path is also the input to the shard calculation.
  Some roots require a second identifier. An authorization `versionId` and a
  UUID in the CDN URL are distinct fields, as seen in the live BL offers.
- The legacy `TDS/data/files/p3/s15/G…/g…/v…/f1/` pattern uses a numeric
  tuple. A single EMUI version can have several catalogue IDs, and a numeric
  ID alone gives only the `v` field. Known old TDS URLs can fail while a newer
  CDN path for the same version still works.

A build number by itself therefore gives too little information to recover
the exact path. Use the manufacturer offer or an archive to obtain the IDs.
The script generates candidates from known inputs and resolves the actual ZIP
filename, size and SHA-256 from the manifest.

```sh
python3 scripts/huawei_firmware_urls.py v3 MJIqFaHAQ6WjoACLApT6Ow --family HWHOTA_hota_900_9
python3 scripts/huawei_firmware_urls.py resolve \
  https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/45/v3/MJIqFaHAQ6WjoACLApT6Ow/
python3 scripts/huawei_firmware_urls.py tds 4344 1755 349949 --file full/update_full_base.zip
```

To look up older entries in the downloaded Firm Finder snapshots, run
`catalog` with the desired CUST and version. `--check` verifies each distinct
manifest and adds its ZIP metadata. To preserve the recorded live Huawei
offers during a rebuild, pass the existing CSV as `--extra` and write the
output to a separate file. [firmwards.hash](https://professorjtj.github.io/firmwards.hash) ·
[BaseArchive_firmwards.hash](https://professorjtj.github.io/BaseArchive/firmwards.hash) ·
[Downgrade_firmwards.hash](https://professorjtj.github.io/Downgrade/firmwards.hash)

```sh
python3 scripts/huawei_firmware_urls.py catalog --cust C636 --version 11.0.0.138 \
  --check firmwards.hash BaseArchive_firmwards.hash Downgrade_firmwards.hash
```
