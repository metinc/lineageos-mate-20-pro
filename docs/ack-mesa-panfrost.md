# Mesa Panfrost Android build candidate

Mesa source is the existing AOSP checkout at commit
`875160ed32cc5bc32777fa04870a0a57ed38c987` (26.1.0-devel); libdrm is
`12b44e2c3b5186a7e84a5f21830b077cb8587861`. The source tree itself was not
modified. An isolated hard-linked source copy replaces just `clc_helpers.cpp`
with the LLVM 23 compatibility patch in `patches/mesa-android/`.

The host shader tools `mesa_clc`, `vtn_bindgen2` and `panfrost_compile` build
and execute from `work/ack-mesa-host/build-tools-llvm23/`. Two packages were
downloaded without installation into `work/ack-mesa-host/packages/` and checked
against the locally installed Arch sync database: `spirv-llvm-translator`
23.1.3-1 and `libclc` 23.1.4-1. Their SHA-256 values and the patch hash are
recorded in `reports/ack-mesa-panfrost-host.json`. They are host build tools,
not GPU firmware or phone binaries.

The two isolated Meson builds use the existing AOSP Clang, generated Android
NDK sysroot, Bionic CRT objects and the exact libdrm already present in the
vendor staging tree. They compile Mesa EGL, GLES 1/2 and Panfrost Gallium for
both ARM64 and ARM32. The configured target is Android API 31 with Mesa's
Android platform level 35 and the product's Android 17 platform CRT objects.
Mesa's `android-stub=true` generates temporary link-only libraries: these are
not included in the candidate and must never be installed as Android runtime
libraries. The cross files, setup/build logs and native tools remain under
`work/ack-mesa-host/`.

Run `python3 scripts/prepare_ack_mesa_candidate.py` once to make an isolated
candidate in `work/ack-mesa-host/candidate/`. It changes the EGL and GLES
SONAMEs to Android loader suffix `_mesa`, removes build-only RUNPATH entries,
checks the ELF class and architecture and records hashes. The candidate is not
an Android image and is not installed on the phone. It must be rebuilt rather
than silently overwriting an existing candidate.

All eight staged binaries pass the existing `scripts/check_ack_elf.py` against
the matching Android 17 system/vendor library dependency graph, including its
Bionic symbol-version handling. The additional 32-bit `libz.so` was extracted
from the frozen system image and matches the previously extracted copy.
Dependency paths and hashes are in the host report. This is an offline ELF
check, not proof of Android linker namespace access, EGL initialization, mapper
compatibility, GPU execution, display output, or protected buffers.

The current build uses Mesa's fallback Android gralloc path when neither a
legacy CrOS gralloc module nor the IMapper integration is available. It can
infer the first fd and linear RGB stride from the native window buffer, but
this is not proof that the minigbm mapper and arbitrary SurfaceFlinger buffers
are imported correctly. A matching mapper implementation and explicit render
node/display node selection are required before the candidate is installed.
The present display driver still copies into the boot framebuffer; direct
scanout and the DSS IOMMU remain unfinished.

## Display device selection candidate

The current upstream minigbm initialization probes render nodes first. Once
Panfrost registers a render node, that order can select the GPU instead of the
LYA display allocator. `003-minigbm-select-display-driver.patch` adds the
optional `vendor.minigbm.drm_driver` property: when present, it searches the
primary DRM cards for an exact driver name and fails rather than silently using
a different backend. `004-composer-select-display-driver.patch` adds the
optional `vendor.hwc.drm.driver` filter to drm_hwcomposer; its named-driver
scan tolerates gaps in card numbering. Neither property is enabled in the
product yet. The existing product still selects `/dev/dri/card0` and the image
on the phone remains unchanged.

A future integrated image needs both properties set to the display DRM driver's
actual name, a wildcard card path for the composer, and correct permissions and
SELinux property access in *every* process loading the mapper. The current init
and ueventd rules explicitly name card0; they must be replaced and verified
before claiming dynamic numbering. GPU render-node access and Mesa's node and
buffer import selection also remain separate work. This pinned Mesa source's
`platform_android.c` already supports exact render-driver selection through
`drm.gpu.vendor_name`; a future candidate can request `panfrost` there instead
of assuming `renderD128`. Property access and runtime behavior are untested,
and that selection does not resolve native-buffer import.
Minigbm also classifies rendering as software from `ro.hardware.vulkan=pastel`
even if GLES is switched to Panfrost. In that mode its lock path skips the
usual CPU-usage check; keeping Pastel for the first GLES-only milestone therefore
does not establish the intended hardware-rendering buffer-lock semantics.

`python3 scripts/test_ack_graphics_driver_selection.py` compiles the actual
selection functions from the locally patched source with mocked DRM nodes. It
checks exact name matching in both helpers, plus a Panfrost node before the
display, card-number gaps, failed creation and descriptor cleanup in the
allocator helper. It does not exercise the composer's outer scanning loop.
This is host evidence only; it does not prove Android property access, KMS
operation or DMA-BUF import.

The targeted Android module build of allocator, mapper and composer completed
successfully for the configured product, including 32-bit and 64-bit minigbm.
It emitted an existing `offsetof` warning in `cros_gralloc_helpers.h`.
Built-file and patch hashes are recorded in
`reports/ack-graphics-driver-selection-build.json`. The property strings are
present in the resulting 64-bit allocator library and composer executable;
no system or vendor image was rebuilt or installed from these outputs.

The module build replaces three mutable files in `out/gapps`, while the already
verified V11 vendor image and its staging tree remain unchanged. The diagnostic
handoff generator checks the original hashes and, only for files listed with the
same hash in the frozen vendor-image manifest, accepts the corresponding V11
staging copy. It records each substitution and hashes the staged copy as a build
input. `scripts/test_ack_frozen_graphics_input.py` verifies acceptance of the
exact copy and rejection of missing, altered, unrelated and traversal inputs.
This does not substitute the new module build into the existing vendor image.

## Isolated Android integration stage

`device/huawei/lya_ack_mali/` holds the experimental vendor permissions,
DRM-selection properties and policy additions. `scripts/stage_ack_mali_vendor.py`
checks the frozen V11 vendor files and the recorded Mesa and Android module
hashes, then builds a separate staging tree under
`work/ack-mali-vendor-candidate/vendor`. It adds Mesa for both ABIs, the
name-selecting allocator/composer, dynamic DRM-node permissions and the
corresponding vendor properties. The `0666` DRM device modes are a bring-up
choice; SELinux remains in force and actual per-process access is untested.

`scripts/stage_ack_mali_system_props.py` separately stages a system `build.prop`
that selects `mesa`, `panfrost` and `skiaglthreaded`, retaining Pastel for
Vulkan. No system image is changed. `scripts/build_ack_mali_policy.sh` built the
new vendor policy and passed the Android neverallow checks, restoring the staged
base BoardConfig afterward. That policy was also linked against the actual
frozen V3 system policy with `secilc`; `checkfc` accepted the combined contexts
and matched all eight Mesa library label cases. Its exit 2 reflects warnings
for unrelated unmatched test contexts. `host_init_verifier` passed for the
staged vendor tree. The compiled policy was copied into the isolated stage.

The full stage report is `work/ack-mali-vendor-candidate/stage-report.json`.
This is not an Android image and was not installed. In particular, loader
namespaces, property visibility from app mapper processes, device permissions,
actual GPU import/rendering and direct scanout have not been verified.

## Isolated system and vendor test images

`scripts/prepare_ack_mali_images.py` created separate V1 images from the frozen
V3 system and the Mali vendor stage. The system image changes the EGL/GPU and
RenderEngine properties; its earlier recorded control files otherwise match the
frozen image. It was relabeled and passed readback and `e2fsck -fn`. The vendor
image was rebuilt from the staged tree, and all 105 regular files were read
back and hashed. The original system and vendor images were not modified.

`check_ack_mali_images.py` checked all 124 vendor inode labels and verified the
combined Android init configuration against the new pair. Their hashes and
limits are recorded in `reports/ack-mali-images-v1.json` and
`reports/ack-mali-images-check.json`. The separate image reports allow the
existing handoff generator to retain its full image and control-file checks;
the 2400-second return watchdog remains part of the candidate. No image has
been uploaded, flashed, mounted on the phone or boot-tested. GPU execution and
real scanout are still prerequisites for the requested combined hardware test.

V60 also builds with the new image hashes, the complete handoff checks and the
2400-second return watchdog (`reports/ack-mali-kernel-v60-build.json`). Its
embedded GPU and DSS IRQ nodes remain disabled, and its CMA allocator property
is absent. Since the new system selects Mesa while no GPU has been activated,
this is an integration build and is not ready to flash or use as a GPU test.

## Shared DMA-BUF GPU diagnostic

`lya-gpu-dmabuf-test.c` opens the display DRM device by driver name, allocates
and exports a 256x256 dumb buffer, imports it as a linear ABGR8888 EGLImage on
surfaceless EGL, and requires a renderer string identifying Mali/Panfrost. It
renders three colors through a GLES framebuffer and checks both GLES readback
and the DMA-BUF mapping after `DMA_BUF_IOCTL_SYNC` and `glFinish`. This is a
real-render test only if run successfully on the phone with the intended GPU;
renderer text alone is not job-completion evidence. The test makes no KMS
commit and cannot establish direct scanout or display interrupt semantics.

`scripts/build_ack_gpu_dmabuf_test.py` builds the ARM64 Android-Bionic binary
against the pinned candidate Mesa libraries. The bootstrap linker was exercised
under QEMU through the usage path; its default linker configuration was absent
in that host environment, so this does not establish the phone's linker namespace
or pre-init execution environment. The program is not yet staged in the
native diagnostic boot and has not executed on the phone. See
`reports/ack-gpu-dmabuf-test-build.json`.

The host now also prepares a small standalone diagnostic bundle using the
actual bootstrap linker extracted from the pinned system image, the test and
the hash-checked Mesa dependency graph. The 9 MB compressed archive has been
read back and its file hashes verified. Its explicit linker invocation reaches
the test's usage path under QEMU even without Android init; that check does not
exercise EGL initialization or the device. The bundle is not integrated into
the diagnostic initramfs, staged on the phone or invoked during boot. A native
runner must supply an executable temporary filesystem, GPU/DRM device access
and a bounded recovery path before use. See
`reports/ack-gpu-diag-bundle-v1.json`.

`lya-gpu-scanout-test.c` extends the GPU diagnostic to two 1440x3120 linear
buffers. It requires the direct-diagnostic DT options, renders and reads back
both buffers with Mesa before any display submission, and uses DRM SETCRTC and
a PAGE_FLIP event for their two presentations. It never redraws a submitted
buffer and relies on the diagnostic kernel to retain it until reboot. A KMS
event is not sufficient proof of direct RDMA or visible pixels: collect kernel
register readback, interrupt evidence and the display/camera result as well.
The ARM64 binary and its pinned Bionic/Mesa bundle V2 were built and their
usage/missing-DT paths exercised under QEMU; neither GPU rendering nor KMS has
been run on the phone. See `reports/ack-gpu-scanout-test-build.json` and
`reports/ack-gpu-diag-bundle-v2.json`.

## Physical two-buffer diagnostic

V82 supersedes the pre-device-test statements above. On the phone, the frozen
bundle reported `Mali-G76 MC10 (Panfrost)`, completed two GLES renders and
verified both DMA-BUF readbacks. The kernel logged two distinct direct RDMA
addresses, a pageflip event and Panfrost job interrupts; the camera showed the
red and green test frames. Eight CPUs, three `schedutil` policies, USB ADB and
UFS HS-Gear3 with two lanes remained available. The detailed evidence and
limits are in `reports/kernel-ack-keymint-test-v82-device.json`.

Both submitted buffers are still retained until reboot. The test does not
establish when a previously displayed buffer can safely be written again and
does not establish that Android's SurfaceFlinger uses Panfrost. Those remain
necessary for a usable Android graphics path; the short test also does not
establish sustained performance or absence of underruns.

V84 supersedes the retained-buffer limitation for the explicitly opted-in
recycle diagnostic. After a new address and its subsequent FRAME_END were
observed, the predecessor's read fence was signaled. A test reused the same
two DMA-BUFs for six further GPU-rendered frames; before each write it checked
that the old buffer's fence had completed and the current buffer's fence was
still pending. The camera showed red, green and blue frames, and the IRQ trace
recorded all eight direct addresses and matching frame ends. See
`reports/kernel-ack-keymint-test-v84-device.json` and
`reports/ack-dss-recycle-v84-device.json`. This is a short diagnostic, not
evidence of sustained workload safety or Android hardware acceleration.

