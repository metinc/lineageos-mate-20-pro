**November 13 milestone, V32.** LineageOS 24 / Android 17 booted on ACK 6.18
with Google Setup visible on the physical display. USB ADB passed a hash-checked
4 MiB transfer in each direction. The screenshot, camera capture and live build
ID were checked. This diagnostic setup used volatile data and automatic return
to the reference system.
[Graphics integration](ack-graphics-integration.md),
[Device evidence](../reports/kernel-ack-keymint-test-v32-device.json).

# Android Common Kernel 6.18 baseline

**Verified status on November 13.** V29 booted Android 17 / SDK 37 with root USB
ADB and SELinux enforcing. The physical Lineage boot animation, UFS and DRM were
verified. BatteryService and HintManager worked with AOSP reference HALs. The
window, activity and package services registered. The graphics path used
software KeyMint while work continued on the Huawei TEE port.

The full Android UI and boot completion still needed verification. V28 cut ART
first-boot processing to 1.7 s. V29 started AudioService with the AOSP audio APEX.
V30 confirmed the standard AOSP 4 GiB heap profile and captured the FontManager
worker waiting for file pages. V31 completed FontManager in 103 s with a timeout
multiplier of 5 and reached boot phase 600. NetworkStats then failed because
AF_KEY was missing. V32 added `CONFIG_NET_KEY=y`. At that checkpoint, the UI
still needed verification. The EMUI 12 binary and official HarmonyOS 4 sources
provided additional driver references, as described in the hardware audit.
[Graphics and framework integration](ack-graphics-integration.md),
[V29 device evidence](../reports/kernel-ack-keymint-test-v29-device.json).

The following sections cover earlier checkpoints and the separate hardware TEE
port.

The V6 device trial confirmed authenticated USB ADB with SDK 37 and SELinux
enforcing. Boot still depended on Huawei Keymaster/TEE, and the Android UI and
boot completion remained pending. In the separate software KeyMint trial, the
service registered its Binder interfaces and Keystore2 connected to AIDL v4.
The optional StrongBox query still followed the blocked Huawei Keymaster 3
path. Maintenance, SurfaceFlinger and the Android UI remained pending. The
[TrustedCore port](../device/huawei/lya/ack/tee/README.md) first reproduced
the firmware data format and wire checks against the reference. These
components made no firmware calls at this stage.

The reference measurement confirmed active Huawei CFC, a 512 KiB code region
and a 784-byte rules region. The live device tree supplied the CPU0 trace chain
and the TEE sink used by the stock driver. The measurements describe the
reference system. CFC operation under ACK still needed verification.
[Measurement](../reports/kernel-ack-trustedcore-reference-state.json),
[Topology](../reports/kernel-ack-trustedcore-topology.json).

The CPU0 CFC trace component was built and linked in a separate ACK compile
profile. The register sequences were checked against the original Huawei
functions, and the component propagated timeouts. The linked code included CFI
and Shadow Call Stack. The device tree still left the component disabled, and
this change had yet to be flashed.
[Build and limitations](../reports/kernel-ack-trustedcore-cfc-kernel-build.json),
[Register and error checks](../reports/kernel-ack-trustedcore-cfc-tests.json).

The compile profile reserved the 512 KiB CFC code region. All runtime functions
for the trace component were placed there, outside freed init memory. The raw
markers ran in ARM64 emulation. The Python 3 rules generator retained the
complete reference state machine with 13 events, 11 states and 143 transitions.
The phone kernel still had no substitute markers or linked rules. Trace entry
remained blocked until the actual client functions became available. New firmware
registration and DMSS configuration still needed hardware verification.
[Markers](../reports/kernel-ack-trustedcore-marker-tests.json),
[Rules](../reports/kernel-ack-trustedcore-rules.json).

The shared clock and voltage provider is extended by CFC ID19. Own tension field,
unchanged previous clock indices and error treatment pass the host tests. The explicit
board profile is built and passes all 22 MMU emulation cases. On the first
device boot, ID19 stage 3 and prepared CFC clocks are confirmed, while USB, UFS
and DRM remain reachable. Tracestart, firmware exchange and keymaster are thus still
not proven. [Test and limits](../reports/kernel-ack-trustedcore-power-tests.json)

