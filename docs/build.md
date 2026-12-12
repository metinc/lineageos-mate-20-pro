# Build LineageOS for the Mate 20 Pro

The device target is Huawei Mate 20 Pro LYA-L29, region C432. The build
workflow produces two signed LineageOS 24.0 `user` variants, Vanilla and
GApps, from the same device tree, kernel and Huawei inputs. This repository
contains source, patches and input checksums. The build downloads Huawei's
firmware archives and extracts the needed files into ignored `work/`.
Git also ignores firmware archives, partition images and vendor binaries by
file type. The build generates the LibTEEC VINTF fragment from its device
compatibility matrix. Upstream source and patches retain their license notices.
Google Apps come from the pinned MindTheGapps checkout for the GApps product.
[MindTheGapps integration](google-apps.md)

## Build with Docker

Use an x86-64 Linux host with access to a local Docker daemon. Plan for
64 GB of RAM and 500 GiB of free disk space to build both Vanilla and GApps
from scratch. That estimate includes downloaded sources, stock extraction
and intermediate outputs. The source sync checks for 180 GiB free, and each
variant checks for 90 GiB free before compilation.

```sh
bash scripts/build_docker.sh doctor
bash scripts/build_docker.sh vanilla
```

`doctor` builds the image if needed and checks its tools and access to host
storage. Choose `vanilla` for a build without Google Apps or run
`bash scripts/build_docker.sh gapps` for a build with Google Apps. Each command
initializes the pinned checkout, syncs if needed, prepares the Huawei inputs
and runs the shared R18 bootstrap before building the selected variant.
Both variants include Huawei Camera when the required ISP file is available.
[Include Huawei Camera](#include-huawei-camera)

The [Dockerfile](../docker/Dockerfile) packages the Linux build tools. Docker
bind-mounts the checkout at its host path and runs with the invoking user's UID
and GID. Keep the checkout and its `work/` data on the host. Stock inputs,
source files and logs stay there across container runs. The container keeps its
host-tool cache, home directory and temporary files under `work/docker-build/`.
Keep locally supplied stock files within the checkout so the container can
read them. Run `bash scripts/build_docker.sh stock --help` for input options.

| Output | Location on the host |
| --- | --- |
| Shared R18 bootstrap | `work/android/out/lya-docker-bootstrap` |
| Vanilla target-files and host tools | `work/android/out/lya-docker-vanilla` |
| GApps target-files and host tools | `work/android/out/lya-docker-gapps` |

Use the `sync`, `stock` and `bootstrap` subcommands to run individual setup
steps. After bootstrap, `vanilla --check` and `gapps --check` resolve product
settings without compiling target files.

Sign the generated target-files on the host with
`scripts/sign_ack_user_target_files.py`. Pass `--without-camera` if the build
printed that camera support was omitted. Use the matching
variant's `host/linux-x86` tools directory and keep the release keys in a
private directory outside the mounted checkout. Kernel calibration, camera
integration and flashing follow their documented workflows.

## Extract Huawei inputs

Use a Linux host with Python 3.11 or newer, `curl`, `liblz4`,
`dump.erofs`, `fsck.erofs`, `debugfs`, `simg2img` and `lpunpack`.
Use erofs-utils with `dump.erofs --path` and `fsck.erofs --extract` support.
Allow scratch space for the stock archives and expanded partitions. The
extractor works offline when given local files.

| Input | Stock build | Huawei download |
| --- | --- | --- |
| EMUI 9 | LYA-L29 9.1.0.358(C432E10R1P16) | [Base ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hotaMigrate_900_9/96/v3/6a3e3b61cc5a44fba999812b21a54cbf/full/update_full_base.zip) |
| EMUI 12 | LYA-L29 12.0.0.170(C432E3R1P2) | [Base ZIP](https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/c5/v3/tzKV1lkfQcKKybV7yWJktw/full/update_full_base.zip) |

[Huawei download catalogue](huawei-lya-l29-firmware-urls.md)

```sh
python3 scripts/prepare_lya_stock.py --without-camera
```

The command downloads both base ZIPs from Huawei and checks their full SHA-256
before extraction. Verified downloads are cached under `work/stock-downloads`.
Pass `--emui9` or `--emui12` to use a local archive, partition image or another
HTTPS URL. When overriding a ZIP, pass its checksum with `--emui9-sha256` or
`--emui12-sha256`.
The extractor accepts supported Huawei base ZIP/UPDATE.APP layouts, a raw or
sparse `super.img`, and directories of extracted partitions. It checks each
output against [the pinned inventory](../config/stock-inputs.json).
The 12.0.0.170 base ZIP contains two sparse `super` records. The extractor
combines them before reading logical partitions. All 28 EMUI 12 inputs,
including the 24 camera APKs, match the previously verified file hashes.

The `--without-camera` option skips the Huawei Camera APKs, ISP firmware and
tuning libraries. The verified output goes to `work/stock-inputs`.
Use `--allow-incomplete --output work/stock-subset` to inspect other stock
archive layouts.

## Build Vanilla and GApps on the host

Sync the [pinned LineageOS sources](../manifests/legacy.xml). The workspace
requires at least 180 GiB free to start a full source sync.

```sh
bash scripts/init_sources.sh
bash scripts/sync.sh
bash scripts/build_ack_user.sh bootstrap
bash scripts/build_ack_user.sh vanilla
```

For GApps, run `bash scripts/build_ack_user.sh gapps` after bootstrap.

The bootstrap builds the two-ABI Android libraries, headers and CRT objects
needed for R18, then stages the EGL payload from the prepared EMUI 12
libraries. The build script applies the pinned patches and stages the verified
Wi-Fi, GNSS and TrustedCore files. TrustedCore uses an empty filesystem
generated locally. The shared bootstrap output is `out/lya-user-bootstrap`.
Install `protoc` and `qemu-aarch64` on the host to build with camera support.

| Variant | Android lunch target | Output inside the Android checkout |
| --- | --- | --- |
| Vanilla | `lineage_lya_ack_mali-aosp_current-user` | `out/lya-user-vanilla` |
| GApps | `lineage_lya_ack_mali_gapps-aosp_current-user` | `out/lya-user-gapps` |

Both targets select the KBase/R18 profile. Append `--check` to a variant
to resolve its product configuration without compiling target files. Use
`scripts/sign_ack_user_target_files.py` with the Android host tools and a
private persistent release key directory. Pass `--without-camera` for builds
that omit Huawei Camera and capture support.

The verified PCIe and UFS microcode can be consumed by
`scripts/extract_ack_pcie_phy_firmware.py` and
`scripts/extract_ack_ufs_mphy_firmware.py`. The kernel still needs the matching
Huawei driver source and the handset's private factory calibration. Use the
matched handoff, vendor and calibrated kernel for installation.
[Unified kernel baseline](ack-unified-baseline.md)

## Check the phone before installation

The prototype preflight expects an unlocked and rooted LYA-L29 128 GB
with the EMUI 9.1.0.358 C432 partition layout and the matching reference
kernel and recovery. Signed kernels built with `--device-calibration`
read the receiving handset's WLAN, battery and sensor records automatically.
That calibration step uses native recovery and the new kernel. A fresh
install from stock and the downgrade from EMUI 12 still need qualification.
[Reference preflight](ack-alpha-preview.md#reference-for-the-first-install-trial)
[Signed kernel calibration](ack-persistent-data.md#system-suspend-in-the-signed-user-trials)

## Include Huawei Camera

Both variants use the original Huawei Camera app and its 23 feature files
from the pinned EMUI 12.0.0.170 download. The build obtains the camera tuning data
from the pinned EMUI 9 libraries. It also needs a verified copy of the full
camera processor (ISP) partition from the matching EMUI 9 installation.
The ISP firmware in the EMUI 12.0.0.170 download uses a different memory layout
and requires a driver update. [ISP firmware preparation](ack-camera.md#firmware-preparation)

Put the 14,680,064-byte partition dump in `work/isp_firmware.img` and run the
command once. It adds the camera inputs to an existing prepared checkout or
prepares them on a fresh checkout.

```sh
bash scripts/build_docker.sh stock --isp-firmware work/isp_firmware.img
```

For a native build, use
`python3 scripts/prepare_lya_stock.py --isp-firmware work/isp_firmware.img`.
The required SHA-256 is
`596ae1c9dc09abc532fc52eb8187fa7d9a62b8021f0baabc59f614d313a048b3`.
An existing verified `work/stock-inputs` copy is reused automatically. The
build patches and signs the app with a persistent local Camera key, generates
four verified tuning files and stages the camera provider. Keep the Camera
key so future builds can update the app.

Capture requires the matching ACK kernel with HISP200 support. Fresh installs
and capture on both signed products remain to be verified.
[Signed capture and flashlight](ack-camera.md#signed-capture-and-flashlight)

## Publish the current tree

Use the tracked files in this checkout for publication. The Huawei downloads,
generated files, handset settings and private bring-up captures stay in ignored
paths. Older Git commits predate this cleanup and contain local details.

Run `python3 scripts/check_public_tree.py` to check the tracked files for
firmware payloads and local identifiers before sharing the current tree.

For bring-up, copy `config/local.env.example` to `config/local.env` and set the
reference serial and archive paths for the bench. Python tools read this file
automatically. For direct shell commands, use `set -a`, source the file, and
then use `set +a`.
The stock download and extraction workflow requires no handset configuration.