### V84/V85 device results (2026-11-14)

V84 rendered alternating RGB frames with Mesa on Mali-G76 and directly scanned
out two DMA-BUFs. Six buffer rewrites, seven page flips and corresponding GPU
job and display interrupts were observed. A replaced buffer's read fence was
released only after a later hardware frame completed with the new address. This
is a short diagnostic, not a sustained scanout validation.

V85 started the Android 17 image using the same GPU and direct-scanout kernel.
Under enforcing SELinux, Mesa could not identify the DRM render device and
SurfaceFlinger aborted. Setting the temporary trial to permissive and setting
the two vendor display-driver properties let SurfaceFlinger initialize:
`GLES: Mesa, Mali-G76 MC10 (Panfrost), OpenGL ES 3.1 Mesa 26.1.0-devel`.
Its open descriptors included `renderD128`, and the Panfrost job interrupt
counter reached 394. This proves actual GPU use, not a functioning UI.

The first Android display updates programmed direct RDMA addresses; a pipeline
state guard then failed during another update and DRM composer reported commit
errors. The camera showed a dark panel. A concurrent atomic state check while a
commit changes the RDMA address is a plausible cause, not yet proven. The next
candidate serializes the guard and register transition and reports exact
registers on mismatch. The Android run used permissive SELinux and a diagnostic
battery configuration without the Android battery power-supply model. Reference
Android and both partition hashes were verified after the trial. Full details:
`reports/kernel-ack-keymint-test-v85-device.json`.

### V86: Android scanout and remaining blockers

With the V86 commit/guard serialization, Android used Mesa/Panfrost and
repeatedly switched direct-scanout addresses `0x94300000`, `0x95500000` and
`0x96700000`. The boot animation was visible on the phone. GPU job interrupts
increased beyond 5,000; USB remained usable and kernel taint was zero.

Enforcing SELinux still blocked device discovery, so this test deliberately used
permissive mode and set the display-driver selection properties at runtime.
The targeted two-uevent-path policy and vendor-init property permission were
subsequently compiled, including Android's neverallow checks, but have not yet
been included in a booted image.

The 32-bit Zygote aborted because Mesa's vendor linker namespace lacked
`libz.so`. A verified copy of the corresponding system library placed in a
RAM-backed, executable vendor-lib mount allowed it to progress; this is a
temporary test workaround, not a persistent image fix. Setup then failed to
allocate its full-screen buffers with `-ENOMEM`; `/proc/meminfo` showed
`CmaTotal: 131072 kB` and `CmaFree: 0 kB`. Consequently a visible and usable
setup screen, frame-time results and reliable application rendering remain
unproven. Occasional DRM composer `EBUSY`/`EINVAL` commits also remain to be
investigated. See `reports/kernel-ack-keymint-test-v86-device.json`.

A follow-up V87 candidate reserves 512 MiB CMA (`CONFIG_CMA_SIZE_MBYTES=512`)
instead of the exhausted 128 MiB. It is built and host-checked, but has not
been flashed or tested; increasing the reserve is a diagnostic capacity change,
not the eventual replacement for correct non-contiguous GPU/DSS mappings. The
reference kernel was restored and read back before the V86 Android handoff;
after the subsequent reboot USB ADB did not yet return, so reference Android
boot completion and post-reboot hashes remain unverified for that return.

### Isolated vendor image V2

`work/ack-mali-vendor-v2/vendor.img` adds the build-matched 32-bit `libz.so`,
labels it as a same-process HAL dependency and installs the narrowly scoped DRM
uevent and vendor-init property policy. The source system image is reused. The
image assembler linked its policy against the actual frozen system CIL, checked
the filesystem and read back every vendor file. A separate check validated 125
filesystem labels, combined init and 48 transitive same-process graphics-library
labels, including 32-bit Mesa and `libz.so`.

These checks are host-only: V2 has not been copied to or booted on the phone.
The `android-init` watchdog and flash preflight must be paired with this image's
hash before it can be used. Relevant reports are
`reports/ack-mali-vendor-v2-image.json` and `reports/ack-mali-images-v2-check.json`.

V88 combines the verified V2 vendor image with 512 MiB CMA and the guarded
Android GPU handoff. Its kernel image is
`artifacts/kernel-ack-keymint-test-6a2428f21631/kernel.img` (SHA-256
`6a2428f216314f5786537350c3a686418af10527f57c72312c51609714392f62`),
paired to vendor SHA-256
`58b9c23ba0b19ff68c8a7c10555cc731182af9f43ec94fd4a9622e9ee3986055`.
It is host-checked only; no claim is made about actual free CMA, enforcing
SELinux, 32-bit applications or visible UI. The separate staging helper checks
reference boot/root/partitions, creates and verifies a fresh plaintext vendor
inode, and preserves the currently selected vendor before replacement. It has
not yet run on the phone. Relevant checks:
`reports/kernel-ack-keymint-test-v88-preparation.json`,
`reports/ack-mali-vendor-v2-verified.json`, and
`reports/ack-mali-images-v2-final-check.json`.

### V88: enforcing bring-up and a fence stall

V88 booted with 512 MiB CMA. The V2 vendor image loaded 32-bit Mesa without the
previous runtime library mount. With SELinux enforcing, SurfaceFlinger reported
`Mesa, Mali-G76 MC10 (Panfrost)`, opened the render node and issued jobs. Vendor
DRM-selection properties were present. App rendering was denied access to the
two specifically labelled DRM uevent files. The test was then switched to
permissive; both Setup Wizard and System UI opened the Panfrost render node and
the setup screen was physically visible. The user reported no response to touch.

A read-only `pidfd_getfd` / sync-file diagnostic showed unsignaled Panfrost
scheduler fences and unsignaled `lya-dss` scanout fences on the same DMA-BUFs;
SurfaceFlinger also logged fence waits and the composer logged `EBUSY` / `EINVAL`
commits. ACK's Panfrost job submission conservatively treats every referenced BO
as writable. A cyclic dependency between an active or queued scanout buffer and
a later render job is plausible but not established by those observations alone.
The 512 MiB reservation retained free CMA during this failure, so the previous
128 MiB capacity issue does not explain this particular stall. See
`reports/kernel-ack-keymint-test-v88-device.json` and its hashed evidence.

An app-domain uevent read rule excluding Android's `isolated_app_all` domain
passed Android's policy build and neverallow checks. It was subsequently
included in V3/V4. Isolated processes do not receive this sysfs access; their
actual graphics behavior remains to be tested.

### V88b: GPU client composition comparison

With the same V88 kernel and V2 vendor image, SurfaceFling debug transaction
1008 forced all application layers through GPU client composition while the
client target continued through direct DSS scanout. SELinux was temporarily
permissive. Both SurfaceFlinger and application processes opened the Panfrost
render node, the camera showed the Android setup UI, and the user confirmed
that touching the UI and moving a font-size slider worked. The user also
confirmed the language list scrolled, but described it as very delayed or
janky. Screenshots and hardware counters are linked from
`reports/kernel-ack-keymint-test-v88b-device.json`.

The recorded 62-frame scroll sample had 55 janky frames, a 109 ms median
frame time and a 150 ms 90th percentile. The kernel log recorded repeated
alternating direct RDMA addresses about 97 ms apart; each direct update still
waits for multiple display events to preserve buffer release ordering. The
sample also included eight `EBUSY` and eight `EINVAL` composer commits. No
permanent GPU-fence wait or direct-pipeline fault was observed during this
comparison. Eight CPUs, schedutil, USB ADB and UFS HS-GEAR3 / two lanes /
FAST_MODE / HS_RATE_B were observed. These results do not prove long-term
synchronization correctness or smooth performance.

A device-opt-in composer property was implemented and 18 related host unit
tests passed. Vendor V3 contains the rebuilt composer, its opt-in property and
the app uevent rule; its image/init/label checks passed on the host. V3 and its
paired kernel are not yet device-tested, and isolated app uevent access remains
a separate unresolved constraint under enforcing SELinux.

Android's current platform policy explicitly prohibits direct GPU character
device access for `isolated_app_all`, except `isolated_compute_app`; see
`work/android/system/sepolicy/private/isolated_app_all.te` (SHA-256
`e65adb199d7fc26cd716f4e376f6068edcd3c350647f121e8d5937fa9bca4ad9`).
Therefore the missing isolated-app uevent permission alone is not evidence
that isolated processes should be granted a render node. A future WebView or
isolated-process test must establish which process actually performs GPU work
and whether the intended isolation architecture works before changing policy.

### Software-renderer fallback status

The V90/V92 Mali system image selects `ro.hardware.egl=mesa` and the GLES
RenderEngine; `ro.hardware.vulkan=pastel` remains available separately. The
property is a read-only boot property, so a live toggle to ANGLE/SwiftShader
has not been established. The earlier V48 software-rendering image pair is
still present and its complete SHA-256 values were rechecked:
`artifacts/android17-ack-graphics-system-8f57c7619366/system.img`
(`8f57c76193667dc932bac9cda3e487d6dcc98f7537018e09674f11c69ce5de72`)
and `artifacts/android17-ack-graphics-vendor-4e4ac2d25de5/vendor.img`
(`4e4ac2d25de58fe6cd6655f994eaa3acdd925e89fa4cbd20665123f72225c08b`).
V48 previously booted that pair; this does not prove a verified runtime switch
or that the old pair can simply be substituted into the V92 guarded handoff.
Those distinctions remain part of the fallback acceptance criteria.

The Android EGL loader provides a possible less invasive selection mechanism:
in its default driver-selection path it checks `persist.graphics.egl` before
`ro.hardware.egl`; explicit GraphicsEnv ANGLE or native selections take other
paths. The live V90 session reported `persist.graphics.egl` unset, Mesa as
the read-only EGL choice and Pastel as the Vulkan choice. Its 32- and 64-bit
system ANGLE EGL/GLES libraries and vendor Pastel Vulkan libraries were
present. The captured file listing is
`work/kernel-ack-6.18/keymint-test-v90-device/software-libraries-photo-page.txt`
(SHA-256 `1092007b5012fb1086406b15bf62e1e8bd871992516e615ef5a1340c9c7ebfa0`).
This is only source and file-presence evidence: no property was changed, and
it does not prove the actual renderer chosen, 32-bit renderer operation, restart
behavior, SELinux access, or a working fallback. Already loaded processes
cannot be assumed to change renderer when the property changes. A controlled
future boot/process test must establish those details.

### Direct-buffer addressing

The active diagnostic does not reuse the bootloader's translation tables for
new buffers: it requires the observed global and physical D2 stream bypass
bits, and its allocator/importer require a contiguous 32-bit physical range
whose mapped DMA address matches that range. An existing Linux IOMMU domain on
the display device rejects this backend. Host models for DMA identity,
physical contiguity, range/overflow, guarded register programming and separate
LPAE table construction pass. The LPAE builder is not enabled in the active
direct path; these checks do not establish scatter-gather scanout or long-term
cache and fence correctness on the device.

The current import callback additionally uses
`drm_gem_dma_prime_import_sg_table_vmap`, which asks the exporter for a kernel
virtual mapping even when the opt-in path scans out directly. This is not a
CPU pixel copy, but it means imports can fail for otherwise usable DMA-BUF
exporters that cannot provide `vmap`. Removing that requirement needs a
separate direct-only import path and a check that no remaining callback expects
the mapping; the shared shadow-copy path must retain its mapping requirement.
The current contiguous CMA-backed Mesa/minigbm test does not establish general
DMA-BUF importer compatibility.

V93 removes the shadow-plane begin/end CPU mapping calls for the direct path
while preserving them for the fallback copy path. Focused host tests cover
both dispatch paths and a fallback mapping failure. It still uses the vmap
import helper described above, so it does not yet support exporters without
vmap. The V93 kernel was built and packaged after device-tree, identity-map,
boot-map, checkpoint and recycle-host checks; its package SHA-256 is
`ac0c3fa49a54dfa002547ccb4624ba45628e7a04dfa7c6c8ca4d01296917a04b`.
V93 subsequently passed the on-device two-buffer GPU render/readback and six
reuse/fence checks, with GPU job and display interrupts. The running Android
17 setup screen also reported Mali-G76/Panfrost and client composition with
SELinux enforcing; both SurfaceFlinger and setup had the render node open.
All CPUs were online and UFS used HS Gear 3 with two lanes. The reference
kernel was restored and read back before the test's guarded Android handoff.
Physical V93 scroll and any performance improvement are not yet established;
the underflow diagnostic was enabled but needs continued observation under
interaction. See `reports/kernel-ack-keymint-test-v93-preparation.json` and
`reports/kernel-ack-keymint-test-v93-device.json`.

