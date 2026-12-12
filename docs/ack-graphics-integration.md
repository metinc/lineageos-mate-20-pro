# Android graphics integration on ACK 6.18

The V16 device trial verified four native RGB formats, USB ADB, and the BPF
probe. It did not run the Android graphics HALs or show an Android UI. See
[device evidence](../reports/kernel-ack-keymint-test-v16-device.json).

The graphics product builds ANGLE, the Pastel Vulkan implementation, minigbm's
LYA linear-buffer backend, and the DRM composer. The allocator releases its
implicit primary-node DRM master so the composer can acquire KMS ownership.
The V22 device trial now verifies that handoff and physical Lineage boot-animation
output. A complete Android launcher/setup UI remains unverified.

## Policy integration

The inherited PHH product sets `SELINUX_IGNORE_NEVERALLOWS=true`. A successful
build with that setting does not prove compliance with the current Android
policy. Linking the actual previous V6 system policy with the new vendor policy
without `secilc -N` exposed PHH root and unrelated OEM rules that violate the
current assertions. The old image cannot simply be paired with the new vendor.

The ACK BoardConfig now removes the PHH private policy and the EMUI-specific
policy M4 flag, and explicitly sets `SELINUX_IGNORE_NEVERALLOWS=false`. This
affects only `lya_ack`; the older EMUI vendor profile retains its configuration.
The standard userdebug ADB policy and the explicit ACK software-KeyMint/debug
policy remain. The new vendor rules label `/dev/dri/card0`, the composer and
allocator executables, and the mapper/Vulkan libraries, and grant access to the
graphics configuration properties. Init restores the DRM device label because
the device node already exists before the Android handoff.

Build and verify the complete matching policy bundle with:

```sh
bash scripts/build_ack_graphics_policy.sh
```

The final checker links installed platform, system_ext, product, version
mappings and vendor CIL **without disabling neverallows**, then checks file,
property and service contexts. Its report is
`reports/kernel-ack-graphics-policy.json`. This is a build-output check; it
does not prove that a system image contains the new files or that the HALs run.

On 2026-11-12 the full build completed successfully (804 actions, 1:49),
including the requested system/system_ext/product policy checks. The independent
checker then passed all five commands for policy version `202604`: the CIL link
with neverallows, combined file contexts, and vendor property, Binder and
HwBinder service contexts. Logs are in
`work/ack-graphics-policy-bundle-build.log` and
`work/ack-graphics-policy-check/check-{0..4}.log`. The report pins the concrete
policy outputs, build variables and maintained ACK profile sources. No phone
partition was written for this integration step.

## Prepared graphics images

The separate [system image](../reports/kernel-ack-graphics-system-v1-image.json)
has SHA-256 `e4f7892e424111db71b0df5fc0dead3af681363a8513bc1dd32373e0ee9c320b`.
It contains the matching modern policies/contexts and the six newly built
32/64-bit ANGLE libraries. It selects ANGLE/Pastel, imports vendor init services,
and provides a two-loop EXT4 fstab without the old Huawei vendor/ODM mounts.
Obsolete PHH/OEM init helpers and the empty legacy `/bt_firmware` and
`/sec_storage` directories are removed. The prior software-KeyMint, authenticated
early ADB and volatile 1-GiB EXT4 data profile are retained.

The offline label tool changes only `security.selinux`. Its real EXT4 fixture
checks symlinks, file content, ownership, mode, capabilities, read-only behavior
and rejection of incorrect/missing labels. On the system image it adjusted 93
labels, then checked all 8,842 reachable entries with zero further changes.
The system image passes six ANGLE ELF checks and `e2fsck -fn`.

The initial 256-MiB vendor image used in the
[V18 trial](../reports/kernel-ack-keymint-test-v18-device.json)
has SHA-256 `b9797f1537ee040165f4d91330e15b2d5e58edffc36f3751483f3e037b1449c1`.
Its policy was linked against the CIL/mappings read from the **new actual system
image**, without `-N`. Its init scripts, 53 ELF roots across both ABIs, file
readbacks and `e2fsck -fn` pass. The ELF check retains AOSP dependency, alignment
and undefined-symbol checks, but implements Bionic's actual version resolution:
a requested version missing from a provider may bind a global symbol. This is
needed for `sync_wait@LIBSYNC` against the real globally exported `sync_wait`.
Seven real ELF fixture cases and 24 cases compiled from Bionic's actual
`check_symbol_version` predicate cover this behavior, including rejection of
missing symbols and mismatching versions.

The [combined image check](../reports/kernel-ack-graphics-images-check.json)
extracts init files/property contexts from both final images and verifies them
together. It independently compares all 85 reachable vendor entry labels with
Android libselinux lookups. All pass. These are offline results; no Android UI or
HAL runtime is claimed, and no phone partition was written for this step.

## Paired kernel handoff

The opt-in `--graphics-vendor-report` profile now pairs these images with the
diagnostic kernel. It replaces the first-stage fstab in the CPIO, updates the
system property/init/fstab identities, removes the obsolete PHH `rw-system.sh`
check, and adds vendor control files. Both loop bindings are checked for size,
read-only state and backing path before and after detaching the staging mount.
The inspection mounts are released with direct `umount`, preserving the loop
bindings for Android's first-stage init. The standard authenticated ADB key,
socket filter, static first-stage binary and checked 600-second return watchdog
remain in place. FUSE is enabled for Android emulated storage.

The [V17 device trial](../reports/kernel-ack-keymint-test-v17-device.json)
verified kernel Build ID `67e4f10db178c4ce5c731a270d64fb65935fcdfd`, root USB ADB,
the live device tree, zero kernel taint and registered `fuse`, `fuseblk` and
`fusectl`. The reference kernel was restored and both kernel/ramdisk partitions
read back successfully. The first native full-system-image hashing attempt was
cancelled during slow cold storage reads, before any Android handoff. It was
not an Android boot failure. The phone subsequently returned to reference
Android with Root, boot-complete, SELinux Enforcing and the reference hashes
confirmed. Trial inputs are frozen under its `inputs-at-test/` directory.

V18 keeps complete image hashes in the **reference Android flash preflight**,
where they are checked before each kernel write. During ACK, the backing UFS
partition and both loops stay read-only; mounted start/policy/graphics files
are checked again. This avoids another cold read of the entire 3.7-GiB image
on the prototype PWM-G1 link. Its prepared gate functions pass 345 compiled
host cases covering both attachment states and every one of 161 file controls.
The V18 kernel build completed successfully; its linked ARM64 checks precede
the next device trial. All four linked ARM64 checks, including the 22 MMU
execution cases, passed. The packaged V18 image has SHA-256
`a6af9e27e69232d9a8f5d59f82cc2e624ba722432d465fe59bde0be49cfaea3a` and Build ID
`f2a851210bfa6abf345e84d9b09c616b0f690ef4`.

Generate the read-only mount preparation script for the matching kernel with:

```sh
python3 scripts/prepare_ack_graphics_mounts.py \
  --kernel-inputs reports/kernel-ack-keymint-test-v18-kernel-inputs.json \
  --output work/kernel-ack-6.18/keymint-test-v18/check-graphics-images.sh
```

The generated script accepts the expected native boot UUID, checks the restored
reference partitions, marks UFS devices and partitions read-only, binds loop0
and loop1, and verifies mounted control files. It deliberately leaves the mounts
ready for PID1 only after all checks succeed. An error triggers cleanup.

The remaining required evidence is the **actual Android graphics HAL and UI
device test**. Native USB/FUSE, offline image checks and host handoff tests do
not establish that the Android display stack runs.

## V18 Android result and mapper lookup correction

The [V18 device trial](../reports/kernel-ack-keymint-test-v18-device.json)
successfully reached Android 17 SDK 37 with PID1 `init`, authenticated USB ADB,
SELinux Enforcing, and read-only loop0 system/loop1 vendor mounts. All native
handoff guards passed, including the inspection-mount cleanup. The allocator
and DRM composer started, and SurfaceFlinger loaded ANGLE and the Vulkan path.
The real DRM node had owner `system:graphics`, mode `0660` and label
`gpu_device`.

SurfaceFlinger then aborted with `gralloc-mapper is missing`. Servicemanager
reported the concrete cause: the native VINTF service name `mapper/minigbm`
resolved to `default_android_service`; SELinux correctly denied its lookup.
Declaring the mapper in VINTF and labelling its shared library was insufficient:
its service name also needs a `vendor_service_contexts` entry. The maintained
vendor policy now maps it to the existing AOSP `hal_graphics_mapper_service`
type. Existing allocator-client permissions already cover that type; no broad
permission grant or permissive domain is added.

`check_ack_native_hal_contexts.py` now reads the actual native VINTF declarations
and resolves their service names with Android libselinux's service backend. It
rejects the original V18 vendor contexts and accepts the corrected mapping.
Both the vendor assembler and final image checker run this semantic check in
addition to the general context syntax/type checks. The final checker extracts
the manifest and service-context bytes from the finished vendor image.

V18 also logged audio-server crashes and ART/zygote thread failures during the
repeated restart cascade; their causes remain unisolated. A measured reference
property gives `ro.sf.lcd_density=480`, while the graphics test system currently
omits that property. The UI is **not verified**.

The 600-second watchdog returned the phone to reference Android automatically.
Root, boot complete, SELinux Enforcing and both partition hashes were confirmed
afterward. The original system image remains unchanged. Its build input bytes
were archived before the next vendor-policy build; the
[archived system report](../reports/kernel-ack-graphics-system-v1-frozen-image.json)
preserves their identities across subsequent builds.

The mapper-corrected V2 vendor image, used by the
[V20 device trial](../reports/kernel-ack-keymint-test-v20-device.json), has
SHA-256 `b401ad58e346cac7bdab55bbc81895b665c8f94b513e38df547383f2305d8ccc`.
The policy build and independent CIL/context checks pass with neverallows
enabled. Its 53 ELF roots, init scripts, EXT4 structure and readbacks pass.
The final image check verifies all 85 vendor entry labels, combined init and
the native mapper service lookup. A
[regression check](../reports/kernel-ack-native-hal-context-regression.json)
rejects the original V18 contexts and accepts the corrected contexts extracted
from the finished V2 image. Kernel preparation now requires this native-HAL
check and confirms that the checked images are exactly the selected pair.
V2 subsequently ran in the V20 Android trial described below.

## ARM32 compatibility and the V20 device result

The earlier ART log contains `futex wait failed for abort lock: Function not
implemented`. Its ARM32 mutex wrapper calls `syscall(SYS_futex, ...)`, syscall
240 in the actual ACK compatibility table. That entry resolves to
`sys_futex_time32`, which is compiled only under `CONFIG_COMPAT_32BIT_TIME`.
The packaged V19 configuration had that option disabled. See the
[source/config/runtime diagnosis](../reports/kernel-ack-compat-time32-diagnosis.json).

