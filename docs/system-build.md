# Local system build

**Current status: 2026-11-09.** Vanilla and Google Apps system image are incrementally
rebuilt with the CLAT checksum correction tested on the device. Both pass image, VINTF
and vendor policy checks; the CLAT object extracted from the respective tethering APEX
matches the hardware test exactly. The Google Apps variant includes Play services,
Play Store and GSF. LineageOS launch and Google registration are still pending.
[Image/CLAT overall report](../reports/clat-checksum-fix.json). The subsequently
audited [XADD kernel](../reports/kernel-bpf-xadd.json) now also runs the same CLAT
programs with real normal and hardened JIT. The system images and their hashes
mentioned below remain unchanged.

## Historical process from the first vanilla build

Status: 2026-11-08. The first vanilla system image is fully built and passes the
static image exams. The native vendor compatibility and the joint SELinux compilation
still fail. There was no boot or flash test; the Google Apps variant has not yet been
built.

All 1.250 projects of the pinned LineageOS 24 Manifesto have been fully downloaded.
Repo reported successful completion at 15:59 UTC. The shell script, previously
modified during the long run, subsequently continued on an old file offset and failed
before writing the final marker. It wasn’t a failed git call. Therefore, a full `repo
sync --local-only` was executed after taking over the audited supplementary manifest
pins. This was successful; only after that were `evidence/source-lock.xml` and the
final token written. In the future, current shell scripts will end before changes or
use their new version only after the process has ended.

The first real `lineage_lya-aosp_current-userdebug` lunch confirms:

- Android 17, LineageOS 24.0, Build-ID `CP2A.260605.016`.
- ARM64 / ARM32 with each ARMv8 -A; Product and System-ext under System.
- `PRODUCT_EXTRA_VNDK_VERSIONS=28`, APEX payload type EXT4.
- Google APK and both XMLs could be prepared from the real pinned MTG checkout; the
  vanilla package selection does not install them.

The initial build stopped in the standard Siso bootstrap: `failed to load
@config//main.star: open main.star: no such file or directory`. The generated file was
actually below the separate OUT_DIR. The launcher now sets standard
`SOONG_NINJA=ninja`, an explicitly existing branch in `build/soong/ui/build/config.go`
and `soong.go`. The compilation of the build tools thus runs. Neither compatibility
nor compiler checks have been shut down for this.

The first full blueprint parse found two concrete integration flaws: In the new GApps
blueprint, `soong_namespace` was behind `package`, although it must be the first
module. The order is corrected. In addition, the old VNDK - 28 snapshot and Lineages
Compatibility directory declared the same two prototype vendorcompat module names.
Patch 017 only provides the two unreferenced VNDK - 28 wrappers with the suffix `-v28`
and disables their separate vendor installation rules. The latter was supplemented
after another concrete Kati conflict: even unselected modules generated dual
installation goals. The separate versioned snapshot modules for the VNDK - 28 - APEX
and all binaries remain unchanged.

The following parse got over both errors and found an unintended dependence on AOSPs
`Calendar`. Cause: `gsi_release.mk` detects lineage GSIs only by the prefix
`lineage_gsi_*`; our product is called `lineage_lya`. The product therefore explicitly
sets `BUILDING_LINEAGE_GSI := true` as expected by the existing lineage branch. Thus,
its selection rule for the unused `aosp_system_image` is activated correctly; our
make-system image remains selected.

The subsequent complete analysis reached about 46 GiB RSS. It stopped in
`continuous_instrumentation_metric_tests` because its existing
`ci_test_package_zip.go` host output only recognizes at the prefix `out` and treated
our absolute path as STAGING input. `OUT_DIR=out/vanilla` respectively `out/gapps` and
controlled symlinks to the previous `work/out-*` directories correspond to the already
supported soong path rules. The artifact paths of the offline examiners are thus
preserved.