In V93, three automated ADB swipes moved the language list; the resulting
contents were captured both by screencap and the physical camera. With
enforcing SELinux and client composition, Android `gfxinfo` recorded 35 frames,
31 janky, with a 109 ms median and 109 ms p90. During the corresponding
window, the kernel logged 36 direct-address updates; 34 short intervals had a
96.947 ms median and consecutive updates advanced the active-start sequence
by three. No diagnostic underflow warning, direct-update failure or GPU
temperature/vote shutdown appeared in that kernel-log sample. This is a short
synthetic-input test, not physical touch or a long-term synchronization proof;
the one-shot underflow monitor may miss events. Skipping per-commit shadow
mapping did not demonstrate a meaningful speedup over the earlier sample.

### Combined milestone evidence and remaining work

| Requested result | Evidence so far | Remaining verification |
| --- | --- | --- |
| GPU rendering and direct scanout in a diagnostic boot | V84 rendered and recycled two shared buffers, observed GPU and display IRQs, and checked fences. | Six reuses do not establish sustained buffer-lifetime safety. |
| Android 17 uses Mali with direct scanout | V88b observed Panfrost, direct addresses and real touch/scroll; V90 observed Panfrost and direct addresses with enforcing policy and the opt-in composer planner. | Repeat physical touch and scroll on the enforcing V90/V92 configuration; V88b used permissive policy and a debug transaction. |
| Usable scrolling and diagnostics | V88b recorded 62 frames, with a 109 ms median and 150 ms p90; V90 programming logs show a 96.891 ms median in the long burst. | Investigate wait phases and `EBUSY`/`EINVAL`; V92 underflow and fence changes are not device tested. Programming intervals are not a presentation benchmark. |
| USB, eight CPUs, CPU scaling and UFS HS | V90 USB ADB, CPUs 0–7, schedutil and UFS HS Gear 3/two lanes were observed in the same boot. | Recheck during the combined interactive test and after reference restoration. |
| Conservative GPU power and thermal control | The diagnostic uses the Huawei-supported minimum OPP and guards votes and temperature; host models exercise its emergency path. | Validate thermal shutdown and sensor-failure behavior on hardware without assuming ordinary rendering proves them. |
| Selectable software fallback | The prior software image pair is preserved with verified hashes. | Prove a deliberate selection and boot with the current integration; an immutable boot property is not a runtime switch. |

V92 is a prepared candidate, not a hardware result. Display cold start,
suspend, Vulkan acceleration, overlays, AFBC and protected content remain
outside this first milestone as agreed. Battery gauge reporting and isolation
behavior are separate from proof of the GPU/direct-scanout milestone.

### V90: enforcing Android with the selected client planner

V90 uses vendor V4, whose composer selects the client-composition planner when
`vendor.hwc.drm.force_client_composition=1`. The phone booted Android 17 with
SELinux enforcing; SurfaceFlinger reported `usesClientComposition=true` and
`Mesa, Mali-G76 MC10 (Panfrost)`. SurfaceFlinger and Settings had the Panfrost
render node open, all eight CPUs were online, and the GPU job and DSS interrupt
counters were nonzero. The Settings version activity was opened for the user's
photograph. Read-only live evidence is recorded in
`work/kernel-ack-6.18/keymint-test-v90-device/live-graphics-photo-page.txt`
(SHA-256 `cf309f70f19bb3a889f5f41dca91884ca96e443bda37564b0cf91d94357fd3bf`).
The reference kernel and ramdisk were verified before the Android handoff.

This snapshot does not independently prove physical touch response or scroll
performance for V90, buffer-release correctness under sustained load, or
isolated-process GPU access. The earlier V88b physical scroll remained janky.
The current direct path intentionally waits for multiple display events before
recycling a buffer; its ordering and performance still need investigation.

Offline analysis of the V84 IRQ trace found that each newly observed address
reached its first separate `FRAME_END` about 17.456 ms after `ACTIVE_START`;
the eight observed address changes had no combined start/end interrupt. See
`reports/ack-dss-frame-timing-v84.json` and the reproducible analyzer
`scripts/analyze_ack_dss_frame_timing.py`. This is a small diagnostic sample,
not an Android frame-rate measurement or proof that all older DMA reads are
complete. In particular, it does not justify removing the extra refresh or
changing the existing buffer-release rule without stronger hardware evidence.
Within the same diagnostic trace, median short-interval spacing was 16.153 ms
for TE (452 intervals), 32.310 ms for active-start (19 intervals), and
32.306 ms for frame-end (225 intervals). Three 32.3 ms intervals are about
96.9 ms, consistent with the V90 programming-log cadence and the direct path's
three refresh/wait phases. This correlation identifies where to instrument
the next test; it does not prove which waits are removable or imply that TE is
itself safe buffer-release evidence.

The diagnostic event-order tracker is in
`lya-dss-frame-observe.h`. It requires a matching active-start followed by a
separate matching frame-end and rejects coalesced or mismatched events. The
caller must arm it under IRQ gating after programming and clearing stale
interrupts, and serialize it with an IRQ-safe lock. Host tests cover stale,
coalesced, mismatched and ordered notifications. The tracker does not change
the V93 kernel, does not itself prove predecessor DMA retirement, and must not
be used to free a buffer without additional hardware evidence. An opt-in V94
candidate connects it to tracing while retaining the existing three-phase
release rule. The tracker, IRQ callback, gate-order and fallback CPU-access
host tests pass; the kernel and its device tree, identity-map, boot-map and
checkpoint checks passed. V94 is packaged at SHA-256
`706224f2c46249f4294df1c03ada7373a3e16a06afd890c3511baadcff41a198`
(`reports/kernel-ack-keymint-test-v94-preparation.json`). Traces are
observations rather than proof of safe DMA retirement.

V94 was subsequently tested in the guarded native diagnostic: Mali rendered
and recycled two shared buffers six times, and the fence checks passed. All
eight tracked starts received matching ordered frame-end observations. The
median was 49.7295 ms from tracker arm to observation, and only 0.021 ms from
observation to the existing `direct diagnostic programmed` log, which follows
the current predecessor-retirement call. See
`reports/ack-dss-frame-observe-v94-device.json`. In this small sample the first
ordered completion observed by the tracker did not precede the current release
point by a full frame; it therefore does not establish the desired safe shortcut.
No Android handoff or accelerated release was tested with V94.

The newer Huawei command-mode path waits on `vactive0_start_flag` as a
condition and clears it after the configuration step; a previously delivered
flag can therefore satisfy that wait. Our V93/V94 first phase instead always
requests a fresh refresh. This difference suggests investigating reuse of a
recent unconsumed active-start event, without changing the later release rule.
The source is `hisi_dss_init.c` from the archived HarmonyOS 4 display tree
(SHA-256 `8cbd175c41b6189f7f2ef6fdbad07a631b42b4c5a3a9126e032a770f9f97705f`).
A policy helper and host test reject stale, duplicate, zero and out-of-order
observations. Concurrent IRQ sampling, Huawei data-gate differences and
on-device safety remain important limitations of any candidate optimization.
A token is not evidence of old-buffer retirement.

V95 implements an explicitly opted-in test of that first-phase optimization:
it claims a previously unconsumed active-start no older than 25 ms, otherwise
retaining the original fresh-refresh wait. The existing later frame-end and
predecessor-fence retirement rule remains in place. In a native GPU test the
token was reused twice across eight submissions, six reuse/fence checks passed,
and one immediate direct-update interval measured 64.597 ms versus 96.910 ms
in the comparable V94 trace. A first Android attempt was interrupted by the
user pressing Power; it is not evidence of a software failure.

In a repeated V95 boot, Android 17 used Panfrost and client composition under
enforcing SELinux. Three automated language-list swipes produced 46 frames,
40 janky, with 73 ms p50 and 133 ms p90; V93's short sample was 35 frames,
31 janky, with 109 ms p50 and 109 ms p90. The comparison has small samples
and V95 had trace instrumentation enabled. During the V95 measurement window,
44 cached starts were used and direct-update intervals had a 64.633 ms median.
A separate 12-pair repeated synthetic scroll produced 252 frames, 246 janky,
73 ms p50 and 150 ms p90; the trace recorded 250 strictly increasing cached
sequences and 253 matching start/end observations. No underflow warning,
direct-update failure or GPU thermal/vote shutdown appeared in the saved
sample. These tests do not prove long-term DMA safety, physical touch response
or zero missed underflows. The reference Android and both partition hashes
were verified after return. See
`reports/kernel-ack-keymint-test-v95b-device.json`.

The next opt-in candidate protects the active-start sequence and timestamp
with a shared IRQ-safe spinlock: V95 published the fields separately, so a
reader could pair an older sequence with the following IRQ's timestamp. It
also rechecks freshness after the potentially sleeping IRQ gate acquisition;
if that window has expired, it closes the gate and requests a fresh start.
The host model covers the expiration and fallback, in addition to the existing
KMS and IRQ tests. This narrows the timing race, but preemption can still occur
after the recheck and it does not prove safe buffer retirement. Device results
must be recorded separately from these host checks.

V96 built and passed the early boot layout and graphics host checks. On the
phone its native test rendered with Mali-G76/Panfrost, completed six buffer
recycle/fence checks, recorded eight frame arms and completions and reused one
cached start. Android 17 then ran with enforcing SELinux and Panfrost client
composition. Three synthetic swipes moved the language list: 41 frames, 35
janky, 73 ms p50 and 121 ms p90. This small sample is not a controlled
performance comparison with V95 and does not replace physical-touch testing.
No matching underflow, direct-update failure or GPU fault was found in the
captured kernel log; the one-shot underflow mechanism cannot establish zero
missed underflows. Reference Android, root, boot completion, both recovery
partition hashes and real battery readings were verified after return. See
`reports/kernel-ack-keymint-test-v96-device.json` for hashed evidence.

The V97 candidate separates DMA-BUF import requirements for the two display
paths. Once direct KMS initialization has succeeded, it uses the standard DMA
import helper without requesting a kernel virtual mapping. The retained shadow
copy path continues to request the mapping it needs. Both paths retain the
existing full-buffer physical-contiguity, DMA-identity and 32-bit checks. A
host model covers an exporter that rejects vmap, both paths, and invalid
scatterlists. The model does not prove behavior with such an exporter on the
device, nor does it establish safe scanout retirement.

V97 passed the build, boot-layout, identity-map and display host checks. On
device, its native GPU test rendered and passed six shared-buffer reuse/fence
checks; Android 17 then reported Mali-G76/Panfrost and client composition and
its screenshot showed setup. The camera view was partly obscured and does not
independently establish the displayed content. A separate one-page DMA-heap
probe reached the display import path but returned `ERANGE`; the driver's
physical-address range guard rejected it. The actual physical address was not
captured, so its exact position relative to the limits is unknown. This test
does not prove a successful external import or test an exporter without vmap.
The reference Android boot, root, recovery hashes and real battery reading
were verified after return. See `reports/kernel-ack-keymint-test-v97-device.json`.

V98 enables the standard CMA DMA-BUF heap backed by the existing 512-MiB CMA
area. On the device, both a 4096-byte allocation and a 17,971,200-byte
display-size allocation imported into the display DRM device. A separate
GPU/KMS test allocated two display-size buffers from that heap, imported each
into both the display and Mesa, rendered and read back both, and completed
five buffer-reuse flips. The next render failed. A repeat with additional
diagnostics failed earlier: `glReadPixels` returned the previous green pixel
when red was requested, without an OpenGL error. The cause is not yet known;
in particular this observation alone does not establish a cache, synchronization,
GPU, or display fault. Do not treat CMA-heap buffer reuse as reliable or use
this result as proof of safe retirement. The existing display-allocated
GPU/KMS test passed six reuse checks in the same boot. See the V98 device
report for the distinct test runs and their evidence hashes.

Two further V98 boots narrowed this observation. Stale `glReadPixels` values
occurred both with and without the test's explicit CPU mapping/sync, with no
scanout submission, and even without importing the CMA buffer into the display
device. A matching render-only control using display-allocated buffers passed
six reuses. Recreating the EGL image for every reuse passed 24 iterations;
recreating only its framebuffer or texture did not prevent the mismatch in
these short samples. `glReadPixels` may itself perform a CPU mapping, so the
absence of explicit test-side CPU access does not rule out cache visibility.