V19's native boot and reference restoration passed. Its Android handoff was
deferred once this additional missing ABI was identified. The graphics profile
now enables `CONFIG_COMPAT_32BIT_TIME=y`; packaging checks both the actual
configuration and `__arm64_sys_futex_time32` in the linked kernel. The V20
kernel has SHA-256
`547bbe37a90558366978358145315fd7c8c008342c7bb404ea513c44a795bb49`, Build ID
`c056e2ec02b44cd8402cd2dddc30914fad138305`.

A static ARM32 probe makes direct legacy/time64 futex wait/wake calls and
monotonic clock calls. The waits intentionally mismatch the current value and
return immediately. Reference Android validates the legacy calls and returns
`ENOSYS` for its unavailable time64 calls. Under real Android17 on V20, all six
[device probe results](../reports/kernel-ack-compat-time32-device.json) pass:
`[-EAGAIN, 0, -EAGAIN, 0, 0, 0]`. The subsequent ART log contains zero
`futex wait failed` lines. This does not establish that every ART/framework path
works. The probe runs through normal Android ADB after the handoff; diagnostic
adbd's inherited AArch64-only socket filter is unchanged.

V20 also confirms the mapper service-context correction: servicemanager reports
`Found mapper/minigbm in device VINTF manifest`. The next concrete failure is a
SurfaceFlinger `{ read }` denial for `/vendor/lib64/libdrm.so`, whose original
label was `vendor_file`. The SP-HAL linker then reports `libdrm.so` unavailable
and SurfaceFlinger aborts. Audio-server crashes remain visible. No Android UI
was shown. The watchdog returned to reference Android, and Root, Enforcing,
boot-complete and both reference partition hashes were verified again.

## Complete in-process library labels

The V3 [vendor image](../reports/kernel-ack-graphics-vendor.json), SHA-256
`01abd4424a2da268d5077765994da05224fbd6824c01732b8b8cb185efb65c86`, gives
`libdrm.so` and `libminigbm_gralloc.so` the standard `same_process_hal_file`
label in both ABIs. It adds no general permission rule. The dependency audit
walks mapper/Pastel DT_NEEDED entries within the vendor namespace; platform
LLNDK dependencies remain in their platform namespace.

`check_ack_sphal_labels.py` checks all 38 reachable vendor libraries against
their expected in-process/public labels. The assembler checks source bytes and
the final image verifier repeats the walk with ELF bytes and inode labels read
from the finished image. The original V2 image is rejected for four paths; V3
passes. Kernel pairing requires this verification in addition to the native
service-name check. These are offline label/ELF results, not a successful
SurfaceFlinger rendering test. V3 subsequently ran in the V21 trial below.

## V21: graphics libraries load; SwiftShader execution is denied

The V21 kernel has SHA-256
`99069a6796d7f77f352d5fc204da2e2106709a6f104c814244c5f0d9dd8aebb2`
and Build ID `2059fa0f3326080a1544c14d16335c273ab3db47`. Its native
USB/Build-ID/live-DTB checks passed. The reference kernel and unchanged ramdisk
were fully read back before handing the same boot to Android17. Android SDK37,
Enforcing, USB ADB and all six ARM32 futex/clock probe results were verified.

SurfaceFlinger now loads the mapper and ANGLE/SwiftShader, initializes OpenGL ES,
registers its Binder service and identifies HWC display 0. The earlier
`gralloc-mapper is missing` failure is absent from its first crash snapshot.
This is not a completed Android boot or a usable UI.

The new [device diagnosis](../reports/kernel-ack-swiftshader-execmem-diagnosis.json)
contains SELinux `surfaceflinger self:process execmem` denials, followed by
`SEGV_ACCERR`, `Cause: trying to execute non-executable memory`, and a
`vulkan.pastel.so` SwiftShader `sw::DrawCall::run` stack. SurfaceFlinger restarts
and its standard onrestart action also restarts Zygote. Audio still lacks a HAL
and crashes independently. The captured final camera frame shows a dark display,
not an Android UI.

AOSP Cuttlefish's SwiftShader policy explicitly allows executable anonymous
memory in SurfaceFlinger, bootanim, Zygote and system_server. The matching
four-domain rule and the observed SurfaceFlinger minigbm-property read permission
are prepared in `sepolicy/vendor/graphics.te`. Automatic approval rejected the
policy-build command because those four `execmem` permissions require explicit
user approval. The user subsequently explicitly approved all four rules. The policy build is
now authorized and passed; device validation of the correction remains required. No
permissive-mode change was made.

The first authorized build rejected `system_server execmem` through the normal
physical-device neverallow. AOSP exposes the corresponding explicit product
option, `PRODUCT_REQUIRES_INSECURE_EXECMEM_FOR_SWIFTSHADER`, used by Cuttlefish's
Pastel profile. The ACK software-rendering product now selects that option; the
policy checker requires its actual Soong value while continuing to require
`SelinuxIgnoreNeverallows=false`. This is the approved system_server exception,
not a general neverallow bypass. Its platform-policy change also requires a new
paired system image; the original V1 system image cannot be used for that trial.

`prepare_ack_graphics_vendor.py` requires an explicit system-image report. It
does not default to the known incompatible V6 system image. Full VINTF device
compatibility and a usable Android UI remain unverified.

The corrected pair consists of System V2, SHA-256
`09916346de99ecff6c50998711461a8d02a71da2a3c58c4d62ef501efcf6f514`, and
Vendor V4, SHA-256
`0160c9d5a3fcdd4178a577637ab04982b64ab7841b49ac67c1ceac4d32b361f6`.
Both actual images passed their readback checks and were staged with verified
final hashes on the phone. The [compiled-policy check](../reports/kernel-ack-swiftshader-policy-check.json)
also tests the policy linked from this actual image pair: inverse neverallow
assertions confirm execmem for the four approved domains and its absence for
servicemanager. V22 pairs those images with kernel SHA-256
`ad8cc0481b47674855d58e4da96e8f14c5be668c5587e8bce96a9916ce9a91e3`,
Build ID `ed05199e7de9eb667182b0ae2f0a1fd941ab717e`. Its complete host checks
passed and the kernel was flashed with full partition readback; Android graphics
validation is pending.


## V22 device milestone: real Lineage boot animation

V22 reached real Android17 with Enforcing, USB ADB, all six ARM32 probe results,
and the same stable SurfaceFlinger PID 2215 through the observed graphics phase.
There are no SurfaceFlinger fatal-signal lines or renewed execmem denials in the
captured boot. The responsive SurfaceFlinger dump identifies 1440x3120 at 60 Hz,
ANGLE GLES3.1/SwiftShader, and the BootAnimation layers (frame 620 in the saved
dump). The late camera recording and inspected final image show the actual white
Lineage boot-animation circles on the physical display. This is Android graphics
output, but no launcher/setup UI or `sys.boot_completed=1` was reached.

Zygote created system-server child 3711 at kernel uptime approximately 929s,
about 522s after the Android watchdog was armed. The child was still loading at
uptime 966s, with activity/window services absent. The fixed 600s watchdog then
returned to reference Android; boot complete, Root, Enforcing, both partition
hashes, battery 100% and 27C were verified. See the
[V22 device report](../reports/kernel-ack-keymint-test-v22-device.json), which
pins the camera, logs, responsive graphics dump and reference-return evidence.

The screenshot tool separately fails to resolve a tethering APEX library from
early adbd's mount namespace. Its listing contains only bootstrap APEXes,
which points to a stale bootstrap namespace; the PID1 namespace comparison and
correction still need verification. This does not disprove the physical output observed by camera. Audioserver
still crashes without an audio HAL; no audio support is claimed.

For the next autonomous run, a bounded 1200s watchdog is available. The actual
transformed main passes the same eight sanitizer-backed UID/parent/argc,
readiness, absolute-deadline, EINTR and fixed recovery-reboot cases as the 600s
version. Kernel preparation/packaging now accept only the fixed 600/1200s profiles
and verify the exact paired watchdog bytes; ADB keys, socket filter, readiness
and reboot gates remain unchanged. V23 uses the same System V2/Vendor V4 images
with the 1200s profile. Its device outcome remains unverified.


## V23: SystemServer starts, then selects absent ashmem

The 1200s profile reaches SystemServer PID3783. It fails in
`ApplicationSharedMemory.nativeCreate` at `SystemServer.run:990` with
`Failed to create ashmem: No such file or directory`. No activity/window services
or boot completion are recorded. SurfaceFlinger remains stable. The
[diagnosis](../reports/kernel-ack-systemserver-memfd-diagnosis.json) pins the
actual device logs, installed init files and current libcutils selection code.

`CONFIG_MEMFD_CREATE=y` is present. A 2176-byte static ARM64
[device probe](../reports/kernel-ack-memfd-device-probe.json) passes ten real
checks under Enforcing: create, resize, shared RW/read-only maps, data readback,
shrink/grow seals, FUTURE_WRITE, rejection of later shared writes and forbidden
resizes. It requests no executable memory. Kernel support is available;
libcutils selected ashmem because `sys.use_memfd` was unset and vendor API28 is
below its automatic memfd threshold (202604). A shell attempt to change the
property is denied by SELinux. The correction sets `sys.use_memfd=true` in the
ACK product/system image without misrepresenting the device's shipping API.

The direct RAM-data mount also bypasses `mount_all`'s `nonencrypted` event.
The actual core init file starts its `main` and `late_start` classes on this
event, but the old RAM-data RC never triggers it. The corrected test-only
post-fs-data action triggers it after data/APEX setup. The new early-init action
enables authenticated root ADB for this authorized private userdebug profile;
post-fs-data initializes Lineage's root setting consistently. Both actions require
`ro.boot.lya_keymint_test=1` and `ro.debuggable=1`. ADB keys and the native socket
filter are preserved. This does not by itself fix ADB's bootstrap mount namespace.

The ACK image also sets the measured reference property `ro.sf.lcd_density=480`
and grants bootanim the same minigbm configuration-property read permission as
SurfaceFlinger. System V3 has SHA-256
`8f57c76193667dc932bac9cda3e487d6dcc98f7537018e09674f11c69ce5de72`;
Vendor V5 has SHA-256
`71c3e1bcd6e4aa049f28ef6fe2c9375d64e34672d5385b83da4e5b6aa78bd653`.
Their policy, image labels, SP-HAL closure and combined init verification pass.
The correction has not yet been device-tested. System V2's original direct inputs
are archived in the separate frozen image report for the earlier graphics proof.

After recording the reproducible fatal exception, V23 returned by an explicit
ADB reboot before its 1200s deadline. Reference boot, root, Enforcing, both full
partition hashes and battery 100%/27C passed. This run verifies watchdog arming,
not the physical 1200s deadline firing. No manual restart was required.


## V24: memfd and main services pass; Health is required next

V24 confirms root USB ADB under Enforcing, `sys.use_memfd=true`, density480,
and successful `nonencrypted` actions starting both `main` and `late_start`.
SystemServer PID3225 passes the previous ApplicationSharedMemory failure and
initializes the display service. PackageManager scans 266 system packages in
197.744s. It then fails in `BatteryService.onStart` because no AIDL Health default
instance is declared; the HIDL fallback is also unavailable. See the
[Health startup diagnosis](../reports/kernel-ack-health-startup-diagnosis.json).