Patch 018 passes an explicitly set `GOMEMLIMIT` through the cleaned `env -i`
environment to the Go process. The launcher validates the value and sets `44GiB` by
default. This is a [Soft Go storage budget](https://go.dev/doc/gc-guide#Memory_limit),
not a hard limit of the entire process RSS. It does not change package selection or
compatibility checks. With these changes, the Soong analysis went through completely
for the first time.

Kati subsequently reported four non-existent historical Treble packages. The patches
limited only to LYA 019/020 remove these references: `vr_hwc` is the old VR composite;
`healthd` is covered here by the Huawei Health HAL 2.0 /default actually covered,
while the current `charger` is preserved. The embedded `TrebleApp` already contains
`OverlayPicker` and `QtiAudio`; the separate old module names are not requested
additionally. Regular checking for missing product packages remains active.

Patch 021 selects for LYA the already inherited lineage load graphics and omits the
eponymous PHH installation goals. This also successfully generated the complete make
evaluation and the installation rules. The first actual system compile comprises
around 216.000 ninja steps. This run stopped on 7. November at 23:37 clock German time
at 88 percent: The PHH - Bluetooth audio providers were abstract classes due to a lack
of method.

The Bluetooth audio AIDL interface V6 used requires
`getLeAudioAseCodecConfiguredParameters`. The pinned PHH tree does not yet contain
this method. [Patch
022](../patches/legacy/022-treble-implement-bluetooth-audio-v6-peripheral-fallback.patch)
supplements them in the common `BluetoothAudioProvider` base class and reports
`EX_UNSUPPORTED_OPERATION`, according to the [Platform reference at the source status
used](https://github.com/LineageOS/android_hardware_interfaces/blob/a0221f11248a924532444fc7de85d41998b9fe1e/bluetooth/audio/aidl/default/BluetoothAudioProvider.cpp#L279).
This closes the C++ interface gap for the derived providers without claiming LE audio
peripheral capabilities. The selected AIDL version, the previous audio paths and the
compiler checks are preserved.

The entire patch series has been tested in isolated file copies before the application
and has been recognized as already present after the application. The service’s
targeted ARM64 build via the same generated vanilla ninja graphs is complete,
including links and ABI checks. The new method is proven in the linked service.
Result, source and binary hashes are in
[bluetooth-v6-module-build.json](../reports/bluetooth-v6-module-build.json). A
successful module build alone does not occupy any Bluetooth function on the phone and
no complete system image.

The system pipeline was established on 8. November at 00:07 clock German time with the
existing editions. The new vanilla log is `logs/build-vanilla-20261107T230707Z.log`
(use file names UTC). Ninja recounts the steps still required when called again; a
smaller percentage therefore does not mean that the previous results are lost.

The continued run came further 4.656 of 24.851 remaining steps far and stopped at
00:10 clock German time in `resetprop_phh`. Two source conflicts with the current
Bionic headers were the cause: The private macro `__BIONIC_ALIGN` no longer exists;
moreover, the Linux UAPI header `linux/fs.h` now also defines `struct file_attr`.

[Patch
023](../patches/legacy/023-magisk-adapt-resetprop-to-current-bionic-headers.patch)
takes over for the property allocator `__builtin_align_up` from the actual Bionic
stand `ff3bb041547924ac1a7504e4b3bd3ea18169ca2f` used. The entire allocator function
is then byte-like with this Bionic model. The compiler documents this operation under
[Alignment
Builtins](https://clang.llvm.org/docs/LanguageExtensions.html#alignment-builtins). The
internal Magisk type and its uses are now called `magisk_file_attr`; Fields, function
names and C-Linkage remain the same. The Linux headers are not altered or obscured by
macros.

The targeted ARM64 build of `resetprop_phh` exists including linking and installation
in the local system output folder. The entire 23 patch set has been retested. Source
pins and artifact hashes are in [Module
verification](../reports/resetprop-module-build.json). The program did not run on the
phone. The system pipeline was continued at 01:00 clock German time with
`logs/build-vanilla-20261108T000046Z.log`.

After further 12.470 of 20.738 steps, the run achieved the installation of the init
scripts. At 01:06 clock German time, `host_init_verifier` reported missing explicit
user details for `phh_on_boot`, `watchdogd-gsi` and `adbd_system`. [Patch
024](../patches/legacy/024-treble-declare-existing-init-service-users.patch)
complements `user root`, i.e. exactly the previously implied UID. Triggers, SELinux
labels and the already enforced ADB authentication remain unchanged. The two affected
files then pass the real init checker with the generated user and property contexts
and are copied into the local system output folder. The full 24 patch set can be
retested. [Testing test](../reports/init-users-build.json) The next pipeline run used
`logs/build-vanilla-20261108T000752Z.log`.

This run ends successfully with `build completed successfully (09:25)`. The first
`work/out-vanilla/target/product/lya/system.img` is a raw EXT4 image of 3.741.319.168
bytes and fits into the captured system partition. SHA-256:
`d89cf87acc9cb9dc8a356873b3c61ae0c2a1018f700119f67fbf7577ba059e80`. The static checks
confirm Android 17 /LineageOS 24.0, ARM64 system-as-root, declared ARM32 support, the
SELinux 28 mapping and the actual VNDK - 28 payload for both ABIs. The general archive
reviewer is not yet able to investigate the payload of `com.android.virt.apex` and
reports a warning for it; complete proof of all APEX content does not follow.

The native testing of the system VINTF metadata also passes. However, the
compatibility check executed against the captured EMUI - 9 files fails: Huawei's own
HAL instances from the vendor manifesto are missing from the framework compatibility
matrices. It is a concrete finding of the real `checkvintf`, not a missing compiler or
a blanket rejection of Android 9. The complete list is in [Proof of the first system
build](../reports/first-vanilla-system-build.json).

The pipeline stops at this VINTF step. For diagnosis, the native joint SELinux
compilation was also carried out: `secilc` cannot resolve `perf_event` in the captured
vendor file `plat_pub_versioned.cil:3665`. This policy conflict is still open. The
proofs [Image](../reports/image-vanilla.json), [VINTF](../reports/vintf-vanilla.json)
and [SELinux](../reports/policy-vanilla.json) therefore distinguish successful build
and static partial checks from the still missing vendor /boot compatibility. The
Google Apps build was not started after the test was terminated.

A separate compiler sample on 8. November limits the policy conflict to two concrete
differences. Huawei's kernel defines `CAP_PERF_EVENT=38` and the SELinux permission
name `perf_event` in `capability2` / `cap2_userns`. The new framework knows there
`perfmon`, but not this Huawei name. An addition to the old name in the `common cap2`
of a local CIL copy fixes this resolution error without adding Allow rules. The core
designation seeks authorizations based on its name; a mere renaming in the vendor
would therefore not be an equivalent proof.

After that, the compiler reports exactly the conflict being investigated for `fuseblk
/`: the framework awards `fuseblk`, Huawei on the other hand `vfat`. A second isolated
sample only removes the competing framework line from the copy and retains Huawei’s
unchanged assignment. Thus, the native common compile with policy version 30 exists.
As with the existing init load path, `-N` is set; this is not a neverallow test. All
original inputs and the finished system image are unchanged. Before a takeover, the
examination of the framework accesses with the old label, a targeted implementation in
the device build as well as the regular new building and the runtime test are missing.
[Isolated compiler detection](../reports/policy-huawei-compatibility-probe.json)

### Pass vendor tests after correction

On 8. November at 18:58 UTC, the regular newly built vanilla image passes both
previously failed tests: `checkvintf` reports compatible, and the unchanged Huawei
vendor CIL files compile together with the new platform to policy version 30. The
output messages above document the previous status. The Google Apps build was launched
for the first time.

The device-specific framework matrix exactly complements the 63 Huawei HIDL instances
that actually exist as optional. This does not provide new clients and does not change
any required platform HAL contracts. [Matrix
detection](../reports/huawei-vendor-matrix.json), [VINTF
result](../reports/vintf-vanilla.json).

Patch 025 activates the Huawei permission name `perf_event` via
`BOARD_SEPOLICY_M4DEFS` exclusively for LYA and retains the `fuseblk` assignment given
by the vendor to `vfat`. The SELinux permissions are still assigned to the kernel by
their name; existing permission IDs are retained. `reqd_mask/access_vectors` is a
symlink to the same private file and does not need a second patch.

The compiled Allow vectors show only the required additional `mount` / `unmount`
privileges from `fuseblkd` to `vfat` compared to the isolated laboratory test. The
separate unprivileged process does not get them; his Neverallow rule for LYA now also
includes this label. MediaProvider and Vold already have their required accesses via
attributes; their checked file, directory and file system rights remain unchanged.
[Source and access verification](../reports/huawei-policy-source-checks.json), [Common
compilation](../reports/policy-vanilla.json).

This remains an offline proof. Actual policy selection and loading in Huawei kernel,
HAL clients, and Android 17 - BPF have not yet been verified by a LineageOS launch.
The native init compile continues to use `-N`; the result does not replace a complete
neverallow check of the old vendor.

Current phase and log file are in `work/pipeline.json`; detailed logs remain under
`logs/`. The pipeline stops at the first build or test error. After each finished
image, follow size /content check, native VINTF against the captured vendor files,
and native joint SELinux compilation. None of these scripts install anything on the
phone.

The additional size estimate for Google Apps reads 1.383.739.392 free bytes in the
vanilla file system and counts 805.356.445 bytes of selected Google inputs including
the compound APK parts. Not selected are the replaced GMS - APEX and the tablet
variant `VelvetTitan`. This leaves around 552 MiB computational scope before metadata,
overlays and other build differences. This is not a final size release and does not
change a partition. [Preliminary estimate](../reports/gapps-storage-preflight.json)

The actual BPF objects and init rules of the finished vanilla image have also been
tested. The previous Netd analysis is confirmed by identical program and map sections and
icon references; the Android 17 - BPF start blocker still exists. [Artifact
proof](android17-bpf-contract.md#confirmation-on-the-built-vanilla-image).

### Continuation after computer crash

The computer crash on 8. November interrupted the Google Apps build at 169.320 of
216.117 actions (78%). On the same day at 22:19 MEZ, the existing output continued
incrementally. Source status, prepared Google inputs, product and build goals are
preserved; it has not been resynchronized nor output removed. The remake
/Soong graph check can display its own percentage counter before Ninja counts the
remaining actions. The subsequent ninja run counts 47.332 actions; the previous
progress is thus not lost.

The normal buildwrapper reserves in advance 160 GiB free space. In this continuation,
most of the build products were already created and around 114 GiB was still free. The
separate resume supervisor keeps the same pipeline and sync locks, continues to use
ninja, 16 jobs and `GOMEMLIMIT=44GiB`, and subsequently performs the regular image,
VINTF and policy audits. It checks the free space every 30 seconds and only finishes
its own build process group in an orderly manner if less than 16 GiB remains. the
general ex-ante test has not been switched off; Partitions and image sizes have not
been changed. [Resume detection](../reports/gapps-build-resume.json)

After strong fluctuations in the free space, an additional guard with 32 -GiB limit
and five seconds check interval for the same build group was started. Free space
recovered without cache extinction from around 62 to 78 GiB; the exact source of
temporary occupancy is not proven. [Space test](../reports/gapps-space-audit.json),
[Additional guards](../reports/gapps-build-space-guard.json).

Current status and log remain visible as before over `scripts/status.py` and
`work/pipeline.json`. The continuation log is
`logs/build-gapps-resume-20261108T211912Z.log`.

The sequel is complete: the build ended all 47.332 actions on 8. November around 23:04
MEZ were successful; by 23:05 MEZ all three regular final exams were also successfully
completed. The raw EXT4 system image comprises 3.741.319.168 bytes and fits into the
unchanged system partition. It includes LineageOS 24.0/Android 17, VNDK 28 for both
ABIs as well as Google Play Services, Play Store and Google Services Framework.

The [Image report](../reports/image-gapps.json) confirmed size and content; the
[native VINTF test](../reports/vintf-gapps.json) is compatible with the captured
vendor- /ODM-Dateien. The Common Platform- /Vendor-Policy [Compiled successfully for
Policy version 30](../reports/policy-gapps.json). Your compile uses Init like
Android’s `-N`; this check does not replace an actual policy load or a LineageOS
launch. Google login and play function are also only verifiable on the device.

The finished image is below `work/out-gapps/target/product/lya/system.img`. Its SHA -
256 is `5e21369e5d1aeeb79fe718cfce252874aba7ff91be75bf10b1c5c193d87ec16e`. Both
placekeepers were terminated without an abort signal; at the end, around 53 GiB was
free. No buildcaches were deleted and no phone actions were performed.
`work/pipeline.json` now reports `system_images_built_and_statically_checked` /
`finished`; the release `flash_ready` remains explicitly incorrect due to the pending
device check.

### Incremental new building with verified CLAT correction

After the successful CLAT device tests were conducted on 9. In November between 00:50
and 00:52 MEZ both system images were successively rebuilt incrementally. By 00:53
MEZ, the additional APEX object proof was also completed. No source sync, Kernelumbau
or telephone flash was necessary for this. The previous test reports are preserved
under `work/clat-checksum-fix/before/reports/`; the above-mentioned earlier image
hashes describe the historical builds.

Both raw EXT4 images continue to include 3.741.319.168 bytes:

| Variant and path | Current SHA-256 |
| --- | --- |
| Vanilla: `work/out-vanilla/target/product/lya/system.img` | `45c27b6b4a7f669ce15dda105b24dbd214d4a6bd4100ad6bc492ce4ca700354a` |
| Google Apps: `work/out-gapps/target/product/lya/system.img` | `48b331dd868e0819e694e2f0ace7e22932689c703ed0c8ee301cd3d332be1e2e` |

The full image checks, native vendor /ODM VINTF check and platform
and vendor policy compilation for version 30 pass for both variants. For GApps, the
presence of Play services, Play Store and GSF was again explicitly requested. The
policy compilation continues to use `-N`; an actual policy load remains to be checked
separately.

| Variant | Image | VINTF | Policy | BPF from finished image |
| --- | --- | --- | --- | --- |
| Vanilla | [Bericht](../reports/image-vanilla.json) | [Bericht](../reports/vintf-vanilla.json) | [Bericht](../reports/policy-vanilla.json) | [Bericht](../reports/bpf-built-image-vanilla.json) |
| Google Apps | [Bericht](../reports/image-gapps.json) | [Bericht](../reports/vintf-gapps.json) | [Bericht](../reports/policy-gapps.json) | [Bericht](../reports/bpf-built-image-gapps.json) |

From each **finished system image** the tethering CAPEX, from it the APEX payload and
from it `etc/bpf/mainline/clatd.o` was read. Both objects have the SHA-256
`9dc614201d9cc39048698752ab97ef893290ecf02ae13c804cccb16c8a52a8e3` tested on hardware.
The previous Netd object contract will be retained. [Build/test/extraction
protocol](../reports/clat-checksum-systemimages.json), [General
report](../reports/clat-checksum-fix.json).

At the completion of this imagebuild, the CLAT programs on the Helper50 kernel were
still running in the interpreter. The
[XADD-Port](kernel-rebuilt-modules.md#kernel-legacy-xadd-and-real-clat---jit-execution)
subsequently tested on the device also performs the same object bytes with actual
normal and hardened JIT. For this purpose, only kernel and matching Ramdisk were
renewed; the system images and their hashes remain unchanged and were not flashed on
the phone. **LineageOS has not yet launched**, Google login is not tested and the full
Android 17 - BPF and loader contract remains open.