In the next boot, `glFinish` followed by a DMA-BUF READ START/END synchronization
before `glReadPixels` passed 24 render-only iterations and a separate test of
six CMA-buffer reuse flips with direct scanout. The tested Mesa source's
`src/panfrost/lib/kmod/panfrost_kmod.c` (SHA-256
`21e4b9a196cb4e3e93acbbcf36cacaa23cfaa84198e147bf3ce28eb4e53f101a`)
explicitly identifies missing DMA-BUF CPU-access synchronization for imported
buffers. This is consistent with the diagnostic result, but a Mesa fix has not
yet been implemented or verified. The test-side synchronization is not an
Android-wide fix, and neither the screen safety nor final fence retirement is
proved by these comparisons. See V98b and V98c device reports.

An isolated Mesa candidate now retains a duplicate DMA-BUF fd for each imported
resource and brackets CPU maps with `DMA_BUF_IOCTL_SYNC` START/END after the
existing GPU wait. Imported persistent CPU maps are rejected because their
individual CPU/GPU transitions are not observable by this map/unmap scheme.
The original AOSP checkout remains unchanged; the pinned diagnostic patch and
preparation script are in `patches/mesa-android/` and
`scripts/prepare_ack_mesa_dmabuf_sync.py`. Host flag tests passed and both
ARM64 and ARM32 libraries built.

In V98d the loaded ARM64 candidate passed two 24-iteration GPU-only reuse
tests and six external CMA GPU/direct-scanout reuse flips without test-side
pre-read synchronization. Process maps and hashes identify the tested library.
In the same boot and with the same test binary, the unpatched control passed
one 24-iteration run and failed on the first reuse in a second run; the original
failure is intermittent, so these short samples do not prove general safety.
The new library has not yet been integrated into the Android image; ARM32
runtime, imported persistent maps, comprehensive CPU writes, and safe scanout
retirement remain unverified. See `reports/kernel-ack-keymint-test-v98d-device.json`.

The V5 vendor image changes only the two `libgallium_dri.so` files relative to
the verified V4 image. Full regular-file readback, filesystem check, labels,
SP-HAL dependencies and combined init checks passed. V99 booted Android 17
with this image in enforcing mode: SurfaceFlinger mapped the pinned patched
64-bit library and reported Mali-G76/Panfrost. Root diagnostic processes loaded
the corresponding 32-bit and 64-bit libraries from `/vendor`; each completed
24 CMA-buffer render/readback reuses without test-side pre-read synchronization.
Those tests did not submit their CMA buffers for scanout; the earlier native
V98d joint GPU/KMS test covers six such flips. A screenshot showed setup and a
synthetic scroll moved the language list (41 frames, 35 janky, p50 77 ms, p90
121 ms). This short measurement shows that the interface remains slow and does
not establish physical touch or a new camera-confirmed display observation.
Eight CPUs, schedutil, USB ADB and UFS HS gear 3, two lanes, FAST mode were
observed. Reference Android, its recovery hashes, root and battery were verified
after return. V5 remains selected for future trials; V4 is preserved at
`/data/unencrypted/lya-ack/vendor-pre-v5-de52.img`. Persistent imported maps,
comprehensive CPU writes, buffer retirement, fallback selection, and sustained
hardware behavior remain unverified. See the V99 device report.

V99b collected Android `gfxinfo framestats` during a separately traced
three-swipe language-list test. The initial attempt was discarded because the
list had not opened; screenshots confirm the later list before and after the
input. In the paired sample, 42 unflagged frames had a median
`DequeueBufferDuration` of 62.150 ms (p90 63.216 ms), while the GPU histogram
reported 11 ms median. The same capture had 43 matching display arm/completion
observations and a median 64.632 ms between short-interval arms. The trace uses
the local trace clock, so these are compared as distributions, not joined as
individual events. Android's dequeue time is included in its draw-commands
phase and cannot be added to that phase. The measurements support investigating
buffer/presentation backpressure; they do not establish the responsible fence
or prove that any frame-end permits earlier buffer retirement. See
`reports/ack-android-framestats-v99b-paired.json`,
`reports/ack-dss-paired-cadence-v99b.json` and the V99b device report.

The V90 kernel log captured while the version page remained open contains 386
direct-address programming records and no matching direct-update or live-guard
failure. Among 377 consecutive record pairs under 200 ms, the median interval
was 96.891 ms. This filtered observation is evidence of repeated slow updates,
not a complete frame-time distribution. Its raw ring buffer is
`work/kernel-ack-6.18/keymint-test-v90-device/dmesg-photo-page.txt` (SHA-256
`7a5c79295ea3706337f1401af7960170e1356ff100c50e6893fc82010bbfe913`). A
filtered V90 error log had no DRM composer errors in its retained entries, but
did report three `getDisplayIdentificationData` failures; this quiet-page
snapshot does not replace the pending physical scroll test.

A reproducible cadence analysis of that V90 ring buffer found a continuous
burst of 361 programming records over about 34.9 seconds. Their median spacing
was 96.891 ms, the 90th percentile was 96.907 ms, and every adjacent pair
advanced the observed active-start sequence by three. The full 385-interval
sample also has a 96.891 ms median. See
`scripts/analyze_ack_dss_commit_cadence.py` and
`reports/ack-dss-commit-cadence-v90.json`. These are programming timestamps,
not independently measured display presentation times or an input-latency
benchmark.

The current hold implementation rejects an atomic `prepare_fb` if the same
GEM object is already held, returning `-EBUSY`. ACK's atomic helper invokes
`prepare_fb` for each new plane state, including states that may retain the
same framebuffer. This is a concrete source of possible `EBUSY` for repeated
presentation, but the V88b log alone does not establish that every observed
error has this cause. Allowing the same buffer blindly would be unsafe: a GPU
writer could be waiting for its still-active display read fence. Any fix needs
to distinguish an unchanged read-only presentation from a producer intending
to modify the buffer, including atomic rollback and fence lifetime handling.

An independent fence-container issue was corrected in the source after V91:
when both an explicit acquire fence and an implicit producer fence are present,
the old code placed the producer inside a `dma_fence_chain`, even though a
producer may already be a chain. ACK explicitly warns against that nesting.
The source now uses `dma_fence_unwrap_merge` to flatten the inputs and releases
the original references only after successful merging. Modeled hold, rollback,
reservation and direct-KMS tests pass, including a modeled container input and
allocation failure. The mocked merge does not prove runtime behavior of the
kernel helper; the change is not included in the built V91 image or device
tested. It does not by itself resolve the same-buffer `EBUSY` behavior.
The subsequent V92 kernel includes this change and the opt-in underflow
diagnostic. Its build, device-tree, identity-map, boot-map, checkpoint and
modeled recycle checks passed, and the package SHA-256 is
`3f87e67ed90316387344b714806a89991ebe3fadc4ddbce016817aa58efae847`
(`reports/kernel-ack-keymint-test-v92-preparation.json`). V92 has not been
flashed or tested on hardware.

ACK also contains its own DMA-BUF selftests, including chained and array
fence unwrapping, merging, duplicates and ordering. V92 has
`CONFIG_DMABUF_SELFTESTS` disabled, so neither its successful build nor our
mocked host test ran those kernel selftests. Enabling them changes the kernel
test configuration and causes tests to run at initialization; it should be a
separately guarded diagnostic decision, not silently treated as V92 evidence.

The archived HarmonyOS 4 display sources provide a further synchronization
reference. In `hisi_overlay_online.c`, the online path creates release and
retire fences and increments `refresh`; `hisi_fb_isr.c` calls the buffer-sync
signal handler from its TE/vsync handler. `hisi_fb_buf_sync.c` advances both
timelines when `refresh` is nonzero, initializes their thresholds to zero, and
separately frees retained layer buffers only when their timeline reaches two.
The source files' SHA-256 values, in that order, are
`9fdbd36e228105a559de6d000d5f28d93817921ba0182af10143ca19c1fb1977`,
`7474ace0d1aef9f85a04363c2608e2be117cec6395f5427c600a8946b13cb6e9`, and
`80ff33b1e8cab195531aebc02ae53302e1f45c8ca62fb463de983a39d1c11b11`.
Huawei's timeline, command-list and layer-buffer lifecycle are not identical
to this DRM implementation. The reference motivates examining TE and frame
ownership together; it does not prove that TE or the first `FRAME_END` alone
is sufficient to release our imported DMA-BUFs.

### Underrun observability gap

The current LYA PDP interrupt owner enables only frame-end, active-start,
active-end and TE. It masks all other LDI sources and filters status through
that same set. In the archived Kirin980 register header,
`BIT_LDI_UNFLOW` is bit 2; that bit is absent from our enabled set. Huawei's
ISR masks this source on detection before scheduling diagnostic handling.
Consequently the absence of an underrun message in any V90 log is **not**
evidence of zero display underruns. The pending implementation needs an
explicit underflow observation and a bounded mask/rearm policy, including
handling events latched while the IRQ gate is closed. It must not disturb the
existing frame-event ownership or silently clear an underflow when gating.
The source for the Kirin980 bit definition is
`work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h`
(SHA-256 `51eedcfdc744d98ffe71649a8f8555e7f38d7e39bd8ed5b37d09adb7c0c3a09e`).

An opt-in source candidate now recognizes `huawei,diagnostic-dss-underflow`.
When enabled, the first observed underflow logs a warning and masks that source
until reboot; normal display IRQs remain enabled. IRQ gate clearing does not
clear the underflow latch, and rearming preserves the one-shot mask. Modeled
IRQ and gate tests cover disabled/enabled operation, a latched event across a
gate, and rearming after detection. The existing vblank, fence and direct-KMS
host tests also pass. The property is not enabled in the current device tree:
the one-shot mechanism cannot count repeated underflows or establish zero
missed events.
The build preparation now offers `--experimental-dss-underflow` only in
combination with the guarded GPU diagnostic device tree. It pins an explicit
device-tree fragment and records the opt-in in the input manifest; the tree
verifier checks the corresponding property when that manifest requests it.
V91 was built and packaged with the option enabled. Its embedded device tree,
kernel build, boot-map, identity-map, checkpoint placement, buffer-recycle
models and guarded handoff passed their respective host checks. The build
retained two previously seen `__primary_switched` section-mismatch warnings.
The kernel package SHA-256 is
`32d846c25605299b7d44e3ace41eb27d93183daac5ed2e893f730296ddda0707`;
see `reports/kernel-ack-keymint-test-v91-preparation.json`. It has not been
flashed or tested on the phone, and the V90 photo session remains separate.

### V100: wait for the existing refresh before requesting another

An opt-in experiment waits up to 25 ms for a new `FRAME_END` carrying the
programmed address before issuing the existing additional refresh. The same
sequence/address condition remains necessary to retire the previous buffer; a
timeout takes the old refresh path, and a mismatch does not release a buffer.
Host models cover the natural event, a mismatched address and the fallback.

On the device, the guarded Mali/DRM native test rendered and reused two buffers
six times, with its fence checks passing. All eight retirement observations in
that test arrived without the additional refresh. Android then booted with Mesa,
SurfaceFlinger loaded `libgallium_dri.so`, and screenshot comparisons show the
language list moving under synthetic input. There was no independent physical
display observation in this unattended run.

The change **regressed this short comparison**: for 32 unflagged Android
frames, median dequeue duration was 95.586 ms versus 62.150 ms for 42 frames
in V99b; the median short interval between display arms was 96.923 ms versus
64.632 ms. All 33 V100 traced retirement waits reported the natural path.
The tests are short synthetic samples, not a controlled production benchmark;
they do not establish the precise cause. This experiment is disabled by default
and is not a performance fix. Neither matching frame-end nor the tests establish
safe long-term DMA buffer retirement. Details and hashes are in
`reports/kernel-ack-keymint-test-v100-device.json` and the associated V100
frame and cadence reports. Reference Android, root and both partition hashes
were verified after the trial.

The traces also show a useful distinction: V99b recorded 40 cached
`ACTIVE_START` reuses for 43 armed frames, while V100 recorded none for 33.
This is consistent with the change disrupting the cached-start path and is a
lead for further investigation, not proof of causation. Any replacement must
preserve the existing age and single-use checks and the separate buffer-retirement
condition.

### V101: cached active-start age