The live namespace comparison proves early ADB's mount namespace differs from
PID1's. Once APEXes are activated, authenticated root ADB can run diagnostics with
`nsenter -t 1 -m -- COMMAND`; the missing tethering library is visible there and
screencap succeeds. The inspected early PNG is black, so it is not UI evidence.
The [namespace diagnosis](../reports/kernel-ack-adbd-apex-namespace-diagnosis.json)
records the two namespace IDs and working command. No init binary patch or ADB
restart is needed for this workaround. Audio/traced crash loops were temporarily
stopped during this run; audio support is still absent.

The phone returned automatically around the expected fixed 1200s deadline;
the attempted manual return command found ADB already disconnected and issued no
reboot. Reference boot, root, Enforcing, both partition hashes and battery100%/27C
passed. [V24 evidence](../reports/kernel-ack-keymint-test-v24-device.json) preserves
the complete stream and diagnostics.

The ACK product now packages unmodified AOSP
`android.hardware.health-service.example`, its AIDL V5 `IHealth/default` manifest,
and normal health HAL policy. Source BatteryMonitor reports no battery present
when no battery device exists; real Huawei battery telemetry is not implemented
or claimed. BatteryService explicitly supports the no-battery/unknown-state case.
The reference implementation supplies the missing framework interface for bring-up;
it does not establish actual charging or battery-driver support.

Vendor V6, SHA-256
`c8e81a24303f51f9c13f9e17b83af37b0c0133d7a9454d6edd1d549ca900293f`,
passes 57 ELF root checks, native mapper lookup, SP-HAL labels, combined init and
actual-image readback for all 91 entries/78 regular files. The final verifier
checks the exact set of image regular files against the vendor manifest. Kernel
pairing checks that verified count instead of the old fixed 85-entry assumption,
which included directories. The image is staged with its final hash verified.
System V3 bytes are unchanged; a frozen direct-input report preserves their
provenance. The next V25 hardware result remains unverified.

## V25: Health/BatteryService pass; Power HAL needed by HintManager

V25 boots ACK build `f8e70e92b0417ecb281cd4507c606dc1aa339599` with
System V3 and Vendor V6. Authenticated root USB and Enforcing remain active.
`android.hardware.health.IHealth/default` is registered in `hal_health_default`;
its live dump reports UNKNOWN/no battery, as expected without the Huawei fuel
gauge driver. BatteryService receives the AIDL update immediately and starts
in 27ms. The scan completes with 266 packages in 196.851s.

The next fatal is `HintManagerService.java:334`: its constructor leaves
`mSupportInfo` null when no Power HAL is available, then dereferences `headroom`.
See [Power startup diagnosis](../reports/kernel-ack-power-startup-diagnosis.json).
The next vendor candidate packages unmodified AOSP `power-service.example`, AIDL
V7, whose `getSupportInfo()` returns a real structure with CPU/GPU headroom marked
unsupported. This supplies the framework interface; Huawei power control and
battery telemetry remain unimplemented. No additional SELinux relaxation has
been needed for Health or this planned Power service.

After securing the fatal log, root ADB requested a reboot at uptime1261.04s.
The reference kernel returned without manual assistance; root, boot completion,
Enforcing and both partition SHA256 values passed, battery100%/27C.
[V25 evidence](../reports/kernel-ack-keymint-test-v25-device.json) preserves the
full stream and frozen input manifest. The repeated Perfetto crash loop and
unsupported audio service were temporarily stopped during this run. Full Android
UI/boot completion remains unverified; V25's Health fix alone does not meet it.

Vendor V7 adds the standard Power service, init and AIDL V7 manifest. Its image
SHA256 is `61161aa6fcfea9c2fc1f58d2ba1ac5a4dc9a783ad92dcd4916ed62f4bcc836dd`.
The host verifies 61 ELF roots, all 97 vendor entry labels and combined init;
staging readback matches. The V26 kernel candidate pairs this vendor with the
unchanged System V3 and guarded1200s return watchdog. Device results are pending.

## V26: Power/HintManager pass; cold ART sweep delays UI

V26 registers Health and Power under Enforcing. BatteryService starts in19ms and
HintManager in5ms; `performance_hint`, `battery`, `window`, `activity`, `package`
are registered. WindowManager creates the1440x3120,480dpi display, with no focused
app yet. No SystemServer fatal appears in the secured stream.

The first-boot ART sweep is a new long phase:159 packages, with127 result lines
recorded before the host requests reference reboot at uptime1547.86s. Full UI and
`sys.boot_completed` remain unverified. This run was deliberately returned before
the fixed deadline; it does not prove the sweep itself would exceed the deadline.
Reference boot completion, root, Enforcing, both partition SHA256 values and
battery100%/27C pass. See [V26 evidence](../reports/kernel-ack-keymint-test-v26-device.json).

V27 reuses exactly the V26 kernel, System V3 and Vendor V7. The guarded early-ADB
profile sets `pm.dexopt.first-boot=skip` and `dalvik.vm.systemuicompilerfilter=skip`
before the batch parameters are constructed. These are ART's supported noop
compiler filters, not a change to runtime code verification or global SELinux.
The native safe-mode helper leaves the noop string unchanged. The test helper
checks root, matching boot ID, SDK37, debuggable and `lya_keymint_test`, then reads
both values back. It changes only this volatile bring-up boot. See
[profile source checks](../reports/kernel-ack-firstboot-dexopt-profile.json).

## V27 interrupted on host before Android handoff

After the host interruption the same native boot was still reachable over USB at
uptime19332.88s (over5h), taint0, no Android handoff marker and no staged loop
mounts. The host restoration log contains a zero-filled tail and no longer matches
its recorded digest, so it is preserved as interrupted evidence, not a successful
readback proof. A fresh readback verifies both reference kernel and ramdisk hashes.
The native toybox lacks a reboot applet. A1112-byte freestanding root-only,
no-argument AArch64 helper invokes the same fixed `RESTART2("recovery")` syscall
as the return watchdog, after host checks; reference boot completes with both
partition hashes intact and battery100%/24C. No user action was required.
[V27 evidence](../reports/kernel-ack-keymint-test-v27-device.json) preserves the
interrupted log, fresh proof and helper source/binary hashes. The ART skip profile
was never applied in this run; V28 reuses the same V26 image bytes for that trial.

## V28: ART noop works; Audio HAL is the next framework dependency

The guarded early-ADB profile sets both ART filters to `skip` at uptime503.67s;
readback verifies SDK37, the matching boot UUID, root and Enforcing. The actual
159-package first-boot batch then finishes in1718ms. This proves the intended
optimization change on hardware; runtime code verification is not disabled.
The ordinary266-package scan still takes196.836s. BatteryService starts in23ms,
HintManager in10ms.

The next blocked constructor is AudioService: SystemServer's watchdog stack
shows `AudioSystem.setLowRamDevice`. Restarting audioserver produces a complete
tombstone: `AudioFlinger::onFirstRef()+712` dereferences the absent HAL. Core
`IConfig/default`, `IModule/default` and effect factory are absent. See
[audio diagnosis](../reports/kernel-ack-audio-startup-diagnosis.json) and
[V28 evidence](../reports/kernel-ack-keymint-test-v28-device.json).

A host-requested reboot returns to reference Android; both partition hashes,
root and subsequent boot completion pass, battery100%/26C. Full Android UI is
still unverified. The next integration builds the official non-updatable vendor
`com.android.hardware.audio` APEX and AOSP/Cuttlefish configuration. The diagnostic
kernel will set the reference implementation's simulated-input/ignored-output
boot options; real Huawei audio remains deferred.

Vendor V8 packages the official67MiB Audio APEX and unchanged AOSP/Cuttlefish
policy, including its full local XML include closure. The final256MiB image is
`artifacts/android17-ack-graphics-vendor-fc3f8f0d3a85/vendor.img`, SHA256
`fc3f8f0d3a85db9eb587ae083265789b89c02308a3df7b889a7f860a83592885`.
The Audio checker verifies the embedded AOSP AVB public key, payload signature,
actual executable labels, required AIDL V4 core/effect instances,63 APEX ELF roots
against actual System V3 providers and6 XML include files. It explicitly does
not prove live linker namespaces or Huawei sound hardware. The combined image
checker includes the actual APEX init rules, verifies114 vendor entry labels/
97 regular files and passes with the actual System V3 policy. Final phone staging
readback matches. Root vendor ELF checks remain61, separate from the63 APEX roots.

The V29 diagnostic kernel adds `--audio-stub` and the reference implementation's
`androidboot.audio.tinyalsa.simulate_input=true` and
`androidboot.audio.tinyalsa.ignore_output=true` options. It passes all four host
kernel verifiers, including22 MMU cases; hardware Audio registration/UI results
remain pending. Its early ART profile also requires both audio boot properties
before applying the already proven `skip` filters. This profile deliberately
simulates input and discards output; it is not a Huawei audio driver.

## V29: AudioService passes; FontManager initialization waits

V29 activates the vendor Audio APEX under Enforcing. Core `IConfig/default`,
`IModule/default` and effect `IFactory/default` register. Both AudioFlinger and
AudioPolicy then register; AudioService starts in1328ms. Simulated-input and
ignored-output boot properties read back as true. The ordinary scan completes
with267 packages in197.190s, and the ART noop batch takes1361ms.

The next wait is boot phase480 in FontManagerService: main joins the asynchronous
font-initialization future. SystemServer's watchdog kills the process after72s.
The secured stream also repeatedly clamps SystemServer's Java heap to16MiB;
Dalvik heap properties are missing in Vendor V8. The full ANR pull missed the
fixed return deadline, so the font-worker stack and the cause of its wait are
NOT secured/proven. Heap pressure is a verified configuration defect and a possible
contributor, not a proven explanation of the FontManager wait. See
[V29 evidence](../reports/kernel-ack-keymint-test-v29-device.json) and
[font diagnosis](../reports/kernel-ack-font-startup-diagnosis.json).

The automatic return restores reference Android boot completion, root, Enforcing
and both partition hashes, battery100%/27C. Full Android UI remains unverified.
Vendor V9 now inherits the unmodified AOSP4GiB phone Dalvik profile. Its six actual
build properties are checked against the source: start8m, growth192m, maximum512m,
target utilization0.6, minfree8m, maxfree16m. This is normal vendor configuration,
not a runtime watchdog extension or SELinux relaxation. Vendor image SHA256
`9011320b81279c439e55298f3e286acbb51a87159abbf567b903d1de2eff65ed`
passes the same APEX/ELF/combined-init/114-label checks and final phone staging hash.
V30 will require the six property readbacks before its ART skip profile runs.
`scripts/capture_ack_anr.py` adds bounded, boot-ID/SDK/root-checked ANR snapshots
with stable-size/end-marker metadata, so a repeated wait can be inspected before
the RAM test data disappears. Its reference-Android rejection is verified; the
positive Android17 capture path still needs the V30 device run.

