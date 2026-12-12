# Persistent Android diagnostic data

## Standalone Android 17 boot

`scripts/prepare_ack_standalone_handoff.py --quiet-system` derives a
standalone archive and quiet system image from a matched ART handoff. The
unified kernel embeds that archive. The supervisor starts Android without a
host request or an EMUI return watchdog. It retains the GPU probe gate,
read-only system/vendor loops, paired image checks, and authenticated native
USB ADB if preparation fails. The required Huawei firmware and device
calibration still live on the device. Restore the off-device images through
the flash recovery route if needed.

The install keeps the existing partition map. This build still uses
permissive SELinux and unencrypted Android 17 data. The userdebug init
action applies permissive mode before the
graphics and HAL classes start, after first-stage policy loading. The
optional init boot logger is disabled in the standalone system image.
`LYA_QUIET_BOOT=1` disables forced kernel console verbosity and initcall
tracing in the unified build.

On the handset, Linux build `5cadb25635076fe96fc7c72b4365c2610b1630a1`
booted Android 17 autonomously before and after the erase of the 11 EMUI
OS partitions. Its original layout stored system, vendor, radio and a
writable 4-GiB Android data image on F2FS. Post-erase boot
`65d9d6ae-579c-4fe7-accc-a209213b41bb`
reached the launcher with writable Android 17 data, USB ADB and Google Play
services. Kernel tracing and the Android boot logger were off, and the
disabled Perfetto setting survived reboot.

Old data cleanup reclaimed 97 GiB on the F2FS backing partition. Some
encrypted EMUI entries remain unreadable and could not be unlinked by ACK.
The Android 17 loops and the modem working trees occupy the same backing
partition. The stock OS partitions were matched to the off-device backup
before zeroing. The handset evidence is under
`work/android17-install/standalone-quiet/` and the backup inventory is
`work/android17-install/stock-backup/verified-archive.tsv`.

### Full userdata partition

The standalone builder's `--partition-data --quiet-system` layout puts
the system image on `sdd63`, vendor on `sdd60`, and the read-only radio
extension on `sdd64`. It validates the exact partition names and sizes
before binding the three read-only loops. Android mounts the 108-GiB
F2FS partition `sdd67` directly at `/data`. The two private modem
working trees stay on that filesystem.

An off-device snapshot preserved the old Android 17 data and modem trees.
The migration staged 12,224 regular files with ownership and security
labels, verified the package database, and retained the old images until
the new mount booted. Build `0c3956e9f29f51dfb7511d76526bc5e02178c6e0`
first mounted the full partition on boot
`cda6a062-7aa2-4fd2-b5b1-b6673f1be2fd`. Google Play services, Play Store,
and 3DMark remained installed. Removing the duplicate images increased
available space from 91 GiB to 103 GiB. Unreadable legacy EMUI entries
are isolated under a root-only directory. Post-cleanup boot
`0294b6cb-4396-49ab-8891-a1f75e59b805` verified the same writable
partition, 103 GiB free and the migrated apps. Evidence is under
`work/android17-full-storage/`.

After the stalled signed Vanilla boot `5e364a48`, native recovery
`a34eb33e` could read userdata but its writable mount returned `EUCLEAN`
during orphan cleanup. The signed System's `fsck.f2fs --dry-run -f`
confirmed three invalid cached extents. Running `fsck.f2fs -f` on the
unmounted userdata partition repaired them and restored the writable
mount without formatting. Only `sdd` and `sdd67` were writable during
the repair. Evidence is under
`work/ack-fingerprint/release-integration/keymint-creation-time/fsck-f2fs-*-a34eb33e.log`.

### Restore EMUI 9 on the existing layout

For the prototype, use the SHA-256 inventory at
`work/android17-install/stock-backup/verified-archive.tsv`. Native recovery
boot `05af8539-94ed-4b1e-89ce-9d10e9132dc8` checked the existing geometry,
staged the images on userdata and verified their hashes and Fscrypt policy.
It restored the eleven EMUI OS partitions and wrote the Huawei kernel last.
Full readback matched the backup. The recovery ramdisk, TrustedCore and
vbmeta also matched their expected hashes. The partition table remained intact.

`secure_storage` (`sdd7`) is a mutable 32 MiB EXT4 filesystem. A later
restore found a different hash from the previous restore. Its preflight
confirmed the partition name, size and filesystem and used the current
read-only hash for both staging and installation. This preserved the
installed TrustedCore state.