A follow-up records the coherent sequence, previous consumed sequence, age and
claim result without changing the 25 ms policy. In the same short synthetic
Android language-list scroll, all 33 claims were rejected as too old. Median
age was 41.721 ms (one initial idle gap was 16.8 s); 33 arm/completion pairs
had a 96.939 ms median short arm interval. This explains the rejection in this
sample, but not the underlying timing change or whether another programming
window is safe. The 25 ms cutoff must not simply be widened on this evidence.
The frame and check reports are `reports/ack-android-framestats-v101.json`,
`reports/ack-dss-paired-cadence-v101.json`, and
`reports/ack-vactive-checks-v101.json`. The matching readback condition is still
only a diagnostic and does not prove that the old buffer is no longer accessed.

The first native EGL attempt ran before the asynchronous Panfrost probe had
completed and returned `EGL_NOT_INITIALIZED`; after probe completion, the
same six-reuse GPU/KMS test passed. Its original stderr was not preserved.
The diagnostic arm script now waits for the Panfrost and display driver links
and a render device after the gate is armed before reporting readiness. This
script change is host syntax checked; its new readiness branch has not yet been
exercised in a subsequent hardware boot. Reference Android, root, both
partition hashes and battery telemetry were verified after V101.

### V102: ordered start/end as an additional retirement guard

The optional `--experimental-dss-ordered-retire` adds a locked check that the
post-programming observation saw `ACTIVE_START` and a later `FRAME_END` with
the new address in order. It supplements, rather than replaces, the existing
separate new frame-end and address check. On mismatch, coalesced or missing
observation, the timeout retains the previous buffer. The host KMS model checks
that even a matching end address cannot retire it without this observation;
the separate observation model covers out-of-order and coalesced interrupts.
This remains disabled unless explicitly selected in a diagnostic build.

V102 disabled the slower deferred-refresh experiment. On the device the GPU
native test completed six reuses and eight ordered observations; its guarded
readiness script also completed before EGL initialization. Android completed
boot using Mesa; screenshots before and after synthetic scrolling show the list
changed. During that short sample, 43 observed starts had 43 matching ordered
completions, and 40 of 43 cached-start checks were claimed. Median dequeue was
63.243 ms for 42 frames; median short arm interval was 64.629 ms. This is close
to V99b, not evidence that scrolling is smooth. No observer independently
inspected the physical display during this unattended run.

The new condition only eliminates some ambiguous IRQ sequences. RDMA register
readback and ordered interrupts do **not** by themselves prove old outstanding
memory transactions have completed; the experiment is not a production-safe
DMA retirement contract. Reference Android boot completion, root, battery
telemetry and partition readback were verified after the test. See
`reports/kernel-ack-keymint-test-v102-device.json` and its linked reports.

### V102b: per-process software EGL fallback

The maintained `lya-egl-renderer-test.c` uses the Android EGL/GLES loader and
renders and reads three pbuffer colors. Both 32- and 64-bit binaries initially
reported Mali-G76/Panfrost and mapped `libgallium_dri.so`. With the initially
empty `persist.graphics.egl` temporarily set to `angle`, freshly started
processes of both ABIs reported ANGLE on Vulkan SwiftShader, mapped their
ANGLE and Pastel libraries, and passed the same readback. After restoring the
property to empty, fresh processes of both ABIs reported Mali again and passed.
The display stayed on the existing SurfaceFlinger process; this was a root
command-line test in the volatile Android environment, not an app, a
SurfaceFlinger restart or a cold-boot fallback test. The copied executable
hashes were not read back from the device. The local reproducible binaries,
build provenance and output hashes are recorded in
`reports/ack-egl-renderer-probe-build.json` and
`reports/kernel-ack-keymint-test-v102b-device.json`.

Restarting SurfaceFlinger would also restart zygote according to the current
Android service definition, so this per-process result must not be reported as
proof that the complete UI can recover on SwiftShader. The reference Android,
root, both partition hashes and live battery telemetry were verified after the
test.

### V102c: driver-name selection and SurfaceFlinger fallback

The Android diagnostic profile no longer assumes `/dev/dri/card0`. It selects
the unique primary card bound to the `lya-boot-display` platform driver,
checks its character-device major/minor against sysfs and applies the existing
app-import mode only to that node. The allocator and composer already select
by DRM driver name. Host tests cover reversed card numbering, gaps, an absent
match and ambiguous matches; in this real boot the display was card0 and the
GPU card1, so reversed hardware enumeration remains host-tested only.

On the same guarded boot, a deliberate SurfaceFlinger restart after selecting
`persist.graphics.egl=angle` produced a new process whose RenderEngine reported
ANGLE/SwiftShader and whose mappings included ANGLE and Pastel. Restarting
SurfaceFlinger also restarted zygote. The volatile UI profile had disabled the
Bluetooth package, causing `system_server` to reject its own advertised
Bluetooth feature. Re-enabling that package let SystemServer restart; the
Bluetooth app itself then crashed because its hardware backend is not ported.
After waking the UI, a screenshot showed the welcome page and a synthetic tap
opened the language list. Resetting the property and restarting SurfaceFlinger
again produced a new process reporting Mali/Panfrost and a welcome screenshot.
These screenshots do not independently establish physical scanout, and this is
not a cold boot or production fallback procedure. The Bluetooth conflict and
its temporary correction are part of the result, not a clean restart claim.
See `reports/kernel-ack-keymint-test-v102c-device.json` for evidence hashes.
Reference Android boot completion, root, partition hashes and live battery
telemetry were verified after the trial.

### V103: read-only Huawei MIF status observations

The full official HarmonyOS 4 display sources include
`hisi_cmdlist_config_mif_reset`, which polls four MIF status words per indexed
channel and checks their low five bits during a reset sequence. The V501 table
maps the observed physical RDMA at `0x50000` to row 6, while the channel enum
calls D2 index 0; the optional diagnostic therefore samples both rows. The
Huawei code accumulates `tmp_reg` with OR without clearing it inside its poll
loop. Neither that code nor the register header establishes the live-scanout
meaning of the bits. Source and archive hashes are in
`reports/huawei-harmony4-dss-mif-reference.json`.

V103 adds opt-in, read-only snapshots before programming, after the address
has latched at active-start and before the existing retirement call. A host
model checks the eight register offsets and existing failure paths; no status
value changes buffer release. On the device the six-reuse native GPU/KMS test
passed. Across its 24 snapshots and 129 snapshots from 43 Android scroll-frame
updates, row 0 was always `00008400,00008400,00008400,00008400` and row 6
was always `00000000,00000000,00000000,00008400`; the reset code's low-five-bit
mask was zero throughout. These sparse samples cannot distinguish active and
retired DMA and cannot justify earlier fence signalling. Android screenshots
showed synthetic scrolling; no physical display observer was present. The
reference kernel, ramdisk, root, boot completion and battery telemetry were
verified on return. See `reports/kernel-ack-keymint-test-v103-device.json`
and the linked native and Android MIF reports.

### V104: an earlier pageflip event is not yet safe

ACK's `drm_crtc_arm_vblank_event` documentation warns that arming after a
hardware update has already been processed sends the event one vblank late.
V104 experimentally holds a vblank reference across the synchronous ordered
frame check, associates completion with the same atomic state and sends its
event after that check. The existing read-fence retirement condition is
unchanged; modesets, unmatched states and errors retain their previous paths.
The feature is off by default.

In the native device test, the first early event followed a matching observed
frame end. The next commit began about 5 ms later, reused an active-start and
failed with `-EIO`; the GPU test then reported a fence-state failure during its
second reuse. The source makes the post-start address/stride readback a likely
failure point, but the individual register values were not logged, so the
exact mismatch is an inference. The test did not proceed to Android and does
not establish an improvement. The candidate must not be enabled as a fix.
The reference kernel and ramdisk were restored and checked; native ADB's reboot
helper was used because this initramfs does not provide `/system/bin/reboot`.
Reference Android boot, root and battery telemetry were verified. Details and
hashes are in `reports/kernel-ack-keymint-test-v104-device.json`.

### V105: bounded latch retry with the earlier event

The opt-in follow-up retains both buffers when the first post-programming
active-start has a mismatched address or stride, requests one additional
fresh active-start and repeats the same readback; a second mismatch or timeout
still fails without retirement. The host model covers transient mismatch,
persistent mismatch and retry timeout. In the native GPU/KMS test all six
reuses passed. The trace showed one retry: the register still held the prior
buffer address on the first check, and the subsequent ordered observation and
flip completed. This supports the V104 latch-timing diagnosis for this
reproduction; it does not prove every possible `-EIO` has that cause.

In a short Android synthetic scroll, all 44 traced frame starts completed and
44 early events were sent, with no latch retries in that window. Median short
arm interval was 64.624 ms and median dequeue was 63.015 ms for 43 unflagged
frames, close to V102's 64.629 ms and 63.243 ms. All 44 initial cached-start
checks were too old (median 26.674 ms), so the candidate does not demonstrate
a performance gain. Android used Mesa, enforcing SELinux, eight CPUs,
`schedutil` on CPU0 and UFS HS Gear 3/two lanes/FAST/HS rate B. Screenshots
show the list moved under synthetic input; there was no independent physical
display observation. The optional event and retry remain disabled by default,
and neither proves old DMA has stopped. Reference Android, root, battery and
both partition hashes were verified after return. See
`reports/kernel-ack-keymint-test-v105-device.json` and linked evidence.

### V106: request the programmed frame after reopening the IRQ gate

This opt-in test defers the refresh normally requested while display IRQs are
masked. It preserves the later refresh after the gate reopens, fresh active-start
and address/stride checks, ordered frame-end observation, and buffer retention
on failure. Host tests cover both settings and validate the register write order.

The native GPU test passed two runs with six buffer reuses each. Android 17
booted with Mesa, enforcing SELinux, eight cores, CPU0 schedutil and UFS HS Gear
3 on two lanes. In a short synthetic scroll 43 observed frames completed; the
median interval between successive updates remained 64.624 ms and median buffer
dequeue was 62.957 ms, essentially unchanged from V102/V105. Median time from
observation arm to completion was 40.562 ms versus 49.744 ms in V105; the
samples also differed in cached active-start usage (40/43 initially claimed in
V106 versus 0/44 in V105), so this does not establish the change as the cause.
The matching V102 baseline had a 40.514 ms median arm-to-completion time with
40/43 claims, so V106 also shows no measurable improvement on that phase.
Screenshots show the list moved, but the physical display was unattended. This
experiment does not establish that old DMA has stopped, nor that all display
underflows were detected. Keep it disabled by default; further work must identify
the remaining pacing bottleneck and establish safe buffer retirement. See
`reports/kernel-ack-keymint-test-v106-device.json` and its linked measurements.


### V107: correlate display events on the global trace clock

This diagnostic adds opt-in IRQ, address-readback, retirement and pageflip-arm
tracing without changing buffer-release conditions. An analyzer rejects traces
without a global clock or with lost ring-buffer entries and associates matching
addresses. Its host checks cover the trace-clock and overflow guards.

The native Mali-G76 test rendered and passed six buffer reuses. Android 17
started with Mesa, enforcing SELinux, eight CPUs, CPU0 schedutil and UFS HS Gear
3/two lanes/FAST/rate B. The short synthetic scroll showed 43 fully paired
records and a 64.626 ms median between arms, with no lost trace entries. Median
arm to address readback was 23.031 ms; readback to ordered frame end was
17.437 ms. The wakeup to retirement call and retirement to event arm took
0.015 and 0.010 ms respectively. The next TE occurred 14.826 ms after the
event was armed, and the following frame arm occurred another 9.306 ms later
(41 short pairs). These are traced events, not an end-to-end latency or GPU
profiling result; the last interval includes work not observed by this trace.
Screenshots confirm synthetic list movement; nobody observed the physical
display. Register readback and IRQ ordering still do not establish that prior
DMA transactions have retired, and the one-shot underflow diagnostic cannot
exclude later underflows. Reference Android was restored separately. See
`reports/kernel-ack-keymint-test-v107-device.json` and the linked global trace.

### V107b/c: composer and GPU-wait correlation

V107b reused the same verified kernel, but its first Android scanout readback
still showed the boot framebuffer address (`37623800`) when `78a00000` was
expected, and the driver faulted. Thereafter Android continued producing
application frames without verified direct display updates. Its apparent low
frame times therefore cannot be used as display performance evidence. The
original address mismatch, trace and reference recovery are recorded in
`reports/kernel-ack-keymint-test-v107b-device.json`. The earlier V107 native
GPU/scanout run preceded Android, whereas V107b did not; the difference is a
lead, not proof of the failure mechanism.