## V30 font initialization evidence and V31 preparation

V30 verified the standard AOSP 4 GiB phone heap properties before zygote and
the first-boot ART skip profile. It still did not reach a launcher/setup UI.
The captured FontManager worker (PID 3605, TID 4837) was in FreeType font
scanning; its kernel stack showed `folio_wait_bit_common` through
`filemap_fault`. This establishes a file-backed page wait at that observation,
not a permanent deadlock or proof that UFS throughput is the only cause.
See `reports/kernel-ack-keymint-test-v30-device.json` and its ANR snapshots.

Vendor V10 sets the existing Android `ro.hw_timeout_multiplier=5` property
from boot, preserving the framework watchdog with a larger bounded timeout.
V31 uses a separately built and mock-executed 2400-second return watchdog
(8 ASan/UBSan cases), with the original recovery/readiness gates unchanged.
Its observer also snapshots the FontManager thread's stat/stack, process I/O
and UFS counters. These are diagnostic changes, not proof of a completed boot.

## V31: FontManager completes; missing AF_KEY stops NetworkStats

V31 verified `ro.hw_timeout_multiplier=5` before zygote. FontManager's worker
completed in 102829 ms; the boot-phase480 wait took 96447 ms. Its sampled major
fault counts increased from20 to88 to183 while in filemap waits. The framework
then reached phases500,520,550 and600 and started SystemUI. A viewed screenshot
still shows only Lineage boot-animation rings; no launcher/setup UI is proven.

SystemServer next dies on `batterystats-handler`: NetworkStats calls
`synchronizeKernelRCU`, which opens/closes `AF_KEY` in the unchanged AOSP
`packages/modules/Connectivity/bpf/headers/include/bpf/BpfUtils.h`. The live
probe returned errno97 (`EAFNOSUPPORT`), and the built config explicitly lacked
`CONFIG_NET_KEY`. V32 adds the exact setting from the pinned GKI defconfig;
packaging now checks linked `pfkey_create` and `pfkey_release` as well.
`scripts/build_ack_net_key_probe.py` builds the UID0/argc1-gated syscall probe.

The V31 reference partitions were fully reverified. Android's recovery property
request failed because this diagnostic environment has no `/misc` path; the
previously proven fixed RESTART2 recovery helper returned the phone without a
cable change. Reference Android9, root, both hashes and the real battery were
then checked. Evidence: `reports/kernel-ack-keymint-test-v31-device.json`.
DRM atomic commit errors (-16/-22) were also captured for follow-up; they are
not assumed to be fixed by AF_KEY support.

V32 early Android ADB now executes the freestanding AF_KEY probe successfully:
open/close succeeds and the argc gate rejects an extra argument with exit125.
The first upload raced the writable `/data` mount; the ART skip properties were
set immediately and the same frozen worker was rerun successfully in the same
boot after the mount existed. Future early uploads must wait for writable data.
Native diagnostic adbd is not a valid socket-probe context because its inherited
filter intentionally allows only AF_UNIX. The full NetworkStats path and Android
launcher/setup UI still require the continuing V32 framework run.

## V122: optional overlay-flush experiment

The official local Huawei HarmonyOS 4 DSS reference configures an OVL0 flush
alongside the channel flush. V122 adds an opt-in experiment that sets only bit 0
of the existing overlay-flush register, preserving its other bits, while the
existing mutex, stopped-display window and address guards are active. This is
not enabled by default and the source comparison alone does not establish that
the flush is necessary or that hidden overlay state is safe to reuse.

The verified V122 diagnostic kernel passed the native Mali render and
three-buffer reuse test, with no kernel taint observed before Android handoff.
Nine complete native transactions had a 32.264 ms median from arm to the first
active start at the new address, and 17.460 ms from that start to completion;
these values show no clear improvement over the prior native samples. They do
not prove DMA retirement or physical frame rate. See
`reports/ack-display-phases-v122-native.json` and the V122 device report.

The reference kernel and ramdisk were read back successfully before the Android
handoff request. Afterwards neither Android ADB nor USB enumeration returned,
and the previous WLAN ADB address was unreachable. The camera recorded the last
green native image; it does not establish whether Android started. The request
itself does not prove that the return watchdog was armed or that reference
Android subsequently booted. Do not treat this trial as an Android performance
result or start another flash without re-establishing the live device state and
the reference recovery checks.

## V124 experimental LDI clock

The opt-in V124 diagnostic requests the Huawei-supported LDI voltage level and
holds PPLL0 and a locally reaffirmed AP vote for the already enabled PPLL2. It
does not start an inactive PLL or disable the inherited vote; references remain
held until reboot. It switches the LDI mux only within the stopped, interrupt-
gated display window, with health checks and a guarded rollback. This is a
diagnostic, not a complete clock/voltage ownership or suspend implementation.

The native device test read back mux/divider `0x4885` before and `0x4905` after
the transition. Three Panfrost-rendered buffers were submitted and reused with
test fences, without kernel taint. Nine complete trace transactions show median
arm-to-first-matching-start of 16.092 ms and start-to-completion of 15.096 ms;
the respective V122 samples were 32.264 ms and 17.460 ms. The median observed
frame-end interrupt interval was 16.153 ms in the V124 captured interval.
These are interrupt and register observations, not a physical frame-rate or DMA
retirement proof. The paired reports are `reports/ack-display-phases-v124-native.json`
and `reports/ack-display-cadence-v124-native.json`. Android performance and
longer-term stability require separate device evidence.

V122 and V124 both lost USB after requesting Android handoff, while the earlier
V121b trial reached Android using the same system and vendor images. Both later
trials enabled the experimental overlay flush, which did not improve the native
V122 timing. This is a correlation, not proof that the flush caused either
failure: the exact stopping point after USB teardown is unknown. V125 keeps the
V124 clock experiment but omits the overlay flush, to make the next device
comparison more informative. Its initramfs is rebuilt from the same source and
is not byte-identical to V124; results are pending actual device testing. A
host comparison of the packaged images found identical embedded device trees
and only the overlay-flush option different in the kernel configurations.
Only the rebuilt supervisor executable differs among initramfs entries; selected
supervisor source files are identical. These checks do not establish full binary
equivalence or runtime behavior; see `reports/ack-v124-v125-isolation-host.json`.

V125 passed the native three-buffer Mali test with the new clock and without the
overlay flush. Nine complete transactions had a 15.097 ms median from first
matching active start to completion. Android ADB did not reappear after handoff;
the streamed log records the return watchdog ready immediately before USB was
disconnected. Thus removing the flush did not by itself restore observed USB;
the cause and Android execution state remain unknown. The log and native trace
are pinned by `reports/kernel-ack-keymint-test-v125-device.json`.

V125b repeated the same V125 kernel and native three-buffer test without mounting
tracefs. The Android handoff then succeeded and USB ADB returned. This supports
the hypothesis that a lingering `/sys/kernel/tracing` mount blocked `/sys`
cleanup after USB teardown in V125, but the inaccessible failure point was not
directly observed. The handoff request helper now refuses unexpected `/sys`
submounts before disconnecting ADB.

In V125b, the physical setup screen was visible; SurfaceFlinger reported Mesa
Panfrost on Mali-G76 and held its render node. The LDI mux/divider read back
`0x4905` in Android, all eight CPUs were online, and a synthetic list swipe raised
the Panfrost job IRQ count from 5722 to 5782. The user reported continued lag
and stutter, perhaps slightly improved. In 132 unflagged captured setup frames,
median buffer dequeue was 46.365 ms; this overlaps other phases and does not
establish the cause. These diagnostic observations neither establish safe DMA
retirement nor prove production stability. See
`reports/kernel-ack-keymint-test-v125b-device.json` and
`reports/ack-android-framestats-v125b.json`.

A subsequent short synthetic two-swipe trace recorded 47 complete display
transactions: median first matching active-start to completion was 15.098 ms.
The 46 intervals between consecutive completed submissions had a median of
48.470 ms; this is a software trace interval, not a measured physical FPS.
In a separate reset-and-swipe sample, 47 unflagged frames had median dequeue
time 46.014 ms. Of 46 temporally associated producer-fence jobs, 45 had an
observed LYA display-fence dependency signal while queued; the median interval
from that signal to GPU job start was 0.366 ms. The same-worker wait-to-arm join
used an explicit 12 ms window and has no shared atomic-state identifier. These
observations point toward display-buffer reuse and fence scheduling as a useful
next investigation; they do not establish causality or safe DMA retirement.
See `reports/ack-display-phases-v125b-android.json`,
`reports/ack-synthetic-scroll-framestats-v125b.json`, and
`reports/ack-gpu-jobs-v125b.json`.

The V126 build opts into a fixed 208 MHz diagnostic GPU vote. The saved EMUI 9
live device tree lists both 139 MHz and 208 MHz at 550000 microvolts; the
HarmonyOS 4 Mali source selects an OPP and uses `hv_set_freq` on the hardware
vote path, and the extracted EMUI 12 configuration enables that path. These
references do not prove that EMUI 12 uses exactly the EMUI 9 OPP table, nor do
they prove actual voltage or physical frequency under ACK. V126 keeps the
existing GPU temperature checks and emergency shutdown, and is intended for
watchdog-gated testing. It is not a dynamic DVFS implementation. Reference
hashes and limitations are in `reports/ack-gpu-208-reference.json`.

V126 reached Android 17 with Panfrost and the direct display path. The GPU vote
register and aggregate result both read back 208000 kHz; this is not an
independent measurement of the physical clock. The native three-buffer test
passed. During the subsequent two-swipe Android sample, reported GPU temperature
was 40–41 C; an earlier startup sample reached 58 C, then declined. Eight CPUs
and UFS HS-Gear3, two lanes, remained active.

Compared with V125b's 139 MHz OPP trial, the median matched GPU job run-to-done
interval was 5.861 ms rather than 8.771 ms, while median consecutive display
submission intervals were 48.476 ms versus 48.470 ms. Median buffer dequeue in
the respective short synthetic samples was 44.665 ms versus 46.014 ms. The
display-fence dependency remains visible. These samples are not a controlled
long-duration benchmark, measured physical frame rate, proof of DMA retirement,
or evidence that running the higher OPP continuously is thermally validated.
The 208 MHz selection remains opt-in; 139 MHz is still the default. See
`reports/kernel-ack-keymint-test-v126-device.json`,
`reports/ack-gpu-jobs-v126.json`, and
`reports/ack-synthetic-scroll-framestats-v126.json`.

The next opt-in diagnostic permits four KMS-retained objects while preserving
the two-later-completions rule, alias rejection, error retention and all fence
guards. The intended comparison changes SurfaceFlinger's framebuffer-buffer
count only in volatile Android test state. It tests whether one extra producer
buffer improves overlap; it does not establish DMA retirement, increase the
display's physical update rate, or replace the existing three-buffer baseline.

