# Android 17 for the Huawei Mate 20 Pro

This project brings Android 17 to the Huawei Mate 20 Pro (LYA-L29) through
LineageOS, a community-built version of Android. It is still experimental.

## What you need to build

- A 64-bit Intel or AMD PC with Linux and Docker running locally. On Windows,
  use Ubuntu in WSL 2 with Docker Desktop.
- 64 GB of RAM is recommended.
- Plan for 500 GiB of free disk space if you build both Vanilla and GApps.
  Full Android builds need substantial disk space because they compile the
  operating system and keep large intermediate files for later builds.

## Build it

Open a terminal in this folder and choose one command.

```sh
# Without Google apps
bash scripts/build_docker.sh vanilla

# With Google apps
bash scripts/build_docker.sh gapps
```

Allow several hours for the first build. The script downloads the LineageOS
source code and Huawei firmware before compiling Android.

The [build guide](docs/build.md) covers signing and preparing the images for
installation. Follow progress in the [project roadmap](docs/project-roadmap.md).

## Flash LineageOS to internal storage

This procedure installs LineageOS to the phone's internal storage by writing
the `kernel`, `vendor`, and `system` partitions. The phone boots the installed
firmware after a normal reboot. Vanilla and GApps previews reached setup on
our prototype. A fresh install from stock and a return to stock still need
validation on a second matching handset before we publish a flashable
package. [Alpha trial results](docs/ack-alpha-preview.md)

### 1. Downgrade to the EMUI 9 reference firmware

The reference handset is a 128 GB `LYA-L29` (`C432`, `hw/eu`) on
EMUI `9.1.0.358(C432E10R1P16)`. We recommend **`HiSuite_11.0.0.650_OVE`**
on Windows for a staged downgrade. Back up your userdata and stock
partitions off the phone first. The rollback options depend on the exact
installed build. In a separate test, we verified the rollback from EMUI
`12.0.0.142` to `11.0.0.200`. Huawei offered no further rollback from
`11.0.0.200` in that test, so the complete route to EMUI 9 still needs
qualification.
[Firmware and rollback results](docs/huawei-lya-l29-firmware-urls.md#query-older-releases)

### 2. Verify the bootloader unlock and root

The original prototype setup used Kirin Tool with a Harmony TP cable. Check
that `fastboot oem get-bootinfo` reports `unlocked` in normal Fastboot after
a reboot. The reference preflight expects rooted EMUI and the matching
kernel and recovery ramdisk. Run it from the checkout with USB debugging
enabled and the PC authorized. [Reference preflight](docs/ack-alpha-preview.md#reference-for-the-first-install-trial)

```sh
python3 scripts/check_ack_alpha_reference.py YOUR_USB_ADB_SERIAL
```

### 3. Flash the Android 17 images

1. Prepare the matching signed kernel, vendor and system images and their
   handoff manifest for Vanilla or GApps. With `--device-calibration`, the
   kernel reads the handset's existing WLAN, battery and sensor calibration
   directly from its NVME partition. The installer checks for valid records
   in recovery before flashing. Builds with embedded calibration use a capture
   from the target handset. Prepare the handset's private modem NV working
   files on rooted EMUI for cellular service. [Image preparation and signing](docs/build.md) ·
   [Calibration options](docs/ack-persistent-data.md#system-suspend-in-the-signed-user-trials) ·
   [Modem NV preparation](scripts/stage_ack_modem_nv_seeds.py)
2. Boot the project's USB recovery to run the installer. The repo contains
   the recovery source and build scripts. Build the initramfs with your
   host's ADB public key and package it with the matching recovery kernel.
   On the prototype we wrote that kernel in Fastboot and restarted from the
   Huawei eRecovery menu. Use the normal USB data cable for authenticated
   recovery ADB. [USB recovery build notes](device/huawei/lya/ack/runtime/README.md) ·
   [Verified recovery workflow](docs/ack-fingerprint.md#signed-firmware-integration)
3. Use `stage_ack_signed_user.py --native` with the handoff, kernel image,
   kernel manifest, and rollback inventory. Pass the running recovery's boot
   UUID and kernel build ID with `--boot-id` and `--kernel-build-id`. The stager
   checks both values, then transfers and verifies the images on the phone.
   [Image staging](scripts/stage_ack_signed_user.py)
4. Run `install_ack_signed_user.py` with the recovery manifest and rollback
   inventory. For the `install` action, pass the same handoff, kernel image,
   and kernel manifest used for staging. The installer needs the modem NV
   working files and verified rollback images of the previous kernel, vendor
   and system. It aborts before flashing if those checks fail. After
   verification it writes `vendor`, `system`, and `kernel` to the phone's
   internal partitions with the kernel written last. After a successful
   install, reboot normally and confirm that LineageOS reaches setup.
   [Installer and rollback](scripts/install_ack_signed_user.py) ·
   [Stock restoration on the prototype](docs/ack-persistent-data.md#restore-emui-9-on-the-existing-layout)

## License

Original project files are available under the [Apache License 2.0](LICENSE)
unless otherwise noted. Linux kernel code and other upstream material retain
their respective licenses.