V107c booted the same kernel again without a preceding native scanout test and
successfully programmed alternating buffers. Existing Android gfx/view ATRACE
markers and DSS events were recorded together on the global clock. Of 43
ordered display frames, 40 short sequences could be temporally associated with
a preceding TE and Composer `Commit_nonblock`; the median TE-to-commit time
was 0.260 ms and commit-to-next-DSS-arm 8.999 ms. In 39 of those 40 sequences,
a SurfaceFlinger `waiting for GPU completion` slice ended between the commit
and DSS arm, with a median 0.015 ms from that end to the arm. The Composer's
`WaitPriorFramePresented` slices had a 60.065 ms median over 40 observations.
These are nearest time matches, not shared frame or fence identifiers: they
suggest investigating the producer fence and GPU completion path, but do not
prove which fence unblocked DRM or establish safe retirement. There was no
independent physical display observation. See
`reports/ack-composer-timeline-v107c.json` and
`reports/kernel-ack-keymint-test-v107c-device.json`. Both runs returned to
verified reference Android with root, battery and partition hashes checked.

### V108: bounded latch retry and kernel fence identity

V108 combines the previously tested bounded latch retry with V107's IRQ
instrumentation; the earlier pageflip-event experiment remains disabled. A
matching address and stride are still required, and a second mismatch or
missing interrupt fails without releasing retained buffers. Host tests cover
transient and persistent mismatches and timeout. On the device the native GPU
and shared-buffer test passed six reuses. Android booted with Mesa, enforcing
SELinux, eight CPUs, CPU0 schedutil and UFS HS Gear 3 on two lanes. No retry was
seen in either recorded native or scroll interval, so these observations do not
prove the retry fixes V107b's intermittent first-frame error.

The synthetic scroll trace combined Android gfx/view markers, DSS IRQs and
kernel DMA-fence wait/signaling events on the global clock. It contained 42
ordered frames. For 39 frames the same worker thread had a completed fence wait
within 5 ms before its DSS arm; all 39 waits could be matched to a signal by
context and sequence number. They were `dma_fence_array` waits, with median
9.027 ms wait duration and 0.043 ms from wait end to arm. The trace does not
identify the array's child fences, and same-thread timing alone is not proof
of the atomic state or buffer identity. The median buffer dequeue was 62.835 ms
for 41 unflagged frames; this short diagnostic provides no speedup claim and
is not proof of safe old-buffer DMA retirement. Screenshots show the synthetic
scroll changed the list; physical feedback is separately recorded if available.
See `reports/ack-dss-fence-timeline-v108.json` and
`reports/kernel-ack-keymint-test-v108-device.json`.

### V109: inspect the selected fence's dependencies

The opt-in IRQ diagnostic also logs the selected fence and its unwrapped
children while references are held. It is limited to 64 children per fence and
releases the iterator reference on truncation. It does not change signal or
release behavior. A focused host model checks empty, short and truncated
iterator ownership; the hold/recycle models and kernel build also passed. These
models do not emulate real concurrent hardware fence behavior.

The native Mali-G76 scanout test passed six reuses. Android 17 booted with Mesa,
enforcing SELinux, eight cores, schedutil and UFS HS Gear 3/two lanes/FAST/rate
B. A short synthetic scroll produced 43 ordered display observations. For 40
matched worker waits, the selected parent ID was associated with two children;
all 80 children had DRM scheduler driver `drm_sched` and timeline `pan_js` at
preparation. In all 40, the last observed child signal was on context 25, at a
median 9.005 ms after wait start; the other child signaled earlier. The trace
also records Panfrost IRQ and scheduler signal events, so this identifies GPU
scheduler dependencies in the waited array, rather than only correlating an
Android marker. Context numbers are specific to this boot. This is one synthetic
sample; signals before trace capture may be missing, identifiers are truncated
to 32-bit trace fields, and wait-to-arm matching is temporal on the same worker.
The measurement does not prove old scanout DMA has retired or establish that
removing either dependency is safe. Screenshots show the list changed; physical
scanout was not independently observed. See `reports/ack-fence-children-v109.json`
and `reports/kernel-ack-keymint-test-v109-device.json`.

### V109b: GPU jobs and display-fence backpressure

The same V109 kernel was reused; no GPU clock or display programming was
changed. The native Mali scanout test passed six reuses. Android's short
synthetic scroll was captured on a global trace clock with scheduler queue,
run, done and dependency tracepoints alongside the selected fence children,
fence signals and DSS events. Of 40 matched late-child jobs, all 40 had an
unschedulable observation. Median queue-to-run was 61.668 ms and run-to-done
8.769 ms; the latter includes driver and interrupt handling and is not a pure
hardware execution measurement. In all 40, a declared dependency identified by
its fence ID as `lya-dss` signaled during the queue interval (median 46.412 ms
after job queue). In all 40, at least one matched GPU predecessor also declared
an observed `lya-boot-display` CRTC fence dependency; that predecessor ran a
median 0.030 ms after that fence signaled. This establishes a display-fence
backpressure path in this sample, but does not establish that any fence may be
signaled earlier without risking buffer reuse. Some other dependencies may have
signaled before capture and the kernel trace records the first unschedulable
fence, not a complete critical-path proof. See `reports/ack-gpu-jobs-v109b.json`.

The provider reports the fixed 139 MHz nominal OPP and a 128 MHz quantized vote;
neither independently measures the physical clock. GPU sensor samples around
the scroll were 41 C and 42 C, with no independent calibration or controlled
shutdown test. The same capture had 43 ordered display records; screenshots
showed synthetic list movement, but physical display behavior was not observed.
USB, eight CPUs, schedutil, UFS HS Gear 3/two lanes, SELinux enforcing and
reference Android/root/battery/partition hashes were checked. More detail and
limits are in `reports/kernel-ack-keymint-test-v109b-device.json`.

### V110: display-state observation and physical scroll

The official Kirin 980 register header in the locally pinned HarmonyOS source
defines `DSS_LDI0_OFFSET` as `0x7d000` and `LDI_VSTATE` as `0x54` within
that block. The candidate records this register when checking an active-start
token, after closing the IRQ gate, and after the ordered frame-end observation.
It also enables the previously tested completed-event option for comparison.
This is instrumentation, not permission to reuse a buffer: a display state
or frame-end interrupt alone has not been shown to prove DMA retirement. The
existing address, stride, ordered event and retained-buffer checks remain in
place. The host models and build passed. The native GPU test completed six
reuses. Android reported Mesa/Panfrost on the G76, eight CPUs online, schedutil
and enforcing SELinux. The user scrolled the language list and reported less
than one second of perceptible delay and an estimated 20 FPS; this is subjective
feedback, not a measured frame rate or a controlled comparison.

In the recorded interval from uptime 210 seconds, 251 of 259 rejected tokens
were observed with LDI state `0x80` (Huawei names it `V_WAIT_TE0`); all 259
subsequent gated snapshots were `0x08` (`VACTIVE0`). The median rejected-token
age was 26.697 ms, just beyond the existing 25 ms limit. This supports examining
programming while waiting for TE, but the snapshots do not prove the controller
stays idle throughout programming or that prior DMA is finished. The median
interval between 259 arm observations was 64.631 ms; the trace also covers idle
and setup activity, so this is not the user's physical frame rate. No buffer
release guard was weakened. See `reports/kernel-ack-keymint-test-v110-device.json`.

### V111: opt-in wait-TE programming window

This experiment permits an unconsumed active-start token up to 32 ms old only
if the LDI state reads `V_WAIT_TE0` both when claimed and after the IRQ gate
closes. After the gate it also requires the same observed active-start sequence;
otherwise it reopens the gate and follows the existing fresh-refresh path. The
normal 25 ms limit remains for other states. Ordered frame observation, address
and stride verification, bounded latch retry, buffer retention and the existing
retirement checks remain in force. Host models exercise state changes, expiry,
sequence changes and fallback. Snapshots cannot exclude a TE transition during
programming; nor does frame end prove prior DMA retirement. This remains an
experimental diagnostic, not a production-safe buffer lifetime solution.

On the device, the native GPU test completed six buffer reuses and Android
reported Mesa/Panfrost on the Mali-G76. During two synthetic scrolls the window
was claimed 32 times in the recorded interval; all 32 were followed by a latch
retry because the first fresh active-start still reported the old address.
The median interval between 36 arm records was 64.635 ms, essentially the
same as V110's 64.631 ms; median arm-to-ordered-completion was 55.344 ms,
versus 49.737 ms in V110. These short, uncontrolled samples include setup and
idle activity; they do not establish physical frame rate. The proposed shortcut
did not eliminate a display cycle in this test and is not a demonstrated
performance improvement. The user was not asked to repeat a physical scroll.
See `reports/ack-ldi-window-v111.json` and
`reports/kernel-ack-keymint-test-v111-device.json`.

In the selected Huawei HarmonyOS reference, command-mode VACTIVE handling can
disable LDI in the interrupt handler; after overlay programming and MCTL unlock,
the online path requests a single-frame update, which sets `LDI_FRM_MSK_UP` and
enables LDI. Our experiment did not port that disable/enable sequence. This is
a source-backed difference to investigate, not proof that changing LDI alone
would fix latching or safely retire the previous buffer. The exact conditions,
ownership of the enable bit and interrupt races need to be modeled before a
further hardware trial.

### V112: one-shot LDI stop

The opt-in candidate arms a one-shot stop and requests a refresh while holding
an IRQ-safe lock. On the next active-start, the handler clears LDI enable and
checks the readback before publishing the event. The commit thread checks that
the stop occurred, then uses the existing MCTL programming and single-frame
refresh. On timeout, missing readback, gate failure or programming failure it
disarms and requests a refresh of the retained display. The stop request cannot
coexist with cached vactive or deferred program refresh in this build. Host
models cover the state transitions, timeout, stop failure and IRQ callback;
they do not model actual display hardware or prove that prior DMA has stopped.
The candidate remains diagnostic.

The native Mali GPU test completed six buffer reuses and recorded eight
successful LDI stop readbacks. Android booted with Mesa/Panfrost, USB ADB,
eight CPUs, schedutil and enforcing SELinux. A physical camera image shows a
list-like screen, though its text is out of focus; an Android screenshot shows
the language list. In a short interval including two synthetic swipes, 203 LDI
stop readbacks succeeded and 203 arms matched ordered completions. The median
arm interval was 64.616 ms and arm-to-completion 49.714 ms, close to the V110
diagnostic sample rather than a demonstrated improvement. After programming,
the trace still showed an interrupt with the old RDMA address before the new
address appeared at a later active-start. The bounded latch retry was not used
in that interval. These observations do not prove old-buffer DMA retirement or
establish a physical frame rate. See `reports/ack-ldi-window-v112.json` and
`reports/kernel-ack-keymint-test-v112-device.json`.

### V113: defer programmed-frame refresh after LDI stop

This candidate combines V112's one-shot stop with V106's deferred program
refresh. The direct register path does not request a frame while the IRQ gate
is closed; the existing refresh after reopening the gate restarts LDI and only
then is the stopped-window state released. Error paths still restore refresh,
and address, ordered completion and old-buffer retention checks are unchanged.
The host orchestration tests cover this combination. The native GPU test passed
six reuses. Android reported Mesa/Panfrost, eight CPUs, schedutil and enforcing
SELinux. In a short sample containing two synthetic swipes, 25 stop readbacks
succeeded and 24 arm records matched completion. Median arm interval was
64.624 ms and arm-to-completion 49.729 ms, essentially the same as V112's
64.616 ms and 49.714 ms. The screen capture showed the language list; physical
display behavior was not independently observed in this trial. These small,
uncontrolled samples include setup or idle time and do not measure the actual
display frame rate. This combination does not show a speedup and does not prove
physical DMA retirement; see `reports/ack-ldi-window-v113.json` and
`reports/kernel-ack-keymint-test-v113-device.json`.

Separately, the selected Huawei reference's `dpufb_layerbuf_flush()` queues
imported layer buffers and marks a flush. Its TE/vsync signal increments queued
nodes only when that flag is set, and a worker drops a layer-buffer reference
once its node reaches two increments. This reference-count lifetime is distinct
from the release and retire fence timelines created by the same driver. It is a
reason to investigate retaining a predecessor through additional confirmed
submissions, but is not by itself proof that the diagnostic driver's current
IRQ bits and address observations are equivalent to Huawei's complete pipeline.

### V114: three-buffer delayed retirement