V127 tested this diagnostic with the 139 MHz GPU OPP and unchanged retention
rule. In the same boot, two synthetic swipes produced median dequeue times of
46.844 ms with three SurfaceFlinger buffers, 29.510 ms with four, and 47.004 ms
after reverting to three. SurfaceFlinger and dependent services restarted between
variants; the test profile's disabled Bluetooth package had to be reenabled
after the first restart, so the comparison is not perfectly isolated. A short
four-buffer trace contained completed submissions at four distinct DMA addresses
and a 32.316 ms median interval between consecutive completed submissions. The
user reported clearly smoother physical scrolling with slight remaining delay.
Neither this observation nor the trace independently proves physical DMA
retirement, physical FPS, or long-duration stability. The property change was
volatile; the persisted product remains at three buffers. Evidence is recorded
in `reports/kernel-ack-keymint-test-v127-device.json` and the three corresponding
`ack-*-buffer-framestats-v127.json` reports.

The runtime UI test profile no longer disables the Bluetooth package. V127
showed that SystemServer requires its adapter service to remain available on a
framework restart even when the Bluetooth hardware itself is not yet supported.
This change does not claim that Bluetooth hardware works.

V128 made the four-buffer setting reproducible as a separate, property-only
system-image derivative, paired with the opt-in four-slot kernel. The previous
three-buffer image is retained on the device. The generated image passed ext4,
file-label and combined-init checks. On the phone, the native three-buffer
render/scanout/fence test passed, then Android 17 reached the visible setup
screen with USB ADB, eight online CPUs and Panfrost GLES. On the first
SurfaceFlinger start, its property and configuration both reported four
buffers, without a runtime property override or service restart. Two synthetic
swipes produced 104 unflagged frames with a 30.751 ms median buffer dequeue;
the preceding V127 sample measured 29.510 ms, but these short runs are not a
controlled benchmark or a measurement of physical FPS. The initial native test
used an obsolete two-buffer expectation and failed as expected under the longer
retention rule; the matching three-buffer test passed. Reference Android and
both reference partitions were verified after the test. See
`reports/kernel-ack-keymint-test-v128-device.json`.

The four-buffer image remains an experimental diagnostic profile, not the
default production product. It still uses volatile Android userdata and the
two-later-completions retention heuristic. Neither these observations nor KMS
events independently prove that the display has finished reading an old DMA
buffer; that hardware synchronization question remains open.

### Experimental Mali product and Soong modules

`lineage_lya_ack_mali_gapps-aosp_current-userdebug` is a separate product
configuration for the tested four-buffer/Mesa setup. It selects Mesa EGL,
`skiaglthreaded`, the display-driver selectors and the Mali policy overlay;
the original ACK product and its ANGLE/Pastel fallback remain available. Its
four Mesa modules deliberately require a prior verified staging step, so a
missing generated prebuilt cannot silently produce a product without GLES.
The product must be paired with a kernel configured for four DSS slots.
The fallback is a separately selected product, `lineage_lya_ack_gapps`, which
sets `ro.hardware.egl=angle` and `ro.hardware.vulkan=pastel`. The Mali product
sets the read-only EGL selector to `mesa`; changing renderers in an already
booted Mali image is not an established fallback procedure. The prior SwiftShader
device evidence belongs to the original ACK diagnostic, not the V145 Mali boot.

