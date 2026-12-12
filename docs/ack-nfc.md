# Mate 20 Pro NFC on Android 17

Rooted EMUI 9 bound an NXP PN80T at address `0x28` on secure I²C4
(`0xfdf0d000`) and exposed `/dev/pn544`. GPIO219 is the interrupt and GPIO250
is the firmware-download strap. The live device tree selects the controller
crystal, while Huawei's generic LAYA source overlay selects a PMIC clock
output. The archived EMUI 12 PN80T configuration also uses `/dev/pn544`
and identifies the chip as `0x08`.

The HarmonyOS 4 and EMUI 9 `pn547.c` drivers both switch VEN through
Hi6421V700 register `0x2e6` bit 0. The HarmonyOS path waits 20 ms after
power-on and 60 ms after power-off. ACK retains those delays and reuses the
firmware-mediated I²C4 driver already exercised with the MP3331 flash. The
Android AIDL NFC HAL uses raw NCI over `/dev/pn544` with the firmware already
on the controller. The diagnostic profile enables the NFC feature for tag
reading through the vendor permissions directory. It reuses the staged
Bluetooth system image and inherits GNSS and MTP.

| Huawei source `drivers/huawei_platform/nfc/NXP_PN547_64/pn547.c` | SHA-256 |
| --- | --- |
| HarmonyOS 4 `hisi_pmic_on`, `hisi_pmic_off`, `pn547_dev_ioctl` | `5904c89f4426770568e3611bae118bdf6b7f845cd8f1db4f739da5d76bb489c4` |
| EMUI 9 source | `eb0e7a1622f451196ae47dae770a7f64128e6f083937ddd1701310c9223ad8f7` |

## Diagnostic trial

```sh
python3 scripts/prepare_ack_nfc_profile.py work/ack-bluetooth/manifest.json work/ack-nfc-profile
python3 scripts/stage_ack_mtp_system.py work/ack-nfc-profile/manifest.json
python3 scripts/start_android17.py --mtp-system work/ack-nfc-profile/manifest.json
```

The launcher enables the PN80T driver for this matched image set and retains
reference restoration, GPU and thermal safeguards, and the watchdog. The
host built the HAL and the unified kernel. The composed device tree, vendor
image contents, EXT4 checks, init RC and merged VINTF manifest passed host
checks.

The launcher refreshes only the NFC APK's generated package parse cache before
handoff. Earlier profiles without NFC left this application disabled and
cached without its persistent-process flag. The launcher restores the package
default if necessary after Android starts. It leaves the NFC radio preference
to Android. Use the built-in **NFC** Quick Settings tile to control the reader.

## Device checks

On boot `8030ba17-680d-46cb-9392-cb09ba81c8fd` with build
`184e940c45cf06cb1bf34fbe5fb00e4b2be339d4`, the driver bound on I²C4, the
AIDL HAL registered, and `CORE_RESET` returned status `0` and NCI version
`0x10`. The framework application also requires `android.hardware.nfc.any`
to start. The corrected profile uses Android's standard permission XML,
which declares both the reader and aggregate NFC features.

On boot `033972d7-ce2a-4fef-af66-c2852a735929` with build
`fea27353f04d697c46123bda375384c1a5cec872`, the framework restored the NFC
application to its default enabled state and loaded it as a persistent app.
The Android reader callback received the physical tag under the phone as
`android.nfc.tech.NfcA`. The Quick Settings tile turned NFC off and on, and
the app detected the tag again. Settings showed the NFC page with a disabled
switch on this build. The tag exposed no NDEF records to the app. Contactless
payments, card emulation and tag writes are unverified.

The guarded launch restored and read back both EMUI 9 partitions before
handoff. The boot, settings and reader evidence is under `work/ack-nfc/`.

## Signed host card emulation trials

The PN80T configuration in the EMUI 12 archive enables host listening on
NFC-A, NFC-B and NFC-F. Both signed `user` products now select Android's
HCE and HCE-F feature declarations and the same `0x07` host listen mask.
The vendor NCI file preserves the existing Android 17 polling, storage and
recovery settings. The AIDL HAL keeps the default route on the host.
The archive's `odm/etc/libnfc-nci.conf` SHA-256 is
`e34503076c66d0d9a5397e88fcb8afd71dde804f6a857a73380ff2cf0f649a0e`.

Both compact trials passed AVB, vendor EXT4, payload and VINTF checks.
VINTF used reference kernel `50d84aa5`. Prepare the matched kernel for each
trial after a fresh recovery calibration capture.
[Vanilla trial](../work/ack-fingerprint/release-integration/vanilla-r18-nfc-hce-test/verified-package.json) ·
[GApps trial](../work/ack-fingerprint/release-integration/gapps-r18-nfc-hce-test/verified-package.json)

Verify ISO-DEP on NFC-A and NFC-B with a second reader and a test AID.
Verify NFC-F with a test service, and verify physical tag reading and an
NDEF text write on a writable test tag. Use Android's
`CtsNfcHceMultiDevicePhone2PhoneTestCases` and `CtsNfcInteractiveTestCases`
where applicable. Record the signed build, physical exchange and readback.