An opt-in diagnostic adds a third retained slot and numbers completed
submissions. A submitted buffer remains write-blocked until two later distinct
submissions have passed the existing address and ordered-frame checks. Pending
or failed submissions do not advance this counter; invalid state and counter
overflow fail closed. A separate native GPU test allocates three buffers and
checks that the first two remain blocked after the second submission, that the
first becomes writable after the third, and that the two most recent buffers
remain blocked during six reuses. Host models and the native device test passed.
Huawei's reference uses a different layer-reference mechanism, so this
is not proof of equivalent synchronization or of actual DMA quiescence. Android
initially stalled with its default two SurfaceFlinger output buffers. A runtime
test set `ro.surface_flinger.max_frame_buffer_acquired_buffers=3` and restarted
SurfaceFlinger. That restart also restarted zygote; the test profile's disabled
Bluetooth package made system_server fail until the package was re-enabled.
After that correction, Android completed boot, SurfaceFlinger reported three
output buffers and Mesa/Panfrost, and synthetic swipes moved the language list.
A camera image showed the list-like screen but its text was out of focus. The
short trace measured 54 matched frames, a median 64.631 ms arm interval and
49.729 ms arm-to-completion; these figures are not physical FPS or proof of DMA
retirement. The product makefile now requests three output buffers for future
builds, but the staged system image used here predates that change. Thus a clean
boot using the property in a rebuilt image still needs verification. See
`reports/ack-ldi-window-v114.json` and
`reports/kernel-ack-keymint-test-v114-device.json`.

### V115: three buffers from the system image

A derived diagnostic system image sets the SurfaceFlinger output-buffer property
in `build.prop`; the frozen base image and the former staged system image remain
available. The recorded system files, vendor labels and combined init checks
passed. The native three-buffer GPU test passed six reuses. In the subsequent
Android handoff, the property was already 3 without a SurfaceFlinger restart;
SurfaceFlinger reported three output buffers and Mesa/Panfrost on Mali-G76.
Android completed boot with eight CPUs online. A screenshot captured the language
list; the user physically scrolled it and reported that responsiveness was
unchanged from the preceding comparison. This remains a RAM-backed diagnostic
boot with the bring-up profile, not a normal persistent-data product boot.

The recorded trace has 460 matched arms and completions, with median arm interval
64.622 ms and arm-to-completion 49.709 ms, close to V114. These intervals include
idle and setup and are not physical FPS. The trace and three-buffer test do not
prove that display DMA has stopped reading a retired buffer. The next optimization
must investigate the display synchronization path rather than assume that adding
buffers solved the bottleneck. See `reports/ack-ldi-window-v115.json` and
`reports/kernel-ack-keymint-test-v115-device.json`.

### V115 display-phase breakdown

A second analysis of the same global-clock trace correlates only completed arm
records with IRQs carrying their address; it does not change the kernel. All
460 completed records had one separately observed TE interrupt before the
first ACTIVE_START carrying the new RDMA address. The median interval was
32.250 ms from arm to that ACTIVE_START and another 17.459 ms from there to the
ordered completion. The program's latch-readback observation occurred at a
median of 32.281 ms after arm. The interval from the most recent observed LDI
stop to arm was only 0.051 ms median. These are trace timestamps, and the new
address in a register snapshot is not evidence of physical DMA quiescence.
In particular, a TE preceding the new-address ACTIVE_START does not establish
whether the new frame missed a latch, whether the TE requested work, or which
internal pipeline state caused the delay.

The pinned HarmonyOS source's `single_frame_update()` for a primary MIPI
command-mode panel writes `LDI_FRM_MSK_UP` followed by `LDI_CTRL`; the LYA
helper uses the same apparent register order. Huawei's `hisi_overlay_online.c`
calls this after online configuration and queues layer buffer references
separately. Their SHA-256 values are respectively
`e77f1472ac304cb051efbf5fa4af4113eb80328f93ef13d90547d3f92f277a79` and
`9fdbd36e228105a559de6d000d5f28d93817921ba0182af10143ca19c1fb1977`.
This establishes a source comparison, not identical panel configuration or a
reason to drop either buffer guard. Investigate why the requested frame takes
another TE interval, including MCTL commit and the command-mode data gate,
before making another timing change. See `reports/ack-display-phases-v115.json`;
`scripts/test_ack_display_phases.py` tests the trace correlation's partial,
coalesced and mismatched-event handling.

### Diagnostic command-mode data gate candidate

The official HarmonyOS Kirin 980 merged defconfig enables `CONFIG_HISI_FB_V501`.
In that source, `ldi_data_gate()` sets bit 2 of `LDI_CTRL` for the command-mode
path when its V501 data-gate option is enabled; the successful vactive setup
calls it with `true`. In V115, the stopped-window `LDI_CTRL` trace readback was
`0x00000ec0`, whose bit 2 is clear. The local evidence does not establish why
Huawei enables the bit, whether the diagnostic retained panel is in an
identical state, or whether the difference causes the observed delay.

A new build option `--experimental-dss-data-gate` enables the bit only in an
IRQ-gated, stopped LDI programming window. It checks readback and aborts the
submission on failure; the existing address, ordered completion and delayed
retirement checks are unchanged. The bit stays set for the diagnostic boot.
The option requires the stopped window, delayed buffer retention and underflow
observation; it defaults off. Host tests model preservation of unrelated bits,
a failed write, an unexpectedly enabled LDI and the existing error cleanup.
The candidate has not yet been built or tested on the phone and does not prove
buffer DMA retirement, correct panel initialization or a performance gain.

### V116: command-mode data gate on device

V116 enabled the data-gate candidate with the same three-buffer setup as V115.
Its build and boot-map, identity-map, checkpoint, GPU and device-tree host
checks passed; LeakSanitizer was disabled for the two mapping tests because
it cannot run under the host sandbox. The native Mali test rendered into three
buffers and passed six reuses with its fence checks. Android completed a
RAM-backed diagnostic boot, SurfaceFlinger reported three output buffers and
Mesa/Panfrost on Mali-G76, and screenshots before and after two synthetic swipes
show the language list moving. Physical scrolling was not tested in this run.

The trace showed successful `LDI_CTRL` bit-2 readbacks (`0x00000ec4`). In 274
completed updates, the median arm interval was 64.607 ms versus 64.622 ms in
V115; arm to matching ACTIVE_START was 32.259 ms versus 32.250 ms, and matching
start to ordered completion was 17.459 ms in both. One unmatched completion was
at the trace boundary. These short, uncontrolled samples include setup or idle
and do not measure physical FPS. They do not support a performance improvement
from this isolated data-gate change, prove correct gate behavior in all panel
states, or prove predecessor DMA quiescence. Keep the candidate opt-in; see
`reports/ack-display-phases-v116.json`, `reports/ack-ldi-window-v116.json` and
`reports/kernel-ack-keymint-test-v116-device.json`.

### Retained DMA-BUF aliases

Distinct GEM objects can represent imports sharing one DMA-BUF reservation;
ACK's `drm_gem_prime_import_dev()` assigns the imported object's reservation
from `dma_buf->resv` (`common/drivers/gpu/drm/drm_prime.c`, SHA-256
`29ddb71feea2055d2dcec46635a2265c62fe3fc621625a67f6875f931b2f9a68`).
The diagnostic hold previously compared only GEM-object pointers. Two wrappers
for the same reservation could therefore occupy separate slots, be counted as
independent completed submissions and cause a read fence to be signalled while
the storage is still selected for scanout. The newer read fence on the shared
reservation would still normally block implicit writers; the test does not
establish that the previous implementation caused actual corruption.

The hold now rejects a prepared object while any retained object has the same
reservation, in addition to rejecting the same object. This is conservative:
independent allocations sharing one reservation will also be rejected. Modeled
host tests cover aliases before and after programming, no new fence on rejection,
and acceptance after the old retained object is retired. This closes that alias
case but does not detect separately reserved exports of overlapping physical
memory and does not itself prove that display DMA has quiesced.

V117 builds this guard with the V115 three-buffer configuration. Its kernel
build, GPU/tree, mapping and checkpoint checks passed. The native Mali test
rendered and reused three buffers six times with its fence checks; Android
completed a RAM-backed diagnostic boot, reported Mesa/Panfrost with three
SurfaceFlinger output buffers, and reached the language list after synthetic
input. These device tests exercise normal separate buffers, not an actual pair
of separately imported alias objects. The alias-specific behavior was then tested separately as described below. See
`reports/kernel-ack-keymint-test-v117-device.json`.


### External DMA-BUF alias device test

A separate native test allocated an external contiguous buffer from the
`default_cma_region` heap and imported it into two separately opened display
DRM files, creating two framebuffers. With the first framebuffer retained, a
pageflip to the second returned `EBUSY` and the shared write fence stayed busy.
Two distinct successor framebuffers then completed; the original write fence
became ready, and the alias framebuffer was accepted with its new write fence
busy. The linked ACK PRIME path creates separate import objects for a DMA-BUF
exported by a non-DRM heap and assigns their common reservation. Host tests
cover the specific alias guard; the device run did not trace the exact return
site of `EBUSY`. It therefore demonstrates the visible contract, not by itself
a proof that the guard was the sole cause of rejection or that DMA is idle.

After the successful test messages and while the test was closing its DRM files,
`drm_atomic_helper_wait_for_vblanks` warned after a 100 ms timeout. The exact
cause has not been isolated. This unresolved teardown problem means the run was
not warning-free. The
reference kernel and ramdisk were then restored/verified, and reference Android
boot, root and battery telemetry were confirmed. See
`reports/kernel-ack-keymint-test-v117-alias-device.json`.

### V118: unsuccessful direct-plane disable refresh

A diagnostic candidate requested a command-mode refresh when disabling the
direct plane, keeping its previous framebuffer and fences retained. Host models
covered the live, faulted and disabled-vblank cases. Build and mapping checks
passed. The external DMA-BUF alias test again rejected the retained alias and
accepted it after two successors, but the same 100 ms DRM vblank timeout occurred
when the test closed its files. The running kernel's taint value became 512.
A global-clock trace recorded six TE-source interrupts between the final
completed event and the warning; it did not record whether the new helper ran,
or whether DRM enabled, counted or filtered those interrupts. Thus an absent
hardware interrupt is not established, and this candidate did not fix the
warning. The baseline remains unchanged; next inspect DRM vblank enablement,
count advancement and teardown state rather than infer DMA safety from TE.
The reference Android boot, root, battery and partition hashes were verified.
See `reports/kernel-ack-keymint-test-v118-device.json`.

### V119: DRM vblank trace during teardown

The V117-style kernel was rebuilt with fresh, hash-matched host evidence. Before
repeating the external alias test, the existing `drm` trace events and the LYA
IRQ trace were enabled on the global clock. The alias test again reported the
expected rejection and later acceptance. After the last completed pageflip at
57.500067 s, six TE-source IRQs arrived before the 57.606538 s timeout. The
last DRM vblank trace before that point had sequence 15 at 57.498728 s; no DRM
vblank trace event occurred in the interval up to the warning. Earlier TE IRQs
and advancing DRM vblank sequences were both recorded, demonstrating that the
tracepoint was active in this boot. The kernel warned and was tainted 512.

The observation narrows the problem to the path between the LYA IRQ source and
DRM's vblank bookkeeping during teardown. It does not establish whether the
notifier stopped dispatching, DRM disabled or filtered events, or another race
occurred. The kernel's `drm_handle_vblank()` explicitly returns without a
trace event when vblank is disabled, but no on/off transition was traced here.
Do not infer physical DMA retirement from these events. The reference system,
root, live battery values and both partition hashes were verified after return.
See `reports/ack-vblank-teardown-v119.json` and
`reports/kernel-ack-keymint-test-v119-device.json`.

### V120: CRTC disable races the previous commit's vblank wait

The opt-in IRQ trace now records CRTC vblank on/off, the DRM callback and a
rejected TE. The alias test and read-fence checks passed, but the timeout
recurred. The last completed pageflip was sent by worker PID 88 at 52.408084 s;
a different worker called the CRTC-off callback with new `active=0` at
52.408273 s, disabling DRM vblank handling. Subsequent incoming TE interrupts
were rejected by `drm_crtc_handle_vblank()`. At 52.510232 s the original worker
PID 88 timed out in `drm_atomic_helper_wait_for_vblanks()`. This explains the
observed ordering: a later disable can occur after userspace receives the final
flip event but while the preceding default commit tail is waiting for another
vblank. The trace does not prove physical buffer DMA has stopped.

