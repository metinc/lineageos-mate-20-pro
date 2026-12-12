# Mate 20 Pro bring-up

Target: LineageOS / Android 17 on Huawei LYA (Kirin 980), using the
`android17-6.18` Android Common Kernel. The two firmware deliverables are the
release-signed Vanilla `user` build and the release-signed GApps `user` build.

Read [the roadmap](docs/project-roadmap.md) before selecting work. Keep priorities,
progress and acceptance criteria there; keep both documents in English.
Write user-facing command output, error messages and documentation in English.

## Working rules

- Commit completed, coherent work steps to Git without waiting for a separate
  request. Keep commits focused and leave unrelated user changes untouched.
- Keep documentation concise: record durable technical findings, decisions,
  blockers and meaningful validation. Update existing summaries; do not append
  routine steps, housekeeping or chronological work logs. The roadmap is for
  project state and priorities, not a diary.
- Maintain one kernel baseline combining Wi-Fi, graphics, UFS and battery support.
- Keep features shared between the two firmware builds. Use preview and
  `userdebug` images for internal bring-up and validation.
- Prioritize implementation. Run short checks that answer a concrete question;
  combine related device observations. No routine long-duration tests or repeated
  reboots without new evidence.
- Use 24 build jobs. Reuse existing outputs and check disk space before large builds.
- Keep generated builds and large binaries in ignored `work/` and `artifacts/`.
  Preserve recovery images, private calibration and reproducibility inputs.
- Archive large files under `$LYA_ARCHIVE_DEST` when mounted
  writable; keep active build outputs local and verify copies before removing originals.
- Compare newer official HarmonyOS 4 sources with the working EMUI 9 driver and
  installed firmware. Follow [the reference policy](docs/huawei-driver-reference-policy.md).
- The supplied archive under
  `$LYA_ARCHIVE_ROOT` is read-only.
- Record the actual build/boot and observed result. Do not infer hardware success
  from a compiled driver, declared HAL or running service.
- After an interruption, inspect existing processes and logs before restarting
  work. Preserve prior evidence and user changes.

## Device access

- Flashing, resets, rooting, SELinux relaxations and bring-up simplifications are
  authorized on this phone. Do not ask again for routine actions within that scope.
  Respect the user's availability for physical assistance.
- Select the ADB serial explicitly: reference `$LYA_REFERENCE_SERIAL`, native diagnostic
  `$LYA_NATIVE_SERIAL`, Android 17 `LYA-ACK-ANDROID17`.
  The reference values come from ignored `config/local.env`.
- Verify root UID, boot UUID and kernel build ID before acting on a trial.
- Use normal USB for ADB. Keep the USB data cable connected when entering
  Huawei eRecovery with Volume Up and Power on this Mate 20 Pro.
- Enter Fastboot with normal USB + Volume Down/Power.
  Fastboot has only enumerated with the Harmony cable on this setup. Switch to
  Harmony for Fastboot commands, then return to normal USB for Recovery ADB.
  Combine log retrieval and any ready installation in one Recovery session.
  Do not modify bootloader or USB firmware merely to eliminate cable changes.

## Builds, boot and recovery

- Treat a successful partition or image flash as confirmation that the write
  completed. Verify the write only if flashing reports an error or returns no
  success status.
- Use `scripts/start_android17.py` for the existing automated diagnostic start.
  For kernel development use `scripts/build_ack_unified_kernel.sh` with fresh
  battery capture and a new image label. Compare calibration again before flashing.
- Follow [the persistent boot workflow](docs/ack-persistent-data.md). Use the
  matched system/vendor/handoff set and check input image hashes before flashing.
  Use the current launcher and templates.
- Before Android handoff, restore and flush the reference kernel. Preserve the
  GPU gate, thermal safeguards and return watchdog. The watchdog starts during
  GPU gate arming.
- Stage and arm the GPU gate while UFS is read-only, then prepare mounts and
  request `persistent` handoff. Only the parent disk `sdd` and userdata `sdd67`
  may become writable; other UFS nodes and system/vendor loops remain read-only.
- Never automatically format persistent data after a mount failure. Keep
  `CONFIG_QUOTA` and `CONFIG_QFMT_V2` for the existing Huawei F2FS filesystem.
- Create staged images as fresh inodes under `/data/unencrypted/lya-ack`; moving
  uploads from `/data/local/tmp` retains Huawei file encryption. Require
  `GET_ENCRYPTION_POLICY` to return `ENODATA`; matching hashes alone are insufficient.
- After returning, check reference Android boot completion, root, and real
  battery capacity and temperature before another flash.

## Android diagnostics

- After APEX activation, run framework commands in PID1's mount namespace:
  `adb -s LYA-ACK-ANDROID17 shell -T /system/bin/nsenter -t 1 -m -- /system/bin/sh`.
- Apply the matched bring-up profile with
  `scripts/apply_ack_android_bringup_profile.py`; it checks boot/build identity
  and handles the early ART settings and AF_KEY probe.
- Use Android ADB for network probes; native diagnostic adbd filters non-AF_UNIX
  sockets. Keep permissive SELinux and ART `skip` identified as diagnostic settings.
- Inspect screenshots or camera captures before claiming visible UI behavior.
  Use `scripts/phone_boot_capture.py` or `scripts/capture_phone_display.sh`.