The next transport stage is prepared as real code in the separate compile profile: CFC
registration data, phases of ring release, checking and deleting of private bootstrap
response, and a limited CFC sequence sequence. Pass original comparison and error
checks. These functions are not yet tied to a real firmware registration or client
marker and do not trigger a new device test. [Protocol and
Borders](../device/huawei/lya/ack/tee/README.md#bootstrap-and-sequence-protocol)

The shared ring is now also ported as productive code: reservation during
authentication, publication, response classification, reuse and shadow agents. 204
serial original /error cases and 1.024 modeled circuits with eight callers consist.
Timestamp /checksum callbacks of the session, SMC - /IRQ-Dispatcher and real agent
services still need to be connected. [Ring
protocol](../device/huawei/lya/ack/tee/README.md#common-command-ring).

The registry and recovery level of the firmware call is also ported: raw registration,
normal operations and `PREEMPTED` / `SCHEDTO` correspond to original request history
in host comparison 3.840 and 36 raw registrations. The real ACK- SMCCC backend code
is linked in the full kernel, but not yet enabled with Power and cache ownership and full
client transport. [SMC Treaty and
Boundaries](../device/huawei/lya/ack/tee/README.md#smc-registry-and-resumption)

The current public reference tree also confirms the SECS firmware path without
regulator /Frequenzadaption and deactivated SPI0/1 without SMC flag or master. The
power owner ported for this purpose serializes references and the four firmware
commands. 32 Original sequences and 1.024 modeled parallel cycles exist; a hardware
power change was not triggered. The link between cache ownership, CFC client markers
and actual transport remains open. [SECS Profile and
Boundaries](../device/huawei/lya/ack/tee/README.md#secs-power-possession-of-the-measured-device)

Decision of 9 November 2026 on explicit user request: The active port switches to the
latest released stable Android common kernel branch. Huawei 4.9 remains diagnostic and
relapse base; the proposed change to Huawei 4.14 is no longer pursued as a goal. New
4.9 - BPF reportations are no longer the work plan.

## Determined starting point

- ACK series: `android17-6.18`, Linux version of this release: `6.18.32`.
- Published release: `android17-6.18-2026-09_r13`, 5. November 2026.
- Commit: `ecdaacc9a0ee87eaf9544e1836d86bd9d590312e`.
- Source pin and working directory:
  [config/kernel-ack.json](../config/kernel-ack.json).
- [Official Release
  List](https://source.android.com/docs/core/architecture/kernel/gki-android17-6_18-release-builds)
  and
  [Release-Tag](https://android.googlesource.com/kernel/common/+/refs/tags/android17-6.18-2026-09_r13).

Android 17 QPR1 is a platform version, not a unique kernel name. Platform
/LineageOS-Quellen and kernel are defined separately. Google’s [Compatibility
overview](https://source.android.com/docs/core/architecture/kernel/android-common)
lists several kernel series for Android 17. The selection here depends on the latest
published ACK release, not on pixel-specific QPR branches or an unversioned
development state.

The selection does not yet confirm Mate 20 Pro compatibility. A generic GKI boot image
is not a finished Huawei flashimage. The existing bootloader, RAM and firmware contract
and the partition format must be operated separately.

## First operational objective

LineageOS / Android 17 starts up to a visible interface, USB ADB works reproducibly
and the critical devices work for it. A boot logo or diagnostic framebuffer alone does
not count as an Android display success. Touch is also planned for a usable surface;
until then, the operation can be done via ADB. GPU Acceleration is not a prerequisite
in the first place, as long as a functioning display
/Composer-/Buffer-Allokationskette with software rendering can be achieved. Its
feasibility remains to be tested.

| Stage | Required demonstration |
| --- | --- |
| 0: reproducible basis | Pinned ACK and matching build tools build unchanged; Source and toolchain versions. |
| 1: early sign of life | Mate- 20 -Pro-DT, boot format, RAM /reserved areas, timers/interrupts and early diagnosis work; Reset/return remains available. |
| 2: Diagnose-Userspace | Small initramfs starts; USB controllers, PHY and gadget repeatedly deliver a ADB connection. No WLAN as a condition. |
| 3: Critical Hardware | UFS /file systems, necessary clocks/resets/regulators/ IOMMU, power supply, battery /temperature monitoring and orderly shutdown work. |
| 4: Android minimal | Android-Init, Binder, SELinux, required firmware /TEE-Dienste, display/buffer/composer and input enable LineageOS launch. |

This order is adjusted based on the actual dependencies; for example, USB and UFS may
already need PMIC - /clock support. Charging and overheating protection are
critical hardware and are not classified as later comfort functions. TEE /Keymaster is
recorded as far as boot or memory access depends on it; complete biometrics remains
later.

Deferred are camera, cellular/ IMS, audio, Bluetooth, NFC, GPS, fingerprint,
additional sensors and GPU optimization. WLAN, deep suspension and optimization of
consumption follow after USB and minimal surface area, as long as they are not a
prerequisite for safe basic operation. Google Apps remain the overall goal, their
login and function check follow the stable base boat. Boat dependencies of optional
services are explicitly adjusted; mere disconnection of a driver must not leave an
endless init /HAL-Wartepfad.

## Maintenance and Updates

The original ACK remains as a traceable basis. Device DTS, configuration fragments and
Kirin drivers are added as separate changes; Changes to the generic kernel require a
justified dependency. Existing upstream drivers are first checked for their specific
suitability. Huawei sources will not be copied flat into the new kernel.

Each stand pins kernels, build tools and patch series. Updates take on newer published
booths of the chosen series, consistently rebuild the required modules and go through
boot, USB, memory, display and power checks. Remaining local core changes are reported
for each update. A later jump to a new main kernel series remains its own port;
automatic compatibility or GKI certification is not claimed.

## Next concrete step

ACK now starts with authenticated USB root ADB, moving DRM output and real UFS access
in the same boat. Complete partition hashes as well as a writing /readback test of the
known reference kernel have passed. Also, the direct recovery restart back to root
android works without additional fastboot flash or cable change.

EROFS - /EXT4-Dateivergleiche as well as the binder ABI, DMA - BUF -, device mapper
and namespace tests have passed on hardware. ACK also now reads the unencrypted
staging directory on F2FS and mounts our Android 17 system image via a read-only loop
device. Init, linker and build properties match the built files. This proves no
decryption of the Huawei-protected user data directories.

The regular Android 17 first-stage init is now actually running as PID1. Before that,
the reference kernel on the kernel partition is fully restored and checked. The
first-stage staff and requirements are below
[`android-init`](../device/huawei/lya/ack/android-init/README.md). The own kernel
/Initramfs-Profil has alle22 boat /MMU emulation cases passed. The regular system
/Vendor-/ODM-Mounts and root change are confirmed with ACK- GPT names and the
corrected backing mount transfer on the device. This is followed by a new start.
Separate child process tests meanwhile confirm the Android 17 linker, init libraries
and the init program entry. The SELinux setup is now also reached in the regular boat.
The policy compilation fails due to a reading problem of the Huawei EROFS extension;
Second-stage init remains open. The return to the tested root android works without
operation on the phone. Subsequently, Android's data /APEX-Pfad, display
/Composer-Integration and critical power management remain to be checked. UFS still
runs in PWM Gear1; HS, PM and complete error handling follow separately. [Detection of
storage](../reports/kernel-ack-android-init-storage.json).

The following paragraphs shall document the previous stages:

ACK 6.18 now reaches the C initialization on the Mate 20 Pro and starts `/init` from
the embedded diagnostic initramf. After the first userspace message, continuous
heartbeats are recorded over 70 seconds. The successful attempt matches the early CPU
state to the measured 4.9 reference; which single change causes the breakthrough is
not yet isolated. The [Proof of time](../reports/kernel-ack-legacy-cpu-runtime.json)
and the [Equipment report](../reports/kernel-ack-legacy-cpu-device.json) document
image, recording and return. Subsequently, the proven kernel was played back and the
Android launch confirmed.

Thus, diagnostic userspace runs under ACK. Android /LineageOS-Init, the Android
interface and USB ADB are not yet proven with this kernel. Next, USB2 should provide
a reliable ADB connection in device mode:

The separate [USB observation build](kernel-ack-usb.md) has since launched on the
phone: SPMI / LDO23 and limited clock /PHY-Abfragen work, the diagnostic userspace
delivers more signs of life over 90 seconds. Android is restored after that.

The new profile `lya_usb2` now combines voltage control, four real clock outputs, a
limited USB2 - PHY path and `snps,dwc3` as a high-speed peripheral. LDO23 is only read
as already activated 3,2 -V supply; ABB, Host Mode, USB3 and DisplayPort remain
disabled. A separate RAM init starts the unchanged recovery ADB daemon only with real
FunctionFS readiness. The complete isolated QEMU - USB test passes: foreign/invalid
keys are rejected, the approved test key gets a root shell. Private test keys are not
transferred to the telephone candidates. [Implementation and
Limitations](kernel-ack-usb.md), [Userspace test
proof](../reports/kernel-ack-usb2-runtime-tests.json), [Driver
tests](../reports/kernel-ack-usb2-driver-tests.json).

The first active device test now confirms Spannungslevel3, the tested PLL -
/Clock-Pfad, the three USB2 - PHY stages and successful probe of generic DWC3 as well
as glue. After that, the kernel reports the start attempt of `/init`; the new
userspace message and USB ADB are still missing. [Recording with register values and
sample results](../reports/kernel-ack-usb2-runtime.json). The reference kernel is
played back and the full Android launch including both partition hashes and SELinux
`Enforcing` tested.

The additional Syscall launch stage has meanwhile run on the phone as PID1. After
successful log and descriptor setup and clone follows a EL0 instruction abortion
with SIGSEGV. The follow-up test shows PC/LR/ FAR `0x204000`: a false jump back to a
correctly protected data page. The value corresponds exactly to the child process
register spill at the same virtual stack position. This speaks for faulty memory
separation; the underlying COW - /TLB-/ context mechanism was thus still to be
measured. Android has been restored with both full partition hashes checked. Both new
images each pass all 22 boot tests. [Current equipment
proof](../reports/kernel-ack-usb2-fault-runtime.json).

The latest limited fork recording now correctly shows separate physical stack pages
and intact parent return data. The CPU ends nevertheless with the child values in the
abort of instruction. After the MM switch, the requested ASIDs 2/4 are also missing in
both TTBR1 readbacks. The next comparison therefore concerns the actual MMU registers
of the functioning reference system; the concrete mechanism of the deviation remains
open. The new image passes all 22 boot tests; its observer additionally 89 sanitizer
assessments and a real QEMU system test with 26 tests. [New
measurements](../reports/kernel-ack-usb2-mm-trace-runtime.json).

The subsequent CnP-free trial achieves an authenticated USB root shell for the first
time, but ends in a late panic when kernel mappings are released. With additional
deactivated LSE support, there are now twelve process calls, parallel short processes,
exact configuration /ELF- identity, full log retrievals, and 8 MiB file transfers on
the phone. The reconnection after a ADB reconnect remains open; for this the hitherto
unique UDC binding process of the RAM supervisor is corrected. [Current device
progress](../reports/kernel-ack-usb2-no-lse-runtime.json)

A local QEMU virtual experiment with the legacy CPU settings consists of Clone/Exec
and all ADB authentication on Cortex A55 and Cortex A76; the earlier phone error is
not reproduced. Permanently re-binding USB ADB, UFS and the full Android launch
remain open.

## Completed starting point

The separate source tree is fully present and its HEAD as well as the annotated tag
object match the pin; the ACK checkout is clean. [Source
test](../reports/kernel-ack-source.json) and [Selection
document](../reports/kernel-ack-selection.json) document the status. The old Kirin980
DT link used `hisilicon,mar-dwc3`, `hisilicon,kirin-ufs`, `hisilicon,spmi-controller`
and `hisilicon,clk-crgctrl`. These strings were not found in the tested ACK among
drivers, ARM64 -DTs and bindings; `snps,dwc3` is there. This is an initial interface
inventory, not proof that there is no other named suitable implementation. Manifest
and toolchain versions are now pinned; the separate build and DT reports document the
further status. The first actual flash and its result are recorded separately in
[Equipment report](../reports/kernel-ack-screen-device.json).

The [unchanged GKI basebuild](../reports/kernel-ack-baseline-build.json) is now
successful: 42 pinned source and tool projects, Kleaf build including KMI icon list
checks, ARM64 headers and image checksums. The local build took about 5 minutes 42
seconds after the tools were set up. The device porting remained open in this basic
build; the current hardware status is described above.

The separate [LYA diagnostic skeleton](../reports/kernel-ack-early-build.json) and its
DT are also successfully built. The gzip image is 2.144.402 bytes in size; ARM64 -
/ELF-Header, embedded configuration (including CFI and Shadow Call Stack), gzip back
comparison and 34 memory reservations are checked. This unchanged framework alone is
not a flash candidate. The following target `lya_screen` complements text output,
reset drivers, Huawei packaging, embedded DT and diagnostic initramfs. The first
device test at that time did not yet show a successful ACK launch. Both diagnostic
targets are not Android systems.


## Android Basic Profile After the UFS File System Test

The separate target `//devices/huawei/lya/ufs:lya_ufs_android` combines the hardware
tested UFS - /DRM-/USB-Fragment with
[`lya_ufs_android.fragment`](../device/huawei/lya/ack/ufs/lya_ufs_android.fragment).
It complements binder and binderfs, AArch32 execution, cgroups and namespaces, loop
devices for APEX, device mapper with dm-verity, fscrypt/fs-verity and a DMA - BUF
system heap. It does not activate any additional Huawei drivers.

The full build and all 22 early boot /MMU checks exist. The packed 24 -MiB core
selimage has SHA-256 `e749485da55d…`, the build ID is
`76c7eddcb3ed127c7f1a03ddd72ee710575cc994`. The packer checks both fragments as well
as the identical diagnostic userspace and unchanged hardware device tree. The previous
native profile remains separately buildable. [Proof of
profile](../reports/kernel-ack-android-foundation.json), [Package and
tests](../reports/kernel-ack-ufs-android-preparation.json).

This profile still starts the diagnostic RAM init. Android-Init and its graphics
services did not start with it. Next, binder /DMA-BUF-Schnittstellen must work on
hardware and the Android 17 -Init- and mount path must be integrated. The existing GSI
configuration in `BoardConfig.mk` is still aimed at EMUI9 vendor and is not issued as
ACK compatible complete BSP. In particular, Minigbm currently lacks a backend for our
DRM driver name; the generic Dumb-Buffer path would have to be tied up and then
checked with the composer. Huawei’s older vendor services require part AArch32 and
Ashmem; the Ashmem driver contained in the pinned ACK requires Rust and is not yet
activated here. These open dependencies are not counted as done.

With AArch32 support, this profile takes over the value `LSM_MMAP_MIN_ADDR=32768`
(bisher65536) given in pinned ACK for `ARM64 && COMPAT`. This is a concrete
configuration delta and not a statement of unchanged protection parameters. The source
comment in `security/Kconfig` establishes the ARM value with the compatibility of low
userspace addresses; the generic source code remains unchanged.


## Android Basic Profile: First API Evidence on Hardware

The image `e749485da55d…` starts on the phone with a matching live build ID and
byte-like device tree. Also on this kernel exist the five file hash comparisons above
EROFS / EXT4. The graphics camera shows the RGB pattern, the demo reports five
successful DRM presentations. USB -Root- ADB remains accessible in the same boat.

The [RAM sample](../device/huawei/lya/ack/runtime/android-primitives.c) checks the
interfaces actually offered by the kernel. All three binderfs domains mounted in a
private mount namespace report ABI8 and accept an empty WRITE_READ query. A 64 -KiB
system heap- DMA - BUF is allocated, CPU synchronized, written, displayed, remapped
and read completely without byte deviation. Device Mapper reports ABI - Hauptversion4.
Binderfs is then unmounted. These are API proofs; they do not replace real binder
transactions between Android services, nor the import of these buffers into the
composer.

The first sample erroneously expected static `/dev/binder` nodes. When the binder is
activated, the pinned driver only applies it when the binder is mounted; a core lumbar
structure was not necessary for the correction. Both experiments are recorded
separately.

The [Static AArch32 sample](../device/huawei/lya/ack/runtime/android-compat32.S) is
built, but ends with SIGSYS from the ADB shell. This shell intentionally inherits the
diagnostic-adbd's only AArch64 allowing socket-seccomp filter. The unchanged filter
and `Seccomp:2` are controlled; `CONFIG_COMPAT=y` is present, but AArch32 execution is
not tested by this attempt. A follow-up test requires a suitable starting path or a
filter designed correctly for both ABIs with an unchanged Unix socket limit. Turning
off the filter is not the test correction. [Equipment
verification](../reports/kernel-ack-ufs-android-device.json)

The basic kernel APIs are thus closer to Android launch. Further open remain
first-stage partition mounts, APEX and data path, binder services, the allocator
and composer connection and critical power management. The existing diagnostic userspace
is not evaluated as an Android interface.

After the basic profile test, the reference kernel is again written back via ACK- UFS
and completely read back. The direct recovery restart results in root android, boot ID
`76a2e1b4-f0cc-475b-b469-ae678aebbdd2`; both partition hashes agree, SELinux is
enforcing, the battery charges bei80 % und27 °C. The phone will remain in the
supported reference system during the next Android init integration.


## Android 17 image readable over F2FS and Loop

The regular `init_first_stage` was successfully built with the existing Android 17 -
GApps product statically for ARM64 ( 3.331.312 bytes). This is the normal first-stage
init, not the already existing microdroid variant. [Proof of
build](../reports/kernel-ack-android-first-stage-build.json).

The GET_POLICY query in the reference android shows: `/data/local/tmp` has an
encryption policy, `/data/unencrypted` does not. There, a 64 KiB test file and the
full 3.741.319.168 byte system image were filed as ordinary files and their hashes
were checked on Android. The previous system partition was not replaced.

ACK `e749485da55d…` reads in the boot `7ec6b114-398b-420e-98cc-91780c0fa4d0` the test
file from the F2FS partition mounted with `ro,norecovery`. A read-only loop device
above the image can be mounted as EXT4 with `ro,noload`. Init, Bootstrap linker and
Build Properties match the hostimage byte accurately; the Properties report Android
17, SDK 37. After that, both file systems and the loop device are released again,
Taint bleibt0 and Root USB runs. [Instrument
test](../reports/kernel-ack-android-init-device.json), [Memory
path](../reports/kernel-ack-android-init-storage.json).

The first test passed the reading exams, but reported on the additional loop-detach
ENXIO. Toybox- `umount` performs itself `LOOP_CLR_FD`. The cleanup test now detects
the already released state, and the full repeat test passes in the same boat. For the
later first-stage handoff, however, the loop binding must be expressly retained
(`umount -D` for the temporary test mount).

No Android 17 processes have been run and no Android init has yet started as PID1.
Write accesses to F2FS under ACK, decryption of existing Huawei directories, and a
persistent Android 17 data layout are not verified by this read test.

After the memory path test, the reference kernel is written back and completely
checked. Root Android starts in boot `40555eeb-3b90-4c94-a481-eb69d0a5fc0b`; both
partition hashes are correct, SELinux is enforcing, the battery charges bei79 % und28
°C. The staged system image remains as a normal file for the next init attempt.


## Own profile for the Android PID1 transition

`lya_android_init` uses the tested ACK hardware profile with a separate initramfs. The
existing static PID1 launch and public ADB access data remain byte-like. Only the
dynamic supervisor receives an explicit start request with fallback
/image hash checks. The regular Android 17 first-stage init and its required mount
points are additionally included; no child process is output as Android PID1.

The image `9c14899cdb87…` (Build-ID `680d310502ea71f5c11fe28209d159251af3f5e4`)
consists of build, configuration, page layout, checkpoint and alle22 MMU -
/fault emulation cases.
[Preparation](../reports/kernel-ack-android-init-preparation.json),
[Initramfs](../reports/kernel-ack-android-initramfs.json).

A fester180 second watchdog is started only after successful pre-checking and reports
its readiness before the USB stop. It should start the already written back reference
kernel via recovery restart. Eight tests of the actual watchdog code with simulated
syscalls pass, including time interruptions and error cases. The physical way back
remains unconfirmed until the device test.
[Watchdog-Tests](../reports/kernel-ack-android-return-watchdog-tests.json)

Kleaf does not accept conflicting values as individually tested post-fragments. The
preparation script therefore generates a complete configuration from the three
fragments, with exactly the two intended overwrites. The tests were not switched off
for this purpose.


## First Real Android 17 - PID1 Launch and Mount Correction

In boot `16224e74-7967-45cc-94b0-128612827221`, the regular Android 17 first-stage
init actually starts as PID1. Previously, the Live Build ID and DT checks, F2FS -
/Loop-Mounts exist and both negative boot requirements: incorrect file mode and still
installed test kernel are rejected, while root USB remains in the same boot. The
reference kernel is then completely written back and read back.

The camera records the actual exec and the early init messages. Sysfs and Selinuxfs
were still attached to the diagnosis PID1; the two mount attempts of the regular init
report `Invalid argument`. Init breaks down with Status7, whereupon Linux panics
because of the PID1 loss. System mount, SELinux setup and second-stage init have not
yet been achieved. [First instrument
test](../reports/kernel-ack-android-handoff-device.json).

A userspace watchdog can no longer run after Kernel Panic. The old profile had
`PANIC_TIMEOUT=0`; the user had to hold power. The already installed reference kernel
then starts successfully with root, SELinux enforcing and both correct partition
hashes. No fastboot flash or cable change was necessary.

The corrected profile cleans up its own Configfs /Selinuxfs-/ Sysfs /Proc-Mounts
before Exec, passes the read-only image path and sets an additional
`CONFIG_PANIC_TIMEOUT=10`. Android’s Init itself and the generic mount checks remain
unchanged. The new image `c55331699a22…` (Build-ID
`16854fef583f4d1a4a58644a420f28edfaf1ff5f`) is again build and alle22 Boot-
/MMU checks. Its actual first-stage progression and the panic return are now
physically tested.


## Second Android 17 - PID1 Launch: Coldboot Names and Automatic Return Route

In the ACK boat `762bd6c9-36f9-49bc-b0b8-69f3d6a5c791` Init passes the previously
failed early mounts. It reads the first-stage fstab and then waits ten seconds for
`sdd60` and `sdd61`. These are the kernel device names; the actual GPT names are
`vendor` and `odm`. `BlockDevInitializer::HandleUevent` If there is PARTNAME, then it
compares them instead of DEVNAME. The source code thus explains the recorded timeout.
The additional message about missing vbmeta partitions is not a reason for termination
in this fstab without AVB flags; the concrete termination occurs during device
initialization.

The following PID1 panic now shows `Rebooting in 10 seconds`. The image then shows the
reference kernel; Android boots without any operation on the phone. Root, SELinux
Enforcing and the full kernel /Ramdisk-Hashes are confirmed, Boot-ID
`f9f7dac9-b18d-40a3-96da-0a9603c3bfda`, Akku75 %, 29 °C, USB loading active. The
userspace watchdog is ready, its own 180 second return route was still not executed on
this panic. [Device test and recording
hashes](../reports/kernel-ack-android-handoff-cleanup-device.json).

The first-stage fstab uses the platform-specific paths
`/dev/block/platform/ff3c0000.ufs/by-name/vendor` for the next candidate and,
accordingly, `odm`. The UFS controller path and both GPT names were read on the
device; Android’s unchanged DeviceHandler generates these platform links on Coldboot.
The loop path for the Android 17 system remains. Actual system /Vendor-/ODM-Mounts and
second-stage init are still pending.


## GPT Paths Alone Don't Fix Coldboot Yet

The candidate `46ab2d52cba3…`, Build-ID `beb61b7d8fb469c354443eeb241753af6a746f7b`,
passes the build again, the page table checks and alle22 Boot- /MMU emulation cases.
Live-Build-ID, DT, Root- USB as well as the read-only Android files are confirmed in
the boot `5f242163-6c4d-47c3-9d02-ca0cef5df15a`; before Handoff, the reference kernel
is completely written back and checked again.

Android's Init is now waiting for the correct names `odm, vendor`, but still can't
find them. Thus, the correction of fstab was necessary for the PARTNAME
reconciliation, but is not enough as a solution. The loop device is not missing from
the waiting list. Which ACK events are actually generated and accepted by Init is not
yet measured. The next diagnosis must first be with ongoing USB ADB the complete ACK
-Sysfs-uevent data for `sdd60/sdd61`, capture the platform path and the repetition of
individual block events with their netlink sender. Thereafter, a distinction can be
made between incorrect event data, lack of delivery and init filtering. Another
unchanged Android... PID1 -Start would not clarify this question.

The automatic panic return path works again. Root Android starts in boot
`9cbecf02-6796-46d8-92ea-0dbf6620aa08`; the full kernel /Ramdisk-Hashes match, SELinux
is enforcing, Akku74 %, 29 °C, USB loading active. No telephone operation was
required. System /Vendor-/ODM-Mounts, SELinux setup and second-stage init have not yet
been proven. [Device test and supporting
documents](../reports/kernel-ack-android-handoff-gpt-device.json).


## ACK-Uevent measurement: GPT -Suffix instead of missing delivery

In the boat `702a95b7-f4ee-4b32-9f92-d40c05df9486`, the limited PID1 netlink sample
runs with root USB still available. A marker with incorrect file mode is rejected. The
actual ACK Sysfs records report for sdd60 `PARTNAME=vendor_a` and for sdd61
`PARTNAME=odm_a`. The names previously taken from the Huawei4.9 reference boat without
`_a` were thus incorrect for ACK. The UFS platform path is in agreement.

Both deliberately repeated events occur: Kernel PID0, Multicastgruppe1, existing
SCM_CREDENTIALS with UID0 / PID0 and without truncation. The sample ends with
`events=2 accepted=2 targets=2`; after that, Boot-ID, Root- USB and Taint0 remain
unchanged. There is no failure of delivery in this measurement. The small receiving
buffer is sufficient for these two events; the sample does not prove Android's
complete coldboot run or its all buffer run and filter paths.

The first evaluation did not find the conclusion due to `/dev/kmsg` rate limitation.
PID1 was already back to normal; a repetition in the same boot with temporary logging
will show both full payloads and completion. After that, the original setting
`ratelimit` is restored. The next Android init candidate uses explicitly `vendor_a` /
`odm_a` and in the experimental kernel cmdline `printk.devkmsg=on` so that the
following init messages remain complete. [Sysfs, Events, Negative Marker Check and
Boot Identity](../reports/kernel-ack-android-uevent-device.json).


After the Uevent measurement, the reference kernel is completely written back and
started via the fixed recovery helper. Root android, SELinux enforcing and both full
partition hashes are tested in the boot `6b76e173-ca6f-4f65-9751-1476ec57b571`; Akku73
%, 27 °C, USB -charging active. The corrected next candidate is built at this time,
the regular Android 17 partition mount thus not yet physically proven.


## Resolve image backing before Androids /mnt-Mount

The candidate with corrected `_a` names starts as a diagnostic kernel in the boat
`50e4ea0c-cc8c-44de-8ffc-cb951812c834`; Build ID, DT, Root USB and all image file
hashes are correct. Before the planned Android exec, another handover conflict was
noticeable during the source check: FirstStageMain mounts new tmpfs `/mnt`. This would
obscure the F2FS staging mount previously hung there; SwitchRoot later goes through
the remaining mounts and also tries to move this old path. An Android PID1 attempt
with this candidate was therefore not triggered.

Instead, the backing mount is displayed with `umount -l -D` in the current ACK. The
read-only loop device remains in place and continues to read Init, Linker and Build
Properties with correct hashes. After `drop_caches=3`, init /Linker-Hashes persists
again; the physical UFS reader increases um10712 sectors. This is a real reading test
of Mount-Detach loop reference living F2FS, not just evidence of already cached bytes.
The kernel then reports as a loop-backing path `/unencrypted/lya-ack/system.img`
instead of the previous mount path. [Proof of equipment with pre- and post-mount lists
and cold reading counters](../reports/kernel-ack-android-handoff-slot-device.json).

The next supervisor will remove the backing mount after all hash checks, watchdog
readiness and stopping the diagnosis USB connection. It then checks loop-read-only,
the unchanged sector number and the backing path measured on the device. In the event
of an error, PID1 remains alive and the already ready watchdog keeps the way back. The
normal Android Init implementation is not changed for this. The automatic handoff with
this additional step is not yet physically tested.

For further recordings, `record_phone_boot.sh` supports optional `--compact`: same
MJPEG input and focus workaround, H. 264 - CRF16 when storing. A real six-second test
liefert1920×1080,30fps and a decodeable video file mit17.6MB; the test image shows the
resting Android display. The readability of the following bootlogs must be confirmed
by the real recording. The previous copy mode remains standard.


After the backing mount test, root android starts in the boot
`1ab54959-2336-4e9a-84c2-5cfac4c95208`; both full boot partition hashes and SELinux
enforcing are confirmed again. The battery charges bei72 % und28 °C. The tested
reference kernel is installed.


The combined follow-up candidate `8a31a782b9a6…` (Build-ID
`cb7f8610da1cf8676d32b7a89ed8e7f11b3dc5e6`) is built and packed. Alle22 Boot
/MMU cases and the exact page tables /checkpoint checks exist. This candidate is not
yet installed on the phone. His sources and inputs are in the current [Preparation
report](../reports/kernel-ack-android-init-preparation.json).


## Regular Android 17 First-Stage Mounts Passed on ACK

The candidate `8a31a782b9a6…` runs in the boot `3d607a9d-b0f3-4051-a987-38880df8c528`
with confirmed live build ID, DT, root USB and image file hashes. After the reference
kernel has been fully read back, PID1 runs the normal Android 17 first-stage init. The
camera occupies backing-mount-detach, EXT4-mount from loop0 to `/system`, the root
switch, and successful EROFS-mounts from `vendor_a` and `odm_a`. The previous Coldboot
/Mount-Blocker is thus physically overcome.

The last visible message is `Skipped setting INIT_AVB_VERSION (not in recovery mode)`.
According to the current source code, the cleaning up of the old Ramdisk has also
happened; next the exec follows `/system/bin/init selinux_setup` with
`/system/bin/bootstrap/linker64` as the ELF interpreter. A SELinux
/Second-Stage-Init-Stufe actually reached is not proven. After that, the screen goes
dark and the phone automatically boots the reference kernel. A concrete panic or
reason for return is not confirmed in this recording.

Root android, both full boot partition hashes and SELinux enforcing are tested in the
boot `f8b1c6c7-0a97-4375-8f52-5beaad874087`; Akku71 %, 29 °C, USB -charging active.
[Device report with full video hash and
frames](../reports/kernel-ack-android-handoff-detach-device.json). The H. 264 Record
is fully 90 s long and the mount messages are readable. For the next confinement,
bootstrap linkers and init libraries can first be tested as limited child processes in
the ongoing ACK. The linker `--list` ends, according to local Bionic source text,
before the program constructors and before the program starts.


## Android 17 -Linker and Init entry confirmed as child processes

In the ACK boot `73d17627-079b-48b2-818d-93fd9ef98274`, the fixed [Bootstrap
helpers](../device/huawei/lya/ack/runtime/android-bootstrap.c) test the unchanged
Android 17 system in private mount namespaces with read-only root. The original PID1
mount lists remain byte-like; USB -Root, Boot-ID and Taint0 remain. The reference
kernel partition is fully restored before the tests.

The bootstrap linker `--help` ends mit0. `--list /system/bin/init` dissolves all init
dependencies including the bootstrap bionic libraries and ends mit0. `--list` does not
yet execute program constructors. A separate `toybox true` test with explicit
bootstrap library path, on the other hand, runs Android 17 code and also ends mit0;
APEX -Setup is not proven by this.

The direct exec `/system/bin/init lya-bootstrap-invalid-argument` over the normal ELF
interpreter as expected ends with SIGABRT / Status134. First of all, the cancellation
text is missing due to lack of Android log service. A short-lived local Unix datagram
receiver on `/dev/socket/logdw` intercepts on repetition in the same boat
`Second-stage init requires an argument to main()`. This also confirms constructors
and the actual init program entry. The receiver is then removed. No `selinux_setup` or
`second_stage` is started in these child tests; the unchanged AF_UNIX socket filter
remains inherited. Kernel’s global SELinux policy will not be changed here. [Device
test including
source/artefakthashes](../reports/kernel-ack-android-bootstrap-device.json).

The [Reproducible helper build](../scripts/build_ack_android_bootstrap.py) creates
exactly the same V2 binary hash as in the hardware test. V1, V2 and the log receiver
are separately archived with their respective sources and build commands; original
test bytes were not replaced by subsequent revisions.

For the next regular PID1 trial, the experimental profile sets
`androidboot.init_fatal_panic=true` and as a relapse target `recovery`. The local init
source text evaluates these parameters before the normal boot properties.
`CONFIG_MAGIC_SYSRQ` is out in this kernel: The desired SysRq crash can therefore fall
back to `_exit(signal)`, which triggers the kernel panic itself at PID1. The existing
panic period remains ten seconds. Init also contains a five-second restart helper; the
physical test must show which way back actually runs. This change is a diagnostic
request, not evidence of a found SELinux error.

After the child tests, root android is tested in the boot
`d48dc37b-3d1c-48b0-ac87-4eb0b3bfffec` together with two full boot partition hashes
and SELinux Enforcing; Akku70 %, 28 °C, USB -charging active. The Android 17 SELinux
setup and normal second-stage launch remain open.


The Init Panic follow-up candidate `d43030802ded…` (Build-ID
`8d5c2d10e71abf9f9fe60d5829771d4d519ad484`) passes Build and again alle22 Boot-
/MMU cases as well as the exact page tables /checkpoint checks. The next physical
execution is a new device test with its own input backup; the previous child tests do
not occupy this boot.


## Regular SELinux setup achieved: Huawei- EROFS - Typ3 blocked policy file

The init panic candidate `d43030802ded…` runs in the boot
`494cea13-3707-4d29-9b2a-b448a4af1479` with exact live build ID, DT, root USB and
confirmed image file hashes. Before the handoff, the reference kernel is completely
read back. The active cmdline parameters as well as PID1 `NoNewPrivs:0` / `Seccomp:0`
are secured.

System, Vendor, ODM and root change work again. After that, the regular `SetupSelinux`
starts, opens the policy and tries to compile it. `secilc` cannot read
`/vendor/etc/selinux/plat_pub_versioned.cil` and ends mit255. EROFS reports for the
same Inode5188224 Readahead- and reading errors `-117` ( EUCLEAN. Init reports `Unable to
open SELinux policy`, then `InitFatalReboot: signal 6`. The requested SysRq crash
falls back to `_exit()` as in the code; it follows PID1 panic with Exitcode0x600 and
the visible restart after ten seconds. SELinux policy load and second stage have not
yet been reached. [Complete recording and device
test](../reports/kernel-ack-android-handoff-initpanic-device.json)

The vendor partition is then read in full under Root Android: 1115684864Bytes, Device
and Host SHA256 `f2d16c790f2e2d300847300b6f02893e1acdf7559efc5aeeda427d81cc976a43`.
The modern host EROFS reviewer fails independently of ACK at `unknown type3`. Huawei's
published4. 9 code documents and implements against it
`CONFIG_EROFS_FS_HUAWEI_EXTENSION`: Typ3 packs head and tail distances into `di_advise`
and `di_clusterofs`. Modern EROFS reading paths use different semantics for this. The
affected inode contains exakt159 such Typ3 entries; its second entry already contains
Clusteroffset4096 with head Distanz1, which the normal reader treats as an invalid
head offset.

The [Fixed off-line proof](../scripts/verify_lya_erofs_huawei_vle.py) translates this
data using the Huawei code and dekomprimiert26 LZ4 extensions. Die649171Bytes long
file has exactly the same SHA256 as under the working Huawei kernel:
`21a551a71c85bb0cb4f58bf72685af5f555479433f24a4f33a2c45aff59cc142`. [Parser/LZ4/source
provenance and result](../reports/kernel-ack-erofs-huawei-vle-offline.json). This
reproduces a concrete format difference. Its targeted ACK reading support has not yet
been implemented; a mere ignoring of EUCLEAN would not be a correct file
reconstruction. Similarly, the content compilability of this old vendor policy with
Android 17 has not yet been proven.

Root android is tested in boot `5fdfdf29-9023-424d-b1ca-7a6a286b1e2e` with both full
boot partition hashes and SELinux enforcing; Akku67 %, 29 °C, USB -charging active.
The next step is an explicitly activatable reader extension limited to the old Huawei
VLE semantics with this file hash as a golden test, as well as separate standard EROFS
controls.

## Explicit Huawei VLE Reading support in ACK

The new [EROFS extension](../patches/kernel-ack/erofs/0001-huawei-vle-opt-in.patch)
activates the old Typ3 image exclusively with the mount option `huawei_vle`. Standard
EROFS remains with the previous reader. The mode requires 4 KiB blocks without set
Compat /Incompat-Features and cannot be switched on an existing mount. A second mount
of the same superblock with conflicting mode is rejected. Vendor/ ODM in the
experimental Android Fstab explicitly request the mode.

The [Host test](../scripts/verify_ack_erofs_huawei.py) compiles six mapping functions
actually extracted from the patched ACK with ASan/UBSan. It checks 1.048.576
combinations of packed index fields, invalid inputs and standard EROFS controls. For
all the 1.091.325 byte positions of two real vendor CIL files, the same mapper
determines the extends. Host- LZ4 reconstructs both complete files with the hashes
measured under Huawei Android. These are not stub returns for the actual mapping;
Metadata I/O is replaced in the host test by the recorded index bytes. [Result and
Source Hashes](../reports/kernel-ack-erofs-huawei-tests.json)

The test does not replace real kernel I/O or mount life cycle tests. The device test
should therefore first read both policy files read-protected, check their hashes and
test conflicting mount and remount options. Only after that does another regular Android
PID1 attempt make sense. The compilability of the old vendor policy with Android 17
remains open separately.

### Huawei VLE confirmed on the device

Candidate `56b289d2b72a…`, Build-ID `d271b6309a710f85845b9e1e09b2f874794656d3`, runs
in the ACK boot `45a8477d-dfcd-4917-88df-db9e74787866` with verified live DT, root USB
and Taint0. The reference kernel and the unchanged recovery ramdisk are fully read
back before the reader test.

Vendor/ ODM can be mounted with `ro,huawei_vle,nosuid,nodev,noexec`.
`plat_pub_versioned.cil` and `vendor_sepolicy.cil` match byte-accurately with the
hashes recorded under Huawei Android. After `drop_caches=3`, the re-read access
delivers the same hashes. A second mount with conflicting format mode fails with
EINVAL; a normal remount gets `huawei_vle` and the correct data. Subsequent switching
on a standard mount is also rejected. After that, all test mounts are cleanly removed
and taint bleibt0. Vendor/ ODM were not described. [Separate instrument
test](../reports/kernel-ack-erofs-huawei-device.json).

This fixes the specific EROFS read blocker of the two policy files on the hardware.
This does not yet confirm any successfully compiled or kernel-loaded Android 17
SELinux policy.

### SELinux Enforcing and Regular Second Init Level Achieved

In the same ACK boot, Android 17 launches as PID1 after the reader test. The regular
init version now compiles the policy, loads it into the kernel and demonstrably
switches to `enforcing=1` ( Aufnahme84 – 84.5 s). Then, the second init level reads the
system, vendor, ODM and product RC files, including the GApps launch definitions. This
is not a bootstrap child test. Old vendor properties still generate SELinux denials;
the policy is therefore not audited as fully compatible.

The new termination is not an observed kernel panic: `SetupCgroups` fails at `Unknown
subsys name 'schedtune'`. Androids `ro.product.first_api_level=28` also dials
`/etc/task_profiles/cgroups_28.json` where this old controller is mandatory. The
current ACK does not own it. The establishment of the Cgroup2 subhierarchies therefore
remains incomplete. `apexd-bootstrap` cannot create its process group
(`createProcessGroup(0,458,0)`, ENOENT) and triggers with its regular
`reboot_on_failure` option `reboot,bootloader,bootstrap-apexd-failed`. The camera
captures the last messages bei88.2 s. Writing a bootloader message also fails due to
the lack of default fist; the device returns to the reference android.

There are root, SELinux Enforcing and both full partition hashes in the boot
`5956fb26-7284-47eb-b597-38062f300fcf` tested; Akku66 %, 27 °C, USB stores. [Evidence,
input assurance and limits](../reports/kernel-ack-erofs-huawei-device.json). Android
17 - APEX activation, Android ADB and interface are not yet reached.

The follow-up patch adjusts the existing API28 cgroup file: `schedtune` remains
included as an optional controller. On Huawei4.9 it can be further mounted; without
this controller, the establishment of the modern Cgroup2 process groups should
continue. No API level is re-declared for this. This subsequent revision needs a new
system image /device evidence.

[Patch027](../patches/legacy/027-processgroup-tolerate-absent-legacy-schedtune.patch)
is included as a single-line configuration change in the tested patch series. The
regular Android module build `cgroups_28.json` exists; the installed bytes contain
only the additional `Optional:true`. The first attempted second prebuilt with the same
installation path failed due to double make rules and is completely removed. There is
no additional override module. [Build/source
proof](../reports/kernel-ack-android-cgroups-preparation.json). The existing system
image and its copy on the phone do not yet contain this subsequent change. The next
step is the new image build, followed by a full staging check and a regular init start
again.

## New Android 17 system image with optional schedtune

The incremental GApps build after Patch027 exists (`systemimage`, `checkvintf`,
`apexd_host`, `secilc`), including host APEX verification and `apex_sepolicy_tests`.
The new raw EXT4 image has weiterhin3741319168Bytes, SHA256
`b8c67448b460539f607562270a0055e18ff55264bb5cb7aae37d108ecd870abb`. It is invariably
below `artifacts/android17-system-b8c67448b460/system.img`; the image tested so far is
secured separately as `artifacts/android17-system-48b331dd868e/system.img`. [Build and
Critical Files](../reports/kernel-ack-android-cgroups-image.json), [Complete static
GApps/APEX content verification](../reports/image-cgroups-gapps.json).

Direct reading with debugfs confirms the same init /Bootstrap-Linkerbytes as before.
The Cgroup28 file now has the tested hash `161b4354ba86…`; `build.prop` has the hash
`550da202d382…` through the new build. The ACK handoff additionally checks the Cgroup
file before handing over PID1 to Android. The unchanged older system image alone would
not pass this new test. The fallback partitions, UID - /Seccomp-, loop-RO, mount and
watchdog exams remain required. Build and content verification are not yet a new boat
proof.

### Cgroup fix on hardware: five Bootstrap APEXes activated

Candidate `9d4638328956…` (Build-ID `3123c2273473d97f205067bc2604287e7a192087`) exists
again alle22 Boot /MMU cases. In the ACK Boot `3c0fcee8-88d4-488c-8cf0-96553e75fce1`
are Live-Build-ID/DT, Root USB and all four image file hashes confirmed. Before the
regular PID1 handoff, both rollback partition hashes are tested. [Staging and
ACK-Lesetest](../reports/kernel-ack-android-cgroups-storage.json).

Android 17 again reaches the second init level with SELinux exams ( `permissive=0`).
This time the process group `/sys/fs/cgroup/system/uid_0/pid_419` is created;
`apexd-bootstrap` starts successfully. At Kernelzeit335.363337, it reports **
Activated5 packages**, then `OnBootstrap done` and Exitstatus0. Init then reads RC
files under `/apex/com.android.virt/etc/`. Both EXT4 and a standard EROFS APEX mount (
`loop2`, root NID39) are visible next to the Huawei VLE mounts. This occupies five
bootstrap activations, not a complete APEX - /Data-/Framework-Bereitschaft. [Separate
device test and recordings](../reports/kernel-ack-android-cgroups-device.json).

It is followed by service managers on `/dev/binder`, logd and repeated Lmkd launches
Exitstatus0. `prng_seeder`, on the other hand, fails with ENODEV when reading
`/dev/hw_random` and parks his thread. This is **not** equivalent to an uninitialized
kernel random generator: the ACK dmesg recorded before the handoff contains `random:
crng init done` bei4.465554 s. Under the returned Huawei kernel, `rng_available` are
empty and `rng_current=none`, although the Char device exists. Any HiSilicon RNG
driver or DT address is thus not yet proven as a Kirin980 source. A suitable
configuration of the Android service for kernel CSPRNG and an independent hardware
source are separate questions.

In parallel, the old Huawei RC files are still running: `oeminfo` waiting time
expires; later `mount_all` actions wait for or skip `driver` and `modem_fw`. The
missing default Fstab and the warning to `vndkcorevariant.libraries.txt` remain
visible. The latter is not proven here as a fatal break. Android ADB,
`sys.boot_completed`, writable Android 17 data and an Android interface are not
reached.

The phone returns to the root reference android without key intervention. Boot
`7baacf81-32b6-420c-9000-d7fefc8b4992`, both full partition hashes, SELinux Enforcing,
Akku65 %, 28 °C and USB stores are tested. The time fits zum180 -second return
watchdog after the hash checks. However, the actual reset line lies between the two
recordings; the concrete trigger is therefore a time and source inference, not an
immediately recorded Syscall proof.

Next, ACK needs its own critical init path. The pinned `LoadBootScripts` supports
`ro.boot.init_rc`: This allows regular system and system_ext-/Product-Definitionen to be
reloaded, while the still unported vendor /ODM device services can be specifically
integrated later. This adds to the selected order Display/ USB /essential hardware
first. For `prng_seeder`, an honest device configuration is to be tested; its CLI
allows an explicit `--source`, and `/dev/random` would wait for the initialized kernel
CSPRNG. That would not be a proven independent HWRNG source. No constant seed,
counterfeit HWRNG or switched off SELinux /BoringSSL check is provided. These
follow-up steps have not yet been completed as a device test.

## ACK-own core init and temporary RAM data

The next candidate bets `androidboot.init_rc` on
`/system/etc/init/hw/init.lya-ack.rc`. Entry into the system imports the regular
system main file and system- and system_ext-/Product-Dienste. The previously parsed vendor
/ODM-Dienstverzeichnisse is not imported; individual ported device services can be
explicitly added later. The inherited `/vendor/etc/init/hw/init.lya.rc` path is absent
on the unchanged vendor. The platform file is last imported, so `override` replaces
the normal PRNG service description.

`prng_seeder --source /dev/random` maintains the real Android conditioner and its
socket, but uses the blocking kernel CSPRNG. It neither simulates a HWRNG device nor
generates entropy from constants. The platform file consists of the existing
`host_init_verifier`; successful service operation can only be proven on hardware.

For this boot test `/data` ( maximal1GiB) and `/metadata` ( 64 MiB) are intended as
tmpfs and are relabeled. This is a temporary volatile boot state, **no proof of
permanent or encrypted Android data**. The old F2FS partition is retained with the
system image as read-only loop backing. No old Huawei `mount_all` action is needed for
these RAM directories. The tested system /Vendor-/ODM-Fstab is also in the image as
`/system/etc/fstab.lya`, so that `ReadDefaultFstab` finds the mounts actually used
even after the root change.

The system image `0a5e2165d425…` consists of build and static GApps /APEX check.
Both new RC files and the Fstab are read directly from the image and compared with
their source bytes. All seven boot-critical files are checked before the PID1 handoff.
[Image and sources](../reports/kernel-ack-android-core-image.json), [Static content
check](../reports/image-core-gapps.json). These reports do not yet prove a successful
core-init boot or Android USB /UI.

### Core entry selected on the device; two more starting brakes

The candidate `60fd9c01570e…`, Build-ID `d35ca49608041c8e627693dd083a8ec67a20dbfe`,
runs in the ACK boat `1f2d45af-0d35-4d20-8915-55a62e7b3ca5`. Live ID/DT and all seven
file hashes are confirmed. The recording shows immediately `Parsing file
/system/etc/init/hw/init.lya-ack.rc` at Kernelzeit280.989493. The intended system
and system_ext-/Product-Importe and the last platform import are loaded. Ueventd continues
to load device permissions; this is to be distinguished from the omitted vendor
/ODM-Serviceverzeichnissen.

Activate five Bootstrap APEXes again; PID428 ends bei296.451703 mit0.
`perform_apex_config` explicitly reports success and a `/linkerconfig` created with
the mounted APEX modules. After that, Aconfig’s early `mkdir /metadata/aconfig` fails
with EROFS: Our `on fs` mount is too late for that. Later, PHHs continues to run
synchronous `exec /system/bin/rw-system.sh` and tries to set thousands of already
imported read-only properties. The recording contains more als17500 display lines; the
`fs` stage with the RAM mounts is not yet positively occupied. Similarly, a
functioning PRNG socket is not proven; the new source alone is not a runtime test.
[Equipment document with unchanged test
bytes](../reports/kernel-ack-android-core-device.json).

The automatic restart is recorded as a transition in the follow-up video; the watchdog
request line itself is not readable by the property flood. Root android is confirmed
in boot `a9cb3bcf-d42b-42c8-a6ce-bfc1ca3b8c80` with enforcing and both full partition
hashes; Akku64 %, 29 °C, USB stores. The first camera shot is fully 180 s long, though
its parent wrapper mit143 ended. Before the second shot, missing cameras
and wrapper processes were explicitly checked.

The resulting status registers the metadata mount directly at the start before the
delayed imports, i.e. before the normal `early-init` actions.
[Patch028](../patches/legacy/028-treble-skip-legacy-fixups-for-ack-core.patch) ends
`rw-system.sh` only at the exact selected ACK core entry immediately; all other entry
paths retain the legacy pass. Three executed guard cases and both init files pass the
host check. [Scope and hashes](../reports/kernel-ack-android-core-v2-host.json). This
result must be rebuilt, staged and tested on the device. Permanent Android data,
Android USB and graphic Android output remain open.

The follow-up build is now successfully completed and statically tested with GApps:
Image `20baf6d8f4ac…` is separately below
`artifacts/android17-system-20baf6d8f4ac/system.img`. Both RC files and the patched
`rw-system.sh` are compared directly from this image with the source bytes. [V2 image
report with eight file hashes](../reports/kernel-ack-android-core-v2-image.json). The
ACK kernel is not yet repackaged for these new file hashes; the previously tested
image `0a5e2165d425…` is still on the phone. The V2 runtime corrections are built with
it, but not yet hardware tested.

## Metadata right of passage corrected before V2 device test

Examination of the actual Aconfig-RC shows `user system`. A metadata mount mit0700
would have denied the service the directory search even after the earlier mount. The
follower uses deshalb0755 for the Metadata parent folder; the Aconfig subdirectories
retain their separate root and system rights. This correction occurs before a ACK device
test of the V2 image. Die20baf6...file is transferred under reference android and
completely read back, but no V2 kernel was flashed for it.

The corrected image `8fe8dbe8fa2c…` is again build and static GApps- /APEX check.
Its eight critical files are read out directly; RC files and legacy guard match the
maintained sources. [Image and
sources](../reports/kernel-ack-android-core-v3-image.json), [Content
verification](../reports/image-core-v3-gapps.json). The handoff now also checks
`rw-system.sh` so that an older property loop does not accidentally start. The source
remains `/dev/random`; no Selinux /BoringSSL check or ADB authentication is turned
off.


## Core V3 reaches fs/post-fs; Security provider is missing

The V3 kernel `0eca2a6a84a8…` runs in the boat `eeafe18a-5d6d-4ee5-833f-37c316ee5474`;
Live build ID, DT and eight image file hashes are checked. Activate five Bootstrap
APEXes, the Bootstrap process ends mit0. At Kernelzeit301.802416, the own `fs` action
appears, after which Androids `post-fs` and `vdc checkpoint markBootAttempt`. The
previously dominant read-only property flood no longer appears in the tested
recordings. This is not yet a direct examination of the RAM data mount or the PRNG
socket. [Equipment report](../reports/kernel-ack-android-core-v3-device.json).

Later, Vold waits for `android.security.maintenance`; in parallel, Hwservicemanager
`android.hardware.keymaster@3.0::IKeymasterDevice/default` requests, whose service
description is missing in the core profile. The local Keystore2 source explains the
dependency: `KeystoreService::new_native_binder` connects the KeyMint
and keymaster provider before registering the maintenance service. `vdc keymaster
earlyBootEnded` in `post-fs-data` awaits this service. According to
`cp_markBootAttempt()`, the first checkpoint call itself does not require a keymaster;
from its starting image, no standstill must be derived exactly on this line.

Reference Android has returned automatically: Boot
`3cbdeda8-2c0e-45de-983f-429c56de9e10`, Root, Enforcing and both boot partition hashes
are checked. The videos umfassen120 und150 seconds; at the second, the parent
Wrapper143 reported, the recording assistant and the actual video duration still
confirm a complete recording. Android ADB and an Android interface are still open.


### Keymaster contract and targeted Android log output

The running reference uses `vendor.keymaster-3-0` and `teecd` with
`/dev/tc_ns_client`. Public `keystore.kirin980.so`, which is copied only by reading,
imports TEEC context, session and command calls and depends directly on
`libteec_vendor.so`. Their strings call the Teecd socket contract. This proves the
required interface chain; it is not a dynamic proof of a successful Secure World call
under ACK. [Source and Binary Hashes, Boundaries and Next
Exams](../reports/kernel-ack-keymaster-contract.json) Only re-importing the old
Keymaster-RC would not provide the missing TEE kernel driver. A software reference
implementation is not an equivalent replacement for hardware-protected keys.

The new user debug diagnosis status installed `init.lya-ack-bootlog.rc`. Exclusively
at the exact ACK core entry, `early-fs` starts a filtered Logcat reader for Keystore,
Vold and selected service entries. Main/System/Crash are written to `kmsg_debug` via
standard init output; the kernel log buffer is explicitly not read to prevent
feedback. The existing enforced `logpersist` context only receives Write/Getattr for
the debug descriptor inherited from Init, not Open permission. Service UID is `logd`,
group `log`; the normal service contexts of Keystore and Vold are preserved. The
logger is limited to Eng/Userdebug and is not started by the reference entry. Passes
the init syntax test. Image /Policy-Build and actual output on hardware are separate,
yet to be completed proofs.


The logging sequence build is successfully completed: Systemimage `bf7e8a2a4a4d…`,
GApps Content Review, `checkvintf` and `sepolicy_tests` pass. RC file and SystemExt
policy were read from the finished image; the RC matches the maintained source and the
tight debug FD rule is included. [V4 image
report](../reports/kernel-ack-android-core-v4-bootlog-image.json). This stand is not
transferred to the phone or hardware tested. The ACK handoff pins continue to dial V3;
before a V4 attempt, its file hashes must be re-recorded and the matching ACK image
built/tested.


## V4 -Device checking: Android logcat on the kernel display

The ACK candidate `3f66be4b8ec6…`, Build-ID
`0dc1bc24287603b5c265926826b83b74f3b33635`, runs in the boat
`5b7b8df6-d176-49f2-a303-57e0133fd10e`. Live ID/DT, unstained kernel, root USB and ten
file hashes over read-only UFS - /Loop-Mounts vote. In addition to the previous eight
files, Bootlog-RC and SystemExt-Policy are checked before the handoff. [Equipment
report](../reports/kernel-ack-android-core-v4-device.json)

At Kernelzeit288.160563, Logcat connects to Logd as UID1036 / GID1007 / PID549. The
display then contains the regular logcat format, including `E/hwservicemanager(539)`
with a Libvintf message. Access runs in the `logpersist` context. A TCGETS Ioctl is
rejected with `permissive=0`; the output still works. For this mere terminal query, no
additional Ioctl authorization is granted. Android again reaches fs/post-fs, later
Vold548 waits for `android.security.maintenance`, while Keymaster3 /default cannot be
started. Android ADB and UI remain open.

The main shot is completely 120 s long. The second recording is **cut**: the container
nennt150 s, but the last existing packages only reach etwa110.833 s, it is missing
`CAPTURED`, and the decoder reports premature EOF. The fast early keystore messages
are also in the recording gap. No complete recording is derived from the container
duration. The return route is directly checked independently: reference boat
`7b07bad4-30e1-4c1e-a417-951892aefded`, boat completion, root, enforcing and both full
boot partition hashes; Akku59 %, 28 °C, USB stores. The first Verifier reached Android
before `sys.boot_completed`; after its setting passed the re-examination.

### Recording independent of the tool waiting window

[phone_boot_capture.py](../scripts/phone_boot_capture.py) starts the appropriate
camera helper based on the file extension in a separate supervisor process: `.jpg` /
`.jpeg` creates a photo with the 180 frame-focus workaround; `.mkv` records a video.
The photo recording is additionally checked for decoding capability. `--seconds`
applies only to videos. PID and process start time allow for real on-going testing;
End and return value are recorded atomically. An existing recording path is not
overwritten. Example from the repository directory:

```sh
python3 scripts/phone_boot_capture.py start work/phone-boot.mkv --seconds 180
python3 scripts/phone_boot_capture.py status work/phone-boot.mkv
python3 scripts/phone_boot_capture.py start work/phone-photo.jpg
python3 scripts/phone_boot_capture.py status work/phone-photo.jpg
```

The echte180 s test under reference Android passes: Helferstatus0, `CAPTURED`, no
FFprobe errors and actually existing video packages up to 179.967 s. [Validation
report](../reports/kernel-ack-detached-camera-validation.json). This checks the normal
recording closure regardless of the calling tool; it is not an additional Android 17
boot. The next launch must cover the fast init /Keystore-Phase in a continuous shot.


## Regular ADB - APEX Prepared for Early Android Launch

The unchanged Android 17 source level already has `ro.boot.apex.early_adbd` in
`IsBootstrapApex()`. With the boot argument `androidboot.apex.early_adbd=1`, the
normal `com.android.adbd` is additionally selected for the bootstrap. This mode does
not decompress CAPEX; our hitherto compressed ADB package must therefore be present as
uncompressed APEX. A daemon fork is not required for this.

The debug product now dials `com.android.adbd.lya_early`, a `override_apex` of the
regular module with `compressible: false`. Manifest name, daemon, init service and
signing key remain regular. The Modulbuild passes Linkerconfig validation, Host APEX
Verifier and APEX SELinux verification. The unpacked daemonbytes match exactly with
the regular compiled APEX daemon. Payload AVB is additionally checked against the
expected public key. The package `472dfbc2c33a…` is archived separately. [Build and
signature proof](../reports/kernel-ack-android-early-adbd-apex.json).

This is still **not an Android ADB device test**. A new system image with the APEX is
not yet built, and the boot argument is not yet set in the kernel profile. For the
next coherent candidate, the normal provision of the already familiar public ADB key,
the release of the previous diagnostic gadget and the Android ConfigFS
/FunctionFS-Konfiguration. only after that image and matching kernel are repinned
together and checked. Early regular ADB access is intended to enable the further TEE -
/Keystore-Diagnose in the actual Android process; it does not solve the missing TEE
connection itself.


## V5: Standard ADB Key and Android ConfigFS

The debug product is now installed `init.lya-ack-usb.rc`. Only the explicit ACK core
entry with early ADB and debuggable starts its init action. After the regular ConfigFS
mount, it creates `g1`, configuration `b.1`, the FunctionFS function and the mount
`/dev/usb-ffs/adb`. The existing Android USB property actions start and then tie the
regular ADBD. The controller name is the one already checked on the device
`ff100000.dwc3`. Since `CONFIG_CMDLINE_FORCE=y` does not currently pass on the
firmware serial number, the USB description uses the diagnosis identifier
`LYA-ACK-ANDROID17` if `ro.serialno` is missing.

After unbind, stopped diagnosis ADBD and displayed FunctionFS, the handoff also
removes its ConfigFS link/function/gadget. Only Unbind would have continued to use the
global FunctionFS name `adb`. The release takes place after the existing return
watchdog is set; if there are errors, the handoff stops and waits for this return
route. The kernel profile activates the existing Android switch
`androidboot.apex.early_adbd=1`.

[prepare_ack_android_adb_key.py](../scripts/prepare_ack_android_adb_key.py)
exclusively adopts the already proven public ADB key from the hash-tested diagnostic
initramf. RSA - 2048 format and Montgomery values are rechecked; neither a new key is
generated nor a private host key is read. Example before the build, after
`stage_device.sh`:

```sh
python3 scripts/prepare_ack_android_adb_key.py --from-initramfs artifacts/ack-android-initramfs-3a918ad9f125/manifest.json
```

The output is only in the ignored Android work tree. The debug product uses
`PRODUCT_ADB_KEYS` if this local file exists; Root symlink and key path are thus
regular Android mechanisms. Fresh checkouts can be built without this local key; an
earlier authenticated access is not provided by itself.
[Provenienz](../reports/kernel-ack-android-adb-key.json).

### Before the flash detected staging obsolescence

The first V5 content review found the old USB -RC in the image `049c1493155e…` despite
a successful build. The old staging copy with `cp -a` had taken over a content-changed
file with a timestamp before the prebuilt output already produced; Ninja therefore did
not recognize her as a new one. This intermediate status was not flashed. Staging now
replaces modified files atomically with a fresh timestamp, preserves unchanged files
and does not remove locally generated files. A re-staging run changes zero files and
gets the local ADB key.

The corrected V5 image `44bd9a52d724…` passes build, VINTF - /SELinux- and static
GApps check. Thirteen critical files were read directly; all RC files match the
sources, `/adb_keys` leads to the same trusted public key, and `ro.adb.secure=1`
remains active. The ADB - APEX is uncompressed, its AVB signature is true, and the
daemonbytes correspond to the regular compiled Android ADBD. The content reviewer
cannot fully examine the AVF - APEX not required for this early start as EXT4; no AVF
proof of function is derived from this. [Image with
borders](../reports/kernel-ack-android-core-v5-image.json), [Static
test](../reports/image-core-v5-early-adb-gapps.json). The matching kernel and the
Android ADB device test are still pending.


### V5 -Device receipt: six bootstrap APEXes, ADB configuration loaded

The candidate `472b3016cdc3…`, Build-ID `82e4206ad00f858c9803b760c5a5194cb185a538`,
runs in the ACK boat `6d14e576-0d3d-465d-b455-be09e10d998c`. Live ID/DT, unstained
kernel, root diagnosis USB and thirteen read-out file hashes are correct. The live
command line contains the early ADB boat argument exactly once. At
Kernelzeit289.013143, the handoff reports full gadget release. This is followed by
real first Android init stage, root change and vendor/ ODM mounts.

The main shot shows six activated Bootstrap APEXes and Status0 of PID449, then
`Parsing file /apex/com.android.adbd/etc/init.rc`. The new early ADB packet path is
thus achieved on hardware. Init again reaches fs/post-fs and starts bei353.073065 `vdc
keymaster earlyBootEnded` as exec PID613. The later maintenance and keymaster Waiting Point
remains. The USB observer does not receive an Android ADB connection in his
observation window. Neither an executed USB setup block nor a bound Android ADBD have
been positively proven so far. [V5 instrument
report](../reports/kernel-ack-android-core-v5-device.json)

Both independently supervised recordings are complete: actual packets bis179.967 s
beziehungsweise149.967 s, Helferstatus0 and no FFprobe errors. reference android has
automatically returned; Boot `cbaea7c2-e426-48ae-86cd-ea63216b06d8`, Boot Delay, Root,
Enforcing and both boot partition hashes are tested. Akku57 %, 27 °C, USB stores.

The init source limits a possible start order error: `init.cpp` ranks `late-init`
before `queue_property_triggers`; `late-init` Lists the file system and data events.
The initial property actions can thus wait behind `post-fs-data`, which blocks here on
Keystore. Our previous USB setup relies solely on such property actions for start-up
and retention. This is a well-founded explanation to be verified, not proof of the
sole USB cause of error. The following candidate should therefore execute Start,
FunctionFS Ready Wait and UDC binding directly in the early init action block and log
the achieved steps as text.


The follower starts the regular APEX - ADBD explicitly in its own early init action
block, waits for its normal FunctionFS-ready signal and then binds `g1` directly.
Entry with Property Values, Start, FunctionFS Readiness and Binding will receive text
messages. The block remains tied to its own core entry and debuggable; the early ADB
boot switch remains active in the kernel profile. Authentication, daemoncode and
SELinux service contexts are not changed. Passes the syntax test. [Sources and Exact
Limitations](../reports/kernel-ack-android-early-usb-ordering.json). This result is
not yet built in the image or tested on the device; the actual tested V5 image is
still stored as a test file on the phone.


### V6 Prepared for instrument test

The new system image `2f69ba346cb1…` contains the direct early USB sequence. The
Bootlog service now starts before waiting for FunctionFS, so that a missing ADB launch
can also be examined on the display. Pass syntax checking, image content checking and
the static GApps checks. Thirteen runtime files are re-pinned; the public ADB key and
regular authentication are retained. The image is on the phone as a fully read back
test file; the original system partition was not described.

The kernel `c0cd687bc8ab…`, Build-ID `1c8b12af0dbfac69f274049078648bec5dd074d0`,
passes the MMU, page table and checkpoint checks. 227 Entries are frozen before the
attempt. These are proofs of preparation; Android ADB and the interface are therefore
still not confirmed on hardware. [V6
image](../reports/kernel-ack-android-core-v6-image.json), [Syntax and
order](../reports/kernel-ack-android-core-v6-host.json),
[Transfers](../reports/kernel-ack-android-core-v6-storage.json).


### V6: regular Android 17 - USB ADB confirmed on hardware

The kernel `c0cd687bc8ab…` starts in the boat `6aced4f0-8e85-475f-9805-6dce8ed2f1a4`
first the tested diagnostic access; Live build ID, device tree and all thirteen file
hashes are correct. Subsequently, real Android init takes over as PID1. The direct
early USB block brings the regular APEX - ADBD online: the host recognizes
`LYA-ACK-ANDROID17`, SDK 37 and the same ACK boot. The shell runs as UID 2000 in the
normal SELinux context, SELinux remains enforcing. The log occupies the loading of
`/adb_keys`; `ro.adb.secure=1` remains set. This is the first time the normal Android
USB access has been confirmed.

The new live diagnosis actually shows `/data` as 1 -GiB-Tmpfs and `prng_seeder` in the
normal service context in the list loop. Keystore2 ask `TRUSTED_ENVIRONMENT` and wait
for `android.hardware.keymaster@3.0::IKeymasterDevice/default`; Vold is waiting in
parallel for `android.security.maintenance`. The previously sourced Keymaster wait
path is now occupied by Android Logcat. In addition, `lmkd` repeatedly ends with a
lack of PSI support; `/proc/pressure/memory` is missing and the built kernel has
`CONFIG_PSI=n`. The next small kernel revision is supposed to activate PSI; this does not
fix the still necessary Huawei- TEE and keymaster connection.

`apexd.status`,  UDC -Sysfs and protected process stacks are partially unreadable for
the normal shell. Empty values of these queries are not counted as missing services.
Android interface, SurfaceFlinger, boot closure and persistent encrypted data are
still unconfirmed. The successful USB change is a milestone, not a release as usable
Android. [V6 instrument report](../reports/kernel-ack-android-core-v6-device.json).

The full camera footage ranges with actual video packages bis179.967 s und149.967 s;
both helpers end with Status0. The automatic restart is confirmed in the reference
boot `e321366f-b013-420b-9c13-1560bc97eb14`: boot termination, root, enforcing and
both boot partition hashes are correct; Akku57 %, 27 °C, USB stores. Sources and
protocols of the V6 attempt are backed up with their own evidence manifesto.


### Follow-up candidate: PSI for Android's memory manager

The Android profile now sets `CONFIG_PSI=y` and leaves
`CONFIG_PSI_DEFAULT_DISABLED=n`. The actual embedded kernel configuration contains
both values. The new building `61642fa6a4c4…` consists of the complete build, the MMU
emulation matrix as well as page table and checkpoint exams and is packed as a
separate candidate. It has not yet been started on the phone; the fixation of the lmkd
aborts therefore remains to be confirmed in the next device test. The proven V6 - USB
document is preserved separately. [Preparation and
boundaries](../reports/kernel-ack-android-psi-preparation.json).


### CFC Board Supply and PSI on Hardware

The separate profile `lya_tc_cfc_board` starts as core elimination `fc924a334420…`,
build ID `edfefd7cfe1032e23fa799131e6b5e7ae769212b`, in boot
`009d4e20-f685-4778-bf5f-3a0ae3006269`. Live device tree and build ID agree; the
kernel remains untainted. The CFC provider confirms ID19 - Stufe3 with prior Feld0 and
successfully prepared AT- /APB-Clocks. No trace is started nor a TEE registration is
executed.

USB ADB, read-only UFS - /Android file checks and the DRM demo exist in the same
boat. A targeted camera shot shows the color stripes and the white test field; five
frames presented and Exit0 are in the demo log. The voltage requirement interrupts
USB, UFS and the existing display pipeline in this attempt does not. This occupies no
suspension, temperature or charging operation of the new kernel.

After fully verified reference flash, Android 17 init takes over in the continuing ACK
- RAM kernel. Regularly authenticated USB ADB reports SDK 37, PID1 `init`, UID 2000,
same boat and SELinux Enforcing. `lmkd` now logs `Using psi monitors for memory
pressure detection` and initializes two reaper threads; two observations show the same
ongoing process. The PSI-related abortions of the V6 status have been corrected in
this observation window. `/proc/pressure/memory` and `cpu` remain locked to the normal
shell; this is not considered a lack of kernel support.

Keystore2 continues to wait for Huawei- Keymaster3, Vold on
`android.security.maintenance`. Android interface, SurfaceFlinger and full boot
closure are still open. The clock supply is a step towards the actual TrustedCore
porting, not a substitute for it. [Mechanical
findings](../reports/kernel-ack-trustedcore-cfc-board-device.json).

The automatic return route ends in the reference boot
`a1085949-e0e8-4d5a-abec-c37054be2a00`: Android boot termination, root, enforcing and
both full boot partition hashes agree. USB store is confirmed, Akku54 %, 27 °C. All
three camera helpers end with Status0; the Android recording contains actual video
packages bis179.967 s. [Evidence
inventory](../reports/kernel-ack-trustedcore-cfc-board-device-evidence.json).

### TrustedCore: composite registration process

The new start controller connects bootstrap metadata, CPU0 - SMC call, cache syncing
and the subsequent CFC binding. Defective ring sides are erased and released before
the transfer; after the transfer they remain reserved. Failed published attempts also
block other controllers. Private root data is deleted in the event of errors.

The full ACK build and the native link /CFI and Shadow Call Stack check exist. The host
tests check the composite success path, 18 error cases and four invalid calls with
synthetic firmware responses. Real client markers and rules are still missing: the
real starting path would break before any allocation and firmware call. No new kernel
was flashed for this test. The reference is still fully started and charges via USB;
most recently 53 % battery at 26 °C.

This is a tested transportation preparation, not yet a working TEE and keymaster drivers or Android boot termination under ACK. [Host
tests](../reports/kernel-ack-trustedcore-startup-tests.json), [nativer
Build](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: session crypto on current kernel API

The AES - 256 - CBC codec with Huawei's IV-on-end format and CMS replenishment is
ported. 2.048 direct comparisons with the original functions, 8.512 padding
comparisons, two public AES vector cases and error cases exist under
ASan/UBSan/LeakSanitizer. The native kernel uses only synchronous Skcipher calls,
waits for the random generator and deletes its private working copies. It copies
results into the target buffer only after successful completion. These functions may
be sleeping and may not be called under ring /Trace-Spinlocks.

The full ACK build and the link /CFI and Shadow Call Stack check exist with actually
integrated AES - /CBC-/Skcipher-Funktionen. There was no flash and no firmware
communication. The host uses OpenSSL as a AES primitive; this is not a runtime
document of the kernel crypto backend on the phone. Session headers, challenge
/token check, client markers and full authenticated transport remain open. [Crypto
tests](../reports/kernel-ack-trustedcore-crypto-tests.json).

### TrustedCore: Encrypted session parameters

The codec for GET_SESSION_SECURE_PARAMS and the later encrypted OpenSession parameters
are integrated. Per session, he holds Challenge, Scrambler and Key in his own private
state. Only a fully confirmed CFC active bootstrap may decrypt a response. The
original checks of Magic, Payload Length and CRC are done before keys are taken over.
Erroneous responses delete and lock the state.

64 OpenSession parameters match byte accurately with the original generator; all 672
individual bit changes of the 84 byte response dataset are accepted or discarded as
assumed by Huawei’s header checker. Seven error cases including zero challenge and
unchanged output for random errors exist under ASan/UBSan/LeakSanitizer. The full ACK
build and the native link /CFI and Shadow Call Stack check exist.

The firmware response does not contain a challenge echo. CRC and format checking do
not replace authentication or assignment to the actual firmware command. Mailbox,
command transfer, real client markers and token integration remain open. No image was
flashed and no session opened on the phone. [Session
tests](../reports/kernel-ack-trustedcore-session-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: Mailbox storage and registration format

The native owner for a contiguous 4 MiB pool and a separate registration page is
involved. The full ARM64 build and the link /protection check exist; the finished image
contains the order 10 allocation. Pool and bootstrap state must fit for preparation. A
deleted release is possible before publication, after which the pool and descriptor
remain reserved until restart. Sub-allocations are only allowed after confirmed
registration. Identifiers and pool binding prevent obsolete or third-party releases;
still buffers used by the firmware remain locked.

16 Check byte-accurate original comparisons UUID, operation and registration command
with different upper address halves. 4.096 Mixed storage operations, full occupancy
with 1.024 pages and six native share /error cases exist under
ASan/UBSan/LeakSanitizer. The host simulates allocation and physical mapping. Neither
actual 4 MiB allocation nor registration on the phone were detected; no image was
flashed.

It still lacks the composite dispatcher that connects cache ownership, power supply,
authenticated ring commands and associated responses. The mailbox helpers themselves
do not send a firmware command.
[Mailboxtests](../reports/kernel-ack-trustedcore-mailbox-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: composite command dispatcher

The dispatcher connects the actual ring, SMC and SECS components. It handles SMC
-Preemption, Notification/ SCHEDTO, PENDING with resumption of the reserved slot,
PENDING2 with agent and terminal SS- /MT-Antworten. A separate examination validates
each response before the treatment as a conclusion. The new terminal ring release only
accepts the unchanged, previously copied SS /MT-Antwort; it cannot cancel a still
running command.

Nine complete transport paths and 18 error paths exist with the four production
components under ASan/UBSan/LeakSanitizer. The original ring comparisons and parallel
concentricities exist again. At unclear SMC output, ring and confirmed current
reference remain; Post-publication errors do not allow reuse. This deliberately
deviates from Huawei’s speculative troubleshooting. The full ACK build and the native
link /CFI-/ shadow-calling stack check pass with actual references to the four
building blocks.

The host counterparts for firmware, power, cache, identity and agents are synthetic.
Real notification and agent paths, cache ownership and session verification still need
to be tied up; there is no activating initcall and no production stub for
authentication. No image was flashed and no firmware communication on the phone
triggered. [Dispatcher-Test](../reports/kernel-ack-trustedcore-dispatch-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: Notification Format and Measured IRQ Assignment

The 4 KiB notification page is ported with the original ARM64 layout: 56 byte entries,
72 usable spaces and a metadata entry. Timers/ RTC have fixed seats; Wakeup and Shadow
/FIQ-Meldungen use the general search. The barriers and receipt of the filed bit match
the original reader. A private copy will be preserved until treatment. Unknown missed
bits are not discarded as done; after errors, published pages and untreated private
data remain reserved.

16 Registrations, 280 Original comparisons of entries including common page changes as
well as timer, missed and possession errors exist under ASan/UBSan/LeakSanitizer. The
full ACK build and the link /protection check exist. The finished ARM64 image contains
the barriers and the atomic exclusive load/store path for the missed mask.

The stored public device tree is called SPI344, level-high. The running reference is
confirmed independently `tc_ns_client` to GICv3 - INTID376, Linux- IRQ142. Boat
termination and reference kernel are checked in the unchanged boat
`a1085949-e0e8-4d5a-abec-c37054be2a00`. Only the public IRQ table was read; neither
IRQ nor firmware were activated by the new code. Native IRQ and wake-up lists and Shadow-
and timer treatment are still missing. The Dispatcher Agreement now explicitly prohibits
global blocks over waiting or agent paths that would block required notification
workers. [Notification comparison and IRQ
evidence](../reports/kernel-ack-trustedcore-notify-tests.json)

### TrustedCore: native Wecklisten

The new owner uses native Linux Waitqueues and Atomics for up to 19 active caller IDs.
Registration takes place prior to the publication of the command and remains valid for
PENDING. early wake-up messages are stored; Shadow-Exit is not overwritten by a later
normal message. Old handles, duplicate IDs and log-out during the wait will be
rejected. In the event of a transport error, all sleepers are woken up with `-EIO` and
the owners are locked until restart. Unsubscribe remains a conclusion to be proven by
the caller, not a cancellation of a still active Secure World command.

59 Original semantic comparisons, 512 parallel waiting and wake-up cycles with eight threads
and eight simultaneously waiting poison receivers exist under
ASan/UBSan/LeakSanitizer. The host models Waitqueues and Spinlocks with pthread
primitives. The full ACK build and link /protection check confirm the actual Linux
waitqueue, scheduler and wakeup calls in the ARM64 image. This is still not a term
document on the phone.

There is no activating initcall.  IRQ Worker, notification routing and dispatcher
connection are still missing; the new implementation has not changed firmware or phone
status. [Wake-up list check](../reports/kernel-ack-trustedcore-wait-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: native IRQ worker and notification routing

Readers and wake-up lists are connected to a native router. He covers timers/ RTC,
caller wakeup, shadow exit, shadow /FIQ requests and missed broadcasts. Missing
callers after the command has already been completed are tolerated as in the original.
A missed FIQ event is expressly passed as a broadcast without a known TCB; no firmware
target value is derived from the missing context. Shadow callbacks must line up
independent work and not wait for this notification worker.

A dedicated CPU0 thread processes a maximum of 128 general events per pass. The hard
IRQ trader merely ranks labor. The separate activation checks the measured GICv3 -
SPI344 / INTID376, level-high, and requires a previously actually confirmed page
registration. `IRQF_NO_AUTOEN` keeps the IRQ until the finished setup and affinity is
switched off. Error disable IRQ, lock notification and wait owners and record private
events and possibly further used pages.

The host model runs the four actual production sources. Eight activation checks, all
routing types, 141 events over limited runs and six error paths pass under
ASan/UBSan/LeakSanitizer. The full ACK build and link /CFI and Shadow Call Stack check
confirm the native Kthread, IRQ, Reader and Wakeup calls in the ARM64 image.

Neither firmware nor real IRQs were activated. There is no activating initcall or
automatic probe path. The actual cache, timer /Shadow- and transport fault callbacks
as well as the calling bootstrap remain connected; Hardware delivery and session
opening are still not proven.
[IRQ-/Router-Test](../reports/kernel-ack-trustedcore-notify-worker-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: special raw shadow launch

The original driver uses its own SMC entry for `shadow_thread_fn`: the communicated
target TCB is already in `x4` on the first `START_SHADOW`. However, the general
`smp_smc_send` does not set this register for the same operation. The new helper
`lya_tc_smc_shadow_start` expressly maps the raw path, while the existing general call
contract is preserved. Both use the same limited preemption and error engine.

96 Register and resumption combinations matches the initializations and preemption
assignments of the original thread function. Four error and two invalid entry paths
exist under sanitizers. The comparison performs these source fragments with synthetic
responses, not the entire original shadow thread function. The existing SMC, bootstrap
and dispatcher regressions exist again. Full ARM64 build and link /protection check
confirm the new entry.

An uninterrupted exit only ends this helper. Power supply, idle and sample loops,
agents and the asynchronous shadow /FIQ-Lebenszyklus remain open. Neither firmware nor
phone status has been changed. [Raw-Shadow
Comparison](../reports/kernel-ack-trustedcore-shadow-start-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: shadow and FIQ lifecycle and CPU0 jobs

The Shadow state machine combines the raw entry with SECS power ownership, SMC
prevention, idle waiting, probation and agent responses. She keeps the power reference
over Preemption and Agent responses and delivers it before waiting. Nach101 Idle
timeouts follow `PROBE_ALIVE`; an actual preemption resets the idle counter. Normal
idle and agent resumes use as in the original zero TA/target. The new Preemption
counter is exclusively private kernel state and does not change any firmware wire
structure.

The native queue generates independent CPU0 threads with actual task PIDs. It
initializes owner and waiting assignment before the first awakening and does not block
the notification worker on the Secure World conclusion. Successful private jobs are
deleted, failed states remain until the restart. Agent buffers and enrolled receipts
shall remain part of their registration log; Job completion does not authorize any
release of these potentially still used memory areas.

Seven life cycle paths, nine error paths, three native job sequences and five queue
and initialisation blocks exist under ASan/UBSan/LeakSanitizer. Existing SMC,
bootstrap, dispatcher and wake-up regressions exist again. Fuller ACK build and native
link /CFI and Shadow Call Stack check confirm the actual embedded SMC, stream, ring,
waitqueue and kthread calls.

Firmware, agents, tasks and timeouts are synthetic in the host model. Real cache
/Agent-/Fault-Callbacks and the calling bootstrap remain open. A FIQ broadcast without
a known TCB is explicitly rejected before execution; its actual firmware contract has
not been clarified. There is no automatic activation and no hardware proof of Shadow
execution under ACK.
[Shadow-/FIQ-Test](../reports/kernel-ack-trustedcore-shadow-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: agent service with mailbox ownership and native wait queues

The agent connection manages registration, request, response and unsubscription via
the existing mailbox. Secure World requests are serialized per agent, while the agent
daemon can respond independently. A private ongoing order prevents old or duplicate
responses. Owner and authorization checks are mandatory callbacks; there is no
automatically activated user access.

32 Registration and deregistration packages matches the extracted allocation blocks of the Huawei
original. 64 sequential and 64 parallel requests from eight callers, two reversals
before handover and three error paths exist under ASan/UBSan/LeakSanitizer. Host
queues and counterparts are models; this is not proof of a firmware call or a running
teecd.

Known errors can be withdrawn before memory transfer. Thereafter, buffers remain
blocked if the output is unclear. Confirmed log-out only removes firmware ownership;
existing user images must remain protected. ioctl/mmap, real file /Credential-Policy,
daemon restart and file system /RPMB-Dienste are not yet integrated. The service is
not automatically activated on the device. [Agent
examination](../reports/kernel-ack-trustedcore-agent-tests.json)

Pass the full ACK build and native exam: Agent functions are within the intended CFC
code range, use Linux queues and the mailbox driver calls; CFI and Shadow Call Stack
are detected in the generated code. Marker and rule regions remains empty, activation is
omitted. [Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: Token counters linked to the actual ring tested

The new session port extends the received CRC primitives with counters,
synchronization flags and the original exceptions for global/agent commands. It checks
the predefined file-/Sitzungs- and UUID and token buffer allocation, but still requires
authorized, pinned and serialized per session owners from the calling transport. There
is no conversion of a response address into a kernel pointer and no automatic session
setup.

The comparison with the full original auxiliary functions consists in 1.024 command
cases, 3.814 counter /synchronization cases and 12.936 bit errors. With the actual
ported ring, there are additional 38 orders and 38 resumptions across all 19 ring
places, respectively for PENDING and PENDING2. This checks the order of ring space
number, token increase, CRC and operation /PID-Scrambling in the joint host run.

The port explicitly rejects missing session data and invalid synchronization flags.
Already synchronized tokens are considered a success; Huawei’s help function returned
an error ignored by the caller. Existing CRC - /Dispatcher-Regressionen, sanitizer,
full ACK build and native link /hardening check exist. The phone has not been
changed. User token copies, session registry, real cache and transport ownership and CFC
client markers are still missing; the verification does not prove any TEE device
function. [Token/command
verification](../reports/kernel-ack-trustedcore-command-auth-tests.json),
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### TrustedCore: Session Owners for Token Handovers and Pending

The token owner connects the prepared command /counter checks to the client
/mailbox handoffs., disconnects the private 42 byte token from the 24 byte client
format, binds file, UUID and session, and holds the order over PENDING. After return,
the mailbox and private client half are deleted in the original order; Resumption only
imports the client half. Only demonstrably unpublished preparation is reversible.
Errors after publication block the owner and notify the transport outside the Mutex;
pinned buffers must not be released.

In addition to `kernel_api`, the original code also copies the neighboring
`login_setup` into the token buffer. The port uses two explicit kernel values for
this. 288 Handovers and 96 pending resumes are consistent with the four full Huawei
token auxiliary functions. 13 Lock /rollback checks and four error notifications
exist under ASan/UBSan/LeakSanitizer. The counterparts are synthetic; Authorization,
real user copy /ioctl-Wrapper, session registry and cache and slot ownership of the transport
are still to be connected. [Token handover
verification](../reports/kernel-ack-trustedcore-token-tests.json).

The full ACK build and the native link /hardening check exist. Token functions are
in the CFC code range; real mutex and auth calls, callback CFI and shadow call stack
are proven in the generated ARM64 code. There is still no automatic device activation
and no TEE boat receipt.
[Kernelbuild](../reports/kernel-ack-trustedcore-bootstrap-build.json).

### Separate Software KeyMint Attempt for Next Android Launch

AOSP’s C++ reference service is built as its own System Ext test service for ARM64. He
explicitly uses KeyMint v4 with `SecurityLevel::SOFTWARE`, RKP3, SharedSecret1 and
SecureClock1. The entry remains except for three exact boot /userdebug checks and a
software test message on the original. The regular LYA products do not select these
modules. The test manifest belongs exclusively in a separate ACK image with volatile
tmpfs data, so Keystore2 s AIDL default selection does not change the vendor route in
the normal product.

The existing service manager also searches the framework manifest; Keystore2 accepts a
real AIDL - v4 implementation. This justifies the start test, but does not prove
actual binder registration or Vold progress. Hardware-protected keys and the Huawei
TEE port remain independent tasks. A visible Android interface remains unchanged the
first goal.

Modulbuild, Init- /VINTF check and Neverallows exist. The full generic policy tests
report PHH - /legacy violations. The same diagnoses and frequencies are created with the
System Ext policy files from the unchanged previous image and identical other inputs;
the new domain does not add any. The complete policy tests are therefore explicitly
considered to have failed. A separate image with a complete library and linker check
as well as the hardware test is still pending. The phone remains in the reference boat
`a1085949-e0e8-4d5a-abec-c37054be2a00`, continuing to bootcomplete and charging at USB
(52 percent, 22 °C at this check).
[Profil](../device/huawei/lya/ack/keymint-test/README.md), [Build and
Boundaries](../reports/kernel-ack-keymint-software-test-build.json).

### Software KeyMint: first separate image and device test

The separate image `5440dadf59ca…` is based on the unchanged V6 image. Service and
three additional libraries pass the static icon/version check against 29 libraries
from system and runtime APEX. EXT4, file modes, stored labels and all previous handoff
hashes except the explicitly new System Ext CIL have been tested. A label class chosen
when assembling proved to be wrong in the device test: The context file requires
`file_contexts_file`, not `sepolicy_file`. The host readback check confirmed the
actually written bytes and labels, but not yet their semantic suitability for Vold.

The isolated kernel `60564642a0ae…`, Build-ID
`0244c91e58f719fc9b3c79e5dd2f7abdb2c8910b`, receives only the explicit test boot
parameter and a supervisor with the new CIL check value. The existing display
/USB-/UFS-Basis and DT are retained. 22 MMU - /error cases, identity
and kernel images and checkpoint placement exist. In CPIO, only `sbin/lya-usb-init`
changes; public ADB keys, socket filters, first-stage bridge and 180 second return
watchdog remain the same.

In the boot `e77337d6-24cf-4df0-84b5-0c224942a894`, live build ID and DT vote; Root
USB and read-only UFS and loop inspection confirm all old and new image file checksums.
Before Android PID1, the reference kernel is completely written back, cursed and read
back including the unchanged recovery ramdisk.

Android 17 launches regular authenticated USB ADB as UID 2000 with SDK 37, PID1
`init` and SELinux Enforcing. The software KeyMint service runs in its own domain,
registers four binder interfaces and can be found directly as a AIDL default.
Keystore2 logs the connection to Version400. This is not a hardware-protected
implementation or verification of generated keys.

Subsequently, Keystore2 optionally requires STRONGBOX. The compatibility layer
initializes all old keymaster providers and blocks the old Huawei Keymaster3 /default.
As a result, Maintenance still does not register; Vold is waiting and SurfaceFlinger
is not starting yet. Logcat and the local source point prove this history, not just a
binder declaration. The context file label correction and the optional provider path
are the next targeted changes; StrongBox is not to be replaced by fake hardware.

The return watchdog returns to reference without user intervention: Boot
`466bb3eb-3b65-4e58-b136-0f2592820bb9`, boot completion and root confirmed, kernel and
Ramdisk total hashes unchanged. The phone charges at 52 percent and 26 °C. the image
and kernel of this experiment remain unchanged; Sources and running logs are pinned in
the device report. [Image](../reports/kernel-ack-keymint-software-test-image.json),
[Kernels](../reports/kernel-ack-keymint-test-preparation.json), [Equipment and
boundaries](../reports/kernel-ack-keymint-test-device.json).

### Optional StrongBox lookup and semantic file label checking

The pinned patch `patches/ack-keymint-test/series.json` changes the actual
`libkm_compat` function `getDevice`: An optional StrongBox query no longer initializes
the independent default /TEE-Anbieter. manifest's keymaster v4 query also captures
v4.1. Without a declared `strongbox` instance, the path returns with unavailable. If
there is an instance, only this is opened and its reported security level is checked;
another level is rejected. The existing default /TEE-Initialisierung is retained. No
software instance is output as StrongBox.

In the host model, there are seven cases in which the function is changed: missing
manifest offer, missing manager, manifest error, existing instance including cache,
missing service, wrong security level and the previous TEE path. The actual ARM64
build of `libkm_compat.so` exists; ELF architecture and new diagnostic sequence are
tested in the built library artifact. That doesn’t prove any further Android boot
progress on the phone.

The image building now additionally examines its label proposals with AOSPs `checkfc`
against the built platform and system-Ext file contexts. This found in addition to the
already observed context file also the correct generic `system_file` label for
System-Ext- CIL and its mappinghash. The context file itself uses
`file_contexts_file`. Exit2 of `checkfc -t` exclusively means that other regex rules
outside the ten image changes tested have no test cases; wrong types or failed lookups
lead to Exit1 and are rejected. The examination is not conducted as full coverage of
all rules.

The separate second image `0b3f8c956e04…` contains the corrected real compatibility
library and labels. Five newly introduced ELF files consist of symbol
/version checks over 41 resolved libraries. For ELF, its own transitive group is
used so that an independent v4 - /v5-Bibliothek does not hide missing symbols of
another group. EXT4, pass byte readback checks, file modes and labels. All ten changed
paths are in accordance with the compiled context rules.

This image is not yet tested on the device. In the secured first run, there is also a
`find` denial of Keystore for the AIDL ShareSecret service; the corresponding client
rights are still to be checked against the SecureClock and SharedSecret call path before
the next start test. The phone remains in the previously confirmed reference boat; an
Android boot termination is not claimed.

```sh
bash scripts/build_ack_keymint_optional_provider.sh
python3 scripts/verify_ack_keymint_optional_provider.py
python3 scripts/prepare_ack_keymint_test_image.py \
  --work-dir work/keymint-software-test/image-v2 \
  --report reports/kernel-ack-keymint-software-test-v2-image.json \
  --optional-provider-fix
```

[provider check and ARM64 build](../reports/kernel-ack-keymint-optional-provider-build.json),
[Second Image and Boundaries](../reports/kernel-ack-keymint-software-test-v2-image.json).

### V3: Maintenance and Volds Early Boot Call Confirmed on Hardware

The separate user debug test policy allows Keystore only to find the two AIDL service
classes SecureClock and SharedSecret in addition. The component build including
neverallows and the comparison against the existing generic policy diagnoses exist.
The third image `0c4438d18a7e…` contains this policy, the corrected file labels and
the optional StrongBox lookup. Its kernel `e49924f491c9…` consists of all 22 MMU
launch cases.

Boot `a62496e0-4c14-4181-88a5-6d1fc13a2caa` confirms live build ID and DT, root USB
and all 22 tested image files via read-only UFS - /Loop- mounts. Before the PID1
handover, Reference Kernel and Recovery Ramdisk are fully read back. Android 17 then
starts as regular PID1 with authenticated USB ADB, SDK 37, Shell- UID 2000 and
SELinux Enforcing.

Now `android.security.maintenance` is actually registered. Keystore skips the
undeclared StrongBox provider without a default keymaster lookup, and Vold’s call
`earlyBootEnded` comes back successfully. This fixes the previously measured blockade;
the software implementation still does not provide hardware-protected key memory.

After that, APEXd unpacked further compressed APEX packets. Two measurement points
show progressive reading counters (Loop0: 322972 → 376844 sectors) and increasing
tmpfs occupancy (149 → 280 MiB of 1024 MiB). The camera still shows Kernelzeit413
seconds the processing of `com.android.mediaprovider.capex`. The fixed 180-second
return watchdog ends this attempt before the APEX activation is completed. This
occupies progress within this time window, not a complete APEX function or sole
remaining cause of error. SurfaceFlinger, Zygote and Android interface are still not
launched.

Without user intervention, the phone returns to the reference boat
`1cee5280-c379-49de-a517-a99835376280`. Boat completion, root, enforcing, full kernel
/ramdisk checksums and charging at 53 percent/26 °C are confirmed. The following
attempt requires a separately tested longer time window before additional graphics
blockers can be assessed.

[V3-Image](../reports/kernel-ack-keymint-software-test-v3-image.json),
[V3-Policybuild](../reports/kernel-ack-keymint-software-test-v3-build.json),
[Hardware vouchers and limits](../reports/kernel-ack-keymint-test-v3-device.json).

### V4: APEX, Classpath and ART boat beyond previous checkpoint

The separate kernel `58625dd62f11…` contains the unchanged V3 system image and a fixed
600 second return watchdog. Eight tests of the actual watchdog-main function as well
as all 22 MMU launch cases pass. Boot `1ebb4b35-6949-4481-99f5-c4cc468c805a` again
confirms Live Build ID, DT, Root USB and all 22 tested image files. Before the
handoff, reference kernel and recovery ramdisk are completely read back.

Regular Android 17 - ADB initially runs as UID 2000 under Enforcing; Maintenance is
registered. The camera shows later `cryptfs init_user0` and `derive_classpath` with
Status0 as well as `art_boot` with Status0. Subsequently, Init `odsign` starts as
PID929. This expiry is behind the previous APEX activation limit. A successful
completion of `odsign`, Zygote, SurfaceFlinger or Android is thus not proven.

An early `adb root` attempt here interferes with the further USB observation. The
lineage extension of `adbd` initially queries `adbroot_service`; this service belongs
to the not-yet-launched class `main`. In recording, `adbd` reports that the interface
is not available, ends with Status0, and Init cannot find
`/apex/com.android.adbd/bin/adbd` again during the APEX transition. Root is not
activated. A control start of the same candidate without this call is intended to
secure the following Android logs.

The later keystore messages for `await_boot_completed` come from a separate waiting
thread. The local implementation there explicitly waits for boot closure; these
messages alone do not declare a blockade of `odsign`. The exact next error must be
determined by its own logs and service states.

Three separate camera shots have been completed. The USB observer and the host
recording control process were later confirmed as finished with Status143; their old
status files are not counted as living processes. The return to the reference boat
`f87b1c55-66f9-499c-b96a-3501e7dfe59e` is directly verified: boat completion, root,
enforcing, both partition hashes and loading at 55 percent / 26 °C. The exact ACK
restart cause is not proven from this run. The existing Pstore files contain the
initialization of the reference kernel and are not output as a ACK error log.

[600-Second Watchdog and Tests](../reports/kernel-ack-keymint-extended-watchdog.json),
[V4 Hardware Evidence and Observation Limits](../reports/kernel-ack-keymint-test-v4-device.json).

### Control run without root query: USB remains available for ART analysis

The unchanged V4 candidate starts again in the boat
`41f9555b-13fd-4566-aa8c-440192942bcc`. Again, live build ID, DT, read-only image
files and the reference partitions restored before handoff are checked. Without `adb
root`, 18 regular Android 17 - USB snapshots remain available as shell UID 2000 under
enforcing. The separately monitored host processes end regularly mit0; all four camera
shots are completely completed.

APEX -Activation, Classpath and ART boat continue to run. `odsign` reports
`Initialized Keystore key.` and `odrefresh` actually starts `dex2oat64` for boot
classpath and system server JARs. This is a software key feature within the separate
test profile, not a hardware-protected key. Android interface, zygote and
SurfaceFlinger are still not occupied.

The runtime now reports a concrete configuration contradiction:
`build_enable_uffd_gc=true`, but `kernel_supports_uffd=false`. The actual kernel built
has turned off `CONFIG_USERFAULTFD`. The pinned ART function `CheckBuildUserfaultFdGc`
thus discards the build and runtime comparison for the boot artifacts. In the same run,
the recompilation is logged by `odrefresh`. An empty volatile data cache and possible
further artifact deviations remain to be assessed independently; Userfaultfd alone
does not prove a boot closure.

The reference boat `3c15a457-9bef-43ee-9191-686f8ae1d161` is then directly confirmed:
root, boot completion, enforcing, both full partition hashes and loading bei57
percent/25 °C. The exact ACK cause of a new start is not conclusively proven here
either. The kernel log buffer was empty because the actual Android property reported
`ro.logd.kernel=false`.

[Control run with raw logs and borders](../reports/kernel-ack-keymint-test-v4b-device.json).

### V5: Userfaultfd for the built Android 17 - ART configuration

Preparation of the separate KeyMint test kernel is now enabled `CONFIG_USERFAULTFD=y`.
The packer also requires the actual linked function `__arm64_sys_userfaultfd` and the
existing `PER_VMA_LOCK` and `SHMEM` options. The system image and the hardware drivers
remain unchanged; the supervisor is rebuilt with the pinned inputs. The Android GC
configuration is not turned off.

The kernel `867f8f2feda0…`, Build-ID `131877aa098012308eaf9e8c95629272355c2477`,
consists of boot layout, page table, checkpoint and all 22 privileged MMU launch
cases. It has not yet been tested on the device. The phone loads in the confirmed
reference android.

A separately built static ARM64 sample checks on the device only its own anonymous
memory: `MREMAP_DONTUNMAP`, `userfaultfd(O_CLOEXEC | UFFD_USER_MODE_ONLY)` and
`UFFDIO_API` including `UFFD_FEATURE_SIGBUS`. This corresponds to the kernel feature
queries of ART. It does not access any files, block devices or firmware. The build
pints compiler, source, actually used UAPI headers and the ART reference source. The
program is built but not yet run on ACK; it proves neither SIGBUS delivery nor a full
garbage collection run.

```sh
python3 scripts/build_ack_art_uffd_probe.py
```

[Test build and scope](../reports/kernel-ack-art-uffd-probe-build.json),
[V5-Eingaben](../reports/kernel-ack-keymint-test-v5-kernel-inputs.json),
[aktuelle Kernelvorbereitung](../reports/kernel-ack-keymint-test-preparation.json).

### V5 -Device test: Userfaultfd confirmed, ART -Artifacts accepted

Boot `7e175591-0a3b-4469-ad09-2e08fc427ba0` confirms the V5 kernel with matching live
build ID and DT, root USB and all 22 image file checksums. The static test insists on
the actual kernel: `MREMAP_DONTUNMAP`, Userfaultfd in pure user mode and `UFFDIO_API`
return success. The Featuremaske131071 contains SIGBUS. This is a kernel API
detection; a complete ART GC cycle and the delivery of a SIGBUS signal are not tested
separately.

Before the Android handoff, both reference partitions are again fully checked. Regular
Android 17 - ADB subsequently runs as UID 2000 under enforcing. Fixed a name error in
the new host observer; the already running logcat process was identified and reused
through PID, start time, command line and output file.

The real ART logs now confirm `Boot images on /system OK` for ARM64 and ARM as well as
`system_server artifacts on /system OK`. The previous UFFD -GC deviation and
boot-classpath recompilation do not occur in this stream. Odsign initializes its
software key and proceeds to the integrity check of the new cache metadata.

There fails `FS_IOC_ENABLE_VERITY` for
`/data/misc/apexdata/com.android.art/dalvik-cache/cache-info.xml` with `Inappropriate
ioctl for device`. `/data` is tmpfs in the previous profile; the file system does not
support this call. Odsign’s detection, on the other hand, only checks the global
kernel path `/proc/sys/fs/verity`. The kernel offers fs-verity for supported file
systems; no tmpfs support follows. Odsign then removes its cache metadata. Surface,
Zygote and SurfaceFlinger are still not occupied as started.

The reference boat `02ce7e8a-6397-430a-82f4-9a7c983a73e6` is confirmed with root, boot
completion, enforcing, both full partition hashes and loading at 62 percent/23 °C. The
exact ACK cause of restart is still not conclusively proven.

[Native userfaultfd device check](../reports/kernel-ack-art-uffd-probe-device.json),
[Android run and raw documents](../reports/kernel-ack-keymint-test-v5-device.json).

### Preparation: real EXT4 on a RAM block device

The following separate test profile uses a 1 -GiB BRD device `ram0` ( Major1 / Minor0)
for `/data`. The normal Android formatter `mke2fs` creates there EXT4 with Verity
feature enabled; Init then mounts this file system. The fs-verity examination of
Odsign remains. The data range is still volatile; this is not a setup of persistent
Android 17 - user data.

The formatter uses its regular SELinux domain `e2fs` and the existing type
`userdata_block_device` for the RAM data node. The additional user debug rights relate
to bootstrap libraries and the diagnostic output descriptor opened by Init. Policy
components and neverallows exist; the comparison with the base unchanged reports the
same existing generic policy diagnoses. The native UFS write-off remains the framework
of the test.

The exact formatting recipe runs with Android’s host `mke2fs` and the same
configuration on a 1 GiB image. The superblock demonstrates 4096 byte blocks and the
Verity feature; `e2fsck -fn` ends mit0. That doesn’t check any Android domain, no
mounted RAM file system, and no Verity call on the phone.

The new system image `317e780c7ef2…` contains the init rules, the formatter and
verified ELF dependencies and updated contexts. It consists of symbol
/version checks for six ELF files across 50 libraries, as well as file, label and
EXT4 checks. The product properties also request kernel logging and a 2 MiB kernel
buffer. Whether the actual boot configuration adopts these values, the device must
show. The matching kernel `4c3919a3dc4e…` is built and packaged. The four host tests
pass, including all 22 MMU emulation cases; the device test is pending.

[host format check](../reports/kernel-ack-ramdata-format-host.json),
[neues Systemimage](../reports/kernel-ack-keymint-software-test-v6-image.json),
[Policy build and limitations](../reports/kernel-ack-keymint-software-test-v6-build.json).


### Hardware test: EXT4 and fs-verity work, regular BPF charger achieved

The paired kernel `4c3919a3dc4e…` (BuildID `f894353fd82a54378587829c1afd193b411084e4`)
runs in the native USB profile with taint 0. The RAM device is confirmed with major 1
/minor 0 and exact 1073741824 bytes. All 25 controlled system files and both read-only
mounts are checked. The first shortened device tree read access contained only 2048
bytes; explicit toybox cat and ADB pull read all 8254 bytes independently and match
exactly with the packaged DTB. The test assistant now uses Toybox.

Before the handoff, the reference kernel is completely written back and read back
together with the unchanged recovery ramdisk. Android 17 subsequently starts as PID1
with SDK 37, USB ADB as UID 2000 and SELinux Enforcing. `mke2fs` runs in the regular
`e2fs` domain and ends with 0. `/dev/block/ram0` carries `userdata_block_device`;
`/data` is actually EXT4 on this RAM device. Kernel logging is now on. The observed
kernel logcat buffer is 256 KiB; the requested 2 MiB is not confirmed as a buffer
size.

ART accepts the prebuilt ARM64, ARM and system_server artifacts. Odsign activates
fs-verity for `cache-info.xml`, reports `On-device signing done` and ends with 0. The
previous tmpfs IOCTL hurdle is thus overcome on hardware.

The next real cause of termination is now fully recorded: NetBpfLoad cannot open
`/proc/sys/kernel/unprivileged_bpf_disabled` ( ENOENT) and ends with 23. Init executes
the regular `reboot_on_failure` rule and explicitly reports `reboot,bpfloader-failed`.
In the actual running diagnostic kernel `CONFIG_BPF_SYSCALL` is switched off. This
restart is thus concretely explained and not just a suspected watchdog return.

The reference boat `5ee0c5aa-af4f-481f-b8a2-59018bcb1d86` is confirmed with root, boot
termination, enforcing, full kernel /Ramdisk-Hashes and loading at 67 percent/28 °C.
Nine observation samples, continuous logcat stream and three fully completed camera
segments are secured. Zygote, SurfaceFlinger, Android interface and boot closure
remain unproven.

The follow-up candidate activates the regular ACK- BPF system calls, JIT, Cgroup-
and packet filters as well as the associated network /Tracing-Subsysteme via a separate
optional fragment. The real Android BPF charger including its abandonment check
remains unchanged. The kernel `342e09b2680f…` is built and packaged. Alle24
Configuration options and the BPF - /JIT-Symbole are confirmed in the actual build.
The four host exams including aller22 MMU cases pass. An additional static ARM64 test
is built that checks a private array map without being connected to a network or
cgroups and runs a JIT program with return value42. Its execution on the phone and the
full Android BPF charger are not yet tested.

In the larger image, the injected instruction disorder hits a level 2 block image. The
emulator checker now derives the expected translation fault code from exactly the
remote descriptor and checks its actual level. Both discontinuation cases and all
framebuffer oracles exist. The fragment generator removes previous conflicting
diagnostic switches before entering the Android BPF settings; the rigorous packet
check remains active unchanged.

[Device test and hashes of the raw evidence](../reports/kernel-ack-keymint-test-v6-device.json).

### BPF hardware test: diagnostic ADB does not start; QEMU - Existing checks

Kernel `342e09b2680f…` is flashed at 70 percent battery and fully read back; the
recovery ramdisk is unchanged. On display, the native diagnostic kernel runs up to the
USB supervisor. However, this one reports `supervision stopped after signal or three
attempts`. ADB and Fastboot are not reachable at this time. A kernel panic is not
visible on the secured image. BuildID, Boot-ID, native BPF execution and Android
handoff are not proven for this attempt due to lack of connection. The fallback kernel
has not yet been installed from the running kernel; manual fastboot boarding is
required for the return flash.

Two separate control kernels from unchanged ACK are checked for QEMU virt: with 48 bit
and with the 39 bit of the telephone profile. Both have been proven to contain all 24
Android BPF options including `BPF_JIT_ALWAYS_ON`. The newly built dummy USB test
environment uses the current supervisor source level with the additional test client
launch, proprietary test key and `dummy_udc.0`. The actual ADB daemon and the static
init wrapper are byte-like with the phone profile; the socket filter is unchanged.
Both complete runs consist of USBFS /FunctionFS, RSA rejection of invalid and foreign
keys, login with the test key, root shell, inherited socket filter, and the
terminated/reaped diagnostic watchdog.

Thus, the error is reproduced neither with 48 bit nor with 39 bit in the unchanged
ACK. Huawei firmware/ HHEE, Kirin hardware and the MMU phone profile adjustments are
not present in these controls. A correlation between JIT and the Seccomp filter
remains a hypothesis to be tested.

The next separate diagnostic candidate maintains BPF and JIT support, but first allows
the interpreter and starts with `sysctl.net.core.bpf_jit_enable=0`. After reachable
USB and installed fallback kernel, JIT should be switched on specifically for the
private BPF test. Android's regular NetBpfLoad would continue to activate JIT
afterwards. This is a diagnostic profile; the permanent abandonment of JIT is not a
goal. The candidate `e86f65101097…` is built and packaged. Actual configuration, boot
parameters and all four host checks including the 22 MMU cases are confirmed. The test
assistants for BPF map, JIT code execution and the unchanged socket filter are
prepared; Hardware test and backflash of the previous attempt are waiting for
fastboot.

[Fehlstart auf dem Telefon](../reports/kernel-ack-keymint-test-v7-device.json),
[beide complete QEMU-Kontrollen](../reports/kernel-ack-bpf-runtime-qemu.json).


### JIT -Diagnosis on hardware: code generation persists, execution is refused

The backflash to Versuch7 is completed via Fastboot and confirmed under reference
Android with full kernel /Ramdisk-Hashes, root and boot completion. Versuch8 then uses
Kernel `e86f65101097…` and starts with `bpf_jit_enable=0`. USB ADB, BuildID, DTB,
Taint0, alle25 system files and the read-only mounts exist. Before the JIT sample, the
reference kernel is again fully installed and read back.

The targeted sample activated JIT - Debugstufe2. ARRAY -Create, update and read map;
the value is correct. BPF_PROG_LOAD and program info consist, the actual JIT length is
68 bytes. In BPF_PROG_TEST_RUN the kernel fails. The separately planned socket filter
test and the Android handoff are no longer achieved.

The camera frames show an instruction abort in the current EL (EC0x21), level 3
permission fault (FSC0x0f), address `0xffffffc08605500c`, PC
`bpf_prog_76b761cdf4203894+0x0/0x44`. The readable PTE is `0x00c0000108b25783`:
locally read-only, PXN not set. The complete ESR is not reliably transcribed. The
kernel announces the restart and returns to reference Android without further key
input. Boot ID `6c6423bb-7b11-4dea-b8b6-c5b378c0762a`, root, boot termination,
enforcing and both partition hashes are confirmed; the device charges bei69Prozent/29
°C. The Pstore files read under Reference Android do not contain this ACK panic; the
camera recording is the proof of error.

The Huawei source level already under investigation registers finished JIT code over
HHEE_LKM_UPDATE ( 0xc6001082) with a token procured by HHEE_HVC_TOKEN ( 0xc6001089.
The current ACK does not have this connection so far. The new, explicitly enabled LYA
help limits the call to this board and to rounded VMALLOC code pages. It uses the
existing ABI, does not log a token and does not turn off a firmware protection
function. The compiler calls them for final ROX copy/cache care. If rejected, RO
allocation and memory billing are released before a JIT entry is published. The
previous GKI paths remain unchanged without the profile.

The actual help besteht204 calls mit2893 tests under ASan/UBSan; the switched path and
three compiling error mutations pass their expectations. These tests emulate firmware
responses. They prove neither a HHEE sharing on the phone nor the lifetime of shared
JIT pack pages. These points and the full Android launch remain hardware tests.

[device run and camera records](../reports/kernel-ack-keymint-test-v8-device.json),
[partielle BPF-Ergebnisse](../reports/kernel-ack-bpf-probe-device.json),
[HHEE-Hosttests](../reports/kernel-ack-hhee-jit-host.json).


The HHEE candidate `cef4162c0e29…` is built and passes all four host trials mit22 MMU
cases. The Packager checks the activated board switch, pinned help, and the order
cache care → HHEE -release → JIT -release. The inputs are frozen separately before the
device test. Diagnostic start with switched off JIT is maintained so that release
responses and a possible further error can be checked via the existing ADB access. The
actual HHEE release and JIT execution have not yet been documented.


### HHEE Attempt: Release with Code8 rejected, debug access preserved

Kandidat9 (`cef4162c0e29…`, Boot ID `fee7d073-d1ed-436e-ad14-19cb787cc6f6`) consists
of native launch, BuildID/ DTB, Root USB and the controlled mounts. Before the sample,
reference kernel and unchanged recovery ramdisk are fully read back. The map
operations work. The token query returns, but its status register was not logged in
this version. HHEE_LKM_UPDATE liefert8. The compiler then discards the JIT allocation;
Program info meldet0 JIT -Bytes. JIT execution, socket filter JIT sample and Android
handoff are not achieved.

After rejection remain ADB, Taint0, JIT - Schalter0 and the read-only reference
partitions confirmed. The return is made by verified, stand-alone reboot system call
from RAM; Toybox does not contain a reboot applet in this archive. Reference boot
`319b0f29-20ff-4723-8931-d024958c8621` is subsequently confirmed with root, boot
completion, enforcing and full partition hashes.

The source comparison takes place in the OASES caller the same token ABI with explicit
verification of a0 == 0, while the module initializer a0 ignores. The help now also
checks this status without logging a token value. In addition, it logs the address and
size of the code pages submitted for release. The meaning of return code8 is not
explained in the existing source package. Whether the token status fails or only the
area is rejected, is open without this further proof.

The current help besteht204 calls mit2887 checks, the turned off path and three
compiling error mutations. Kandidat10 is built, packaged and passes the four host
tests including 22 MMU cases. His inputs are frozen; the hardware test of this
additional diagnosis is pending.

[HHEE-Lauf auf Hardware](../reports/kernel-ack-keymint-test-v9-device.json),
[abgelehnte BPF-Probe](../reports/kernel-ack-bpf-hhee-device.json).

### Token request restricted as error source ( V10)

The kernel `e091710af438…` starts with verified build ID and device tree, USB root
access and only reading system mounts. Before the BPF test, the reference kernel was
written back completely and read back from the partition; the recovery ramdisk
remained unchanged.

The additional status check shows on the phone `LYA_HHEE_JIT token query status=8`.
This already fails HHEE_HVC_TOKEN; HHEE_LKM_UPDATE is not called at all in this
attempt. This is not evidence of a rejection of the JIT address range. The meaning of
Status8 is not known from the available sources. Private BPF map operations work, a
JIT execution is still unoccupied. USB remains reachable, the kernel remains untainted
and the JIT switch is back to 0 after the attempt. Android was not launched in this
attempt.

An exclusively reading access to the previously identified firmware event buffer via
`/dev/mem` fails with `Bad address`. The 106 output bytes are error messages, not
event data; a process return value0 does not validate this recording.

The source comparison also shows a testable difference: Huawei uses an inline HVC
while V10 calls the separate ACK assembly function. V11 therefore uses the existing
inline interface `arm_smccc_1_1_hvc` with unchanged function numbers, arguments and
error checks. Whether this form of call affects the status, must show a device test.
The host tests do not replace this proof.

[device status V10](../reports/kernel-ack-keymint-test-v10-device.json),
[BPF-/token check V10](../reports/kernel-ack-bpf-hhee-v10-device.json).

### Inline call on hardware unchanged rejected ( V11)

`1dc07a210f23…` again passes all four host checks including the 22 MMU cases. The
disassembly of the actual helper confirms two inline HVC instructions with Immediate0
and unchanged x0 – x7 arguments. On the phone, Build ID and device tree, system
mounts, and fallback partition hashes are voiced. Nevertheless, the token request
wieder8 provides; LKM_UPDATE is not executed. USB is preserved, JIT is thereafter
again on 0, Taint bleibt0. The invocation form alone does not solve the blocker.

The next candidate V12 already queries the token like Huawei's `module_token_init` at
the device initcall level. A failed request will not be cached and may be repeated at
the later JIT attempt. The status check remains mandatory. The actual helper consists
of 207 authorization calls with 2945 assertions as well as the three previous mutation
tests. A success on hardware is not yet proven.

[device status V11](../reports/kernel-ack-keymint-test-v11-device.json),
[BPF-/token check V11](../reports/kernel-ack-bpf-hhee-v11-device.json).

The existing Android loader code in `validateProg` explicitly checks the actual JIT
length. As of `NETBPFLOAD_25Q2_VER`, length 0 with `-ENOTSUP` is rejected (
`work/android/packages/modules/Connectivity/bpf/loader/NetBpfLoad.cpp`, Zeilen978 –
1010. The functioning interpreter fallback treatment is therefore not sufficient for
this Android contract. Positive JIT execution remains a required proof for the next
complete start attempt.

### Early token initialization on the phone successfully ( V12)

The kernel `722b4075df92…` receives during the device initcalls after 2.62 s
`LYA_HHEE_JIT token query status=0` and `LYA_HHEE_JIT init token result=0`.
Registration on Initcall Stufe6 is checked at the actual linked ELF including PREL32
destination. Build ID and device tree as well as the reading system mounts are tuned
to hardware. This proves the successful early token request of this candidate; LKM
code release and JIT execution must exist separately.

The subsequent real BPF sample consists: creating, writing and reading private ARRAY
map; Loading program; positive JIT-length68 bytes; BPF_PROG_TEST_RUN delivers 0 and
the program the expected Wert42. The firmware confirms the release of a code page in
each case. Also, the 24 socket filter and exec inheritance tests pass. JIT is
demonstrably reset to Anfangswert0 after the test. This is a hardware proof for these
programs, not a full BPF load or Android NetBpfLoad proof.

Before these tests, the reference kernel and the unchanged recovery ramdisk were read
back from their full partitions. After passing the BPF test, the Android 17 - PID1
handoff was requested. Its outcome will be assessed separately.

[BPF-/JIT-Lauf V12](../reports/kernel-ack-bpf-hhee-v12-device.json),
[device trial V12](../reports/kernel-ack-keymint-test-v12-device.json).

### Full loader reached; common codepage as next error

V12 launches Android 17 as PID1 with SDK 37, USB shell and SELinux Enforcing. APEXd
activates 41 packets, Odsign terminates successfully. The real NetBpfLoad loads
`schedcls_tether_downstream6_ether` with 2172 JIT bytes. However, in the immediately
following `schedcls_tether_upstream6_ether`, a size 3558879232 (`0xd4203000`, ARM64 -
BRK filling instructions) is read from the RO header; the firmware rejects this
request with 8. The error path then warns of an invalid vfree address, and the loader
rejects JIT length 0. Zygote and SurfaceFlinger do not start. The automatic reference
start and both partition hashes are confirmed.

Both requests relate to the same 4 KiB code page. The ACK ALLOCator packs programs
into 64 byte blocks, but HHEE authorizes entire pages. The result is compatible with a
neighbouring allocation that is no longer described after initial authorization. V13
therefore isolates small programs in single-page packs with only one slot; larger
programs use the existing path for their own VM allocations. Even released slots do
not remain next to a living program in the same protected VM allocation.

In addition, the finalization under the Board-Config compares the entire RO copy with
the still existing RW buffer. For copy errors or deviations, VM allocation and memory
billing are released based on the trusted RW size; the possibly unchanged RO header is
not used for the release size or firmware request.

The host test compiles the actual ACK ALLOCator and the actual finalization. A model
of the lateral protection reproduces the invalid header with the old pack profile. The
isolated profile consists of 1714 assertions and 100 allocations, including releases,
including living neighbors, reoccupation, multipage programs, as well as faulty
header, faulty codebytes, and explicit copying error. This is a model test. Firmware
teardown and real code execution must insist on hardware. In the future, the
instrument sample keeps 16 JIT programs open at the same time, replaces half each and
checks executions in two rounds 64.

### Side isolated JIT passes the multi-program device test ( V13)

The candidate `0af02389bdce…` passes all four host exams including the 22 MMU cases.
On the phone, vote build ID and device tree, which delivers early token request again
0, and read Android system mounts pass. Before the JIT sample, reference kernel and
recovery ramdisk are again fully verified from their partitions.

The extended native sample keeps 16 programs open at the same time, replaces half with
living neighbors and checks in two rounds 64 actual JIT executions, each with their
own return values. All of them exist. In addition, the previous map /JIT-Probe passes
with return 42 and 24 socket filter and exec inheritance tests. The kernel remains
untainted, USB remains reachable and JIT is then back on 0. This proves code execution
and the tested re-occupation with separate VM allocations on hardware; larger Android
programs and the full loader remain their own proof. Subsequently, the actual Android
17 handoff was requested.

[multi-program JIT device test](../reports/kernel-ack-bpf-hhee-v13-device.json),
[device status V13](../reports/kernel-ack-keymint-test-v13-device.json),
[Allocator and copy error host test](../reports/kernel-ack-hhee-pack-host.json).

### Android's complete BPF loader exists; Netd self-test follows

V13 again launches Android 17 with SDK 37, PID1 -Init, USB -Shell and SELinux
Enforcing. `NetBpfLoad: success.` is now actually recorded. All 31 programs logged
from the main loader with lengths have positive JIT lengths; including multipage code
with 9300 bytes. Thus, the previous loader error with the BRK header is no longer
present.

Then `netd oneshot` breaks off in `getsockoptTest()` and Init restarts because of
`reboot_on_failure` with reason `netd1shot-fail`. The library with build ID
`79d61b479b74aa68f47ca16c211a8610` is matched to the Stacktrace. The issued PC 0x93b8
is the Abort call for the first failed eight-byte getsockopt after Android's ARM64
wind correction. Socket system as well as the later value and seven-byte test have
their own abortion sites. The specific errno value was not output in this Android run
and remains open. Zygote and SurfaceFlinger did not start. The automatic return to
Android 9 is verified with root, full launch, SELinux Enforcing and both reference
partition hashes.

The new static sample examines the socket contract in its own cgroup without other
processes: real IPv6 - UDP socket system, BPF - socket storage with 128 bytes such as
Androids `SkStorageValue`, eight-byte response 0, and seven-byte rejection with
`EINVAL`; subsequently, detach, return of the process and unmount. It insists on the
pinned unchanged ACK- 6.18 - QEMU kernel with actual JIT execution. This is not
Huawei device proof and no proof of the full Android program.

[Android device run V13](../reports/kernel-ack-keymint-test-v13-device.json),
[Isolierter Sockopt-QEMU-Test](../reports/kernel-ack-bpf-sockopt-qemu.json).

### Diagnostic seccomp. Static key control candidate prepared

The native sockopt sample is stopped under diagnostic-adbd already at the IPv6 socket
plant with `EPERM`. Even a control call without BPF hooks fails. `/proc/self/status`
confirms Seccomp 2 for its child trials; PID1, on the other hand, has Seccomp 0 and
NoNewPrivs 0. The filter is only installed in the forked adbd-child. It has not been
relaxed and does not explain the Android Netd cancellation. The native sample has
therefore not executed its socket contract on hardware; JIT -Switch, own Cgroup and
Mount were demonstrably cleaned up, the kernel remained untainted.

When the V13 Android start is unchanged again, a static client runs under UID 2000.
His IPv6 - UDP socket system succeeds. However, the Android-specific option still
delivers `ENOPROTOOPT` (- 92); NetBpfLoad reports success again and Netd breaks off at
the same Getsockopt break point. The early first client start failed at the unprovided
`/data/local/tmp`; the actually restarted observer therefore explicitly waits for a
writable directory. This boat also returns automatically to the fully tested reference
system.

An open, concrete hypothesis is the activation of the Cgroup hooks via static keys:
`cgroup_bpf_enabled` used `static_branch_unlikely`, the jump label optimization
thereby alters kernel instructions. V13 has CONFIG_JUMP_LABEL =y, Huawei's working
reference kernel, on the other hand, n. A live read-out proof of a rejected jump label
letter is not yet available; ENOPROTOOPT alone does not prove this cause.

V14 therefore checks the generic data path for static keys. ACK 6.18 enforces Jump
Labels on ARM64 and necessarily builds in jump_label.o. The explicit board test
profile receives a limited Kconfig exception and a conditional object integration. In
addition, the existing base Kconfig is retained in the same byte. All BPF connections
and Android self-tests remain active; neither a loader success is fabricated nor a
network check skipped. The control kernel is built, but not yet tested on hardware. A
separate QEMU variant checks the same data path before flash without Huawei drivers or
HVCs.

[socket option device isolation](../reports/kernel-ack-bpf-sockopt-device.json),
[Android Comparison with Client](../reports/kernel-ack-keymint-test-v13b-device.json),
[Static-Key-Quellaudit and Boundaries](../reports/kernel-ack-static-key-hhee-audit.json).

The V14 hardware candidate is built and packaged as `f3447dc8f8bf…`. All four host
checks, including the 22 MMU cases, pass. The additional full ARM64 - QEMU start with
data static keys consists of the same socket contract: both JIT programs run, socket
storage is available, eight-byte-getsockopt delivers 0, seven-byte-getsockopt delivers
-EINVAL. After Detach and return to the parenting process, the no longer implemented
option returns -ENOPROTOOPT. Huawei diagnostic drivers and HVC connection are
switched off in this control variant.

Packet checking requires this proof of control and checks both empty jump table
boundaries and the absence of non-empty orphan jump table sections on the hardware
ELF. The board exception in ARM64 /Kconfig is normalized against the existing display
base so that its other adjustments are maintained. The first pure Config experiment
and the first build with jump_label.o still necessarily integrated failed; their logs
are preserved separately. Only the corrected complete build was packaged.

[Daten-Static-Key-Socketvertrag im Emulator](../reports/kernel-ack-bpf-sockopt-data-keys-qemu.json).

### V14: Android socket contract passed; missing firewall tables follow

Hardware running with kernel `f3447dc8f8bf…` confirms USB, build ID and embedded
device tree. After full re-reading of the already restored reference kernel, 64 real
JIT executions and 24 diagnostic socket filter tests pass. The kernel remains
untainted.

In the subsequent unchanged Android 17 system run, NetBpfLoad reports success; all 31
designated programs have positive JIT lengths, up 9300 bytes. The socket client
running under UID 2000 is now actually observing the transition from -ENOPROTOOPT to
successful eight-byte retrieval with value 0 and -EINVAL at seven-byte retrieval.
Netd confirmed `libnetd_updatable_init success`. Thus, the previous socket contract on
hardware is fulfilled. The comparison supports the data-static key path; a direct
reading of a rejected jump label instruction change still does not exist.

The next termination is visible regardless: Netd cannot initialize the classic IPv4 -
/IPv6-Tabellen raw, mangle, filter or nat and ends with status 1. Its unchanged
onrestart action restarts both zygotes. Zygote and SurfaceFlinger will be launched for
the first time; SurfaceFlinger achieves graphic initialization. An Android interface
or completed boot is not yet proven. Next, the netfilter configuration is complemented
by the GKI defconfig of the same ACK revision.

[Hardwarebeleg V14](../reports/kernel-ack-keymint-test-v14-device.json),
[Native JIT check V14](../reports/kernel-ack-bpf-hhee-v14-device.json).


The following V15 candidate complements the 83 Netfilter settings of the ARM64 - GKI
Defconfig and eight IPsec and routing requirements of the same ACK revision. The first
configuration experiment failed due to the missing XFRM for the policy matcher; the
corrected build contains all 91 requested settings. Preparation and package checking
are explicitly opt-in ( `--android-netfilter`); the package checker also requires the
linked IPv4 - /IPv6-Tabellenfunktionen.

V15 (`3667e5744b33…`, Build-ID `20079cfcf96bc1b409ee4ba72d4cb527cf86837f`) has
subsequently passed the hardware run: identity, USB and read-only mounts match; 64
native JIT versions and 24 socket filter checks pass again. Android's unchanged
NetBpfLoad again loads all 31 designated programs with positive JIT length. The real
socket client confirms the correct eight- and seven-byte contract.

Netd now initializes the firewall rules and reports `Netd started`. The old error
`Failed to initialize iptables rules` no longer occurs. The still missing interface
dummy0 is reported, but does not prevent the Netd start. The later restart circuit has
a different, recorded cause: SurfaceFlinger breaks off in libEGL because there is no
OpenGL-ES implementation. Its unchanged onrestart action restarts Zygote; its
onrestart restarts Netd. This is not a renewed firewall initialization error.

For the graphics connection, the next contracts are recorded in the source audit:
minigbm requires a backend entry for `lya-boot-display`; the Android buffer formats
XBGR / ABGR do not yet fit the exclusively offered XRGB plan. The existing generic
blitter cannot perform this backconversion. New formats may therefore only be offered
with a functioning, tested conversion. A suitable EGL / GLES implementation, composer,
allocator/mapper and SELinux connection are still missing. A running LineageOS surface
remains unproven.

[Hardwarebeleg V15](../reports/kernel-ack-keymint-test-v15-device.json),
[Graphics errors and next interfaces](../reports/kernel-ack-graphics-next-stage-audit.json).

The return path of V15 is fully verified: reference android reports boot completion
and SELinux Enforcing, root works, kernel and recovery ramdisk match the known full
SHA-256 values. The phone remains for charging in the reference system.

### V16: Android Pixel Formats Checked on Display

Kernel `db200318cddc…` extends the primary DRM plane by ARGB8888, XBGR8888 and
ABGR8888. The Blitter also uses the existing symmetrical red/blue conversion for the
opposite direction to the native ARGB frame buffer; the alpha channel is set to cover.
The previous XRGB path is preserved. The adjustment is explicitly selectable via
`--android-display-formats`, with pinned host proof as a preparation requirement and
package check against the actual prepared drivers- and blitter files.

The actual DRM blitter and conversion functions are 800 ASan /UBSan cases for color
order, alpha, clipping, padding and RAM - /I/O- targets. Three intentional errors are
detected. Four small static ARM64 programs use the existing fixed DRM sample with
different pixel formats; their actual character and error paths each exist 36 host
cases. The kernel build checks, including the 22 MMU cases, also pass.

On the phone, all four formats with five presentations each were output. The secured
camera images show matching stripes and the white rectangle versus the XRGB reference.
The ABGR sample intentionally sets alpha to zero; the output remains covered by the
conversion. This checks actual native scanout, not calibrated color rendering or
Android interface. USB remains achievable, the kernel remains untainted and the 64 JIT
- /24 socket filter regression cases persist. Subsequently, the complete return to the
reference android was confirmed with root, SELinux enforcing and both known partition
hashes.

In the shortened native process, the preparation of the individual RO flags previously
included in the mount test was initially missing. The protection against the write
call therefore stopped the first backflash. All UFS block devices and partitions are
now first explicitly set to RO individually; after opening exclusively sdd/sdd40, all
other sdd partitions are checked again for RO. The corrected flash back and its
complete reading back pass. This preparation is also required for display tests
without Android mount test.

[V16 device evidence](../reports/kernel-ack-keymint-test-v16-device.json),
[Actual Blitter im Hosttest](../reports/kernel-ack-display-formats-host.json),
[Vier DRM-Proben](../reports/kernel-ack-drm-formats-probes-build.json).

### Own ACK graphics product and Android modules

`lineage_lya_ack_gapps` builds the Android graphics components with its own product
identity and uses the existing lineage /GApps-Basis. packages include ANGLE,
SwiftShader (`vulkan.pastel`), the AIDL - DRM -composer, minigbm-allocator and mapper.
The pinned minigbm patch series registered `lya-boot-display` with linear RGB and data buffers. Non-existent camera /Video-/Protected-/Cursor-Funktionen are not
offered.

The inherited LYA product guards have been explicitly extended to include the ACK
product: removed old packages are not requested, existing lineage loading resources
are used and the generic TCP - ADB tunnel is not included. The complete legacy patch
series can still be checked backwards/forwards in source snapshots. The GApps product
remains limited to the two explicitly named LYA GApps products.

ANGLE is already in the unchanged V6 system image as `/system/lib64/libEGL_angle.so`;
offline inode testing confirms this. The previous driver suffix was not set to ANGLE.
The new profile selects `ro.hardware.egl=angle` and the Vulkan software driver
`pastel`. The current EGL loader source explicitly searches the ANGLE suffix in the
system library path. For future images, APEX compression will be shut down to avoid
re-unpacking into the fleeting /data.

The first full module build exists; installed ARM64 - /ARM32- libraries and ARM64
services are captured with build ID, ELF dependencies and hashes. The subsequent
incremental build with the release of the implicit DRM master by the Allocator also
exists. The ARM64 - /ARM32-Bibliotheken contain the LYA driver name and the required
libdrm calls. The release follows the existing minigbm helper for primary nodes; their
interaction with the composer is still to be checked for hardware. Vendor file system,
SELinux rights, service launch and the actual Android render path are still to be
integrated. The modules alone do not prove a running LineageOS surface.

Before the next Android candidate, you must also activate FUSE: V16 has CONFIG_FUSE_FS
=n, and the existing Vold recording reports the missing `/sys/fs/fuse/connections`.
This affects Android’s emulated user memory. The separate missing AF_VSOCK for
Perfetto explains its restarts, but not the SurfaceFlinger termination.

[Grafik-Modulbuild](../reports/kernel-ack-graphics-build.json),
[Grafik-Patchserie](../patches/ack-graphics/series.json).