The ACK DRM helper documentation recommends `drm_atomic_helper_wait_for_flip_done()`
as an alternative for drivers using tracked atomic commits; the in-tree VKMS
driver uses this helper in its commit tail. A narrowly gated candidate should
retain the existing completed-frame event and buffer retention, and follow the
full standard commit ordering with a flip-done wait, rather than treating CRTC
disable or TE alone as a DMA release signal. It requires independent host and
device verification, including timeout and error paths. The device disconnected
after trace capture; it subsequently appeared in reference Android with root,
100% battery, 30.0 C and both partition hashes verified. The source of the
restart was not observed. See `reports/kernel-ack-keymint-test-v120-device.json`.

### V121: tracked flip completion in the atomic commit tail

An explicitly enabled diagnostic commit tail follows the default helper order
but waits for the tracked `flip_done` completion instead of waiting for a new
vblank after `hw_done`, as in ACK's VKMS implementation. It is installed only
for the direct path and requires the completed-event and delayed-retention
options. The completion event is still sent after the existing ordered
start/end check; scanout buffer fences are still retained for the established
additional submissions. This does not establish physical DMA quiescence.

A modeled host test checks helper order. On V121 the external CMA DMA-BUF alias
was rejected while retained and accepted after two subsequent frames. CRTC-off
occurred after the last completed event; no vblank or flip-done timeout or
kernel taint was observed in the two seconds sampled after test exit. This is a
single short diagnostic test, not proof of all teardown and error paths. The
reference kernel, ramdisk, Android boot, root and battery were verified after
return. A separate V121b boot tests Mali and Android; see
`reports/kernel-ack-keymint-test-v121-device.json` and
`reports/kernel-ack-keymint-test-v121b-device.json`.

In a separate V121b boot the native Mali test rendered and reused three buffers
six times. Android then completed its RAM-backed diagnostic boot with all eight
CPUs online, three SurfaceFlinger output buffers and Mesa/Panfrost on Mali-G76.
With `debug.hwui.profile=visual_bars`, a camera photo captured the visible
language list and profiling bars. An automated swipe moved the list; a physical
scroll was not confirmed during the observation period. The frame timings in
`reports/ack-hwui-v121b-scroll.json` are a short, overlay-instrumented sample,
not a controlled FPS comparison or proof of DMA safety. The camera helper uses
the user's streaming/focus workaround with focus 21 then 23, exposure 50, and
captures a clockwise-rotated frame after frame 180.

### V122 and prior traces: TE and frame-end cadence

`scripts/analyze_ack_irq_cadence.py` groups the raw traced IRQ status bits,
including simultaneous bits, without interpreting an interrupt as a presented
frame. In the V122 native trace, 998 TE observations have a median spacing of
16.151 ms, and 499 frame-end observations have a median spacing of 32.302 ms.
Each of the 498 intervals between consecutive frame-end observations contains
exactly two TE observations. The longer V115 and V116 Android traces show the
same two-TE pattern over 3,596 and 1,609 intervals, respectively; their median
frame-end spacings are 32.315 and 32.311 ms. The input trace hashes, counts and
ranges are recorded in `reports/ack-irq-cadence-v{115,116,122-native}.json`.

This is a reproducible observation across separate trials, including trials
without V122's optional overlay flush. It is a reason to investigate retained
bootloader LDI/DSI settings, command-mode update sequencing, and the IRQ status
and mask semantics against the official Huawei source. It does not establish
why every other TE lacks a corresponding frame-end observation, whether these
interrupts represent physical panel updates, or whether a buffer is safe to
reuse. Trace gating and missed status events remain possible; do not reduce the
existing retention or synchronization solely on this evidence. The Android
handoff in V122 remains unverified due to loss of USB enumeration.

Correlating separate ACTIVE_START and subsequent FRAME_END observations with
the same RDMA address provides a more specific timing hypothesis. V115 had 966
such pairs, V116 had 562 (one address mismatch excluded), and V122 had 28. In
every included pair exactly one separate TE was observed strictly between the
start and end. Median start-to-TE was 16.155, 16.151 and 16.153 ms respectively;
median start-to-end was 17.454, 17.454 and 17.456 ms. The next TE therefore
arrives about 1.3 ms before the reported end in these samples. This temporal
overlap could explain a missed update opportunity if the hardware requires the
previous transfer to end before accepting a TE; the traces alone cannot prove
that condition, the internal hardware phase, or the actual bottleneck. A source
and register comparison of LDI timing and the DSI data path is more informative
than weakening the delayed retirement check. The analyzer rejects disordered
traces and excludes coalesced, overwritten, mismatched and incomplete pairs;
`scripts/test_ack_irq_cadence.py` covers those distinctions.

For a later reachable native diagnostic boot, the read-only collector
`scripts/collect_ack_ldi_config.py --device-report REPORT --output WORKFILE`
captures a fixed allowlist of the LDI timing, command-mode, TE configuration
and frame-mask registers used by Huawei's V501 initialization. It checks native
root, boot UUID and kernel build ID before and after the reads, records two
sequential samples, and excludes the update-trigger and interrupt-status
registers. It will fail if `toybox devmem` or `/dev/mem` is unavailable. The
collector's host tests check the allowlist, absence of a write operand, identity
failure and evidence overwrite prevention. It has not been run on the phone;
configuration snapshots alone cannot establish the transfer rate or DMA safety.
The V122 packaged config has `CONFIG_DEVMEM=y`, `CONFIG_STRICT_DEVMEM=y` and
`CONFIG_IO_STRICT_DEVMEM` disabled. The actual ARM64 toybox extracted from the
V122 initramfs ran under QEMU and read the expected 32-bit test-file value using
the collector's `devmem ADDRESS 4` syntax with no write operand. This does not
establish that the live LDI MMIO range is accessible: exclusive-resource checks,
capabilities and runtime policy still apply. See
`reports/ack-ldi-collector-feasibility-v122-host.json`.

On the later V122b native boot, the collector successfully read the LDI
configuration before and after a native Mali-G76 three-buffer test. All four
sequential samples were identical. `LDI_DSI_TE_CTRL=0x00020041` agrees with
the bit fields set by the selected Huawei V501 `init_ldi()` for command mode:
hardware TE enabled, TE pin selected, mask enable/dis/und clear, pin enabled.
`LDI_DSI_TE_HS_NUM=0` and `LDI_DSI_TE_HS_WD=0x24024` also match that source's
initialization. The recorded vertical and horizontal settings are available in
`reports/kernel-ack-keymint-test-v122b-device.json`; no pixel-clock measurement
or conclusion about their suitability follows from these snapshots. The test
rendered on Mali and completed six buffer reuses, then reference Android booted
with root and both expected partition hashes. Android 17 was not started in
this trial. Static register readback neither proves physical DMA retirement nor
explains the previously measured two-TE cadence.

The running Huawei reference identifies the panel as BOE_R66451 and reports
`clk_ldi0=320000000` Hz with its display on and that clock enabled. With the
display off the clock summary showed 276666666 Hz and zero enable count; the
two states must not be compared as if both were active. Huawei V501 computes
the low field of `LDI_DSI_TE_VS_WD` as `2 * pxl_clk_rate / pxl_clk_rate_div /
1000000`. The previous ACK register read gave low field 213, which is consistent
with 320 MHz divided by three under that formula. The ACK and reference samples
were taken on different boots, the divisor has not been established, and a clock
framework value is not an electrical measurement. This is a hypothesis for a
later live clock comparison, not proof of the ACK rate or a reason to change it.
The captured reference data and post-checks are in
`reports/ack-ldi-reference-clock-20261115.json`.

V122c resolves part of that hypothesis with read-only measurements in an
identified native ACK boot. The captured Huawei reference DT places LDI0's
mux and divider in `media1_crgctrl + 0x60` with masks `0x3c0` and `0x3f`.
The reference Huawei divider driver maps the encoded value to divisor + 1.
Two ACK reads returned `0x4885`: mux index 2 selects `clk_ppll0_media` in the
captured Huawei DT and the divider is 6. Two same-boot reads of the previously
reviewed PPLL0 configuration gave a derived 1,659,999,998 Hz from the 38.4 MHz
reference, giving 276,666,666 Hz after division. In contrast, the active Huawei
clock tree reports `clk_ppll2_media` at 1.92 GHz and `clk_ldi0` at 320 MHz,
also a divisor of 6. These are configuration-derived values from different
boots, not electrical measurements, and the link between LDI clock and the
observed 17.45 ms IRQ interval still requires validation. The difference is a
concrete candidate for the slow scanout; no mux, PLL or clock was changed, and
the second PLL's availability, shared owners and safe transition remain to be
established before any test that changes clocks. Reference Android, root,
battery and both partition hashes were verified after returning. See
`reports/kernel-ack-keymint-test-v122c-device.json`.

V122d captured PPLL2 state in another verified native boot without writing
clock registers. The captured Huawei device tree identifies PPLL2 enable,
output gate and bypass at CRG offsets `0x954`, `0x958` and `0x95c`, bit 5,
and control0 at `0x508`. The official HarmonyOS reference driver checks
control0 bit 26 for lock; the Huawei media gate is at offset `0x410`, bit 27,
with the gate driver's status at enable offset + 8. Both sequential ACK samples
showed enable=1, output gate=1, bypass=0 and media gate status=1; LDI0 still
selected PPLL0. **Correction:** the collector read offset `0x508` from CRG
instead of PMCTRL. That reading does not establish PPLL2 lock, and the earlier
claim that it did was incorrect. The correct address is `0xfff31508`; it must
be read in a subsequent verified boot. The other observations neither acquire
a PLL vote nor establish continuous availability or safe switching.
PLL ownership, reference counting and display clock transition ordering must
be resolved before changing the mux. The native samples and successful
reference return are recorded in `reports/kernel-ack-keymint-test-v122d-device.json`.

V122e repeats the measurement with PMCTRL `0xfff31508` and `0xfff3150c`.
Both samples show PPLL2 lock bit 26 set and frequency fields corresponding to
1.92 GHz with the 38.4 MHz input. However PMCTRL control0 reports direct
enable=0 and bypass=1, and control1 reports direct output gate=0, while the
separately observed CRG vote fields and media gate are set. The relationship
between those votes and direct control bits is not established, so these
values do not prove a usable output or continuous ownership. No clock was
changed. Reference Android and its partitions were verified after return; see
`reports/kernel-ack-keymint-test-v122e-device.json`.

The captured Huawei reference DT also assigns LDI0 voltage poll ID 33 to
PMCTRL vote field `0x354 & 0x03000000`, with thresholds 300 and 415 MHz and
voltage levels 0, 1 and 3. Thus the 320 MHz reference configuration calls for
level 1; switching only the mux would omit a required dependency. The shared
USB/CFC voltage owner now has an independent LDI client which requests at least
level 1, preserves an inherited higher request, waits for the shared actual
voltage status and refuses to overwrite a changed field on release. The LDI,
existing USB and CFC mocked transaction tests pass with address and undefined
behavior sanitizers. The API is not yet used by the display driver or tested
on hardware. PPLL2 ownership and the clock switch remain
separate requirements; see `reports/ack-ldi-voltage-host.json`.

The official HarmonyOS and EMUI 9 Huawei PPLL implementations determine the
existing PPLL state from the CRG enable/gate/bypass votes and check PMCTRL lock
when enabling; they do not use the PMCTRL direct enable/bypass bits as their
`get_ppll_state()` test. This source behavior does not itself prove the actual
output or provide an ACK clock reference. An unconnected, opt-in transaction
model in `lya-ldi-clock-core.h` now specifies a hiword-masked mux switch only
under an IRQ-gated stopped-LDI window with held voltage and PLL dependencies.
It retains dependencies after ambiguous writes until verified restoration.
Mocked host tests cover prerequisites, rejected writes, lost PLL readiness and
restore failures. It has no production caller, has not been built into a kernel
or exercised on hardware, and does not change
the earlier PPLL2 uncertainty. See `reports/ack-ldi-clock-host.json`.

V123 compiles the LDI voltage API and an opt-in, inherited-state-only PPLL2 CCF
output in the existing shared USB/UFS clock provider. The provider validates
two consecutive snapshots of the reference vote, lock, media-gate and 1.92 GHz
integer configuration. Its local CCF lease never writes the shared PLL and is
not a firmware vote; it therefore does not satisfy the separate clock-switch
model's requirement for a proven persistent PLL pin. The LYA DT does not enable
this output and the display driver does not consume it. Host tests cover the
new validator and provider API along with USB/UFS and CFC coexistence; the full
kernel built with the two previously observed section mismatch warnings. No
image has been flashed and no hardware behavior is claimed for V123. See
`reports/ack-ldi-clock-resources-v123-build.json`.