On the first normal reboot EMUI recovery requested a userdata format. After
the reset, boot `7a6ad541-62a4-4856-b5a1-39a444f9d49c` reached
`sys.boot_completed=1` on `LYA-L29 9.1.0.358(C432E10R1P16)`. ADB reported
kernel `4.9.148-lya-diag-20261108+`, enforcing SELinux, and 105 GiB available
on the 108-GiB `/data` partition. Confirm the erase separately when EMUI
recovery requests a format. The earlier off-device Android 17 data and modem
snapshots remain under `work/android17-full-storage/`.

After the reset, boot rooted EMUI through the Magisk recovery ramdisk. If
the app is the Magisk stub, install the full manager matching the ramdisk
version (27.0 on this handset) from the [official release](https://github.com/topjohnwu/Magisk/releases/tag/v27.0).
Dismiss Huawei's USB mode dialog if it covers the Superuser Request, then
grant Shell access on the handset. Confirm `adb shell su -c id` reports UID 0
before using the reference calibration workflow.

## Guarded diagnostic workflow

The persistent profile keeps system/vendor as read-only loop images and replaces
the disposable RAM-backed Android `/data` with a 4-GiB EXT4 file:
`/data/unencrypted/lya-ack/userdata.img` in reference Huawei Android. This does
not repartition the phone. The image is deliberately unencrypted bring-up data.

`scripts/prepare_ack_persistent_data.py` prepares the image, changes only the
platform init RC in the current no-Bluetooth-v2 system image, preserves its
SELinux label, and compiles the paired native handoff runtime. It records hashes
under `work/ack-persistent-data-v1/manifest.json`. Creation refuses to overwrite
an existing frozen candidate. The image uses the previously exercised Android
EXT4 formatting recipe with fs-verity support. No boot-time formatter is present
in the persistent platform RC; missing or damaged data must never silently reset.

Build through the normal unified kernel wrapper, with a fresh battery capture:

```sh
BUILD_JOBS=24 \
LYA_CHARGE_CONTROL=1 LYA_THERMAL_CONTROL=1 LYA_GPU_THERMAL_CONTROL=1 \
LYA_WIFI_HANDOFF_CPIO="$PWD/work/ack-thermal-hal-integration-v4/thermal-handoff.cpio" \
bash scripts/build_ack_unified_kernel.sh <fresh-capture.json> <new-label>
```

The current thermal-integration CPIO selects the fresh unencrypted
`/data/unencrypted/lya-ack/vendor-thermal-v4.img`, with the read-only AIDL thermal
HAL and narrow sysfs policy. It retains the tested composer, properties,
supplicant, GPU gate, watchdog and recovery checks. The matched 500 mA USB system
remains `work/ack-charging-system-v1/system.img`. The launcher checks all selected
image/template hashes, enables conservative charging and CPU/GPU thermal control,
and omits thermal emulation by default. `--no-thermal-hal` selects the preserved
`vendor-display-v1.img` and charging CPIO/mount pair. The earlier `vendor.img`
remains on the phone. The pre-charging system image is preserved in
`work/ack-country-system-v2/system.img`.

`scripts/prepare_ack_thermal_hal_policy.py --revision 2` reproduces the installed
policy before its read-only extension; `prepare_ack_thermal_hal_images.py --revision 4`
builds the matched vendor/CPIO/mount set. `stage_ack_thermal_hal_images.py --revision 4`
requires rooted reference Android and creates a fresh ENODATA inode. Each stage
records input hashes. If only the USB supervisor build script changes, the
launcher rebuilds the supervisor from the prepared profile's verified sources.
It reuses the handoff only when the rebuilt binary exactly matches the binary
inside the verified archive. [Charging and thermal evidence](ack-charging-thermal.md)
The selected CPIO remains in the unified output configuration for subsequent
builds. The packager reads that actual configuration rather than assuming the
historical policy-v44 CPIO. Historical images remain evidence/recovery inputs.
The Mali product selects the same persistent platform RC through the
`lya_ack.persistent_data` Soong setting for subsequent system builds. Its paired
handoff remains required; no complete system rebuild is needed for this change.

To start the current diagnostic profile yourself from rooted reference Android,
connect the normal USB data cable, enable and authorize ADB, then run from the
project checkout:

```sh
python3 scripts/start_android17.py
```

The prepared workspace selects dual SIM automatically. Use `--dual-sim` to
require the radio profile or `--no-dual-sim` to boot the base profile.
[Dual-SIM inputs and verification](ack-cellular-data.md#dual-sim-diagnostic-profile).

The USB file-transfer diagnostic uses a matched derivative of thermal v4.
Prepare and stage it once from rooted reference Android, then select that set
in the guarded launcher.

```sh
python3 scripts/prepare_ack_mtp_system.py work/ack-mtp-hardware-v1
python3 scripts/stage_ack_mtp_system.py work/ack-mtp-hardware-v1/manifest.json
python3 scripts/start_android17.py --mtp-system work/ack-mtp-hardware-v1/manifest.json
```

The launcher builds the unified kernel with 24 jobs and current battery data,
checks calibration again before flashing, verifies the image and both reference
partitions, restores and reads back the reference kernel before handoff, then
arms the existing protection gate and starts persistent-data Android. It applies
the maintained permissive/ART diagnostic profile. By default it also stages a
speaker-enabled derivative of the selected vendor and handoff, including when
the GNSS profile is selected. Use `--no-framework-speaker` to isolate audio.
[Speaker bring-up](ack-speaker-playback.md#music-app-playback).

The watchdog starts during gate arming and returns to reference Android after
40 minutes (2400 seconds). The time available after the visible UI appears
is therefore shorter. The automatic PM launcher derives its handoff from
the already verified CPIO and updates the supervisor's watchdog hash. The
watchdog arms a `CLOCK_BOOTTIME_ALARM` timer before reporting readiness.
Suspend counts toward the deadline, and the RTC can wake the SoC at expiry.
Without a registered wake-capable RTC it uses `CLOCK_BOOTTIME` and requests
recovery after the next independent wake. Host tests cover timer arming and
the fixed recovery reboot. On guarded build `b05c39d606640afab9d9434a48688db6c3e3bf58`,
both the diagnostic gate and Android first-stage watchdog armed for 2400 s
and exposed timerfds with clock ID 9 (`CLOCK_BOOTTIME_ALARM`). The gate's
watchdog armed before the GPU gate opened. The trial entered s2idle several
times in the final minute. Its last recorded RTC wake preceded the watchdog's
recovery request by 4.68 s. The handset returned at the expected deadline to
boot-complete rooted EMUI 9 with both reference hashes verified and the
battery at 100% and 29.0 °C. This verifies elapsed standby time in the deadline.
The watchdog alarm itself waking the handset remains unverified. The private
capture is in `work/ack-power-qualification/ordered-wlan-resume/`.

For a bounded trial that needs an early return, first verify the live boot
identity and both reference partition hashes. The statically checked
[`restart-recovery` helper](../device/huawei/lya/ack/runtime/restart-recovery.S)
syncs and supplies the same fixed kernel restart command as the watchdog.
It returned the retained-WLAN trial to rooted EMUI after Android init's
ordinary recovery command failed to find `/misc` in the guarded profile.

If calibration changed during the build, the launcher stops before flashing
and can be run again. It requires the already staged system/vendor images,
private firmware/calibration and verified reference artifacts. It is a
diagnostic start. A return loads EMUI 9 with the restored Huawei 4.9 kernel
and recovery ramdisk. Running EMUI 9 userspace under ACK 6.18 has not been
qualified and would change the kernel and driver baseline. Preserve the
original stock result archives and rehearse independent stock restoration
before replacing the on-device EMUI system.

The current default also enables
DSS NoC retirement, native BOE panel power/reset with checked DSI ULPS, native
backlight, DPHY/DSI host reconstruction, shadow-aware LDI initialization and
native firmware parent power ownership (`LYA_DSS_POWER=0` disables it).
`LYA_BOE_POWER=0` keeps panel rails/reset retained for diagnosis.
Stopped-LDI handoff and latch-time presentation are unified defaults; independent
DSS read fences still wait for completed-frame/NoC retirement.
`LYA_STOPPED_HANDOFF=0` rolls both pacing options back;
`LYA_LATCH_PRESENT=0` retains stopped handoff with later presentation events.
The normal launcher selects matched USB/UFS system PM and arms the existing WLAN
transport handshake before Android opens Wi-Fi. It enables the UDC's
`rebind_after_suspend` policy: the gadget disconnects before controller suspend
and reconnects through fresh FunctionFS descriptors after wake. Startup keeps
freezer until boot completion, SurfaceFlinger/SystemSuspend, release fencing,
backlight and reconnect readiness have been checked. It then leaves Android in
normal automatic PM (`pm_test=none`); it never writes the suspend request node.
Firmware ACK, traffic/station guards and the return watchdog remain active.
The opt-in `--retained-wifi-standby` selection builds the same guarded kernel
with single-station WoWLAN. Before releasing the startup freezer, the Android
profile enables station power save for an associated interface and checks the
`any` trigger readback. A failed setup restores the Wi-Fi controls and keeps
the startup freezer. Guarded Android boot `6233f322-5d03-4be2-90b8-58dd062743ca`
confirmed this startup path with station power save and the `any` trigger
enabled, `pm_test` at `none`, and Wi-Fi ADB reachable.
[Handset wake evidence](ack-display-reliability.md).
Before handoff, `ack_display_backlight_prepare.sh` validates the selected class
device and grants only brightness/power controls to system/graphics for the
existing Android composer. The launcher verifies
the paired mount template and requires ENODATA on all three staged images before
flashing. See [display evidence](../reports/ack-display-integrated-v1-device.json).

Use `python3 scripts/start_android17.py --no-automatic-system-pm` for bounded
startup during further diagnostics. Explicit `LYA_USB_SYSTEM_PM=1
LYA_PM_DIAGNOSTIC=1` (and optionally `LYA_UFS_SYSTEM_PM=1`) then selects the
older freezer-guarded PM profile. Conflicting explicit disabled PM selectors
require the bounded opt-out. Standalone kernel builds retain explicit PM selectors.
See [automatic startup acceptance](../reports/ack-automatic-pm-startup-v1-device.json).

### System suspend in the signed user trials

The signed Vanilla and GApps standby trials pair USB cold re-entry, UFS
hibernation and the WLAN transport handshake. The native handoff checks
the device tree and holds one kernel wake lock before starting Android.
Platform init releases it after boot completion, SurfaceFlinger,
SystemSuspend, USB configfs and the compositor's release-fence policy are
ready. Kernel packaging verifies the embedded suspend and USB rebind
properties and the wake lock interface. This profile uses ordinary
Android suspend with PM diagnostics off.

Both compact trials passed AVB and the host startup checks. Their enforcing
policies grant platform init access to release the wake lock.
[Vanilla suspend trial](../work/ack-fingerprint/release-integration/vanilla-r18-pm-test/verified-package.json) ·
[GApps suspend trial](../work/ack-fingerprint/release-integration/gapps-r18-pm-test/verified-package.json)

The paired `--system-pm --retained-wifi-standby` trial uses the vendor
supplicant overlay to select the driver's `any` wake trigger. Android
requests station power saving through its Wi-Fi stack. The driver falls
back to ordinary suspend unless exactly one active interface is a connected
station with power saving enabled. The compact images passed AVB, exact
image reconstruction, and VINTF against the reference Android 17 kernel.
Both packaged SELinux policies allow the supplicant to open and read the
overlay and its template.
[Vanilla retained Wi-Fi trial](../work/ack-fingerprint/release-integration/vanilla-r18-retained-wifi-test/verified-package.json) ·
[GApps retained Wi-Fi trial](../work/ack-fingerprint/release-integration/gapps-r18-retained-wifi-test/verified-package.json)

Build the paired kernels with device calibration. Qualify cold boot,
USB rebind, writable UFS and WLAN across suspend and resume. For
retained Wi-Fi, verify the same association and IP route across suspend
and a wake on the WLAN GPIO from an incoming LAN packet.

With the matched signed handoff selected, build its kernel once using
`bash scripts/build_ack_unified_kernel.sh --device-calibration <label>`.
The installer checks the target handset's NVME records through native
recovery. During boot, the kernel opens the NVME partition read-only,
selects the newest valid runtime slot, and supplies the WLAN, battery
and enabled sensor drivers. Use the same signed package on matching
handsets.

For trials with embedded calibration, run `scripts/capture_lya_release_calibration.py
capture` with a new directory under `work/`, the verified native recovery boot
UUID and kernel-notes digest, and `--motion-reference` pointing to the verified
EMUI capture. One read of the read-only NVME partition supplies battery, light,
proximity, pressure and magnetometer calibration and checks the motion records
against the EMUI capture. Use `--sar` for a trial that includes the SX9323.
Only the selected records are saved. Pass the capture directory to
`scripts/build_ack_unified_kernel.sh` with a fresh label. Supply the same
directory to `scripts/install_ack_signed_user.py` using `install --calibration`
so it matches the kernel input hashes and rechecks the live records before
the partition writes. The separate battery and sensor captures still work
with the existing build workflow.

Reference staging must create fresh inodes in the unencrypted directory; an ADB
upload moved from `/data/local/tmp` is insufficient. The libc-free
`scripts/ack_fscrypt_policy_probe.c` checks the actual legacy encryption-policy
ioctl and accepts only `ENODATA`. Verify full image hashes before activation.

The images staged under `/data/unencrypted/lya-ack` and the temporary staging
uploads share EMUI's internal storage. Measure available space with
`df -k /storage/emulated/0`. Remove superseded phone copies after verifying
their full SHA-256 against retained files, and clear temporary uploads after
verifying the staged image. Keep the current boot images, userdata, recovery
and private calibration. Removing 20 verified superseded images and two
duplicate uploads brought EMUI's shared storage to 29.6 GiB free. The retained
copies and hashes are listed in `work/emui-storage-20261126/verified-plan.tsv`.

Native preparation order differs from the RAM profile:

1. Identify root, boot UUID and kernel build ID; restore and fully read back the
   reference kernel/ramdisk, then mark UFS nodes read-only as before.
2. Run `ack_gpu_diag_stage.sh`, then `ack_gpu_diag_arm.sh` while UFS remains RO.
3. Run the paired generated `prepare-mounts.sh`. It requires the armed GPU gate,
   opens only `sdd` and its `userdata` partition `sdd67` for writes, mounts Huawei
   F2FS with `nodiscard,background_gc=off`, and creates RO system/vendor loops.
4. Bind the exact data image to writable `loop2`, validate its size/UUID, and run
   Android's `e2fsck -p` through the mounted system bootstrap linker. Only status
   0 or 1 is accepted; there is no automatic reformat on failure.
5. Call `scripts/ack_gpu_android_handoff_request.sh <boot-UUID> persistent`.
   Both its checks and native PID1 validate the data loop and other UFS nodes.
   After lazy detach, loops pin the underlying F2FS superblock. Android mounts
   `loop2` at `/data` and reports `ro.lya.data_mode=persistent`.

The native guard in `persistent-data.h` permits the parent disk and userdata
partition to be writable, and requires every other enumerated UFS node to stay
RO. Kernel/ramdisk readback, readonly system/vendor, GPU safeguards, and the
return watchdog remain in effect. Unlike the RAM profile, this does write the
existing Huawei userdata filesystem. F2FS compatibility and behavior after
unexpected resets need device evidence; `sync` is not equivalent to a clean
Android shutdown. No normal encrypted daily-use installation is established.

Focused host checks cover the actual guard's accepted/rejected block and loop
states, both EXT4 images with `e2fsck`, and compilation of the real supervisor.
Device status and persistence evidence are in
`reports/ack-persistent-data-v1-device.json`.

The first native attempt rejected the writable Huawei F2FS mount with
`Filesystem with quota feature cannot be mounted RDWR without CONFIG_QUOTA`.
Cleanup restored the device RO flags; no writable mount occurred. The unified
wrapper and native/full kernel fragments now enable `CONFIG_QUOTA=y` and
`CONFIG_QFMT_V2=y`. The retry is labelled `persistent-data-v2` while retaining
the same system, data image and handoff CPIO.

The Quota-enabled retry successfully mounted Huawei F2FS RW. Preparation also
needed to permit execution on the read-only system loop for its e2fsck/bootstrap
linker; the backing F2FS mount and vendor inspection mount retain `noexec`.

Device result: two Android 17 boots with kernel build ID
`0f5d1157a11b672d37800d3e885e6f87b48d7f13` mounted writable `loop2` at `/data`
and reached `sys.boot_completed=1`. A test file and an Android global setting
written in boot `79d6976b-5228-41ac-8f70-ba0668e7cbd2` survived the intervening
Huawei reference boot and were read unchanged in boot
`1d9da5bc-7b66-4cc0-92ff-4a40270cfa5f`. No data image was uploaded or formatted
between them. The second native e2fsck reported a clean filesystem with 4,337
files, compared with 11 in the fresh image. The reference system also booted
with root and matching kernel/ramdisk hashes after the first Android writes.

The reference kernel was restored and read back before each handoff. The second
Android boot is left running with its existing return watchdog. This confirms
short reboot persistence, not power-loss resilience or persistent metadata/FBE.
The setup wizard has not been completed as part of this storage change.
