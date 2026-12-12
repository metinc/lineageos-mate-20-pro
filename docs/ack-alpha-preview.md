# Internal Android 17 alpha preview for Mate 20 Pro

These preview images support local validation of Android 17 on the Huawei
Mate 20 Pro LYA-L29 (128 GB, Kirin 980). They use the full-storage standalone
layout from the installed prototype and require a matching boot package and
local ADB key. A personalized trial booted on the prototype. A fresh install
from stock and a stock restore still need a second handset. The two firmware
deliverables are signed Vanilla `user` and signed GApps `user`.

## Preview files

- `system.img.zst` expands to the 3,741,319,168-byte raw EXT4 system payload.
- `system.json` records the raw SHA-256 and the paths removed from the matched
  standalone image. The default variant omits Google Apps. Each variant is
  prepared without a preauthorized ADB key and rebuilt from allocated EXT4
  blocks to exclude discarded data.
- `SHA256SUMS` covers the preview files. Run `sha256sum -c SHA256SUMS` and
  `zstd -t system.img.zst` in the preview directory to verify the download.

The system keeps the quiet boot configuration and the full F2FS `/data` mount.
It uses a userdebug build with permissive SELinux and unencrypted userdata.
Google Apps installation, upgrades and banking apps have no acceptance results
for this preview.

Both variants set `persist.traced.enable=0` in the product build
properties. Android loads these after its system-wide defaults, so fresh
userdata starts with the Perfetto daemons disabled. The standard platform
tracing tools remain available for explicit diagnostics. The GApps variant
verified the new default on its first boot with fresh userdata.

Offline verification inspected 111 APK package IDs, confirmed the bundled
Google apps were absent and found Lineage Setup Wizard. The decompressed image
matched the raw SHA-256. An offline build also packaged a unified kernel with
a separately generated test ADB key.

## In-place trial on the prototype

The personalized alpha used the prototype's authorized ADB public key. The
standalone supervisor's loadable ELF sections and mount checks matched the
installed kernel's handoff. Native USB recovery wrote `system_a` and verified
SHA-256 `f92a265c19a5349469fba4bdcb7d4bbcd7a469b4ec276b63fe626d2da95d310d`.
Kernel build `0c3956e9f29f51dfb7511d76526bc5e02178c6e0`, boot
`cd75efdb-b948-410e-b7c8-cafbf7a10713`, reached the LineageOS welcome screen
with the full 108-GiB writable userdata partition. Play Store, Play services,
and Google Services Framework were absent from Package Manager. The first
alpha inherited AOSP's default that enables Perfetto on fresh userdata.
Perfetto was stopped and the tracing controls read zero during the trial.

The existing system backup matched the original partition hash. The previous
app data and package database were set aside before boot and checked again
afterward. The local rollback command is `bash work/android17-alpha/phone-trial/switch.sh restore`
with the prototype attached over USB. The trial verified native recovery entry
and backup hashes. The rollback command is prepared for this handset.

## In-place GApps trial on the prototype

Native USB recovery flashed and read back system SHA-256
`16ac7031e713f8180ebe0e0f0e2276cca8340be905b041b1ff910d1d22ac6b51`.
On kernel build `0c3956e9f29f51dfb7511d76526bc5e02178c6e0`, boot
`a1f3a68f-0bf1-4dc2-8159-d159d4458d04` reached the Google Setup Wizard
welcome screen. Package Manager reported Play services, Play Store, and
Google Services Framework. The full 108-GiB writable userdata mount had
96 GiB free after removing the duplicate upload. Perfetto and kernel tracing
were off on first boot without a runtime override. Google Speech Services
crashed once while credential storage was still locked. User 0 subsequently
reached `RUNNING_UNLOCKED` and the welcome screen remained available.

The verified clean-alpha system backup and its previous app data were set
aside. The local rollback command is
`bash work/android17-alpha/gapps-trial/switch.sh restore`.

## Reference for the first install trial

Start with an unlocked, rooted LYA-L29 128 GB on EMUI
`9.1.0.358(C432E10R1P16)`. The current checks require the exact verified
reference kernel and recovery ramdisk. Run the read-only preflight from the
project checkout with an explicitly selected USB ADB serial.

```sh
python3 scripts/check_ack_alpha_reference.py <usb-adb-serial>
```

The preflight checks the bootloader state, running kernel identity, reference
partition hashes, and the names and sizes of system, vendor, product and
userdata. Before an install trial, back up the tester's stock partitions and
userdata off-device and verify that the tester can reach their flash recovery
route. The current kernel package embeds handset-specific WLAN NV records,
battery calibration, and motion calibration. Private modem working files are
prepared on each handset. Keep all of these and the tester's ADB private key
local. The Mali and radio payloads require matching Huawei binaries and
must be assembled from the applicable stock firmware.

## Local assembly in the prepared development workspace

Generate the key-free system in a fresh directory, using the verified
full-storage standalone system as input. Prepare the locally signed Huawei
Camera APK set first. Both flavors import it as a regular system app and verify
the base and split APKs in the resulting image. [Camera preinstall](ack-camera.md#firmware-preinstall)

```sh
python3 scripts/prepare_ack_alpha_system.py \
  work/android17-full-storage/partition-fixed/s-standalone.img \
  work/android17-alpha/system.img
```

For a local Google Apps variant, pass `--gapps` and choose a separate output.
This retains the existing MindTheGapps payload, including Play Store, Play
services and Google Services Framework. The preparation checks the three
APK identities and the shared quiet and full-storage settings. The local
bundle's three APKs matched the original bytes and passed signature checks
for API 37. Keep the Google Apps bundle local. [Google Apps provenance](google-apps.md)

```sh
python3 scripts/prepare_ack_alpha_system.py --gapps \
  work/android17-full-storage/partition-fixed/s-standalone.img \
  work/android17-alpha/gapps-preview/system.img
```

For a local boot candidate, generate a matching standalone handoff and system
using the tester's ADB public key. The builder writes the same key into both
and rebinds the early boot hash checks. Always stage the personalized system
with its paired handoff.
An in-place trial can reuse an explicitly supplied authorized key if every
loadable supervisor section and mount check matches the installed handoff.

```sh
python3 scripts/prepare_ack_standalone_handoff.py \
  --quiet-system --partition-data \
  --alpha-system work/android17-alpha/system.img \
  --adb-pubkey /path/to/tester-adbkey.pub \
  work/ack-art-boot/97602de593afaf22153f/art-handoff.cpio \
  work/android17-alpha/local-validation/paired
```

The current battery and WLAN build tools still assume reference handset
inputs. Before offering a flashable alpha, qualify
per-handset calibration capture and kernel generation, provide reproducible
vendor and radio extraction, and validate fresh boot, full userdata, and stock
restoration on a second matching phone. The preview contains no flash script.
[Standalone partition layout](ack-persistent-data.md#full-userdata-partition)
and [unified kernel baseline](ack-unified-baseline.md) document the verified
installation and private build inputs.