For comparison, a [2020 HiKey 960/970 DRM patch discussion](https://lists.openwall.net/linux-kernel/2020/08/20/220)
describes a performance penalty when separate VACTIVE and VBLANK waits miss a
narrow interval, and proposes relying on the DRM vblank wait for that driver.
This is useful context for analyzing our pacing, but describes a different SoC
and display path. It neither establishes Kirin 980 command-mode IRQ ordering
nor proves that our previous buffer's DMA reads have completed.

`bash scripts/build_ack_mali_soong_prebuilts.sh` checks the pinned patch series,
stages the product and eight Mesa binaries, validates evaluated product values,
then builds the four modules for ARM64 and ARM32 using the existing Android
output. It requires at least 12 GiB free for a possible full Soong-graph
regeneration; it does not build or flash an image. The module build passed
Soong's ELF checks and all eight installed files matched the pinned vendor
image byte-for-byte. See `reports/ack-mali-product-config.json` and
`reports/ack-mali-soong-prebuilts-build.json`. A complete image built from this
product, its combined policy and init setup, and the 32-bit runtime still need
separate verification on the device. The binaries are pinned outputs from the
existing Meson workflow, not yet native Soong source builds of Mesa.

The Mali product explicitly enables a separate ext4 vendor image. The size
`1115684864` bytes was read from the connected LYA's vendor partition and is
pinned in `reports/ack-mali-vendor-partition-reference.json`; it is not a claim
about every regional variant. The original system-only product leaves vendor
image creation disabled. `bash scripts/build_ack_mali_vendorimage.sh` rebuilds
the vendor image under the existing Android build lock and invokes
`scripts/check_ack_mali_vendorimage.py` for a read-only filesystem and contents
check. The Android vendor build has completed and the filesystem, expected
properties and eight pinned Mesa libraries pass the host checker; see
`reports/ack-mali-vendorimage.json`. Its init scripts and property contexts also
pass `host_init_verifier` with the earlier four-buffer diagnostic system image;
see `reports/ack-mali-built-vendor-combined-check.json`. The actual split SELinux
policies also compile together with neverallow checks and the vendor property,
service and file contexts pass host checks; see
`reports/ack-mali-built-vendor-split-policy.json`. A separate readback checks
507 vendor filesystem labels and the graphics library dependency labels; see
`reports/ack-mali-built-vendor-combined-check.json`. The VINTF metadata check against that same
diagnostic system reports compatible after host APEX extraction; see
`reports/ack-mali-built-vendor-vintf.json`. A separate check with the V131
kernel version and config also passes, while a 3.10 negative control fails.
The applicable 202604 matrix specifies a 6.18 minimum but no kernel config
keys; see `reports/ack-mali-built-vendor-kernel-vintf-v131.json`. The checks use
an empty ODM and do not prove runtime HAL behavior. These tests use the
earlier diagnostic system rather than a newly built product system. The initial
device test remains a read-only loop mount; no vendor partition flash is implied.
The checked vendor image is frozen separately with hashes for all 270 regular
files in `reports/ack-mali-built-vendor-frozen.json`; a second combined image
check including the matching audio APEX init is recorded in
`reports/ack-mali-built-vendor-frozen-check.json`. This is a host preparation,
not by itself a device staging or boot result.

V131 subsequently started the frozen vendor with the four-buffer diagnostic
system. Native Panfrost rendered and recycled three buffers, and Android 17's
visible setup used Panfrost. Both 32- and 64-bit Android EGL loader probes
rendered and read back colors with the vendor Gallium library mapped. The
reference kernel was restored on storage before handoff, and reference Android
and both partition hashes were verified after return; see
`reports/kernel-ack-keymint-test-v131-device.json` and
`reports/ack-mali-dualabi-v131-device.json`. This does not prove physical DMA
retirement, sustained thermal behavior, or a full production-system build.

An offline VINTF check of that first built vendor image found that its device
manifest was absent: the image contained only HAL fragments. The checked-in
Mali BoardConfig now supplies the same minimal target-level 202604 device
manifest used by the earlier diagnostic vendor, with the required SELinux
version, and the Mali product excludes obsolete CAS 1.2. The replacement image
has passed the host VINTF, policy and label checks described above; see also
`reports/ack-mali-built-vendor-vintf-before-manifest.json` for the earlier failure.

For a subsequent verified Android boot, `scripts/run_ack_egl_dualabi_device.py`
can run the pinned 64-bit and 32-bit Android EGL-loader pbuffer probes in the
same session, using a device report and a unique label. It checks the boot UUID,
kernel build ID, input hashes, renderer string, vendor Gallium mapping and RGB
readback. The probes have been built but have not yet been run on this product.
Even a pass would not establish SurfaceFlinger behavior or display retirement.

### Huawei synchronization comparison and V127 IRQ ordering

The pinned official HarmonyOS 4 sources and the older local Huawei kernel both
retain layer-buffer references until their per-node timeline reaches two. For a
command-mode panel, Huawei's TE handler invokes buffer sync; a boolean flush
flag gates increments of those node timelines. The separately created release
and retire fences use their own timelines and zero default thresholds. These are
distinct mechanisms: retaining a kernel reference is not itself proof that a
producer is prevented from writing, nor does source code establish physical
DMA quiescence. The ACK diagnostic counts later completed submissions instead
of copying Huawei's TE/flush protocol; the two counts are not interchangeable.

Re-analysis of the saved V127 four-buffer trace matched 68 complete arm-to-
completion transactions. Each contained one TE status observation, and in all
68 the TE and active-start bits appeared in the same interrupt status word.
That word cannot establish which event occurred first. The trace had one
unfinished arm at its end. Consequently this comparison does not justify
earlier fence release or prove that the display has stopped reading the old
buffer. The reproducible source checks, input hashes, trace counts and limits are
in `reports/ack-dss-retirement-reference-v127.json`.

The existing V125b and V127 traces also permit a direct scheduler-dependency
comparison without another device boot. The ACK Panfrost code attaches implicit
dependencies in write mode for its submitted objects. Joining recorded
`lya-dss` fence signals to scheduler dependency snapshots and job-run events
found 90 dependencies in the V125b three-buffer trace where the snapshot came
before the display-fence signal and the job ran afterward; three other matches
were already signaled when observed. In the V127 four-buffer trace all 100
matched display fences had already signaled at the dependency snapshot. That
snapshot is emitted when a job is pushed, not necessarily when the dependency
was originally inserted. The two traces cover different short runs and only
captured matches: these observations support further investigation of the
buffer-pipeline overlap, but do not prove why the user saw smoother scrolling,
which dependency was critical, a specific physical buffer mapping, or safe DMA
retirement. Details and hashes are in
`reports/ack-scanout-gpu-dependencies-v125b.json` and
`reports/ack-scanout-gpu-dependencies-v127.json`.

### Producer-fence error handling

The V129 diagnostic retains references to the explicit input fence and the
implicit write-fence snapshot before merging them for DRM. Before marking a
slot programmed, it checks the status of each retained fence and its still
visible unwrapped leaves. Pending or failed inputs reject the update; cleanup
then aborts only an unprogrammed display-read fence. References are dropped on
unprogrammed cleanup or eventual slot retirement. This closes a specific gap:
the generic atomic helper waits and then releases the plane fence without
checking its completion status, while `dma_fence_unwrap_merge` can discard
already-signaled fences when building its result. A source fence removed from a
reservation or pruned from a container before our snapshot cannot be recovered
or checked by this mechanism.

Host models cover pending and failed explicit or implicit inputs, a failed
visible leaf, reference cleanup, the existing alias guards, and delayed
retirement. V129 built successfully and the device passed native Mali rendering
and three-buffer reuse. Android 17 showed setup, retained USB ADB and Panfrost
with four SurfaceFlinger buffers, and completed two synthetic list swipes
without the checked display/GPU errors. The injected error branches were tested
in the host model, not on the phone. None of this proves physical DMA
retirement; see `reports/kernel-ack-keymint-test-v129-device.json`.

### GPU vote recheck before power-on

V130 repeats the selected GPU vote and checks its quantized aggregate result
after the clock-ready and start-temperature checks, immediately before PCTRL
and firmware power-on. A missing, out-of-range or unreadable result rejects
power-on; the unchanged one-second diagnostic monitor continues afterward.
Host models cover a changed vote, zero result and read error for both 139 and
208 MHz selections, and check that neither PCTRL nor GPU power is touched in
those cases. The recheck narrows a race; a firmware vote can change immediately
after readback, and workqueue scheduling is not a hard thermal deadline.

On the phone V130 passed the native Mali three-buffer test, reached the visible
Android 17 setup with four buffers, and executed eight synthetic swipes. The
reported sensor values sampled after these gestures were 44–45 C; an earlier
Android startup sample was 52 C. These are brief readings, not independently
calibrated temperature measurements or a sustained thermal test. The test did
not inject the error cases or exercise actual overtemperature shutdown on the
phone. See `reports/ack-gpu-preenable-v130-host.json` and
`reports/kernel-ack-keymint-test-v130-device.json`.

## Product system image verification

After `scripts/build_ack_mali_systemimage.sh` reports successful completion,
run `python3 scripts/check_ack_mali_systemimage.py`. It checks the Soong/Ninja
receipt against the system image mtime, the raw ext4 filesystem and the five
graphics properties actually present in the image. The checker refuses a
still-running build. It does not replace GApps preflight, combined system/vendor
init, SELinux or VINTF checks, nor a device boot. The image and general build
logs are mutable and must be frozen with their receipts before later builds.
The graphics handoff generator and flash preflight now derive the required
system image size from the paired image report, including the baseline
post-detach loop check. They continue to require the exact size and hash. This
removes an old 3,741,319,168-byte assumption; the generated path for a
differently sized image remains to be tested with the finished system build.
The evaluated product still selects the legacy-vendor fstab, the base tmpfs
platform rc and no diagnostic software KeyMint service. These differ from the
V131 loop-vendor/RAM-ext4 setup; see the [source comparison](../reports/ack-mali-built-system-handoff-gap.json).
Inspect the finished image and integrate a matching diagnostic variant before
running the combined init, policy and VINTF checks or attempting a device boot.
`python3 scripts/check_ack_diagnostic_system_contract.py IMAGE` checks the
relevant files and loop mount rules in the image itself. The existing V131
system passes this targeted check; the older base image correctly fails it.
It checks neither binaries nor full Android compatibility or device behavior.
The first full Mali product system was frozen as
`artifacts/android17-ack-mali-system-d05095398f47/system.img`; the preflight
found the three expected Google packages, without checking APK signatures.
It does not meet the V131 diagnostic handoff contract. The Mali product now
selects the tested loop fstab, vendor init import, RAM-data rc and diagnostic
software KeyMint modules; this source change requires a new build and separate
system/vendor and device checks. The build wrapper stages maintained device
sources before invoking Soong, so BoardConfig changes cannot silently be omitted.
See [frozen-image evidence](../reports/ack-mali-system-d05095398f47-frozen.json).
The rebuilt diagnostic product is frozen as
`artifacts/android17-ack-mali-diag-2d8c1a6b5f58/system.img`. Its actual
filesystem, graphics properties and targeted V131 handoff files passed host
checks. The frozen system and vendor also pass host SELinux CIL/context checks,
VINTF metadata checks with an empty ODM, combined init verification and 507
vendor label checks. These do not establish runtime permissions, kernel config
compatibility, real HAL behavior or physical scanout safety. A device boot
was subsequently performed as described below; see
[build evidence](../reports/ack-mali-diag-system-2d8c1a6b5f58.json).
The V132 kernel preparation binds the new image pair and verifies every
supplied system-file digest against the image before embedding it. The
handoff host model passed 741 cases; the kernel and its device boot were then
checked separately.

V132 booted the built diagnostic system with the frozen vendor on the phone.
The native three-buffer GPU test passed; Android 17 reached setup over USB ADB,
SurfaceFlinger reported Mesa/Panfrost on Mali-G76, and separate 32/64-bit EGL
pbuffer probes passed. A camera photo showed the language list, opened by a
synthetic tap; no real touch or frame-rate measurement was made in this trial.
All eight CPUs and schedutil governors were observed. The captured UFS log did
not establish high-speed mode. The reference kernel and ramdisk were verified
after return; the diagnostic kernel reports an unknown battery. The delayed
buffer-retirement heuristic remains unproven physically. See
`reports/kernel-ack-keymint-test-v132-device.json`.

After V132, the diagnostic hold path was changed to reserve a slot under its
mutex but drop that mutex before acquiring a DMA reservation lock. Otherwise a
writer holding a reservation while waiting for an earlier display fence can
prevent that fence's retirement from acquiring the hold mutex. Preparing slots
still reject aliases and cannot be marked for scanout. A focused host model and
an isolated ARM64 object compilation passed. Linux documents the
relevant [DMA-fence cross-driver locking contract](https://docs.kernel.org/driver-api/dma-buf.html).

V133 includes this change and was built and tested on the phone. A short native
Mali render and three-buffer scanout test passed. The built diagnostic Android
17 system reached its setup interface over USB ADB; a camera photo shows the
physical screen and SurfaceFlinger identified Mesa/Panfrost on Mali-G76. A
synthetic tap opened the language menu. All eight CPUs were online, and UFS
reported HS gear 3, two lanes, fast mode and rate B. The reference kernel and
ramdisk were verified after returning to Android. This test does not establish
the physical DMA retirement point or real finger input; the diagnostic boot
uses volatile userdata and reports an unknown battery. See
[`reports/kernel-ack-keymint-test-v133-device.json`](../reports/kernel-ack-keymint-test-v133-device.json).

After that trial, the frame-end counter and sampled RDMA address were put
under one IRQ-safe lock, including the baseline snapshot. Previously a reader
could combine a counter from one interrupt with an address being written by a
subsequent interrupt. Focused host models exercise the IRQ and direct KMS paths;
the modified driver also compiled as an ARM64 object with the V133 Kbuild flags
and generated headers. V134 completed a full kernel build with 24 jobs and
passed the focused boot preparation. On the phone, a short native Mali render
and three-buffer recycle test passed; Android 17 reached setup, reported
Panfrost on Mali-G76 over USB ADB, and was visible in a camera photo. Reference
Android, root and the kernel/ramdisk hashes were verified after the test. No
physical touch or long-duration test was performed. The diagnostic Android
still uses RAM userdata and reports an unknown battery. See
[`reports/kernel-ack-keymint-test-v134-device.json`](../reports/kernel-ack-keymint-test-v134-device.json).
An internally consistent interrupt sample still does not prove physical DMA
quiescence. See [`reports/ack-dss-frame-end-coherence-host.json`](../reports/ack-dss-frame-end-coherence-host.json).

After V134, a failed `drm_crtc_vblank_get()` was corrected to finish the
otherwise stranded commit event, report its error on an out-fence when one
exists, and fault the display so further updates stop. A legacy pageflip event
has no error field; receiving it on this path does not establish presentation
or safe buffer reuse. Focused host models cover error handling with and without
an out-fence, and the changed display driver compiled as an ARM64 object with
the V134 Kbuild configuration. A full kernel link and device test remain open;
see [`reports/ack-dss-vblank-failure-host.json`](../reports/ack-dss-vblank-failure-host.json).

The LYA minigbm backend previously mapped CPU-accessible GEM buffers without
calling the DMA-BUF CPU synchronization ioctl, and minigbm ignored some
invalidation/flush errors. The updated backend brackets CPU access with
`DMA_BUF_IOCTL_SYNC`, so the kernel waits on the appropriate implicit fences
and performs the exporter's cache synchronization. Failed synchronization is
propagated; the mappings mutex is released before the potentially blocking wait.
Focused host checks and the Android allocator/mapper module build for ARM and
ARM64 passed. An incremental vendor image containing both new libraries was
then built and frozen; its filesystem check passed, the libraries match the
built modules, and selected policy, manifest, HAL and mapper files match the
previously tested image. Its combination with the frozen system was checked
for SELinux policy, VINTF metadata, file labels and
combined init. The new vendor was staged on the reference phone as a verified
plaintext file, retaining the prior image, and tested with V135. Android 17
booted over USB ADB, reported Mesa/Panfrost on Mali-G76, and the camera showed
the setup UI. Both installed minigbm library hashes matched the new build. An
Android HardwareBuffer CPU write/read round-trip succeeded, and a system-call
trace recorded four successful DMA-BUF sync calls. The test used a buffer not
being scanned out; it does not establish CPU blocking against a live display
read or identify every internal allocator path. Reference Android, kernel and
ramdisk were verified after return. See
[`reports/kernel-ack-keymint-test-v135-device.json`](../reports/kernel-ack-keymint-test-v135-device.json).
The configured vendor property selects a DRM driver by name, and the minigbm
source maps that name to its LYA backend; the earlier V135 trace did not record
the actual descriptor or property. In the later V136 test the variant recorded
both the `lya-boot-display` property and an open card with that driver binding.
In a separate short native V135 trial, a CPU writer entered
`DMA_BUF_IOCTL_SYNC` on a retained scanout buffer and was observed blocked in
that ioctl. After two later frame submissions, the call returned and the writer
completed. This exercises the actual kernel reservation fence and CPU sync
ioctl; it does not execute the Android mapper or independently establish when
the hardware stopped reading the buffer. The reference Android and partition
hashes were checked after the trial. See
[`reports/kernel-ack-keymint-test-v135-cpuwait-device.json`](../reports/kernel-ack-keymint-test-v135-cpuwait-device.json).
This does not prove the display's
physical retirement point. See
[`reports/ack-minigbm-cpu-dmabuf-sync.json`](../reports/ack-minigbm-cpu-dmabuf-sync.json).
The reservation snapshot uses `dma_resv_get_singleton()`, whose unlocked
iterator skips already-signaled fences, including failed ones. Therefore an
implicit producer error that completed before the snapshot is not reliably
observable; only explicit fences and implicit fences retained by the snapshot
can be checked by this path. Do not treat the producer-status check as proof
that every earlier implicit GPU operation succeeded.
The source now inspects producer fences still present under the reservation
lock before taking that snapshot and rejects a reported error. This catches
some completed failures that the unlocked iterator would skip, but cannot
recover fences already removed by another producer. A focused host model
passes; this source change has not yet been built into a device image.
The reservation is also checked immediately after snapshot creation, closing
the window in which a pending producer could fail and be skipped by that
snapshot. Fences captured as pending remain referenced for the later check.
The image identity and scope of its checks are in
[`reports/ack-mali-cpu-sync-vendor-frozen.json`](../reports/ack-mali-cpu-sync-vendor-frozen.json).

The V135 mapper still holds minigbm's global driver mutex during a CPU fence
wait, even though the lower-level mapping mutex is released. This can prevent
another buffer's CPU operation from progressing. A subsequent source patch
pins the buffer's lifetime while running CPU operations outside the global
mutex and serializes those operations per buffer. A focused concurrent host
model and ARM/ARM64 allocator/mapper builds pass. This newer patch is not in
the tested V135 vendor image. A new vendor image with the patch was paired
with V136 and booted on the phone. Android reported Panfrost on Mali-G76; a
HardwareBuffer write/read test passed and observed its open DRM card bound to
`lya-boot-display`. Reference Android, root and partition hashes were checked
after return. The device test did not force one CPU operation to wait while
another progresses; that specific concurrency case remains host-model evidence.
See [`reports/ack-minigbm-cpu-locking-host.json`](../reports/ack-minigbm-cpu-locking-host.json)
and [`reports/kernel-ack-keymint-test-v136-device.json`](../reports/kernel-ack-keymint-test-v136-device.json).

After V136, the LYA allocator was corrected to release the mapping reference
after its final CPU unlock, including when DMA-BUF END fails. Concurrent CPU
reads of one buffer share the original access interval; overlapping CPU writes
are rejected instead of starting an additional unbalanced interval. A focused
host test exercises these branches, including END failure, and the ARM and
ARM64 Android libraries and mappers compile. V137 booted Android with this
vendor image: SurfaceFlinger reported Mali-G76/Panfrost and a HardwareBuffer
CPU write/read roundtrip passed. Reference Android and both recovery partition
hashes were verified after return. The device test did not exercise overlapping
CPU locks, explicit flush/reread access sequences, cross-process CPU access or
prove the display's physical retirement point. See
[`reports/ack-minigbm-cpu-lifetime.json`](../reports/ack-minigbm-cpu-lifetime.json)
and [`reports/kernel-ack-keymint-test-v137-device.json`](../reports/kernel-ack-keymint-test-v137-device.json).

V140 booted the derived system with the Gralloc5 status translation and the
updated vendor mapper. An overlapping CPU lock returned `-12` and a retry
after unlock succeeded; the prior framework returned `-38` for that case.
SurfaceFlinger reported Mali-G76/Panfrost. Reference Android, root and the
recovery partition hashes were verified after return. This one sequence does not
establish physical display DMA retirement or concurrent fence behavior.
See [`reports/kernel-ack-keymint-test-v140-device.json`](../reports/kernel-ack-keymint-test-v140-device.json).

The lock-status fix does not cover unlock failures: `Gralloc5Mapper::unlock`
logs a mapper error but returns only a fence descriptor, while the framework's
`GraphicBufferMapper::unlock` returns success. A failed DMA-BUF END can thus
remain invisible to the caller. Propagating it requires changing that interface
and its callers. A source change now routes Mapper 5 unlock through a
status-returning helper while keeping the existing interface for older mappers.
ARM and ARM64 `libui` build successfully. V141 booted the new system and a
device test confirmed that unlocking an unlocked buffer returns an error while
a subsequent normal lock/unlock works. A focused host check of the actual
helper covered successful fence return, error translation and closing a fence
returned alongside an error. A DMA-BUF END failure has not been injected on
the device. See [`reports/kernel-ack-keymint-test-v141-device.json`](../reports/kernel-ack-keymint-test-v141-device.json).

The newer Huawei V501 source also has a DSS NoC idle request, invoked as
shared display clocks are disabled. The older Mate 20 source uses a similar
request. This is a shared power-state transition, not a documented per-buffer
retirement indication; neither the meaning of its status bit for outstanding
reads nor a non-disruptive use during scanout is established. No register was
changed for this comparison. See [the pinned source findings](../reports/ack-dss-noc-idle-reference.json).

In the archived HarmonyOS 4 DSS source, `hisi_dss_check_reg_reload_status()`
does not read a reload or DMA-idle status: it delays 50 ms on non-FPGA hardware
and returns true. Its caller uses it during overlay shutdown after requesting a
single frame. Consequently this function cannot establish a per-buffer release
point during normal scanout, despite its name.
The similarly named `g_dss_smmu_outstanding` is written into `SMMU_SCR`
during SMMU setup in the archived Huawei source; it is a configuration value,
not a sampled count of current display reads. It cannot by itself signal
that a scanout buffer is free.

Another Huawei shutdown path polls bit 4 of `MCTL_MOD17_STATUS` as interface
idle after panel shutdown and display deinitialization. The Kirin 980 header
places it at MCTL offset `0x2c4`. The opt-in IRQ trace now samples that
register at latch and after retirement for a future combined device test. Its
meaning while scanout runs, and any relationship to outstanding DMA, remain
unverified; the sampled value does not control buffer release.
V142 also sampled the register immediately before signaling retirement fences,
because producers can run as soon as those fences signal. In the retained
three-buffer capture, nine latch samples were `0x2f` and nine pre-retirement
samples were `0x3f`. Seven post-retirement samples were `0x3f` and two were
`0x2f`. The native test rendered and recycled three buffers six times; an
earlier two-buffer test failed its incompatible fence expectation and is not
counted as a pass. The captured correlation does not establish what bit 4
means during scanout, rule out lost trace entries, or prove that outstanding
DMA reads are finished. It therefore does not justify changing buffer release.
See [the V142 device report](../reports/kernel-ack-keymint-test-v142-device.json).

After V142, the source also propagates `-EIO` to a disable out-fence when the
display is already faulted, matching the enable and flush failure paths. The
focused host callback model covers this case; it has not been device-tested.
The disable event remains software bookkeeping, not proof of scanout shutdown.

The checked-in drm_hwcomposer source uses the current present fence as the
release fence for a layer that was scanned out in the previous frame
(`hwc/HwcDisplay.cpp`, `GetPriorBufferScanOutFlag`). Our experimental DSS
reservation read fence can remain pending until a second later completed
submission. Those are different fence lifetimes: the present fence alone must
not be assumed to represent the longer DSS retention. The current product forces
client composition; this observation does not establish that a direct-layer
buffer was reused too early in the tested configuration. Before enabling device
composition, provide and verify an explicit per-buffer release fence that covers
the actual DSS lifetime, including clients that do not wait on implicit fences.

A direct-layer fix must retain the previously submitted buffer identity, not
export from the layer's currently staged buffer. In the checked-out composer,
`HwcLayer::SetLayerProperties` replaces `layer_data_.bi` and `fb` when a new
buffer is supplied, whereas `GetPriorBufferScanOutFlag` retains only a boolean.
`BufferInfo::prime_fds` are borrowed descriptors whose lifetime depends on
`fds_shared`; saving a raw integer alone is therefore insufficient. A future
implementation must keep owned references for the actual previously committed
buffer and handle failed commits, layer destruction, multiple planes and fence
export/merge failures. The product still forces client composition, and no
direct-layer synchronization fix is claimed here.

The same mismatch also affects the current client-composition path:
`FramebufferSurface::onFrameCommitted()` returns the previous client target
to its producer with a merge of its acquire fence and the current HWC present
fence. That explicit fence does not include our independently retained DSS
read fence. Panfrost and the LYA CPU access path have separately exercised
implicit reservation waits, which can protect those specific accesses, but
they do not make the explicit client-target fence a complete release contract.
Fix the client-target release fence as well as direct-layer fences before
claiming explicit synchronization is complete. Exporting and merging the
relevant DMA-BUF reservation fences is a candidate, subject to validating the
buffer handle, fence ownership, error paths and Android compatibility; it is
now prepared for LYA client targets in graphics patch 015. It exports the
first plane's DMA-BUF reservation as a write dependency and merges that with
the original release fence; export and merge errors fail closed. This relies on
the LYA linear single-plane allocator contract and is not yet device-tested.
Direct-layer release fences and physical DMA quiescence remain unproven.
The diagnostic KMS prepare path rejects a framebuffer while any retained slot
references the same GEM object or DMA-BUF reservation (`-EBUSY`). This avoids
counting an alias as a distinct replacement, but also means the driver does not
yet support resubmitting an already-retained buffer, even for an unchanged
frame. The V145 short test does not prove how all Android clients handle that
case; do not remove the alias guard without a safe same-buffer lifetime design.
V143 booted Android and revealed that this product uses
`LegacyFramebufferSurface`, not `FramebufferSurface`; the initial patch was
therefore not exercised, even with the property enabled. Patch 015 now also
updates the legacy path and fails closed if adding its release fence fails.
V144 booted this revision with the runtime opt-in enabled: SurfaceFlinger
issued 13 successful DMA-BUF fence-export ioctls, with sync merges observed
nearby, while the visible setup and Panfrost were running. The same
SurfaceFlinger process remained alive and CPUs 0–7 were online. This does not
prove which dependencies were present in each merged fence or physical DMA
quiescence; the vendor image used for V144 did not contain the opt-in property.
See [the V144 device report](../reports/kernel-ack-keymint-test-v144-device.json).
A property-only derivative of that vendor image includes the opt-in and
passes the combined-image init and label checks. See
[the vendor report](../reports/ack-client-release-vendor.json).
V145 subsequently booted that vendor image with the property enabled from
startup. SurfaceFlinger stayed alive, Panfrost rendered the visible language
chooser, and the trace recorded 247 completed successful DMA-BUF fence exports
plus two split trace entries. Before Android handoff, the native test also
identified pending `lya-dss` fences in both exported busy buffers and recycled
three buffers six times. These observations do not establish physical DMA
quiescence or the exact membership of each Android merged fence. See
[the V145 device report](../reports/kernel-ack-keymint-test-v145-device.json).
A focused host test compiles the actual legacy release method with controlled
fence primitives. It covers opt-out, successful export and merge, missing
buffer FD, export failure, merge failure, and failure to add the release fence;
the failure cases do not return the buffer to its producer. This model does not
replace an Android fault-injection test.
A bounded, default-off SurfaceFlinger diagnostic is prepared in graphics patch
016. When `vendor.hwc.drm.lya_fence_trace` is enabled, it logs up to 16
reservation and resulting merged sync-file member lists. Observations can race
fence signaling and do not prove physical DMA quiescence; property access and
the diagnostic had not been verified on the device at preparation time. The patched
`surfaceflinger` module compiled with 24 jobs. A derivative of the V145 system
image was prepared and passed the combined init and vendor-label host checks;
it has not been staged or booted. See
[the combined report](../reports/ack-client-fence-diagnostic-combined.json).
The earlier V142 native three-buffer test already exercises the same export
ioctl with `DMA_BUF_SYNC_WRITE`: after displaying B it requires exported fences
for both A and B to remain pending while C is ready; after displaying C it
requires A to become ready and the later buffers to stay pending. It repeats
the ready/current checks during six successful GPU redraws. The executed
binary matches the recorded build hash and the recorded source includes those
checks. This demonstrates reservation-fence behavior in that native run, but
does not inspect the contents of Android's merged fence or establish physical
DMA quiescence. See [the V142 report](../reports/kernel-ack-keymint-test-v142-device.json).

The local Kirin 980 DSS register header also names `SMC_DFX_RCMD_CNT_*`,
`SMC_CS_IDLE` and `SMC_DFX_RDFIFO_CNT1`; similar names appear in a
[HiKey 960/970 driver submission](https://lists.openwall.net/netdev/2020/08/19/211).
The HiKey submission groups these definitions under MMBUF. The available LYA
display sources do not identify their mapped base, field meanings, counter
behavior or relationship to the active D2 channel. They cannot be assumed to
measure outstanding system-memory reads and do not justify MMIO access.

## Reusable early Android diagnostic profile

The checksum helper waits on the subprocess pipe rather than sleeping 100 ms
after each poll. It retains each individual checksum and a roughly 90-second
monotonic deadline, including when a child closes stdout but remains alive.
A focused host check covered correct and incorrect hashes, missing files and
a closed-pipe hung child. V146 booted this revision; the full verification-log
span is reported below, but no comparable V145 timing has been established.

Use `scripts/apply_ack_android_bringup_profile.py --device-report REPORT
--work-dir WORK --clear-perfetto-vm-relay` for future trials. It waits for
Android ADB, verifies the live boot UUID/UID/SDK and kernel build ID, checks
the six heap values and timeout multiplier, and sets the ART skip properties
before waiting for writable data. It then streams the pinned AF_KEY executable
inside PID1's mount namespace, verifies its hash, and checks both the argc
rejection and real socket open/close. The maintained runner was executed on
V32 and its source/evidence hashes are recorded in that trial report.

The optional relay flag clears only the known `vsock://-1:2010` value or accepts
an already empty value. AOSP's Virtualization `build/apex/product_packages.mk`
sets this product property. Clearing it allowed Perfetto to listen on the
existing Unix sockets with the same traced PID for more than two minutes.
This remains a runtime bring-up adjustment: immutable System V3 still has the
AVF product default, and no complete AVF or kernel VSOCK support is claimed.
The flag neither disables global SELinux enforcement nor stops trace collection.

The Mali product source now explicitly selects an empty relay endpoint, and an
ACK-only AVF product patch prevents the inherited vsock value from creating a
conflicting duplicate assignment. Evaluated product variables confirm one empty
value for the Mali product and preserve the existing endpoint for the base ACK
product; Android's property parser accepts the empty assignment. This prepares
the next system image to start local tracing without the runtime relay adjustment.
The individual Android `product-build.prop` module was built and contains one
empty relay value. The existing frozen image has not changed and no new image or
device test has yet verified the product change. See
[`reports/ack-mali-product-buildprop-relay.json`](../reports/ack-mali-product-buildprop-relay.json).

## Foundation milestone verified on V32

The real Mate20Pro displayed Google's Android17 welcome/setup UI (screenshot
and physical camera inspected). Live properties identify Lineage24.0, SDK37
and ACK6.18.32; the live kernel build ID matches the V32 artifact. Boot completed
with SELinux Enforcing. Four MiB in each USB direction round-tripped byte-for-byte
and by SHA256 in2.03s. SystemServer8576, SystemUI13023 and SetupWizard14297 remained
the same through the final live check at uptime2970s. One USB re-enumeration
recovered automatically in the same boot; full streaming resumed separately.

The remaining app-mapper failure was DAC access: apps lacked the graphics GID
needed by card0 mode0660. Mode0666 on this sole DRM node fixed app imports while
SELinux remained Enforcing. The maintained runtime profile now applies this
setting and AOSP's `cmd activity set-app-zygote-preload-timeout 300000` before
WebView startup. An ordered Netd/secondary-zygote/primary-zygote restart recovered
the earlier mutual restart loop; WebView then finished preloading.

This proves the requested development foundation, not a production phone ROM.
Data is volatile, a2400s watchdog returns to the reference kernel, and an
unattended cold UI boot has not been independently repeated. Software rendering,
retained scanout, CPU0/PWM-G1 UFS and reference HALs remain limitations. VendorV10
still contains mode0660; the runtime profile is required. See the exact image
identities, profile hashes, camera, screenshot, USB and final live evidence in
`reports/kernel-ack-keymint-test-v32-device.json`.

V146 exercised the optimized handoff checksum helper with the V145 system and
vendor images. Android reported boot completion, the release-sync property was
enabled, and SurfaceFlinger reported Mesa Mali-G76 (Panfrost). The saved kernel
log contains 758 verification entries spanning 46.009–72.348 seconds after
boot; this span is not an isolated checksum benchmark or a V145 comparison.
The reference Android was restored, booted, and its kernel and ramdisk readback
hashes verified. See [the V146 report](../reports/kernel-ack-keymint-test-v146-device.json).
This run does not resolve the physical DMA retirement or direct-layer fences.

V147 booted the diagnostic SurfaceFlinger and Android reported the Mali-G76
Panfrost renderer. In five observations (samples 11–15), the exported reservation
and the resulting merged sync file both showed a pending `lya-dss/lya-scanout`
member; the merged fence also showed the display CRTC fence. The logcat lines
were seen in command output, but a later attempt to save the raw log did not
retain them; the [device report](../reports/kernel-ack-keymint-test-v147-device.json)
records the observation and this evidence limitation. This checks Android fence
membership, not physical DMA quiescence. Reference Android boot and partition
readback were verified afterward.

For a future combined test, `scripts/capture_ack_client_fence_log.py` starts
the log stream before enabling the diagnostic property, records matching raw
SurfaceFlinger lines without an on-device grep pipeline, and checks the boot
UUID and release-sync property. It reports paired pending `lya-dss` members
without claiming physical DMA completion. The script is syntax-checked but has
not yet been exercised on the phone; the 16-sample diagnostic counter is per
SurfaceFlinger process.

The diagnostic hold cleanup now keeps the buffer object and fence pinned and
marks the display faulted if cancellation of an unsubmitted read fence fails.
This is defensive handling of an inconsistent tracker state, not a failure
observed on the device. A focused host test exercised the actual cleanup in
two-, three- and four-slot configurations; this change has not been built or
booted on the phone and does not prove physical DMA retirement.

The corresponding prepare-time merge-failure path now also retains the slot,
producer references and read fence, and marks the display faulted if tracker
cancellation unexpectedly fails. Focused host injection covers this path in
all three slot configurations. This is defensive handling; no such failure
was observed on hardware, and this revision has not been built or booted.

V148 booted the two defensive fence-cancellation fixes and Android reported
Mesa/Panfrost. The bounded capture saved 16 raw samples in which an unsignaled
`lya-dss/lya-scanout` member appeared in both the reservation and merged
client-release fence. The tested frames do not inject either exceptional
cancellation error and do not prove physical DMA quiescence. See
[the raw observations](../reports/ack-v148-client-fence-observations.txt) and
[the device report](../reports/kernel-ack-keymint-test-v148-device.json).

The archived Kirin 980 header also defines channel debug registers
`DMA_BUF_DBG0/1` at D2 DMA offsets `0x838/0x83c`; Huawei reads them when a
command-list clear times out. They fit the ACK D2 register window, but the
available source does not decode their fields or establish their read side
effects or DMA-retirement meaning. They must not control release; the later
V149 diagnostic read them as described below. See [the source comparison](../reports/ack-dss-rdma-debug-reference.json).

A separately opt-in diagnostic hook can now sample these two registers at
address latch and immediately before fence retirement in a future combined
test. Both `CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE` and the device-tree property
`huawei,diagnostic-rdma-debug` are required; neither the sampled values nor
the hook affect fence decisions. Register read side effects and field meanings
remain unverified. The hook is absent from the normal device tree and was
subsequently built and sampled in V149 as described below. The existing
direct-KMS host model passes with the hook disabled.

For a future gated test, `prepare_ack_keymint_test_kernel.py` now offers
`--experimental-dss-rdma-debug`. It requires both IRQ tracing and recycling
and adds the diagnostic-only device-tree property through a separate overlay.
This merely enables observation; the register fields and read side effects
remain unknown, and no values have been read or used for release. The option
was subsequently built and used in V149 as described below.

V149 sampled the optional D2 debug registers during a short native three-buffer
GPU/render/fence test. Nine recorded `before_retire` samples read DBG0=`c0000000`,
DBG1=`00000000`; nine latch samples varied. The saved trace is filtered, so lost
entries or ordering cannot be excluded. Bit meanings and read side effects remain
unknown; this correlation is not proof of DMA completion and does not change
release. The reference kernel and ramdisk readback passed before the requested
return; reference Android boot and root were subsequently confirmed. See
[the capture](../reports/ack-v149-rdma-debug-trace.txt) and
[the device report](../reports/kernel-ack-keymint-test-v149-device.json).

The next optional D2 capture retains the complete trace, including its header
and surrounding events, instead of filtering before saving. This allows loss
counters and event timing to be examined; the V149 filtered evidence cannot
be retroactively strengthened. The adjusted script has not run on the phone.

The live reference Android was also checked for a non-flashing comparison:
its debugfs tracing directory is mounted, but `available_tracers` reports only
`nop`, and kernel config disables KPROBES, FUNCTION_TRACER and DEVMEM. Therefore
this reference boot cannot provide the desired function/register comparison
through those mechanisms. No reference tracing or register state was changed.
See [the capability report](../reports/ack-reference-kernel-tracing-capabilities.json).

An IOMMU-unmap fault probe is not applicable to the current direct path:
it checks global and D2 stream-21 SMMU bypass, and programs a validated
physically contiguous DMA address. The separate LPAE table builder is not a
published, invalidatable per-buffer mapping. A translated probe would first
need a separate mapping, TLB invalidation and fault-handling implementation;
it cannot safely be inferred from the current path. See
[the feasibility note](../reports/ack-dss-iommu-probe-feasibility.json).

The extracted EMUI 12.0.0.142 kernel config and archived EMUI 9 defconfig both
select `CONFIG_DRMDRIVER=y`. In the HarmonyOS source, non-MDC SMMU setup makes
a conditional `DSS_SMMU_INIT` secure-service call; a separate Kirin980 4.14
source implements that service as an SMC. The config alone does not prove the
exact EMUI 12 runtime path or compatible firmware ABI. No secure call was made.
See [the feasibility note](../reports/ack-dss-iommu-probe-feasibility.json).

A pinned instruction check of the actual archived EMUI 12.0.0.142 kernel now
finds the SMMU-init sequence loading the same four secure-service arguments
(`c500aa01`, `abcde0`, `2`, `55bbcce7`) and branching to a matching `smc #0`
stub. The extractor warned about kallsyms address encoding; the instruction
sequence and branch target were checked independently. This strengthens the
binary/source correspondence for that call, but does not establish runtime
firmware behavior, ACK compatibility or DMA retirement. No secure call was
executed. See [the analysis](../reports/ack-emui12-dss-smmu-smc-analysis.json).
