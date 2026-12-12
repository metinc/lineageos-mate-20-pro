# Pinned ACK baseline build

Official build `16831611` for `android17-6.18-2026-09_r13` provides the
[full release manifest](../config/kernel-ack-release-manifest.xml).
Its SHA-256 is
`b2e0fade4ee660f72387f93d118357bdabbd03d571480003b866ebefdb2d9809`.
The manifest pins Kleaf, Clang `r584948c`, Rust `1.91.1.p3` and every
other project. The Android platform tree has a different Clang revision.
This build uses the pinned revision.

Run the following commands at the repository root `.`.

```bash
python3 scripts/sync_ack_build.py
python3 scripts/build_ack_baseline.py
```

The sync script downloads the projects needed for GKI to
`work/kernel-ack-6.18`. It checks exact commits and rejects existing
checkouts with uncommitted changes or different revisions. For Clang and
Rust it checks out only the required release directories at the exact
manifest revision. The build skips GBL, U-Boot and their unneeded platforms.
After a successful sync, `reports/kernel-ack-build-sources.json` lists the
included and omitted projects.

The baseline uses the unmodified `//common:kernel_aarch64` target with
twelve Kbuild jobs. Each attempt writes its own log and result under
`work/kernel-ack-6.18/build-logs`. The most recent attempt is summarized in
`reports/kernel-ack-baseline-build.json`, with its status, exit code,
compiler identities and, on success, image checksums. An interrupted
process can leave the status at `running`. Check the process and log
to determine its actual state.

To monitor a build, run these commands.

```bash
tail -f work/kernel-ack-6.18/baseline-build.log
cat reports/kernel-ack-baseline-build.json
```

The `baseline-build.log` symlink points to the latest attempt. During the
initial download the kernel build is still pending. Per-project sync logs
are under `work/kernel-ack-6.18/sync-logs/`. Large Git downloads may write
their first message after completion.

The independent DT target uses the device files under `device/huawei/lya/ack`.
The sync script links them as `work/kernel-ack-6.18/devices/huawei/lya`.

```bash
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya:lya_diag_dtb --jobs=12
```

The second device target, `//devices/huawei/lya:lya_early`, uses the same
unmodified ACK tree with `lya_early_defconfig`. It supports early initramfs
startup. Android, USB, UFS, display output and the device reset path still
require integration. CFI and Shadow Call Stack are enabled. Huawei
packaging is a separate step for this target.

```bash
tools/bazel build //devices/huawei/lya:lya_early --jobs=12 --make_jobs=12
```

After building both device target groups, run the verification script from
the repository root.

```bash
python3 scripts/verify_ack_early.py
```

The script compares the gzip and raw images and checks the ARM64 and ELF
headers, the configuration embedded in the image and all 34 active
reservations in the Kleaf DTB. It saves results under `artifacts/` in a
directory derived from the image hash. The
[build report](../reports/kernel-ack-early-build.json) records a successful
build and a compressed kernel of 2.144.402 bytes. The kernel fits the
existing payload window. Device boot still needs verification.

`scripts/prepare_ack_diag_dts.py` regenerates the DTS from a local firmware
FDT capture. It also compiles with host `dtc` and reads the resulting DTB
back to verify the memory reservations. DT schema validation and a boot
trial remain separate checks.

These scripts run on the host. A GKI baseline build still needs Huawei
packaging before it can be flashed. The
[hardware audit](kernel-ack-hardware-audit.md) records the differences and
the remaining device work.

The related `lya_screen` target has a text console, embedded DT,
diagnostic initramfs and reset driver. See the [ACK text
diagnostics](kernel-ack-screen.md). This target uses the same baseline.
