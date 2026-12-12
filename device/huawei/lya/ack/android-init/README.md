# Android17 PID1 handoff preparation

The normal Android17 `init_first_stage` now executes as PID1 and successfully
mounts the loop-backed system, switches root and mounts vendor/ODM on ACK.
The next regular exec into `/system/bin/init selinux_setup` still needs a
confirmed diagnosis. Separate bounded child tests already verify the Android17
bootstrap linker, init's dependency resolution and init main itself, without
running SELinux setup or second-stage init. See the device reports for the
separate physical evidence and remaining limitations.

`fstab.lya` uses the exact GPT mapping verified on this phone. It is intended
for `/first_stage_ramdisk/fstab.lya` with `androidboot.hardware=lya`. It mounts
the staged system as root through Android's normal first-stage path, followed
by the existing vendor and ODM filesystems. It does not mount or format
Userdata as Android17 data, and does not claim AVB image verification. The
staged image has been verified against the pinned host SHA-256 instead.

The transition must preserve these requirements:

1. Start with the authenticated diagnostic USB shell on the expected ACK image.
2. Mount Userdata read-only with recovery disabled; verify the unencrypted
   staging file and the expected Android17 init/linker/build-property hashes.
3. Restore and read back the known reference kernel before executing Android
   init, so a failed Android boot leaves the supported kernel for the next boot.
   Keep the reference recovery ramdisk unchanged.
4. Retain the read-only loop binding when unmounting the temporary image
   inspection mount. Toybox `umount` detaches loop devices by default; this
   handoff requires `umount -D` or a direct unmount syscall. After the file
   hashes and watchdog readiness, detach the backing F2FS mount itself: normal
   FirstStageMain covers `/mnt`, and SwitchRoot must not see an unreachable
   old staging mount. The loop file pins that read-only backing mount; cold
   reads and physical UFS read counters verified this on hardware. The guard
   checks loop read-only, size and the resulting detached backing path.
5. Handoff by exec from PID1 to the fixed normal first-stage init. A child
   process or an ADB shell is not a substitute for Android PID1 execution.
6. The diagnostic ADB socket filter remains in its child process. It must not
   be disabled or unintentionally inherited by Android PID1 and its services.
7. Record first-stage mounting, SELinux setup and second-stage init separately.
   A successful storage inspection does not prove any of those stages.

Android17 data/APEX setup, Binder service startup, allocator/composer integration
and native power/thermal support remain open. The working GSI still targets
EMUI9 vendor interfaces; reading it through ACK does not prove those interfaces
are functional with the new kernel.

The profile is `//devices/huawei/lya/ufs:lya_android_init`. Its generated full
fragment composes the native and Android fragments with only two overrides:
the embedded initramfs and the experimental Android-init command line. Kleaf config checks
remain enabled. The builder preserves every original CPIO entry except the
supervisor, then adds normal first-stage init, its Fstab/mount directories and
the fixed return watchdog. Public ADB credentials and the socket filter remain
unchanged.

The explicit root-owned mode0600 request `/tmp/lya-android17-start` must contain
`ANDROID17_PID1_HANDOFF` followed by a newline. PID1 consumes the request and
verifies its identity, absence of an inherited filter, read-only block/loop
state and all pinned kernel/ramdisk/Android executable hashes. It directly
unmounts the temporary inspection mount, requires the watchdog readiness
handshake, stops diagnostic USB, and execs the normal first-stage init as PID1.
A rejected request does not stop the diagnostic shell.

The fixed watchdog accepts only UID0 with parent PID1 and its inherited ready
pipe. It requests a recovery restart after an absolute180-second monotonic
deadline. Eight ASan/UBSan tests execute the actual watchdog main with mock
syscalls, including EINTR and early failures; they do not prove a physical
reboot. This trial is designed to return to the installed reference even if Android
progresses further; the panic return is hardware-proven, while the userspace
deadline return is host-tested. It is not a daily-use boot configuration.

The initial trial panicked after Android PID1 aborted; a userspace watchdog
cannot run during kernel panic. The corrected trial therefore also sets
`CONFIG_PANIC_TIMEOUT=10`. Its supervisor unmounts configfs, selinuxfs, sysfs
and proc before exec so normal FirstStageMain owns their fresh setup. No
Android init source or generic mount checks are patched to ignore errors.


A separate root-owned mode0600 marker `/tmp/lya-android17-uevent-probe`, with
exact content `ANDROID17_UEVENT_PROBE` plus newline, requests a bounded PID1
measurement instead of Android exec. PID1 must be unfiltered, UID/GID0 and
untainted. It opens one kobject-uevent netlink receiver, reads and replays
only the two fixed vendor/ODM sysfs uevent files, and logs their resolved
paths, kernel sender/credentials and payloads. The receiver closes after at
most twenty100ms polls and64 messages. It neither changes ADB authentication
or its child filter nor mounts, writes or formats a block device. The fixed
sysfs `add` writes only replay existing device events. All results remain
available through the diagnostic USB shell in the same boot.


The ACK hardware probe established `PARTNAME=vendor_a` and `odm_a` for
sdd60/sdd61. Huawei4.9 had reported `vendor`/`odm`, so its sysfs names were
not a valid source for the ACK fstab. Both replayed events arrived with
kernel PID0, multicast group1 and kernel credentials. The explicit `_a`
paths match those measured ACK names; no inferred boot-slot suffix is used.
The first probe completed but its final messages were hidden by `/dev/kmsg`
rate limiting. Repeating it with temporarily enabled logging captured both
events and completion; the previous setting was restored. This Android-init
trial profile now uses `printk.devkmsg=on` so first-stage diagnostic messages
are not silently lost. This setting applies to the experimental boot only.
