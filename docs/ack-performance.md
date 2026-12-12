# Mate 20 Pro performance comparison

Compare EMUI 9 and Android 17 on the same handset using identical app and
workload versions. Use standard 3DMark Sling Shot Extreme with OpenGL ES
3.1 and PCMark Work 3.1 Performance. Wild Life requires Android 10.
[Sling Shot Extreme](https://support.benchmarks.ul.com/support/solutions/articles/44002136652-overview-of-3dmark-sling-shot-extreme) ·
[Wild Life requirements](https://support.benchmarks.ul.com/support/solutions/articles/44002135597) ·
[PCMark requirements](https://support.benchmarks.ul.com/support/solutions/articles/44002199303-pcmark-for-android-system-requirements)

Preload the workloads, then match display resolution, brightness, USB power
state and starting battery temperature. Record each OS's power mode, build
identity and WebView version. Use the standard governor and thermal limits
for each OS. Capture scores and sub-scores after each run and repeat after
cooldown where the return watchdog window permits.

## Benchmark inputs

Both APKs passed APK Signature Scheme v2 verification at Android 9's API
level. The Futuremark signer SHA-256 is
`32438ea0ebbe9b3e7edd3a1354d96c8983c3cd5e24da5a1aae236b8fb864278e`.
The downloads are in the ignored `work/android-performance/` directory.
Android 17 needed the signed ARM64 split from 3DMark 2.5.4969 to fit the
4 GiB data image. All 17 ARM64 libraries matched the universal EMUI APK.

| APK | SHA-256 |
| --- | --- |
| 3DMark 2.5.4969 | `9887cb4388dd9cce57e4e50789752d83525bd60d514e5af7fd8947fee5926116` |
| PCMark 3.1.4119 | `661b793228964c80df195b675a2f7a3e7a244b3770ac3266b96c6e895beb6970` |

## Android 17 preparation

The guarded LineageOS Android 17 image `CP2A.260605.016` booted with ACK
6.18.32 build `653ef93ab24707d713716e110bb60fed26f035a3` and boot UUID
`71e3d9d9-fd57-4834-a997-2e320334cd93`. The boot used the persistent
4 GiB ext4 image, permissive SELinux and the diagnostic first-boot ART
skip. Report those settings and the image-backed storage with any scores.

Android 17 installed PCMark after reclaiming 294 MiB from 21 unused
ISP scratch files whose hashes matched the retained workspace firmware.
Free space after installation was 418 MiB. The base profile rejected the
owner's pattern and `gatekeeperd` reported that no HAL was available.
Run the matched Gatekeeper session with the guarded launcher. Keep
`CONFIG_FTRACE_SYSCALLS` for its TrustedCore policy check. The combined
image fits the stock boot limit with optional `CONFIG_SLUB_DEBUG` and
pstore console/pmsg logging disabled.

```sh
LYA_PSTORE_DIAGNOSTIC=0 python3 scripts/start_android17.py --dual-sim --motion --trustedcore-only 1 \
  --fingerprint-hal-check work/ack-fingerprint/archive-stock-runtime-sensor-info \
  --fingerprint-framework work/ack-fingerprint/framework-session-v8 \
  --fingerprint-until-return --fingerprint-quiet
```

On guarded benchmark boot `da47d405-2b92-4f1a-a0a5-b86be300b7e3`, kernel
build `14815b1a0b564ebd4b6b40bcd8547c506a2f7e6d`, TrustedCore accepted
all three setup requests and the matching Gatekeeper HAL registered.
The owner's existing pattern unlocked the phone.
The quiet option skipped fingerprint hardware polling and IRQ changes.
After framework readiness, the verification stopped the Android boot-log
collector and Perfetto daemons, turned off recording and events in the
top-level, DRM, Wi-Fi and radio tracefs instances, and set the kernel
console to errors only. The thermal service and both RTC watchdogs
remained active. Android 17 used WebView 156.0.8078.47.

The base codec path segfaulted in `CCodec::createInputSurface()` when
Work 3.1 reached Video Editing. The built-in AIDL input-surface fallback
avoided that crash, but Video Editing failed with a released-codec state
error. The run bundles retain Web Browsing sub-scores of 7,195 and 6,669.
Neither run yielded an overall score. The codec setting was restored.

The Android 17 3DMark result bundle confirmed standard OpenGL ES 3.1.
The run started at 36.0 °C on USB power at 100% charge and ended at
36.7 °C with thermal status normal. 3DMark reported Mesa Panfrost on
the Mali-G76 MC10. The test used the EMUI display size and density, then
restored the original Android 17 display settings.

## Android 9 reference

Rooted EMUI 9 `358C432` returned on verified kernel and ramdisk hashes.
Boot `4d2f46b4-a1ca-426a-9804-94875862c159` used kernel 4.9.148 build
`ca2af5b7bcf5abfad4c633551c2e56d20d0793f2`. Both benchmark APKs installed.
The effective display size was 1080 × 2340 at 640 dpi. PCMark used Chrome
WebView 101.0.4951.61. The battery was at 100% and 30.0 °C before and
after the Work 3.1 run on USB power. The first 3DMark run scored 2,223
in Unlimited mode.

The Android 17 watchdog returned to boot-complete rooted EMUI on boot
`b5d3591d-58c6-4270-90ba-8a95b25c5835` with both stock hashes verified.
The matched standard 3DMark run used 1080 × 2340 at 640 dpi with manual
brightness at 64 on both systems. EMUI started at 36.0 °C and 100% on
USB power, then ended at 35.0 °C. 3DMark reported the stock Mali-G76
renderer. The phone stayed on EMUI and its brightness setting was restored.

## Initial scores

| Workload | EMUI 9 | Android 17 | Change |
| --- | ---: | ---: | ---: |
| 3DMark Sling Shot Extreme, OpenGL ES 3.1 | 1,993 | 1,131 | −43.3% |
| Graphics | 1,933 | 977 | −49.5% |
| Graphics test 1, FPS | 12.05 | 6.64 | |
| Graphics test 2, FPS | 6.45 | 3.12 | |
| Physics | 2,238 | 2,533 | +13.2% |
| PCMark Work 3.1 Performance | 8,092 | Incomplete | |
| Web Browsing | 6,422 | 7,195 / 6,669 (incomplete runs) | |
| Video Editing | 5,801 | Failed | |
| Writing | 10,163 | Unreached | |
| Photo Editing | 12,874 | Unreached | |
| Data Manipulation | 7,119 | Unreached | |

## GPU frequency scaling and media qualification

The original Android 17 run used the fixed 208 MHz GPU policy. The live
EMUI 9 DT and devfreq interface list eleven stock OPPs from 139 to 720 MHz.
HarmonyOS 4's `mali_kbase_devfreq_target()` selects an OPP, applies its
thermal policy and requests the rate through hardware voting. The vote
source and integer ratio are pinned in the reference report. The ACK
trial lets Panfrost's `simple_ondemand` governor select OPPs and uses the
same PMCTRL vote path, with voltage sequencing left to firmware. The
provider retains board cooling maps, its 70 °C GPU limit with a 65 °C
release, and the independent 85 °C shutdown.
[OPP, source and firmware vote reference](../reports/ack-gpu-208-reference.json)

Set `LYA_GPU_MAX_MHZ=490` for the first scaling trial with the guarded
launcher above. On boot `08d4d904-4319-4100-b5ce-4f3a3249857a`, ACK
build `9497845f003a5d1c054dd1e0a3dbe58da263ea62`, Panfrost moved across
all six exposed OPPs and reached the 490 MHz request under load. The
quantized PMCTRL result was 480 MHz. A manual cooling request reduced
the vote to the 139 MHz OPP while Panfrost still requested 490 MHz.
Releasing cooling restored the higher vote. Removing the temporary
minimum-frequency request returned the GPU to the idle OPP under the
standard governor.

On the same boot, the public GLES-to-MediaCodec probe encoded 12 frames
and drained EOS at both 1280 × 720 and 1920 × 1080 with Panfrost,
`c2.android.avc.encoder` and the AIDL input surface. Both runs logged
a Codec2 release-transaction error after reaching EOS.

The 490 MHz trial scored 1,763 overall, 1,634 graphics and 2,438
physics in the same standard OpenGL ES 3.1 workload. The graphics
tests ran at 9.37 and 5.72 FPS. It started at 32.7 °C and finished at
36.5 °C with thermal status normal. This improved the initial
Android 17 result by 55.9% and left an 11.5% gap to EMUI 9.

A separate 720p AVC decode probe reproduced the PCMark buffer failure.
Codec2 requested CPU-write and GPU-texture usage for YV12 and the LYA
allocator rejected it. After adding the linear format, decode reached
`SurfaceTexture.updateTexImage()` but Mesa's fallback could not obtain
the plane offsets. The existing CrOS gralloc metadata module supplied
the DRM format, plane offsets and strides. The decoder then imported
all 24 frames as Panfrost textures and drained EOS on the same handset.
The `--media` launcher option derives a hash-checked vendor and handoff
from the selected image set and enables the AIDL encoder input surface.

The 490 MHz boot completed PCMark Work 3.1 with both gralloc changes
and the AIDL encoder surface enabled. It scored 5,889, down 27.2%
from EMUI 9. Both runs used USB power. This Android 17 run started
at 36.8 °C and finished at 37.7 °C. EMUI 9 started at 30.0 °C.

| PCMark Work 3.1 | EMUI 9 | Android 17, 490 MHz | Android 17 with matched ART | Android 17 with matched ART, CPU topology and RGBX conversion |
| --- | ---: | ---: | ---: | ---: |
| Overall | 8,092 | 5,889 | 5,533 | 9,591 |
| Web Browsing | 6,422 | 7,175 | 7,939 | 8,155 |
| Video Editing | 5,801 | 1,920 | 1,683 | 5,601 |
| Writing | 10,163 | 10,631 | 9,461 | 15,365 |
| Photo Editing | 12,874 | 13,909 | 10,706 | 16,353 |
| Data Manipulation | 7,119 | 3,477 | 3,832 | 7,070 |

The two result bundles showed gaps in video export and data parsing.
PCMark recorded 47.07 s in `time_decoding` on Android 17 and 2.95 s on
EMUI 9. The 3.1.4119 APK times this interval from decoder dequeue
through the texture wait and GLES draw. Android 17 registered software
Codec2 AVC components. EMUI 9 exposes the HiSilicon OMX AVC components and
`/dev/hi_vdec` and `/dev/hi_venc`. Android 17's CSV, XML, JSON and
protocol-buffer parses took 3.7–6.7 times as long as EMUI 9's. Its
chart rates held up, including 59.68 FPS against 60.09 FPS for the
pie chart. The saved PCMark bundles are in `work/android-performance/`.

The full-range trial booted with the media profile integrated at startup.
On boot `a06f88c4-e43c-4d84-9e15-abd960bc52df`, ACK build
`9dad00f38d4a5339e7a76e09a905f23f39a62cda`, the installed media
libraries decoded all 24 test frames to the Panfrost texture.
3DMark scored 1,553 overall, 1,407 graphics and 2,440 physics at the
720 MHz ceiling. The run started at 36.1 °C and finished at 38.5 °C
on USB. The kernel applied its cooling vote during the run, and the
Android thermal status was normal after it ended.

On the same boot, the devfreq ceiling of 644 MHz scored 1,609 overall,
1,506 graphics and 2,118 physics. Battery temperature rose from 35.0 °C
to 37.8 °C on USB, and Android reported normal thermal status at the end.
The 586 MHz trial on the matched ART image scored 1,563 overall,
1,422 graphics and 2,389 physics, from 36.0 °C to 37.9 °C on USB.
The best measured Android 17 result remains 1,763 at 490 MHz. The guarded
return after these runs verified the EMUI 9 kernel and ramdisk hashes.

## Matching ART to the guarded system

The radio extension changes `telephony-common.jar`. The shipped
`boot-telephony-common.oat` rejected that DEX checksum and a standalone
ART process started without its precompiled image. The Soong
preopt set matched the new telephony JAR. Its framework JAR differed
from the installed system in the fifth DEX entry.

`scripts/build_ack_art_boot_images.py` checks all 52 installed
boot-classpath JARs and rebuilds both ARM ABIs for the installed
framework. A private mount-namespace trial loaded the matching
ARM64 image. On the same two big cores, first-pass parsing of
8,192 records fell from 20–23 to 5 ms for CSV, from 43 to 7 ms
for XML and from 60–61 to 15–16 ms for JSON. All checksums matched.
The framework and user applications kept their original boot files
through the isolated trial.

Pass the resulting manifest to the guarded launcher with
`--art-boot`. The system derivative preserves the framework and
radio JARs and replaces only the compiled ART files. Host readback
verified all 90 artifacts and the matched parent handoff.
Boot `fd960eb6-7044-454d-b4ef-33d7d746c92b`, ACK build
`f825ccc4888eb19c5f515b3ad2e139ea053ca579`, completed Android startup
with the installed ART files mapped by both zygotes and
`system_server`. The AIDL encoder input surface was enabled and
optional diagnostic recording was stopped.

Work 3.1 completed all five workloads on that boot, from 34.2 °C to
36.2 °C on USB, and scored 5,533. PCMark's XML parse took 120 ms
against 257 ms on the previous 490 MHz boot. CSV improved from 729
to 681 ms and JSON from 116 to 95 ms. The video export `time_decoding`
interval increased to 61.47 s, and the total score fell.

The same boot scored 1,688 in Sling Shot Extreme OpenGL ES 3.1,
with 1,564 graphics and 2,334 physics. It ran from 35.6 °C to 37.7 °C
on USB. Android reported normal thermal status at both measurements.

After the run, the firmware DDR index matched the highest EMUI 9 DT
OPP, 2,133 MHz. The L3 vote result was 1,280 MHz in 16 MHz steps,
corresponding to the highest reference L3 OPP, 1,287 MHz.

## Hardware codec reference

The verified EMUI 9 vendor image starts a 32-bit OMX service. Its
AVC decoder links directly to the legacy ION libraries. The archived
EMUI 12 32-bit AVC decoder uses a different library set, and the
HarmonyOS 4 VDEC v1 driver maps DMA-BUFs through Huawei's IOMMU.
QEMU loaded the matched EMUI 12 OMX libraries with the installed
Android 17 32-bit Bionic runtime, enumerated the AVC decoder and
constructed its nonsecure component. Both port queries succeeded.
The transition to Idle tried to open `/dev/hi_vdec`, which was absent
in the host test. The library digests and output are in
`work/android-performance/avc-reference/`. Physical decoding still
requires the Kirin 980 kernel driver and buffer integration.
The matched 32-bit encoder closure also loaded in QEMU. Creating
`OMX.hisi.video.encoder.avc` reached the missing `/dev/hi_venc` node.

## CPU scheduler capacity

The matched ART trial reported capacity 1,024 on all eight cores,
even though the three cpufreq policies exposed different top OPPs.
The LYA reference DT assigns capacities 317, 752 and 1,024 at
1,805, 1,920 and 2,600 MHz, respectively. The CPU vote DT now supplies
the corresponding per-MHz weights for ACK's topology parser. Host DT
readback found only those eight new properties and reproduced the
reference ratios after normalization. The first 586 MHz trial exposed
all eight properties in the live DT and still reported 1,024 for each
CPU. ACK reads those weights while walking `/cpus/cpu-map`; the
generated DT lacked that node. The unified build now stages the
reference four-plus-two-plus-two core map. The compiled-DT check
verified all eight phandle targets and weights.

On 490 MHz boot `7e1919d5-b578-4df3-9302-9d1b44f6d105`, ACK
build `f2c93cd09813903452fad203604c07f265109bb4`, all eight cores were
online. The scheduler reported 317 for cores 0–3, 752 for cores 4–5,
and 1,024 for cores 6–7.

## AVC export on the corrected CPU topology

The public MediaCodec decoder advertised all eight PCMark preview
sizes and rates. A generated 180-frame 1080p60 AVC clip decoded at
122–126 fps into buffers, and Panfrost drew the decoded texture to a
1080p pbuffer at 142 fps. The software encoder advertised 1080p up to
30.12 fps. Every preview that recorded zero frames in the saved Android 17
PCMark results also exceeded the software encoder's advertised
size or rate. The benchmark's selection logic is unverified.

A separate export decoded the same clip, applied a grayscale GLES
shader, encoded all frames and wrote an MP4. Export took 23.1–23.4 s
at 1080p, even though decoder dequeues took under 0.3 s. Encoding a
flat-color input also took 23.9 s. Restricting the software media service
to the four Cortex-A76 cores reduced one export to 21.5 s. The service's
original affinity was restored and checked. These measurements identify
the software encode path as a bottleneck in the synthetic export.
[UL Video Editing methodology](https://support.benchmarks.ul.com/support/solutions/articles/44002199333-video-editing-3-0)

The Codec2 patch vectorizes packed RGBX/RGBA-to-I420 conversion
with the same coefficients, clipping and top-left chroma sampling.
The packed conversion matched the scalar output for 32 combinations
of color range, matrix, channel order and row width on both a small and
a big Kirin core. A controlled library substitution in the media service
cut the same full export from 23.3 s to 5.84–5.98 s in both run orders.
All 180 decoded output frames matched pixel for pixel. The original
library and media service were restored after the trial.

The guarded launcher accepts `--codec-build-apex` alongside
`--art-boot`. It copies the ARM and ARM64 codec utility libraries from
the Soong software codec APEX into the original payload, preserving
the other files, package identity and signing certificate. Host checks
verified the re-signed APEX hashtree and payload, the ext4 system image,
and the matched system and handoff hashes.

Guarded 490 MHz boot `ecdd6164-4433-46a2-86a2-e14e35028936` ran ACK
build `667ac089d74147be26606abbb332f6ffac8ea429`. `media.swcodec`
mapped the ARM64 utility from the activated APEX. With optional Android
and kernel tracing stopped, the same integrated export completed all 180
frames in 5.70 s without a library overlay.

PCMark 3.1.4119 completed all five Work 3.1 workloads on that boot and
scored **9,591**, 18.5% above EMUI 9. The run started at 31.7 °C and
ended at 35.2 °C on USB, with thermal status normal at both checks.
PCMark's full video save took 12.86 s, down from 76.54 s on the matched
ART trial and 15.59 s on EMUI 9. Its four timed asset reads and parses
also improved from the matched ART trial. The run combines the CPU
topology and codec changes, so the individual effects on the overall
score are unmeasured. Result bundle SHA-256
`dee3de3a12dfcb9f2e6e607cc0556e3f1084a7542803a4774c2307e6f73b7976`.

The signed Vanilla and GApps step-event trial images contain the same
software codec APEX. Both copies of `libsfplugin_ccodec_utils.so` match
the optimized ARM32 and ARM64 libraries. The signed images still need a
PCMark run under the same starting conditions as the root build.

The same build scored **1,661** in 3DMark Sling Shot Extreme OpenGL ES
3.1, with 1,547 graphics and 2,242 physics. EMUI 9 scored 1,993 overall,
1,933 graphics and 2,238 physics. The Android 17 run started at 35.1 °C
and ended at 37.9 °C on USB, with thermal status normal at both checks.
Panfrost's devfreq statistics added 200 s at the 490 MHz request over the
234 s of accounted frequency time. The time counters track requests.
Result bundle SHA-256
`8f2a76d156b7a1ebb839dde7ed53d571ba27b0bff34cc7975758fc02db1c7e1a`.

An offscreen Unlimited run on the same Android 17 boot scored 1,783
overall, 1,625 graphics and 2,705 physics. The earlier EMUI 9 Unlimited
result was 2,223 overall, 2,089 graphics and 2,869 physics. Android 17
started at 36.6 °C and EMUI 9's reference started at 30.0 °C. The
graphics deficit persisted offscreen, where display scaling and
vertical sync do not limit the workload.
[UL Unlimited mode](https://support.benchmarks.ul.com/support/solutions/articles/44002136652-overview-of-3dmark-sling-shot-extreme)

Guarded boot `a51a8314-1549-49ef-81a5-fe65296c0537`, ACK build
`da5aaca0508387d6724c67a82de05bb021371264`, used the same system and
raised the GPU ceiling from 490 to 644 MHz. The matched standard run
also scored **1,661**, with 1,517 graphics and 2,485 physics. It started
at 33.6 °C and ended at 36.7 °C on USB, with thermal status normal at
both checks. The devfreq counters added 198 s at the 644 MHz request
over 232 s of accounted frequency time. Result bundle SHA-256
`77c3983f47738dbf1349e0b62947b23752f37f1ded42b1fd4a59503d25a0154e`.

A short offscreen shader probe on that boot isolated the frequency
change. It rendered 448 identical frames at 100.3 fps with a 480 MHz
PMCTRL readback and 130.8 fps with a 640 MHz readback. A repeat in both
orders reproduced the rate difference and matched pixel readback. The
higher vote reaches the GPU and improves arithmetic throughput. Sling
Shot Extreme's graphics score remained lower at the higher request.

A temporary 644 MHz minimum on the same boot scored 1,515, with 1,372
graphics and 2,385 physics. The run started at 35.7 °C and ended at
38.2 °C on USB. The provider reported a 640 MHz readback and no active
cooling at the start and end. The original minimum was restored.
Separately, with 90 ms between synthetic draws, increasing Panfrost's
autosuspend delay from 50 ms to 250 ms increased median draw time from
23.4–23.5 ms to 34.9 ms in both run orders. The 50 ms delay was restored.

A 538 MHz ceiling on the same boot scored 1,617, with 1,504 graphics
and 2,194 physics. The run started at 36.1 °C and ended at 38.2 °C on
USB. The original ceiling was restored. For a synthetic draw-submission
test, overriding Mesa's GL threading default produced matching pixels
and overlapping frame rates in both run orders. The override was scoped
to the probe process.

## Mesa 26.3.1 trial

The upstream Mesa 26.3.1 archive matched the published SHA-256. The
ARM and ARM64 Android builds retained the imported DMA-BUF CPU sync
patch. The eight EGL, GLES and Gallium libraries passed the Android
ELF dependency and symbol checks.

In a private mount namespace on the 644 MHz boot, the ARM64 candidate
reported Mesa 26.3.1 on the Mali-G76. Both shader probes produced the
same readback pixels in both run orders. The installed build submitted
1,832–1,847 frames per second in the small-draw probe, and the candidate
submitted 1,735–1,769. The candidate exported the same 180 AVC frames in
7.16 s against 6.14 s on the installed build. The decoded frames matched
pixel for pixel. Readback verified the installed vendor libraries after
the namespace closed.

The guarded launcher accepts `--mesa-candidate` with `--media`.
Host readback verified all eight staged libraries, ELF identities,
vendor SELinux labels and hashes in both handoff checks.
[Mesa 26.3.1 archive checksum](https://docs.mesa3d.org/relnotes/26.3.1.html)

Guarded boot `848af5d9-8374-4299-ae0b-8faf95ff5e55`, ACK build
`5a9350c64d22e773fffe92aac8ecab664fd634e3`, loaded the staged Mesa
library in SurfaceFlinger and 3DMark. Standard Sling Shot Extreme
scored **1,811**, with 1,673 graphics and 2,545 physics. At the same
490 MHz ceiling, the previous driver scored 1,661. The newer run
started at 34.7 °C and ended at 37.2 °C on USB, with thermal status
normal at both checks and optional tracing stopped. Result bundle
SHA-256 `248750e1b39af9a8cfa917c2af80699b9698184a89e784d8d4c412623733574e`.

PCMark Work 3.1 on the same boot scored **9,409**, 16.3% above EMUI 9.
All five workloads completed. The run started at 35.7 °C and ended at
36.4 °C on USB, with thermal status normal at both checks. Result bundle
SHA-256 `e947729db9477b12815f7a34925c042c5ea6b13e9ebceee8e7d826915a626208`.

Guarded boot `5af05e63-16b7-4c5d-8c45-0b015c7e02ac`, ACK build
`37f649396e0cf1931aaae5b1b480f323c9cb9d8e`, ran the same Mesa and
system with higher GPU OPPs available. Standard Sling Shot Extreme
scored 1,586 at 586 MHz and 1,575 at 644 MHz. The runs started at 36.2 °C
and 35.0 °C and ended at 38.1 °C and 37.7 °C respectively on USB. Android
thermal status was normal at the endpoints. Both scores were below the
1,811 result at 490 MHz.

A sustained shader load on the scaling boot showed the 644 MHz request
repeatedly falling to a 128 MHz hardware vote under the hard cooling
guard. Repeating the same 4,160 frames from 37.2 °C battery temperature
with an earlier two-step cap increased throughput from 76.8 to 86.1 fps.
The clock spent 26 of 52 temperature samples in hard cooling with the
original policy and 8 of 46 with the steps. Pixel readback matched.

For GPU ceilings above 490 MHz, the new policy caps to 538 MHz at 60 °C
and 490 MHz at 65 °C. It releases the steps at 61 °C and 56 °C on
cooldown. The 70 °C hard cut, board cooling and independent 85 °C
shutdown still take precedence. The policy reuses the driver's existing
temperature reads. Host callback, ARM64 compile and DT checks passed.

Guarded boot `3b9e2e6d-a8c6-44ca-abe2-c931bec72a05`, ACK build
`c20de6a6cc7e60b0122aeb6721dee7ddb9ce683f`, applied the two steps with
no userspace clock changes. While the request stayed at 644 MHz, the
provider reported 528 and 480 MHz hardware votes. The same 4,160-frame
probe ran at 87.9 fps with seven hard-cooling samples and matching pixel
readback. Standard Sling Shot Extreme scored 1,684, up from 1,575 on the
previous 644 MHz build. It ran from 36.2 °C to 37.6 °C on USB, with
optional tracing stopped and thermal status normal at the endpoints.
Result bundle SHA-256
`c33983d4b7b821e33a84780b27fa7b365796cf3a4c70ce89f7e32b9fd1a30eaf`.

On guarded 490 MHz boot `7bdaaf47-61c2-48f7-8981-55ba5a7afab7`,
ACK build `7445690423e1eeef4fea4597b82c29c39a4f25fa`, the same
4,160-frame probe sustained 99.2 fps with a 480 MHz hardware vote and
zero hard-cooling samples. Its GPU temperature reached 68 °C from
44 °C with the battery starting at 33.4 °C. These readings cover the
synthetic probe.

The ARM64 Mesa 26.3.1 PanVK build enumerated the Mali-G76 as Vulkan
1.3.363 in a private mount namespace. Zink requires Vulkan
`nullDescriptor`, which PanVK leaves disabled on this GPU. Android's
bundled ANGLE used PanVK and exposed only GLES 2.0 EGL configurations.
PanVK advertised neither transform feedback nor vertex stores and
atomics, which ANGLE needs for GLES 3.0. Native Panfrost exposed GLES
3.1 and passed compute and pixel readback. The parent namespace retained
its original Vulkan and GLES library hashes.

At the 490 MHz nominal OPP, native Panfrost rendered an eight-sample
texture pass at 494–511 fps and a four-target fill and resolve at
539–576 fps. After a longer warmup brought EMUI 9 to the same nominal
OPP, stock measured 380 and 534 fps respectively. Both tests produced
identical full-frame checksums. Turning off AFBC slowed the four-target
test to 397 fps, and forcing AFBC packing stayed within the default
range for that test. The stock governor and both frequency limits were
verified after the trial. Raw probe outputs are under
`work/android-performance/mesa-26.3.1/zink-isolated/`.

The matched indexed geometry and compute probes ran on Android 17 boot
`e324286a-4e73-46f5-9ab3-58ad7a6e80ee`, ACK build
`52c2e4c03633e924f328508d9dd934def32eb94b`, and EMUI 9 boot
`f2524a3f-67cc-43ad-9fc7-e2659bffc7a8`. At the shared 490 MHz
nominal OPP both runs produced identical output checksums and passed
CPU reference comparisons. Android 17 drew 32,768 indexed triangles
per frame at 1,073 fps against 507 fps on EMUI 9. The four-pass
buffer compute workload measured 390 and 392 fps respectively.
The benchmark covers heavier scenes, including geometry, particle
effects and FFT-based bloom compute passes.
[UL graphics test methods](https://support.benchmarks.ul.com/support/solutions/articles/44002136680-sling-shot-extreme-graphics-tests)

## Governor polling and demo

The same Android 17 boot used a temporary 20 ms devfreq polling
interval with the 490 MHz ceiling and normal governor and cooling.
With the demo included, 3DMark scored 1,982 overall, 1,856 graphics
and 2,600 physics. The battery went from 32.4 °C to 36.0 °C on USB.
The prior 50 ms run started at 34.7 °C, so this comparison combines
the polling and starting-temperature changes.
Result bundle SHA-256
`89901c5c0f27b528327d707d0c9361850f7e22f66389e296e17c0e79c7b44100`.

The included demo ran for about 122 seconds before the scored graphics
passes. Turning it off in the app kept the standard OpenGL ES 3.1
workload and all three scored passes. This run scored **2,143**, with
2,047 graphics and 2,566 physics, from 35.1 °C to 36.9 °C on USB.
Perfetto, boot logging, GPU profiling and tracefs recording were off
for both Android 17 runs. The thermal service and return watchdog were
active. Result bundle SHA-256
`e79bb477d0a3d5887d4c652ceb0a3566ceeddfb80c23537b097ad73a55c8b13d`.

PCMark Work 3.1 on that boot scored **9,577**, 18.4% above EMUI 9's
8,092. It completed all five workloads from 36.4 °C to 36.3 °C on USB.
The EMUI 9 reference started at 30.0 °C. Both Android 17 benchmarks used
the same 20 ms interval with optional recording and GPU profiling off.
PCMark result bundle SHA-256
`b82dee63228f476680edaafa4add1b9cb559a0d5a415f8fe43630152c2712b19`.

With the demo included, the guarded 538 MHz boot
`00c05324-9e1d-4a62-8c5d-8fd415c1ca7f`, ACK build
`0dc922a4613798d521cc6902e9702678f2665f5c`, scored **1,988** at
20 ms polling. Graphics scored 1,872 and physics scored 2,540.
The battery went from 31.6 °C to 35.4 °C on USB. At 10 ms polling
the same boot scored 1,817 from 34.9 °C to 37.2 °C. Both runs
completed the demo and three scored passes with optional recording
and GPU profiling off. The different starting temperatures prevent
attributing the score difference to polling alone. The 20 ms score
was five points below the demo-included EMUI 9 reference.
Result bundle SHA-256 values are
`39344f85bb35fba7bc76b675e743254afd3ecff87878043fe46df7d1ae505569`
and `c0c9deabf797dd989e132febb579ab7f4738531c4cc0f47359b7566f7010be8c`.

The demo-disabled EMUI 9 reference on boot
`7630bd9a-8acf-4ba3-916d-756e285919aa` scored **4,019** overall,
4,205 graphics and 3,480 physics. All three scored workloads passed in
standard Sling Shot Extreme OpenGL ES 3.1. The display used 1080 × 2340,
640 dpi and brightness 64 as in the Android 17 run. EMUI 9 started at
26.0 °C and was at 30.0 °C after collection. Its stock GPU governor
reported 59.7 s at 720 MHz since boot by the end of the run. The
Android 17 result of 2,143 started at 35.1 °C with a 490 MHz ceiling.
The results establish the stock score and show different starting
conditions. The stock demo preference and display settings were restored.
Result bundle SHA-256
`e994eff37f030f133445d0b1adc15f8910b6694152e674a70b05fdc7e7eb3b28`.

The demo-disabled Android 17 trial at a 720 MHz ceiling and 20 ms
polling scored **2,261** overall, with 2,159 graphics and 2,710 physics.
Boot `8b67d12f-b629-43ce-8836-281c827e12f0` ran ACK build
`f190fe7f9cd55c6c5929e71107c2f66ca23d4fb9` with Mesa 26.3.1.
All three scored workloads passed with boot logging, Perfetto,
tracefs recording and GPU profiling disabled. The battery went from
31.6 °C to 34.1 °C on USB. Result bundle SHA-256
`91f40a353bc4d0ec3993a28823504e0694c5874bfcbd37e9c8d61145ea3fb26f`.

A separate 4,160-frame synthetic shader probe on that boot started
at 33.7 °C battery and 46 °C GPU. The reported hardware frequency
reached 528 MHz at 5 s and 480 MHz at 10 s with a sustained
720 MHz request. It reached the 70 °C hard trip and had three
hard-cooling samples in 42 s. The probe completed at 95.2 fps with
matching pixel readback. The official workload's effective GPU clock
remains unmeasured.

After a display-off cooldown, the same boot and settings scored
**2,447** with the demo still disabled. Graphics scored 2,314 and
physics scored 3,065. The battery went from 29.9 °C to 32.6 °C on USB.
That is 39.1% below EMUI 9's 4,019. The 3.9 °C starting-temperature
difference remains a comparison limitation. The temporary demo,
display and polling settings were restored.
Result bundle SHA-256
`1ff5789e48b622bf3a113281cbe50ae67dafd11f713371488ea88144b90d8bbd`.

The offscreen 4,160-frame floating-point shader probe on EMUI 9 boot
`2513c8f2-6210-483d-ac1b-e731c2593c1f` reached 151.8 fps. The GPU
started at 24 °C and peaked at 56 °C. With stock settings, devfreq
reported a 586 MHz request for most samples and the GPU cooling state
stayed at zero. The battery sensor read 24.0 °C at both endpoints.
The installed stock GPU sensor exports whole degrees, and the stock
SoC and board power allocator targets were 80 °C and 75 °C. The colder
start, different reported clocks and different pixel values prevent
attributing the throughput difference to shader compilation alone.

## Fragment throughput at a fixed OPP

The demo-disabled 3DMark repeat on Android 17 boot
`005084ad-27cb-4ee9-9ed3-87050fca9dad`, ACK build
`da07bed5dcaf488a5f365c3fc302ec09f0bc4f70`, scored **2,297**
overall, 2,221 graphics and 2,609 physics. It completed the three
stock workloads with optional recording and GPU profiling off.
The battery went from 30.1 °C to 33.2 °C. Devfreq spent about 84
additional seconds requesting 720 MHz during the run and result
collection. That counter does not measure thermal caps. The result
bundle SHA-256 is
`930cd1c0113918cf61b9ae320830b3855c663f4453248cfdf1d561e838831865`.

The Panfrost topology query returned shader mask `0x670067` and
one L2 core group. Stock reported the same ten-core mask on all
three job slots. The ACK Panfrost power-on path therefore selects
the full shader mask on this GPU.

The 1,200-frame integer fragment probe used a nominal 490 MHz OPP
on both systems. Android 17 completed at **81.8 fps** from 43 °C
GPU and 33.2 °C battery. Its 480 MHz aggregate firmware vote stayed
constant in the samples, with no cooling state active. On verified
EMUI 9 boot `5e0aa41c-9ca2-4370-8d07-4ed1327a68dc`, the cooled
repeat completed at **113.7 fps** from 42 °C GPU and 32.0 °C
battery. Stock devfreq reported 490 MHz throughout the samples,
also with no cooling state active. Both matched the CPU reference
at five pixel locations. The warmer stock run fell below its
requested OPP and scored 44.7 fps. The stock governor and original
frequency limits were restored. The matched result shows a 28%
throughput deficit on this shader at the sampled OPP. Per-frame
`glFinish` includes driver submission and synchronization in the
timing. Raw logs and probe source are under
`work/android-performance/mesa-26.3.1/zink-isolated/exact-fragment/`.

The same fragment code compiled offline with Mesa 26.3.1's
[Panfrost DRM shim](https://docs.mesa3d.org/drivers/panfrost/drm-shim.html)
targeting product `0x7211`. The default Bifrost shader used 13 work
registers and zero spills. Disabling pressure scheduling used 12
registers with zero spills. Both variants compiled one loop.
Separate GPU execution and submission measurements are needed to
relate these static compiler results to the timing gap.

The matched resolution sweep used the same shader, 490 MHz nominal
OPP and five exact pixel comparisons per run. At 1280 × 720, Android
17 rendered in 12.1–12.2 ms per frame and EMUI 9 in 8.7 ms. At
256 × 144, Android 17 took 0.86–0.88 ms and EMUI 9 took 1.08 ms.
On Android 17 boot `85ba4775-c950-4c02-ab38-2909570b0065`,
ACK build `9c8be846f2cbab9cbfad4c9890cd36d706e5a086`, the full-size
GPU timer measured 11.9 ms out of 12.3–12.4 ms host time. The stock
timer measured only 0.015 ms out of 8.9 ms host time, so the
resolution sweep is the usable cross-driver comparison.

At the same 480 MHz aggregate vote, grouping four shader iterations
under each loop branch cut Android 17's full-size frame time to
8.9 ms and GPU time to 8.7 ms. The fully unrolled variant took
10.6 ms per frame, and disabling pressure scheduling alone took
11.5–11.7 ms. Every variant passed the pixel checks and the sampled
cooling states stayed inactive. These changes were applied only to
the offscreen probes. The official 3DMark score is tracked above.

The [Bifrost loop grouping patch](../patches/mesa-android/0003-bifrost-group-counted-fragment-loops.patch)
implements that transformation in Mesa 26.3.1. It groups four
iterations of small, exact-count arithmetic loops in Bifrost v7
fragment shaders when ordinary full unrolling is declined. The
pass peels the remainder on entry and keeps the terminating test.
The host build retained one loop, using 1,840 bytes and zero spills.
Both Android ABIs built with the same shared-library dependencies as
the published trial. All 6,187 enabled Mesa NIR host tests passed,
including the regression test for loop-carried values across the
peeled and grouped iterations.

On the same Android 17 boot, an isolated ARM64 candidate lowered the
unchanged shader's GPU timer from 11.93–11.95 ms to **8.88 ms** at
the same 480 MHz aggregate vote. Two surrounding baseline runs
measured 12.05–12.23 ms per frame and the candidate took 9.03–9.05 ms.
No cooling state was observed. All 9,216 pixels matched the CPU
reference for loop counts 31 and 60–65. The private mount left the
framework Mesa image intact and the temporary GPU limits were restored.

The integrated candidate boot `63084732-55c1-4d96-9714-c0d62b5c0a7e`
ran ACK build `0b86b1a3b099df6da73dbab8c3af538882babfab` and both
patched Mesa libraries. It scored **2,268** in the standard
demo-disabled OpenGL ES 3.1 benchmark, with 2,200 graphics and 2,545
physics. All three scored workloads passed with boot logging, tracing
and GPU profiling off. Heads-up notifications were temporarily
suppressed. Battery temperature went from 33.8 °C to 36.1 °C on USB.
The warmer candidate scored below the earlier 2,447 run from 29.9 °C.
The demo, display, notifications and polling settings were restored.
Result bundle SHA-256
`e0f8725a5fce26c2ad0ef799c6624ba5baab0c93a9820c195c3f8bd975ea40e7`.

## Compute post-processing

The same GLES 3.1 probe ran an independent two-pass FFT on 64 × 64
tiles across a 1024 × 1024 image. Both passes used shared memory and
workgroup barriers. At a nominal 490 MHz, stock EMUI 9 boot
`6a3e32ec-322d-4e2a-a7f3-0fa88c436541` took 17.48 ms per transform
with shader storage buffers and 10.52 ms with image textures.
Android 17 boot `eb9ffd6b-9bc3-48fe-918f-bccdc6fe555c`, ACK
`aecd93f084331cdf13dc1b15e8071f296ce5c2df`, took 16.10–16.19 ms
and 8.89–8.90 ms on the same Mesa 26.3.1 baseline.

All 1,048,576 pixels matched the CPU reference with checksum
`e5209dc5`. No sampled cooling state was active. Stock started at
36 °C GPU and 33.0 °C battery, and the Android 17 baseline started
at 58 °C GPU and 34.7 °C battery with a 480 MHz aggregate vote. A
precomputed twiddle table took 16.20 ms with buffers and 9.91 ms
with images on Android 17. The tested FFT cases ran faster on
Android 17. Raw measurements are under
`work/android-performance/mesa-26.3.1/postprocess/`.

## Cooling before the hard trip

On the same Android 17 boot, a 4,160-frame sustained fragment
probe ran at 85.3 fps with the existing cooling steps and a 720 MHz
ceiling. It reached 70 °C and had 11 samples at the hard 128 MHz
aggregate vote. A temporary 415 MHz ceiling at 68 °C, released at
66 °C, completed the same work at 90.0 fps. It peaked at 69 °C with
zero sampled hard cuts. The 95th-percentile draw time fell from
34.94 ms to 11.99 ms and the pixel readback matched. Starts were
51 °C GPU and 34.8 °C battery, then 50 °C GPU and 35.4 °C battery.

The kernel adds this step using the existing GPU guard sampling and
the stock 415 MHz OPP. The 70 °C thermal limit, independent 85 °C
shutdown, board cooling and aggregate vote checks retain precedence.
The host callback test covers the new entry and release thresholds,
the hard trip and recovery. ARM64 compile and DT checks passed.

The integrated policy on boot `8b289701-040a-4732-a078-178c8a27501c`
and ACK build `a7ba9d7db7c5e1eeb8a3000ffd87d57b1e9611ac` used the
baseline Mesa 26.3.1 libraries. The shader probe again ran at
**90.0 fps**, starting at 52 °C GPU and 36.8 °C battery. It peaked at
68 °C with zero sampled hard cuts and the same pixel readback. The
devfreq request remained at 720 MHz under load while the kernel
applied the 400 MHz aggregate vote at the new step.

Standard demo-disabled 3DMark scored **1,996**, with 1,937 graphics
and 2,233 physics, from 35.4 °C to 37.3 °C battery on USB. All three
scored workloads passed with optional recording and GPU profiling
off. Heads-up notifications were temporarily suppressed. At result
collection, the GPU cooling device was active while the independent
GPU sensor limit was clear. All cooling zones had released by the
follow-up, so the active zone at collection is unknown. The warmer
run did not improve the 2,447-point Android 17 best. The demo,
notification, display and polling settings were restored.
Result bundle SHA-256
`2766e55942dfdc17040dc33d1d43f1f3b55ea2ac96f9bfdc994e1bcb1bd0aa5d`.

## Shared cooling under mixed load

On Android 17 boot `e5947f5f-3047-46a8-afaa-edc9937d87c9`, ACK
`7313c81a0f9b77c743191f48ab2b16351766c27a`, two CPU workers shared
the thermal budget with the same 1,600-frame GPU probe. At the default
2.600 GHz big-core ceiling, the cluster1 70 °C trip asserted
the shared cooling vote while the GPU zone read 68 °C. With a
temporary 2.112 GHz ceiling, the first shared vote came later from
cluster0, followed by the GPU zone. All three probes
started at 53 °C GPU and 36.7–37.2 °C battery.

The temporary cap cut the number of sampled 128 MHz GPU votes from
13–14 to seven and raised throughput from 54.2–55.5 to 68.3 fps.
Pixel checksums matched. CPU iterations in 20 seconds fell by 15%.
The cap therefore trades CPU throughput for GPU headroom on this
mixed workload. The diagnostic trace ran only during the probe
and its instance was removed before 3DMark.
Raw evidence is under
`work/android-performance/mesa-26.3.1/mixed-thermal/`.

The same kernel cooling policy and baseline Mesa scored **2,081**
with the temporary 2.112 GHz cap in standard Sling Shot Extreme
OpenGL ES 3.1. Graphics scored 2,024 and physics scored 2,308.
The unrestricted run above scored 1,996. Battery temperature went
from 35.8 °C to 37.3 °C on USB with the cap, compared with 35.4 °C
to 37.3 °C unrestricted. All
three scored workloads passed with the demo, boot logging, Perfetto,
tracefs recording and GPU profiling off. The comparison showed a
4.3% increase under these conditions. It leaves the cold best of
2,447 below the EMUI 9 target. The CPU ceiling, display, polling,
notifications and demo settings were restored.
Result bundle SHA-256
`1fb939acfc636248630cc8413beeb3660d9b6b11771776dcee7df8b222a6fd3f`.

## GPU copy throughput and DDR readback

The read-only `lya-gpu-power/ddr_frequency_hz` attribute decodes
Kirin980 SYSCTRL SCBAKDATA4 bits 11:8 through the installed LYA DDR
OPP table. It follows `hi3xxx_xfreq_clk_get_freq_idx` in Huawei's
HarmonyOS 4 `drivers/clk/hisi/clk-kirin-common.c` (SHA-256
`f6a4a683062da7bfd96e5d51ac70eaa34c5d5a71546d4833e797e9bf3c71c5f1`).
EMUI 9's live DT supplies the matching 0x41c offset and seven
operating points. The clock read performs no background sampling.
The first trial failed to bind the GPU because syscon support was
absent. The corrected read-only mapping uses the board's existing
SYSCTRL window and leaves GPU registration independent of reporting.

A GLES 3.1 storage-buffer copy alternated between two 32 MiB buffers
for 128 passes. All 8,388,608 words matched the CPU reference. In
EMUI 9 boot `33c396a6-70c3-4fe6-b9d4-ef2ea1e5995e`, DDR rose from
415 MHz to 2.133 GHz with the GPU at a nominal 490 MHz and cooling
inactive. The copy reached **18.93 GB/s**. A temporary 1.244 GHz DDR
floor reached **19.53 GB/s**. A separate baseline sample hit GPU
cooling to 139 MHz and was excluded. Stock frequency limits were
restored.

On Android 17 boot `d1d7aea9-1d3a-444c-b3e2-884afaa65cf0`, ACK
`47282e6314b8fd68a88ae2d41373802248b7b962`, DDR reported 2.133 GHz
throughout all three copies and matched a direct register read.
Actual GPU vote samples read 480 MHz, with a nominal request of
490 MHz and both cooling states inactive. The copies reached
**17.01–17.05 GB/s** from 55–57 °C GPU and 34.3–34.5 °C battery.
The stock run started at 37 °C GPU and 33.0 °C battery. GPU limits
were restored and optional profiling stayed off. Copy throughput
was about 10% lower even with the highest DDR OPP reported.
The measurement describes bytes moved by the copy and leaves
effective bandwidth in the scored graphics workloads unmeasured.

DDR stayed at 2.133 GHz through four display-off samples while the
GPU vote was 128 MHz. The Kirin980 PMCTRL floor result and its sole
nonzero floor slot both read `0x85`. Huawei's DDR devfreq
`calc_vote_value_hw` in `ddr_devfreq.c` (SHA-256
`c7fd0565192b301d029046481576a1231b5f4a55a48466a7bc13f661356e7b24`)
encodes the stock OPPs in 16 MHz steps. Temporarily moving that slot
to the 1.244 GHz vote dropped idle readback to 1.244 GHz. Firmware
still raised DDR to 2.133 GHz during the same copy, which reached
**17.22 GB/s** with exact output, then returned to 1.244 GHz.
The original DDR floor and GPU limits were verified after restoration.

On the same boot, the lower DDR floor scored **2,343** in standard
Sling Shot Extreme OpenGL ES 3.1, with 2,236 graphics and 2,815
physics. The subsequent original-floor control scored **2,227**,
with 2,155 graphics and 2,522 physics. Battery temperature went
from 33.6 °C to 35.8 °C in the lower-floor run and from 33.8 °C to
36.0 °C in the control. Both passed the same three workloads with
the demo, boot logging, Perfetto, tracefs and GPU profiling off.
The 5.2% difference comes from one pair with the lower-floor run
first. The vote was restored explicitly after the test timer's
process exited. The display, notifications, polling and demo
settings were restored.
Result bundle SHA-256 values are
`14bfc12718be30779577d34348a8313cbb69900c794c61bac8ecd7d18055f0ba`
and `45d4a0ddef979a14c1ae3ccca2a2aa06dcab94ba65db63b2461eadc0769dcd8a`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/interconnect/`.

### DDR floor with compact scheduling and full-blit elimination

On ACK boot `ffb37831-9eca-4506-97d1-b9e9fa415f3e`, build
`60463057ff6744b9de2d5eb63cd322d426fcb645`, both runs used the same
boot-staged Mesa driver with compact fragment scheduling and full-blit
preload elimination enabled. The installed EMUI device tree maps
`clk_ddrc_min` to PMCTRL offset `0x2b0`. The temporary 1.244 GHz vote
changed only the low byte. Firmware retained control of upward DVFS.
The recorded floor vote and DDR readback agreed at each run's start
and at result collection.

Both runs started at 33.1 °C battery and 44 °C GPU, with the guarded
720 MHz ceiling and 20 ms devfreq polling. All three standard Sling
Shot Extreme GLES 3.1 workloads passed with the demo, boot logging,
Perfetto, tracefs and GPU profiling off. TrustedCore firmware logging
was unregistered before and after each run.

| DDR floor | End battery | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.244 GHz | 35.3 °C | 2,458 | 2,361 | 2,870 | 16.11 | 7.53 |
| 2.133 GHz | 35.5 °C | 2,401 | 2,323 | 2,722 | 16.38 | 7.30 |

The lower floor ran first and improved the overall score by 2.4% and
Graphics Test 2 by 3.2%. Graphics Test 1 fell by 1.6% and Physics rose
by 5.4%. DDR frequency during the timed workloads remains unmeasured.
An early stop interrupted the rollback script. The original vote was
restored explicitly and verified before the control. A separate 12-second
check verified that the revised timer restored the vote on expiry.
The trial restored app, display and polling settings and verified the
EMUI 9 kernel and ramdisk after the return boot. Stock DDR devfreq read
830 MHz with `min_freq` and `max_freq` both reporting zero.

Result bundle SHA-256 values are
`efeb2da9dd94b23b6a8c4b62fc1dc411fba2bb558baf9841275844e47a394255`
and `5bf087596871feb02de9a62118a60f93f81c9c27f1f67217462d5a79ceb12bbf`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/ddr-floor-current/`.

## Combined DDR floor and fragment compiler trial

Android 17 boot `34d90721-c9bb-499b-a283-c1b91a412d7d`, ACK
`69c64f19f937a3fd0ea295489bbf323cd91a1306`, used Mesa 26.3.1 with the
Bifrost loop grouping patch, a 1.244 GHz DDR floor, a guarded
720 MHz GPU ceiling and 20 ms devfreq polling. The 2.112 GHz
big-core cap scored **2,294** in standard Sling Shot Extreme OpenGL
ES 3.1, with 2,183 graphics and 2,789 physics. The same-boot
control with the default 2.600 GHz CPU ceiling scored **2,312**,
with 2,190 graphics and 2,872 physics.

Both runs started at 34.1 °C battery on USB and ended at 36.1 °C
and 36.4 °C. All three scored workloads passed with the demo, boot
logging, Perfetto, tracefs and GPU profiling off. The cap was 18
points lower in this pair. Both results were below the cooler
2,447-point Android 17 best, which used a different driver and
started at 29.9 °C. The temporary clock, display, polling,
notifications and demo settings were explicitly restored and verified.
Result bundle SHA-256 values are
`593d63993a1f0d7c00d39d7679e95aaa1f7f6960bdef7022112b2cc25522aeca`
and `9cc75ca8917e12596ef9300c069e7650da8bd03847ddb03b54dc818c72ea604f`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/combined/`.

## Aggregate GPU votes during the graphics tests

On Android 17 boot `58946669-39ef-4bfd-973b-7e4e6dc5a09c`, ACK
`ccf1fb7449c50634c523d2d8be5741fec1b8dfb5`, a separate diagnostic
run sampled the Kirin980 PMCTRL aggregate GPU vote at 5 Hz. The
driver's cached vote matched the register throughout the timed
workload samples. Samples were aligned to the benchmark's workload
markers and absolute timestamps. The readback reports the
firmware's aggregate vote.

The governor requested 720 MHz for 99.96% of Graphics Test 1 and
100% of Graphics Test 2. Aggregate votes averaged **464 MHz** and
**402 MHz**. The 400 MHz vote occupied 40.6% and 75.2% of those
passes. The second pass spent another 5.2% at 128 MHz with shared
cooling active and the independent GPU limit clear. The GPU zone
peaked at 68 °C in both graphics passes. The Physics Test stayed at
128 MHz throughout with shared cooling active.

The diagnostic run started at 35.1 °C battery, completed all
three workloads and scored 2,149 with the sampler present. The
quiet benchmark comparison uses the independently verified results
above.

A guarded trial on boot `4c6a8ff9-47b9-491e-a917-3c7e129bc52c`,
ACK `4836b3521c2c7528a182cd8188198fd53b74fd5f`, released the
415 MHz cooling step at 67 °C instead of 66 °C. Both diagnostic
runs started at 46 °C GPU and 35.1–35.2 °C battery, with the same
Mesa build and 20 ms polling. The candidate raised the first
test's mean vote from 464 to 479 MHz and the second from 401.5 to
402.4 MHz. The second test's shared cooling rose from 5.2% to
6.4%. Neither run sampled the independent GPU limit during timed
work. The candidate completed all workloads, scored 2,116, and
reached 14.57 and 6.44 fps against 14.61 and 6.40 fps. The 66 °C
release was restored in the unified kernel source.
Result bundle SHA-256 values are
`bdd9e4f624e8a77f503d3d92376990a1cf3789e50056ddcab79bf27889dc9316`
and `f693b04a10c0bb9b78f7ed3549da798c26617f76d3c88273be865ed920aaee13`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/clock-residency/`.

The retained Graphics Test 2 replay sampled a 400 MHz aggregate vote at
67 °C on 24 of 34 sensor readings. The 415 MHz requested cap remained
latched until 66 °C under the original policy.

The opt-in `thermal_headroom` policy uses the stock 682, 644, 586, 538,
490 and 415 MHz OPPs starting at 60, 62, 65, 67, 68 and 69 °C. Each cap
has a 1 °C hysteresis band below its entry point. The guard checks every
200 ms during a request above 415 MHz with the policy active. Any
independent hard limit or shared cooling request latches the original
policy until the option is explicitly disabled and re-enabled. Host
callbacks verified the new steps, the two fallback paths and the 85 °C
shutdown. The 70 °C hard trip, 65 °C release, board cooling maps and
firmware vote readback retain precedence. The option defaults off.

On ACK boot `4cd75b21-da63-4486-8f8a-607064177aaa` and build
`725c5d4def4e545df2b292ead8a6a6b2b2f74f46`, the headroom policy
raised a 4,160-frame fragment probe from 109.7 to 115.3 fps with
matching readback. The candidate ran first from 34.0 °C battery
and 50 °C GPU. The control started at 34.6 °C and 51 °C. Both
requested 720 MHz under load. Their mean sampled votes were 451.7
and 441.3 MHz, with 18 samples each at 400 MHz. The GPU peaked
at 69 °C with the option and 68 °C in the control. Neither sampled
hard cooling. The option was disabled before returning to stock.
Raw evidence is under
`work/android-performance/mesa-26.3.1/thermal-headroom/`.

Scaling the baseline diagnostic rates linearly from the measured
463.9 and 401.5 MHz votes to a sustained 720 MHz gives 22.68 and
11.48 fps. The cold EMUI 9 reference measured 26.49 and 13.96 fps.
This estimate assumes the same work per frame and linear frequency
scaling. It leaves about 14% and 18% to recover in the two tests even
with the higher vote, so the benchmark also needs better rendering
throughput per GPU cycle.

The official HarmonyOS 4 KBase source uses `idvs-group-size` when
present and defaults to `0xf`, the same setting as Panfrost.
`kbase_pm_hw_issues_detect` also accepts a nonzero
`gpu_outstanding` value for the L2 MMU register. The restored EMUI 9
boot `7af3fcd3-2c53-4b2c-9f6c-11de04dd30d3` identifies the GPU as
Mali-G76 r0p0 (`0x7211`). Its live device tree has
`gpu_outstanding = 0` and no `idvs-group-size`, `l2-size` or
`l2-hash` override. These device-tree observations leave no
board-specific override to carry over from these settings. The
reference `mali_kbase_pm_driver.c` SHA-256 is
`29d754d019d17c879a4be361aa2b8c875d3d93d6384d5e8b995f759f5038ce74`.

### Latched headroom in 3DMark

On Android 17 boot `475736e9-5422-403f-a370-5b1b63e7980a`, ACK
`65542e15028f6e957fc57fea0ba0a8bedd0da713`, both standard Sling Shot
Extreme GLES 3.1 runs used the same Mesa build, `simple_ondemand`,
20 ms polling and the guarded 720 MHz ceiling. The demo, boot logging,
Perfetto, tracefs and GPU profiling were off. TrustedCore firmware
logging was unregistered. All three scored workloads passed in each run.

| Headroom | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Disabled | 32.5 / 44 °C | 2,415 | 2,330 | 2,771 | 16.36 | 7.34 |
| Latched | 32.9 / 44 °C | 2,456 | 2,375 | 2,788 | 16.95 | 7.42 |

The latched mode ran second and scored 1.7% higher. It started with
fallback clear and was in fallback at collection, even though both
hard-cooling readbacks had cleared. The quiet runs leave the time of
the fallback transition unmeasured. Healthy battery and USB telemetry
persisted through both runs. The nominal 720 MHz request occupied
79.3 and 79.4 seconds in the same start-to-collection windows.

Result bundle SHA-256 values are
`17c4d9171702b210f50415a94ea7a142153cc0e95220289d584838623146e921`
and `f8afd8bf256ca12ef9f477605b1a4e72413821e94ec205a5f39cc8b46190c0ed`.
The trial restored the original benchmark, display and clock settings.
EMUI 9 return boot `cae52ef8-d852-4ad2-a4a5-959ba711314a` verified
both stock partition hashes and reported USB online with 68% battery
at 33.0 °C.
Evidence is in `work/android-performance/mesa-26.3.1/headroom-score/`.

### Headroom recovery after cooling

In the earlier instrumented benchmark the shared cooling state
asserted 5.4 seconds before Graphics Test 2 and cleared 1.8 seconds
into it. The original headroom option would have remained in fallback
for the rest of the benchmark. In an offline replay through the
policy functions on those same sampled temperatures and states,
the recovery option spent 11.2% of Graphics Test 2 in fallback, versus
100% for the latched option. Its mean calculated cap was 499 MHz
against 447 MHz with the original fallback. The replay calculates
cap choices at the recorded temperatures and cooling states.

Writing `recover` to `thermal_headroom` opts into re-entering the
intermediate steps after both hard guards release and the enabled GPU
reports at most 67 °C for two seconds. A warmer sample, another hard
cooling request or GPU power-off clears the recovery timer. Use `0`
to disable headroom and `1` to select the latched policy. The
`recover` readback counts successful re-entries since selection. The host
callback tests exercised both hard guards, reset and timer wrap.
ARM64 compilation passed.
The offline replay is under
`work/android-performance/mesa-26.3.1/headroom-score/`.

Android 17 boot `1e8db322-6b77-4f19-93be-68bc82e5936a`, ACK
`8d7a53c8026f78b3b52f08ba191908ed581a6015`, compared the latched and
timed policies on the same Mesa build with `simple_ondemand`, 20 ms
polling, the guarded 720 MHz ceiling and the default DDR floor. The
foreground allocator and CPU cap were off. The latched policy ran
first. Both passes excluded the demo, boot logging, Perfetto, tracefs
and GPU profiling. TrustedCore firmware logging was unregistered.
All three scored workloads passed in standard Sling Shot Extreme GLES
3.1.

| Headroom | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Latched | 32.7 / 46 °C | 2,380 | 2,310 | 2,664 | 16.47 | 7.22 |
| Timed recovery | 32.9 / 44 °C | 2,497 | 2,450 | 2,676 | 17.08 | 7.74 |

The timed mode scored 4.9% higher, with a 7.2% gain in Graphics Test 2.
It counted two re-entries and had fallback clear at collection. The
latched mode remained in fallback. Both hard-cooling readbacks had
cleared in both runs by collection. Battery and USB telemetry stayed
healthy. Both runs requested the nominal 720 MHz for about 78.8 s.
The re-entry counter covers the full window through collection and
the frequency counters report nominal requests. The timed run started
2 °C cooler at the GPU and its first benchmark battery sample was
0.3 °C warmer. Keep the timed option experimental.

Result bundle SHA-256 values are
`476c606a110ad90b4a41becca668aa4709855564b4a1e8e82314aae79f688ac5`
and `a0ec8f09a5a2172505989329e62e1d2ef7dd3ca88ec3c6f717f4d6137adf69d0`.
The original benchmark, clock and display settings were restored.
EMUI 9 return boot `50786d2b-025e-4bf7-926d-bd07dea3c7ba` verified
both stock partition hashes and reported USB online with 67% battery
at 34.0 °C.
Evidence is in `work/android-performance/mesa-26.3.1/headroom-recovery-score/`.

### GPU thermal headroom feedback

Writing `feedback` to `thermal_headroom` keeps timed recovery and
the existing hard guards. From 65 °C under GPU demand above 415 MHz,
it immediately applies the existing temperature ceilings and reviews
the cap every 800 ms. It drops one stock OPP if the temperature is at
least 68 °C and steady or rising. It can recover one OPP at a steady or
falling temperature of at most 67 °C. The host checks covered both
hard guards, recovery, low demand and a timestamp wrap.

A replay at recorded temperatures gave mean Graphics Test 2 caps of
499.0 MHz with timed recovery and 503.3 MHz with feedback. The second
trace gave 401.4 MHz with both. The replay uses the recorded thermal
states and does not model subsequent temperature changes.

ACK boot `4080d4b3-38fd-42e4-800e-0465210704d8`, kernel build
`b6d58bcf27eed4717706cb3fff0fcd544b9590d0`, scored **2,722** in standard
Sling Shot Extreme OpenGL ES 3.1. Graphics scored 2,673 and Physics
scored 2,908. The graphics tests reached 18.23 and 8.53 fps. The run
used the same Mesa renderer, 1.244 GHz DDR floor, `simple_ondemand`,
20 ms polling and guarded 720 MHz ceiling as the 2,691 run. It started
at 29.8 °C battery and 40 °C GPU, compared with 29.3 °C and 43 °C for
the earlier run. The score rose 1.2% across those two builds. The
starting temperatures differ, so this pair cannot isolate the effect
of feedback.

All three workloads passed. The demo, boot logging, Perfetto, tracefs
and GPU profiling were off. TrustedCore firmware logging was
unregistered. The kernel reported 16 upward adjustments, zero
downward adjustments from the feedback rule and two exits from
fallback. No hardware-clock trace was collected during scoring.
Result bundle SHA-256
`02f4a8d7ac8ea17ae58d20d06348de02bdafa2bc5f84e4c6d446b62975511593`.
The saved DDR floor, benchmark preference, GPU limits, polling and
display settings were restored. EMUI 9 return boot
`a28da5b3-bb75-4ea3-8e2f-c02c2b2898a5` verified both stock partition
hashes and reported USB online with 69% battery at 31.0 °C.
Evidence is in `work/android-performance/mesa-26.3.1/headroom-feedback-score/`.

### EMUI 9 GPU policy reference

The installed EMUI 9 device tree supplies `power_allocator` defaults
of 55 °C activation and 4,500 mW sustainable power for both zones.
The booted policy on `8e96cf4f-a4b9-487a-9ae1-7c2ee41ce409` used
55 °C and 4,500 mW for `soc_thermal` and 30 °C and 200 mW for
`board_thermal`. Their control targets were 80 °C and 75 °C.
The device tree sets polling to 200 ms, or 50 ms during passive cooling.
At runtime each zone bound three CPU cooling actors and the GPU
actor with equal weights. The SoC zone uses the filtered maximum of
its configured on-die sensors. The board zone uses the `system_h` NTC
on HKADC channel 7.

The stock `gpu_scene_aware` governor and the stock thermal allocator
control separate parts of the frequency decision. The older Linux
4.9.148 Huawei source and the official HarmonyOS 4 source both use a
moving average of frequency times utilization for the request. Live
scene 0 uses a 20 ms poll, ten-sample window, an 85% hispeed load,
a 277 MHz hispeed frequency and target loads of 80% below 277 MHz,
90% up to 644 MHz, and 98% from 644 MHz. The stock Kirin 980 GPU
power model uses the installed OPP voltages and
dynamic capacitance 5,697. The 720 MHz state at 800 mV gives 2,625 mW
dynamic power at full GPU utilization using Huawei's model. KBase adds
temperature-dependent static power. ACK's current configuration omits
the Energy Model and devfreq thermal cooling and uses separate
protective GPU and CPU limits.

A foreground 3DMark diagnostic on the same stock boot used scene 0
and reported a 4,500 mW board budget at launch. EMUI 9 reported
720 MHz at 81 °C raw GPU temperature and cooling state zero,
then 644 MHz at cooling state two. Later the board budget fell to
1,000 mW while the activation threshold remained at 30 °C and the
SoC budget stayed at 4,500 mW. The app's demo preference remained
enabled for this bounded capture. The app was stopped after 80
samples. The prior headless probe timed out with the 200 mW board
budget and a 139 MHz devfreq reading throughout its samples. The
1,000 mW budget persisted immediately after closing 3DMark and turning
the screen off in that capture.

The newer EMUI 12.0.0.142 init configuration gives the system UID
write access to both zones' `sustainable_power` for PerfGenius.
`libperfhub_service.so` identifies the board zone and its sysfs path.
Its dependency `libperfhub.so` implements
`IpaSustainablePowerGroup::DoConfig`, including a separate board
policy path. The archived vendor override XML files have empty policy
roots, and the service also has compiled default configurations.

The installed EMUI 9 libraries also have this path. Its compiled
`PerfHub::loadDefaultConfigsFromHeadFile` pairs the board
`sustainable_power` path with 4,500 mW. `IpaSustainablePowerGroup::doConfig`
dispatches to `boardIpaSwitch`, which calls `SysWrapper::sysOpenAndWriteStr`.
The verified EMUI 9 return boot above read 200 mW at the board zone and
4,500 mW at the SoC zone. The installed library hashes and disassembly are under
`work/android-performance/mesa-26.3.1/kbase-feasibility/emui9-perfhub/`.

#### PowerGenie board-budget selection

Two bounded stock diagnostics on boot
`50786d2b-025e-4bf7-926d-bd07dea3c7ba` captured the budget drop
86 and 79 seconds after launch. The filtered `board_thermal` reading
was 47.55 and 47.73 °C at detection. The second Binder trace showed
`com.huawei.powergenie` calling iAwarePerf `uniPerfSetConfig`, followed
0.47 ms later by iAwarePerf calling PerfGenius `perfRequest`. The
budget then read 1,000 mW and the GPU read 208 MHz, down from 538 MHz
at the previous sample. After closing the workload and turning off the
screen, the same caller issued `uniPerfSetConfig` followed by
`perfRelease`. The budget returned to 4,500 mW while `board_thermal`
was still rising and read 47.99 °C. Both captures kept the 4,500 mW SoC
budget. The diagnostic ran with the original demo preference and the
temporary trace instances were removed.

The installed LYA `thermal_config_cust.xml` defines the default
foreground 1,000, 850 and 700 mW board budgets at `shell_frame` levels
that enter at 40, 43 and 46 °C and clear at 38, 41 and 44 °C. Its
screen-off scene uses 250 mW starting at 37 °C and 200 mW at the
warmer steps. The game scene specifies direct GPU and CPU limits.
The capture measured `board_thermal` for the allocator and the config
identifies `shell_frame` for selecting the budget. The XML SHA-256 is
`b10e62a3a5e0cbf39e65f813602a14fe23564814b373cf71291e9fc1d107c1a7`.

The installed DT gives `shell_frame` five samples at 5 s intervals
from six sensors. Battery uses its existing temperature provider, and
`usb_port`, `charger`, `system_h`, `rfboard` and `ir` use the Austin
SoC NTC curve on HKADC channels 3, 4, 7, 8 and 12. All six returned
readings on the stock phone. HarmonyOS 4 `calc_shell_temp` uses the
same weighted sum and output slew rule as EMUI 9. The source hashes
are `3a912728f6fd2d1475d562824dc896644bf68ac77ed812773b6b1440682e3033`
and `e3eeadbd8208f638fd1c9d4889126fb4520faa687327c14649def93a9f3cf680`.
Evidence is in `work/android-performance/mesa-26.3.1/stock-policy-event/`.

#### ACK board-budget selector

`lya-board-budget.c` applies the normal-ambient default and screen-off
budget tables from the installed LYA XML to the opt-in board allocator.
It uses the panel's actual brightness to select the table and samples
the frame estimator every 5 s. The foreground budget is 4,500 mW below
40 °C and falls to 1,000, 850 and 700 mW at 40, 43 and 46 °C. With the
panel dark it selects 250 mW starting at 37 °C and 200 mW at 40 °C.
Each threshold clears 2 °C below entry. The stock device also reported
200 mW at a lower frame temperature in one idle capture. The default
and screen-off tables alone do not account for that observation.

The standalone selector takes the `shell_frame/temp`, panel
`actual_brightness` and `board_thermal/sustainable_power` paths. The two
allocator zones are enabled separately for a trial. The selector holds
the existing budget through a sensor error or estimator warm-up and
restores the original budget on SIGTERM. CPU/GPU hard trips, shutdown
and the return watchdog retain precedence.

The thresholds and budgets matched the saved EMUI 9 XML. The host
checks passed 19 transitions and an integration run verified warm-up,
duplicate-owner rejection, a 4,500 → 1,000 mW step, holding the budget
through a bad read and restoring 4,500 mW on termination. The Android
ARM64 binary was built with the retained Android sysroot.

#### Stock-style allocation in 3DMark

Android 17 boot `79a9bbfb-4c63-4ac6-8eb4-ea6258a4dc26` used ACK build
`99500b3992964f602a99ff2f6187cfd2b9406e5d`. The two standard Sling
Shot Extreme GLES 3.1 runs used the same staged Mesa renderer,
`simple_ondemand`, 20 ms polling, GPU thermal feedback, guarded
720 MHz ceiling and 1.244 GHz DDR floor. The demo, boot logging,
Perfetto, ftrace and GPU profiling were off. TrustedCore firmware
logging was unregistered.

Both allocator zones started enabled at 4,500 mW for the first run.
The selector reported one change to 1,000 mW before collection, a
42.163 °C peak frame estimate and zero read errors. It restored the
original 4,500 mW budget, both zone settings and the DDR floor before
the second run.

| Allocator | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock-style board budget | 30.2 / 40 °C | 2,647 | 2,587 | 2,883 | 18.20 | 8.14 |
| Both zones disabled | 30.4 / 41 °C | **2,730** | 2,684 | 2,906 | 18.28 | 8.57 |

All three workloads passed in both runs. The stock-style run scored
3.0% lower despite the cooler start. The `devfreq` table accounted for
46.3 seconds of nominal 720 MHz requests with the allocator and 78.5
seconds with it disabled. Neither run recorded aggregate hardware
clock telemetry. Graphics Test 2 ran 5.0% slower with the allocator.
Keep it opt-in for policy comparisons. The disabled run set a new
Android 17 best, eight points above the previous best of 2,722.
The saved result bundles and selector logs are in
`work/android-performance/mesa-26.3.1/stock-board-budget-score/`.
Result bundle SHA-256 values are
`f3c703223f0062272833a9f64ca8ce64baf63960da4fa7bdbef6fa8c26a64534`
and `96d9941db7190e9e53f45c6a74740058a3934a25a9c66c6b72f65102a8087266`.
The original benchmark preference, display settings and GPU limits
were restored. EMUI 9 return boot `2ce0b85a-80e5-4864-8374-74e6a02bed1d`
verified both stock partition hashes and reported USB online with
69% battery at 32.0 °C.

#### ACK frame-temperature estimator

The opt-in `LYA_STOCK_IPA=1` profile adds the four calibrated NTCs
and the frame estimate as zero-poll thermal zones. The shared ADC
owner serializes all requests with battery and USB traffic. A read
of `shell_frame` samples at most once per 5 s window. The estimate
uses the captured 30 coefficients, warm-up, sample bounds and
1 °C slew step. A read error or a gap of at least two windows clears
its history. The zone has no trips or cooling maps.

The host test verified the coefficient and channel mapping against
the installed device tree. An idle replay from seven EMUI 9 samples
agreed with its reported frame temperature within 0.024 °C for the
three full windows. The shared ADC checks passed 294 transport cases
and 393,216 decodes. The isolated ARM64 and stock-IPA DT checks passed.

Android 17 boot `363d0395-1c68-4910-aa17-ab32e63aab86`, ACK
`e180c3713d490d23b9254ca4458639e94e6d503e`, read all six sensors
in seven consecutive samples. The frame estimate went from battery
warm-up to 38.199–38.411 °C. An independent replay of the sampled
inputs agreed within 0.019 °C in the three full windows. Battery
and USB telemetry stayed healthy at 69% and 29.0 °C. Both stock-IPA
zones remained disabled. The PowerGenie budget selector still needs
integration. Evidence is in `work/android-performance/mesa-26.3.1/shell-frame/`.

#### Combined timed recovery and DDR floor

On that same ACK boot, the timed headroom policy and a temporary
1.244 GHz DDR floor scored **2,691** in standard Sling Shot Extreme
GLES 3.1. Graphics scored 2,634, Physics scored 2,913, and the two
graphics tests reached 17.98 and 8.40 fps. The run started at 29.3 °C
battery and 43 °C GPU. It used the same staged Mesa renderer,
`simple_ondemand`, 20 ms polling and the guarded 720 MHz ceiling.
Both allocator zones were disabled and the frame sensor check ended
before scoring. The demo, boot logging, Perfetto, tracefs and GPU
profiling were off. TrustedCore firmware logging was unregistered.

All three workloads passed. The kernel counted two exits from
fallback and reported healthy battery and USB telemetry at collection.
The score exceeded the prior verified Android 17 best of 2,646 by
1.7%. The earlier run started at 29.1 °C battery and 44 °C GPU.
This single run tests the combination across builds. The separate
contributions of the floor and timed recovery remain unmeasured.
Result bundle SHA-256
`a9ec8f05f7e490cba5116d9b9db38609c42681e0bd488775a690ce1c30a978a1`.
The early-stop timer left the DDR floor in place. Explicit
restoration and register readback verified the original floor.
The original test preference, polling and display settings were
restored. EMUI 9 return boot `e39022b3-b2a5-46e3-a14c-de8eb5928784`
verified both stock partition hashes and reported USB online with
69% battery at 31.0 °C.

#### Huawei renderer compatibility

The archived EMUI 12.0.0.142 Mali EGL library identifies itself as
`r18p0-01rel0`, the same release as the official HarmonyOS 4 KBase
source. It opens the Mali device and imports ION allocation calls. The
current Android 17 graphics stack uses Panfrost DRM and DMA heaps.
ARM64 compilation of the vendor UAPI headers gave the same six
command encodings for version negotiation, context flags, GPU
properties, allocation, import and job submission on EMUI 9 and
HarmonyOS 4. Their advertised API versions are 11.13 and 11.38.

A scratch ARM64 compile of the R18 core and memory objects against
ACK 6.18 stopped at obsolete `struct timespec` use and Huawei's GMC
dependencies, which include `linux/zpool.h`. Using the vendor renderer
would require an ACK kernel port, a buffer allocation compatibility
path and runtime validation. The EGL binary SHA-256 is
`7bf066781ce39b881d4af23a7783121b577c0e5d3553a89254942eddbfea5c75`.
The HarmonyOS 4 KBase ioctl header hash is
`04c3581f260f060c829fe7513ab0eb91ee3056848c5210f8576eb309f3ac59d3`.
The tested source and compile evidence are under
`work/android-performance/mesa-26.3.1/kbase-feasibility/`.

Google's published R52 source has a Job Manager path for `tNOx`,
the Mali-G76 model. It advertises API 11.49 and negotiates the lower
minor version. ARM64 header compilation matched five of the six
checked Huawei commands. Buffer import uses a 24-byte argument and
`0xc0188016`, while Huawei uses 32 bytes and `0xc0208016`. Huawei's
additional field at byte 24 controls the header-page boundary for
GPU page scrambling. ARM64 header checks confirmed the shared prefix
and reply layouts. The legacy GPU page-table implementation sets
descriptor bit 39 on the scrambled pages. Huawei uses allocation flag
bit 26 for scrambling and R52 uses it for import synchronization.
The archived Huawei EGL
binary issues the larger ioctl and has a call path that fills the
extra field from a caller argument. A compatibility path must account
for both differences.
The R52 Job Manager real-hardware configuration compiled and linked
to a single relocatable ARM64 object with a built-in initcall. All
310 external symbol names were present in ACK 6.18 `vmlinux` build
`99500b3992964f602a99ff2f6187cfd2b9406e5d`. The port updates Linux
APIs and uses the Android Common Kernel memory mapping path. It
leaves legacy KBase page migration disabled and removes Pixel-specific
tracing and error notifications. The object
SHA-256 is `04ce4bb0b1e0761dcc797894d70f98e36bf5002e29fa861facf05b664bf13ee4`.
The device probe must use the existing diagnostic gate, and KBase's
devfreq path must leave voltage control to the LYA firmware owner.
The archived renderer's one direct `ion_alloc_fd` call requests heap
20 with flag `0x8`, matching Huawei's DRM heap and secure-buffer flag.
The protected allocation path requires the corresponding secure heap.
The pinned archive and build evidence are under
`work/android-performance/mesa-26.3.1/kbase-feasibility/google-android16/`.
[Google R52 source](https://android.googlesource.com/kernel/google-modules/gpu/+/c009f0a10bf01666ee94f7a3f96e8ad1f122a2ed)

#### Guarded Mali Job Manager probe

`start_android17.py --kbase-probe <pinned-source-tar>` builds the R52
Job Manager into the unified ACK kernel and selects a device-tree
compatible used only by KBase. The native supervisor verifies recovery
and arms the existing watchdog before either the GPU supplier or
KBase can probe. KBase holds the checked clock and supply. With a
guarded OPP table it registers devfreq for clock requests and leaves
the voltage vote to LYA firmware. Without that table it uses the
owner's fixed boot vote. The probe runs before persistent handoff and
returns via RESTART2.

Native build `df394ff643cb7491e424c12c195c1ad8daafe5a0` on boot
`8cf0b467-339c-4e12-96ed-1ff6a858487b` identified Mali-G76 r0p0 and
registered `/dev/mali0` at the verified 208 MHz firmware vote. The
userspace probe opened it and negotiated API 11.49. Its GPU ID
reader expected four bytes, while R52 encodes the raw ID in eight.
EMUI 9 return boot `3c423a0c-dc15-4978-b6d0-d2b7ad0b66e1` verified
both stock partitions and reported 70% battery at 27.0 °C.

The archived Huawei R18 EGL binary passed `dlopen(RTLD_NOW)` and
resolved its EGL and GLES entry points in an AArch64 QEMU process
using the retained Android linker. Its first EGL initialization
attempt opened `/dev/mali0`. This host check had no GPU device.
The loader probe and library bundle are in
`work/android-performance/mesa-26.3.1/kbase-native-probe-v1/egl-runtime/`.

Native build `43352b07201ec161b4c3baef854e63687ecc3c49`, boot
`5ab883de-8027-4114-bd42-f01dec68d8cb`, reported raw ID `0x72110000`
with the corrected property reader. The job probe created a context,
mapped one GPU allocation at the same CPU and GPU address, and
submitted a Bifrost Write Value job. The completion event was
`0x01` and the GPU wrote the expected 64-bit value. With the verified
208 MHz firmware vote, the archived R18 library initialized EGL 1.4,
reported `Mali-G76` and returned the exact magenta pixel
`255,0,255,255` from an offscreen render. Kernel taint remained zero
after the Job Manager test. The EGL probe used an ordinary pbuffer.
The R18 binary imports `AHardwareBuffer_getNativeHandle` and contains
both `EGL_ANDROID_image_native_buffer` and `EGL_EXT_image_dma_buf_import`
extension strings. Probe the actual Android allocator's handles with
this renderer before replacing the compositor's graphics stack.

`scripts/build_ack_kbase_egl_probe.py` rebuilds the optional native
EGL bundle from private workspace inputs. Pass it to
`start_android17.py --kbase-egl-bundle` with the KBase probe. The host
rebuild of the original pbuffer bundle reproduced all 42 members.
EMUI 9 return boot `1f00ecc2-c4f4-44a1-8035-a5b5de28379f` verified
the original kernel and ramdisk and reported 71% battery at 26.0 °C.
Evidence is in `work/user-android17-261202035133723883/`.

#### Huawei EGL display-buffer imports

The LYA minigbm backend allocates linear buffers with DRM dumb GEM
objects on `lya-boot-display` and exports them as PRIME DMA-BUFs.
The KBase port accepts Huawei's 32-byte import ioctl for API 11.38
and older clients importing ordinary DMA-BUFs. It passes the shared
24-byte prefix to R52. Scrambled or protected imports require their
corresponding page-table and heap support and are rejected by this
path. The existing R52 ioctl retains its own bit 26 meaning.

On native ACK build `8420c0e193d71af375353f8462560f59c67903ca`, boot
`eb87100e-4b91-46aa-bd10-40cde31eb6e7`, the archived R18 EGL library
imported a 64 × 64 linear PRIME DMA-BUF allocated by the display DRM
driver. KBase logged the Huawei import. The GPU cleared the same
buffer to green and then red. Both GLES readback and synchronized
CPU DMA-BUF reads returned the expected RGBA bytes at the 208 MHz
firmware vote. The probe did not submit scanout. EMUI 9 return boot
`4f3ac835-52b6-41b7-8a66-1b748afeb213` verified both stock partitions
and reported 72% battery at 25.0 °C. Evidence is in
`work/user-android17-261202040043278040/`.

Native build `a9bf6e94501b3bb6cac7bff95a7c4e8f4db3ba6d`, boot
`346f2ff1-4168-4f1f-b398-f0f4456c21e9`, registered the guarded KBase
devfreq table from 139 to 490 MHz. The probe temporarily set the
devfreq minimum to 490 MHz. The firmware reported its 480 MHz step,
with no active cooling or sensor limit at the test endpoints. The
hardware job and display DMA-BUF checks passed. This verifies the
clock request path. Automatic frequency selection under a sustained
workload remains unmeasured.

The probe allocated a 64 × 64 RGBA buffer using the Android 17
`libminigbm_gralloc.so`, with one pixel-plane fd and a separate metadata
fd. The R18 DMA-BUF path rendered two colors with matching GPU and
synchronized CPU readbacks. The vendor's native-buffer EGL path
rejected the same handle with `EGL_BAD_PARAMETER` (`0x300c`), even
though both calls used the same underlying pixels. EMUI 9 return boot
`ade225f4-e0e7-4bd9-a9b5-cfbbb6996575` verified both stock partitions
and reported 73% battery at 25.0 °C. Evidence is in
`work/user-android17-261202040741836924/`.

The optional `--native-buffer-adapter` bundle preserves the renderer's
entry points and translates `EGL_NATIVE_BUFFER_ANDROID` image imports
for ordinary, single-plane linear RGB minigbm handles into the R18
DMA-BUF import. The Android EGL loader supports a monolithic
`libGLES_<suffix>.so`. For an EGL 1.4 driver, its EGL 1.5 image entry
forwards to `eglCreateImageKHR` with the converted attributes.

Native build `3a38a2a125edbdb4872f4846b0c0b4fb7f06327c`, boot
`8a8794fb-adb4-4915-a6f2-15385241fb47`, used the same kernel inputs,
job probe, executable and dependencies as the preceding trial. The
Mali library and its adapter were the only changed EGL bundle files.
Huawei EGL accepted the minigbm native buffer with the adapter.
Both GPU and synchronized CPU reads matched after each color change
at the same 480 MHz firmware vote. The GPU job and direct PRIME
DMA-BUF tests also passed. Android framework window surfaces,
native fences and a scored render with this driver remain unverified.
EMUI 9 return boot `894321b6-adee-4c97-805f-694d61a9a9f8` verified
both stock partitions and reported 73% battery at 26.0 °C. Evidence is
in `work/user-android17-261202041212297559/`.

#### Huawei EGL in the Android framework

The opt-in `--kbase-android` profile stages both ELF architectures,
pins the vendor libraries in the guarded handoff, and verifies the
Mali platform binding and `/dev/mali0` before starting Android.
The first full-radio build exceeded the stock bootloader's 15,886,335
byte gzip payload limit. KBase trial builds omit the unbound Panfrost
driver and non-text kallsyms. The display, battery, thermal owner, gate,
and recovery watcher remain in the unified build.

Android 17 boot `d90ffac5-80c1-430a-8ecb-1272a3cc884c`, ACK
`0f680ddc78ec07b91646d63e78d731a9c5807dd1`, verified both stock
partitions before arming on read-only UFS. SurfaceFlinger mapped
the adapter and archived R18 renderer and reported ARM Mali-G76,
OpenGL ES 3.2. KBase accepted the reference scene 0 governor at
20 ms with a guarded 720 MHz ceiling. No sustained clock or scored
workload was measured. Android was running with permissive SELinux.

The renderer created app window surfaces, but HWUI aborted after
`eglSetDamageRegionKHR` returned `EGL_BAD_ACCESS`. Setting
`debug.hwui.use_partial_updates=false` for the boot exposed
`EGL_BAD_SURFACE` on swap and KBase rejected allocations with
flags `0x400300f`. Bit 26 is Huawei's page-scrambling flag and
has a different meaning in R52. The Android screenshot was black.
The stock radio startup also exited before its session was ready.
Preserve the verified linear import path and validate the legacy
allocation and GPU page-table semantics before retrying app
presentation and native fences. EMUI 9 return boot
`baa9bfaf-a390-429a-903e-2d7f43c6736c` verified both stock
partitions and reported USB online with 75% battery at 30.0 °C.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-android-first/`.

#### Huawei scrambled native GPU allocation

The working Android 9 R16 ioctl ABI 11.13 uses flag bit 22 for
scrambling. The HarmonyOS 4 R18 ABI 11.38 uses bit 26. Both
`entry_set_ate_scramble_bit()` implementations set bit 39 on the
GPU page descriptor. The R18 implementation's SHA-256 is
`02c7ad6ba4c80713125325204a20031d5be461833bf714ae05223932b89d88c5`.
On stock boot `baa9bfaf-a390-429a-903e-2d7f43c6736c`, KBase
accepted `0x0040300f` and the GPU wrote the expected 64-bit value to
the second page. The CPU verified the value after cache synchronization.

The ACK port applies the descriptor attribute to the fully backed
4 KiB native allocation used by R18 on this Kirin GPU. The backing
addresses must fall below descriptor bit 39. The driver keeps the
mapping fixed and excludes it from aliasing and eviction. R52 keeps
its existing import ABI.

Native ACK boot `76124bc9-5eb6-452b-b0e3-087bba155b5b`, build
`4321282a39bc61836e50cddc2ca5c888cf6eaf1f`, rejected bit 26 on
ordinary 11.49 allocations, accepted `0x0400300f` for the
11.38 context, and reproduced the exact stock GPU write and CPU
readback. The Huawei EGL offscreen, display DMA-BUF, and minigbm
native-image checks still passed at the 480 MHz firmware vote.
EMUI 9 return boot `8d380f96-ab41-4abd-ad06-0086531e2814` verified
both stock partitions and reported 76% battery at 27.0 °C.
Evidence is in `work/user-android17-261202044245416457/` and
`work/android-performance/mesa-26.3.1/kbase-scramble/`.

The archived EMUI 12 EGL binary requested and negotiated API 11.16
in an isolated EGL process on Android 17 boot
`402d42f7-f551-4d4a-946f-580eeb114be4`. Its working image imports
and rejected window allocation therefore used an older version than
the 11.38 declared in the HarmonyOS 4 source. The compatibility
path accepts both vendor versions on the Kirin GPU.

Android 17 boot `b583ed5d-433f-42f6-b724-72f6d5380c05`, ACK
`4e77cf940b724ba4fdb96bc5d35df6ec6535ec1c`, verified GPU writeback
and synchronized CPU readback from a scrambled allocation in the
running Android kernel at API 11.16. The same probe rejected the
flag on ordinary 11.49 allocations. The matched Huawei profile set
full HWUI updates and assigned `gpu_device` to `/dev/mali0` before
framework startup. R18 reported that boot animation's window buffers
used an incompatible gralloc private handle. The 64-bit EGL validator
expects magic `0x03141592` at byte 20, a 12-byte native header, one
or two fds, and 81 ints or 83 combined fields. The archived Huawei
gralloc helper contains the same validation. The Android screenshot
was black and no scored workload completed on that boot. EMUI 9 return boot
`70a399ff-1071-44e8-a334-efdda4d42934` verified both stock
partitions and reported 74% battery at 33.0 °C. Evidence is in
`work/android-performance/mesa-26.3.1/kbase-scramble/abi16-framework/`.

#### Huawei EGL window buffers

The window adapter presents a Huawei private handle for ordinary
linear RGB minigbm buffers. The pixel fd stays the same. Android
receives its original buffer and the render fence at queue or cancel.
The adapter retains the original buffer while R18 holds references
and leaves the producer connection with Android's EGL frontend.

On native ACK boot `ad421527-6e14-4bfb-baaf-c70b9f615f54`, build
`3e37b556bb9c2963db641f2b62b4555417983d79`, the unmodified minigbm
handle failed the first window swap with `EGL_BAD_SURFACE`. With
the Huawei layout on the same minigbm allocation path, two swaps
queued and produced signaled fences. Synchronized CPU reads from
the original DMA-BUF matched green and red. Running the new adapter
with the unmodified input handle passed the same two frame checks.
The earlier pbuffer and image-import pixel checks passed in all
three cases. EMUI 9 return boot
`f90ff495-45d3-4eb6-a098-0cacd141c36d` verified both stock
partitions and reported 75% battery at 29.0 °C. Evidence is in
`work/user-android17-261202050129166708/`.

Android 17 boot `5fd87fa4-185d-41fa-bd6f-dc024c097fee`, ACK
`7297f161d9cb0470ac99b1d84fb31bcb2b52537a`, presented boot
animation, the home screen and 3DMark using the adapter. The
launcher reused the identical previously verified ART system
while pinning the new vendor and handoff. The first standard Sling
Shot Extreme GLES 3.1 run scored **2,959** overall, with 2,980
Graphics and 2,888 Physics. Graphics Test 1 ran at 20.57 fps and
Graphics Test 2 at 9.46 fps. The result bundle confirmed all three
workloads passed and the demo was absent. The process mapped both
the adapter and the Huawei R18 library. The result bundle's
renderer field was empty.

The run used the stock-style 20 ms scene 0 governor, the guarded
720 MHz ceiling, GPU thermal feedback and the existing hard limits.
The panel used the stock benchmark's 1080 × 2340 override, 640 dpi
and brightness 64. Battery and GPU started at 31.5 °C and 42 °C.
The battery ended at 34.4 °C on USB, and Android thermal status
remained normal. Boot logging, Perfetto and ftrace were off.
Nominal 720 MHz request time rose by 60.3 seconds. The GPU clock
readback at benchmark endpoints and the nominal residency do not
establish the aggregate clock during the workloads. The first result
bundle SHA-256 is
`1f269b868526dc561688669c621c9b39dbc9e39945c6aa2258e427acba2695d8`.

The same-boot CPU budget run scored **2,821**, with 2,886
Graphics and 2,616 Physics. It ran the same mode without the demo
or optional recording and started at 32.9 °C battery and 43 °C GPU.
Nominal 720 MHz request time rose by another 60.2 seconds.
The per-workload start and end timestamps in `Arielle.xml` place
Graphics Test 1 first, followed by Graphics Test 2 and Physics, in
the 2,821, 2,959 and 4,019 results. The stock monitoring CSV starts
at the end of Graphics Test 1 and wraps back to its beginning.
The warmer start limits attribution of the score change to the CPU budget.
The benchmark's own CPU samples put stock CPU 6 at an average of
1.46 GHz in both graphics workloads. The 2,959 run averaged 1.62 GHz
in Graphics Test 1 and 1.81 GHz in Graphics Test 2. Keep the CPU
budget disabled for this renderer pending aggregate clock evidence.
The CPU budget result bundle SHA-256 is
`b3c6e471631bbcf9bcb1f0cf398913d4bb87a50b90f4becab43d75ebb400ad43`.
The original app, display and clock settings were restored. EMUI 9
return boot `bfed59df-6b05-481f-bd1c-16f44f3008c0` verified both stock
partitions and reported 73% battery at 34.0 °C.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/framework/`.

#### Clock residency with Huawei EGL

Android 17 boot `d9608c6d-2a29-4ded-aa82-b3142730e75f`, ACK
`233bcee95884f8c9085e1ffb7e784bcfaa117159`, ran all three workloads
with the Huawei renderer, 20 ms scene 0, the existing feedback policy
and no demo. A read-only 5 Hz PMCTRL sampler reported both the raw
aggregate GPU vote and the driver's cooling state. The run started
at 32.4 °C battery and 46 °C GPU and scored 2,650 with sampling
and HWUI console profiling present.

| Graphics Test | 720 MHz requested | Mean firmware vote | 128 MHz vote | Independent trip | Shared cooling only |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 94.6% | 379 MHz | 23.5% | 16.6% | 6.9% |
| 2 | 95.8% | 375 MHz | 12.1% | 6.0% | 6.0% |

Graphics Test 1 began at a median 26.4 fps over its first five
seconds, against 27.6 fps on the cool EMUI 9 run. During seconds
5–10 Android 17 fell to 20.6 fps as the vote averaged 440 MHz
and the GPU was 67–68 °C. EMUI 9 held 28.0 fps in that window.
The recorded vote is a firmware readback. The reference result has
no samples from the equivalent firmware register. All 411 timed
Android 17 samples matched the kernel's capped target after 16 MHz
step rounding.

A separate stock diagnostic on EMUI 9 boot
`bebbe4eb-59cb-40c7-b561-5d9857b18f1c` synchronized the Mali-G76
`GPU_ACTIVE` counter with the raw GPU and SoC temperatures, clock
requests and board budget. Active cycles per elapsed second give
a lower bound on mean clock frequency because the job manager
counts at most one active cycle per GPU cycle.
[Arm Bifrost counter reference](https://developer.arm.com/community/arm-community-blogs/b/mobile-graphics-and-gaming-blog/posts/mali-bifrost-family-performance-counters)

| Workload | Full timed clock lower bound | Intervals bracketed by readings ≥70 °C | GPU range in those intervals | Clock lower bound in those intervals |
| --- | ---: | ---: | ---: | ---: |
| Graphics Test 1 | 709 MHz | 12.0 s | 70–77 °C | 716 MHz |
| Graphics Test 2 | 716 MHz | 31.0 s | 71–81 °C | 716 MHz |

The stock governor requested 720 MHz in the hot intervals and
the board budget stayed at 4,500 mW throughout both graphics tests.
It switched to 1,000 mW during Physics, 89.5 s after launch. This
confirms stock sustains approximately its top state during Graphics
Test 2 above the ACK independent 70 °C trip. The protected ACK
profile averaged 375 MHz in the separate Huawei EGL capture above.
The two samples used different starting temperatures. The stock
diagnostic started at 29.0 °C battery and 30 °C GPU, scored 3,892
with the sampler active, and passed all three workloads with the
demo off. The quiet 4,019 benchmark remains the acceptance baseline.
Result bundle SHA-256
`3f66192f24162f84856fe6f1f24d71b5fe1ec0b2e29c27f7a4cf175113a81cbb`.
The counter capture, temperature samples and aligned report are in
`work/android-performance/mesa-26.3.1/kbase-window/emui9-clock-bound-4Svz1RrU/`.
The sampler was removed and the app preference, stock clock policy,
and both stock boot hashes were verified after the run.

An experimental feedback controller used the stock 332 MHz step
when GPU temperature remained at least 68 °C after a review interval
at 415 MHz. The 70 °C trip, recovery at 67 °C, shutdown and shared
cooling behavior were preserved. Host callbacks verified the lower
step, recovery and hard cut.

The sampled result bundle SHA-256 is
`1ee3bb8036a067d44f6e00abb66b6eb7e836fc399aebc08c22de7f790e3e987f`.
On the same boot, the 1.244 GHz DDR floor restored idle scaling. A
separate run started at 33.2 °C battery and 44 °C GPU with this floor,
the existing feedback code, and HWUI console profiling, the clock
sampler, ftrace, Perfetto and firmware logging off. It scored 2,940
overall, 3,000 Graphics and 2,747 Physics, with 20.78 and 9.50 fps.
All three workloads passed. The previous best had 2,980 Graphics,
but started cooler and used the original DDR floor. The difference
cannot be attributed to the floor or to profiling alone. The quiet
result bundle SHA-256 is
`f16d261db63cf67a7ab7d67cc5f3e53d62a061cc09fd19200b796aea7fd41924`.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/residency-N6bbyOsM/`.

The 332 MHz candidate boot `0c11a59e-ada3-4cf2-a610-9d12418b1c90`,
ACK `85cba7ba78aaadb9e8fcc834797b9c98038f2094`, scored 2,888 overall,
2,899 Graphics and 2,849 Physics in the quiet configuration above.
It started at 33.5 °C battery and 45 °C GPU. Graphics Test 1 and 2
ran at 20.11 and 9.18 fps, compared with 20.78 and 9.50 at the 415 MHz
floor. Both quiet runs used the same workload order and had sampling,
HWUI console timing, Perfetto and ftrace off.

A separate candidate run with the original DDR floor and sampler
started at 33.7 °C battery and 44 °C GPU. Graphics Test 1 spent 45.5%
of the timed workload at the 320 MHz firmware step and had no
sampled 128 MHz cuts. Its mean vote rose from 379 to 408 MHz.
Graphics Test 2 averaged 380 MHz against 375 MHz, with the 128 MHz
fraction falling from 12.1% to 9.1%. The sampled candidate started
1.3 °C warmer at the battery and 2 °C cooler at the GPU. It also
had HWUI console profiling disabled. The improved sample averages
and fewer hard cuts did not yield a higher quiet score. The source
returned to the 415 MHz feedback floor.

Candidate quiet and sampled result SHA-256 values are
`f4139b3542ed5e1a1f787c2228d17af1ec5c2bb30758e8a5a168a67c305d7b9d`
and `644b3e20aea868452321b445858c220259401476ea83c2e35cb68707c8b10864`.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/feedback332-koPCJ9Pv/`.

#### Stock CPU idle states

Rooted EMUI 9 return boot `a3c641af-7194-4325-bf66-4d8a158493c3`
verified both stock partitions and reported 70% battery at 34.0 °C.
Its menu governor recorded increasing residency in `cpu-sleep-0`
and `cluster-sleep-1` on CPU 4, and in `cluster-sleep-2` on CPU 6
over a three-second idle sample. The matched Android 17 candidate
had `CONFIG_CPU_IDLE` disabled and reported no cpuidle states on
CPUs 0, 4 and 6. The firmware interface in both device trees uses
the same HVC suspend function ID. The stock DT assigns the per-core
state only to the little and middle clusters. The big cores use the
coupled cluster state.

HarmonyOS 4 `psci_cpu_suspend_enter()` reads the DT state and uses
the arm64 context-save path for powerdown states. Its source SHA-256
is `433714410b223a364f3babc1439a4ba4c3311bda50fbb3dbc870d766581fb1c1`.
Captures are in the candidate directory above.

The opt-in `start_android17.py --core-idle` profile adds the stock
per-core state to CPUs 0–5. It starts disabled and the native test
requires the live return watchdog and verified, read-only recovery
partitions before enabling one CPU at a time. The big cores retain
their existing idle path.

Native ACK boot `244482c2-863b-4022-900b-bce9f07d2fe3`, build
`9fa8b9c5a0bf86e9db5f836cb44649cfa9233d2c`, registered all six
states. With the periodic kernel and the `bc_hrtimer` broadcast
device, a bounded CPU 4 trace recorded 80 WFI entries and zero
deeper entries. Verified EMUI 9 return boot
`97d315a5-e804-4dd5-bd14-e170606c2fd1` reported `arm,sp804` for
broadcast, `arch_sys_timer` for CPU 4, and tickless idle with the
menu governor at 250 Hz. The LYA DT gives SP804 the 32.764 kHz
oscillator at `0xfff14000`. HarmonyOS 4 initializes the same
`arm,sp804` binding in `sp804_of_init()`, source SHA-256
`d1cae10917b70597d6fcda79bc949b2c5a1e63a255320f3836c2e4399a672a64`.

With SP804 and tickless menu, ACK build
`8b1f7a824ad2e6b814c885c4214c5769e76a3e88` reached the deeper
state entry and CPU 4 recorded zero successes. A short repeat on
boot `8bef0708-d282-4a7b-8fe8-73a3dd7920ec`, build
`7be04c316014a934c017e235c5706e5e67b0b1a1`, returned raw PSCI
`-9` (`INVALID_ADDRESS`), which becomes Linux `-EINVAL`. The ACK
kernel code starts at `0x80000` and its `cpu_resume` symbol resolves
to physical `0x1460038`. All six states were verified disabled
before Android handoff. Verified EMUI 9 return boot
`7019d374-7d20-49f6-ad95-19b9256fafc3` reported its `cpu_resume`
at physical `0x1419340`, which is 64-byte aligned. ACK boot
`63535b50-0adf-4fde-bb75-2087f62b1898`, build
`b2ff40c33d3fa907b6801c167eb222b785096292`, sent the aligned address
`0x1460040` and received the same `INVALID_ADDRESS` result. Huawei's
HarmonyOS 4 linker places the identity-mapped resume code inside
executable kernel text. ACK puts it after `_etext` in `.rodata.text`.
The address rejection does not establish the firmware's exact validation rule.

Native boot `7ff8821d-0047-4cf9-9999-d8b4baeca7d0`, build
`cda01197de56064b07908f3c77dc6ca325dd1107`, passed a 64-byte-aligned
entry at physical `0x94340` in executable text to PSCI. The entry
was a single branch to the original identity-mapped `cpu_resume`.
The CPU 4 wake test timed out. Its successful and rejected counters
both stayed at zero. Other cores, native USB and the watchdog
remained responsive. Android handoff did not run.

The SP804 counted down and asserted its interrupt. GIC SPI 80 was
pending and routed to CPU 4, with zero delivered interrupts. Moving
the pending interrupt to CPU 6 through Linux IRQ affinity delivered
it on CPU 6 and left the timer broadcast SGI pending at CPU 4's
redistributor. CPU 4 still did not resume. Both entry variants are
retained as evidence. The opt-in profile retains the original resume
entry and now logs the rejected physical address. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/` in
`core-idle-align-UPsKqB5b` and `core-idle-text-fXTuuGrw`.

The regular reboot waited in `perf_reboot` for the stalled core. With
all UFS nodes read-only and both stock hashes verified, an emergency
restart on the repeated RCU stall returned to rooted EMUI 9 boot
`ac324c54-7d3e-43ee-9f35-167cb39fde69`. Both reference hashes matched.
Stock delivered SP804 interrupts, changed timer affinity from CPU 3
to CPU 4 and advanced its timer broadcast IPI 3 count while CPU 4
recorded new core-sleep residency. ACK's pending timer broadcast was
SGI 4. HarmonyOS 4 also assigns the timer IPI index 3 in
`arch/arm64/kernel/smp.c`, SHA-256
`4499fa77dfb81bd974af0aadfb007bbd5b52f98cb9462b1577bf435d6aa1b2cc`.

Native boot `e7426e52-8dab-4776-8499-1c8451929373`, build
`62e9ef74f9661c8fb828f15b24f2f0aba3694834`, assigned the timer to
SGI 3 and wrote a marker from the executable resume entry at physical
`0x94340`. The marker was set before Linux delivered the SP804
interrupt. CPU 4's pinned wake task still stalled with no successful
or rejected idle entries. CPU 6 delivered the timer after an affinity
change. SGI 3 then became pending at CPU 4 with no Linux delivery.
The marker confirms that execution reached the kernel resume entry.
After disabling the deeper states and verifying read-only UFS and
both reference hashes, emergency restart returned to EMUI 9 boot
`18224609-b75f-4b91-93b5-11bffc12b939`, at 69% battery and 28.0 °C.
The capture and temporary probe patch are in `core-idle-sgi3-0JTLaWwc`.

The ACK resume path entered the shared EL and MMU setup without
the flag used by secondary startup to bypass primary-only diagnostics.
The primary path uses the stack before the resume code restores it.
The candidate kept the secondary flag across both helpers and
preserved the boot exception level for resume. Native boot
`4f781477-ae0c-42c3-8496-540d67461c18`, build
`c5777067a2f8ad19c3a22d64e291f0688b0ff109`, still stalled on CPU 4
with the same timer routing and zero completed idle entries. The
verified EMUI 9 return boot was `c2a2559a-8ac7-4e3a-91e2-53fe62c6c77d`.
The candidate and capture are in `core-idle-resume-PWFi6mRV`.

Native boot `030a1c8d-9343-4c1c-924f-fddbb27e31f4`, build
`385e86c3136dfd584f4a4084a1c1a0f3bc52f960`, recorded the marker at
physical `0x94340`. The first checkpoint at the identity-mapped
`cpu_resume` at `0x1460038` never became visible, even after CPU 6
delivered SPI 80 and SGI 3 became pending at CPU 4. The marker does
not identify the exact fault. The temporary instrumentation and
disassembly are in `core-idle-stages-IjwIcRCl`. Rooted EMUI 9 boot
`87387e83-3ba6-4e49-874c-0feca041a5dd` returned with both reference
partition hashes verified.

Moving `IDMAP_TEXT` into executable kernel text matched the HarmonyOS 4
linker layout and placed `cpu_resume` at physical `0xf48038`. The compiled
identity-map span remained 4 KiB aligned and fit within one page. Boot
`d74aa221-945a-42be-9f50-4693661be5f0`, build
`237fa46e386ea836c49a79b2654eea9e1dfb9449`, recorded successful idle
residency on all six eligible cores during individual wake tests.
All six pinned timers also completed while the six states were enabled
together. There were zero rejected entries and the states were disabled
before Android handoff. This build retains the stock SGI 3 mapping and
the stackless secondary path through EL and MMU setup. It removes the
resume checkpoints. Evidence is in `core-idle-stock-link-DVrh8rll`.

With tickless menu and SP804 active, boot `8bef0708-d282-4a7b-8fe8-73a3dd7920ec`
scored **2,828** in quiet Sling Shot Extreme GLES 3.1. Battery and GPU started at
31.1 and 43 °C. All six deeper states remained disabled and their
successful-entry counters stayed at zero. The measured Graphics
subscore was 2,831 and Physics was 2,816. All three workloads
passed with the demo, HWUI console profiling, Perfetto and ftrace
off. The prior 2,959 run started at 31.5 °C battery and 42 °C GPU.
The tickless trial result SHA-256 is
`e8a554443474b156c71c4cc21236a6f4330812f404bd7456c3f1026bbdce2f36`.
Evidence is under `work/android-performance/mesa-26.3.1/kbase-window/`
in `core-idle-sh2CsqUN`, `core-idle-sp804-kzjjhBAg` and
`core-idle-psci-Afccih3T`.

With all six qualified states enabled, the stock-link build scored
**2,937** overall, with 2,946 Graphics and 2,906 Physics. Graphics
Test 1 reached 19.97 fps and Test 2 reached 9.43 fps. Battery and GPU
started at 31.4 and 44 °C after a stopped default launch and display-off
cooldown. All three standard Sling Shot Extreme GLES 3.1 workloads
passed with the demo, ftrace, Perfetto, boot logging and HWUI profiling
off. All six idle residency counters increased through collection.
The earlier tickless WFI run scored 2,828 at 31.1 and 43 °C, and the
The best Android 17 score at that point was 2,959. The stock Android 9
target is 4,019.
The result bundle SHA-256 is
`6ee6942771cdf9f2053921b9c8a89fe403743d46cddd2c7851f21047eee9cb16`.
The app and display preferences were restored. Rooted EMUI 9 return
boot `9a827394-3974-458b-acb3-10bc29df048d` verified both stock hashes
and reported 68% battery at 33.0 °C with USB online.

#### Big-cluster coupled idle

EMUI 9 assigns `cluster-sleep-2` to both big cores, with PSCI state
`0x1010000`, 1 ms entry latency, 5 ms exit latency and 20 ms target
residency. HarmonyOS 4 `enter_coupled_idle_state()` makes the first
core wait in WFI and wakes it once the whole cluster is idle. Its
source SHA-256 is
`d9a0daba9b78aade56d27a95960cbaa95a1f6338791ced4798f61d6858ab21d1`.

The guarded `--cluster-idle` profile adds that state to the existing
per-core profile. ACK uses its coupled-idle framework with WFI as
the safe state and the CPU topology mask 6–7. All deeper states
start disabled. On native boot `50430361-a5ce-44ca-af50-277d9c9fa46e`,
ACK `c7038e677212a277d0ec1e36ce29ac86714291c4`, both pinned timers
completed. CPUs 6 and 7 each recorded one successful request with
244 and 263 ms measured residency and zero rejections. All eight
states were disabled before Android handoff. The counters measure
the kernel's request and wake completion. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/cluster-idle-SE4s1I5B/`.

With all eight states enabled, Sling Shot Extreme GLES 3.1 scored
**2,883** overall, with 2,909 Graphics, 2,797 Physics and 19.48 and
9.37 fps in the two graphics tests. All three workloads passed with
the demo, clock sampling, HWUI profiling, boot logging, Perfetto and
ftrace off. From launch to collection the big cores completed 1,305
and 1,309 more idle requests with zero rejections. Battery and GPU
started at 31.6 and 47 °C versus 31.4 and 44 °C for the earlier 2,937
run with per-core idle only. Keep the coupled state opt-in. The result
bundle SHA-256 is
`db686fe17bc698214457b0061dd6b7b9bf89c7fac132ee399f900a4126c61194`.
The original preferences were restored and EMUI 9 return boot
`bebbe4eb-59cb-40c7-b561-5d9857b18f1c` verified both stock boot hashes
with USB online and 68% battery at 33.0 °C.

The official HarmonyOS 4 `get_temp_value()` and `hisi_model_dynamic_power()`
are in sources with SHA-256 values
`a451d745a2fd9687022d5356f183f2bd49351a584f323358f2fb6e9aeb0124b6`
and `656f9dfd7f9db39dbeacf0ce0bd3a0d827997d4b2d33db219fa1bf260a530345`.
The live capture and reference source hashes are under
`work/android-performance/mesa-26.3.1/thermal-headroom/`.

#### Scene 0 GPU requests

`LYA_GPU_SCENE_AWARE=1` with guarded GPU scaling adds the opt-in
`lya_scene_aware` devfreq governor. `simple_ondemand` remains the
default. The port uses the observed fixed scene 0, including the
ten-sample moving average, load thresholds and hispeed request.
It uses Panfrost's existing utilization and nominal clock reports.
For a comparison, set both modes to the reference 20 ms interval.
Devfreq still applies QoS limits and the existing owner still validates
each firmware vote and enforces the CPU, GPU and battery protections.

The host test checked 501 samples including ring wrap, warm-up,
thresholds and busy times above the measured interval. The governor
also compiled for ARM64.
The compared HarmonyOS 4 and EMUI 9 `governor_gpu_scene_aware.c`
SHA-256 values are
`15382d01ad57f2b90d1359f63d1a4718b6516801ea7a325f3e2c92741a3e2e6a`
and `b67928a3989137e52736ac9fe72bae43ecc5a252f494724366fc704dff4fdcb6`.

Android 17 boot `f4cde045-3a61-44ec-9b7b-98fddd562e6d`, ACK
`75b737ac09334a07e5e0bb7d569d75a64544c185`, registered both governors.
The pair used the same Mesa build, 20 ms polling and the guarded
720 MHz ceiling. The foreground allocator was excluded and the
CPU budget and GPU headroom options were off. The default governor
ran first. Both standard Sling Shot Extreme GLES 3.1 runs passed all
three workloads with the demo, tracing and GPU profiling disabled.
TrustedCore firmware logging was unregistered.

| Governor | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `simple_ondemand` | 31.8 / 46 °C | 2,434 | 2,364 | 2,717 | 16.29 | 7.51 |
| `lya_scene_aware` | 32.2 / 43 °C | 2,466 | 2,385 | 2,801 | 16.10 | 7.65 |

Scene 0 gained 1.3% overall and 1.9% in Graphics Test 2. The
starting temperatures differed. The devfreq counters recorded 2.236 s
at the nominal 720 MHz request with scene 0, down from 79.824 s in
the control. Scene 0 spent 52.3 s at 586 or 644 MHz nominal. Mean
nominal requests were 446 and 614 MHz. These counters do not report
the aggregate firmware clock. Healthy battery and USB telemetry
persisted through both runs. Keep scene 0
opt-in. This pair does not show that changing requests recovers the
stock throughput gap.

Result bundle SHA-256 values are
`7e214c84db3118481aa8168de20eae88a975f99b6855eb3cb8fd9478b060f581`
and `5807d83eb9557a5e501578e33d61ea89ae7b498bebbe594f24c0d93870138404`.
The trial restored the default governor and original app and display
settings. EMUI 9 return boot `040ffe42-e05d-4c07-b725-60b54cf16eaa`
verified both stock partition hashes and reported USB online with 69%
battery at 33.0 °C.
Evidence is in `work/android-performance/mesa-26.3.1/scene-aware/`.

#### Board temperature input

The guarded Android 17 boot `5d270e46-19df-4a89-b35d-8d4c8cf1be06`,
ACK `d842f04b98dfdf548fd0777b99e736623a56bdf8`, returned repeated
`system_h` readings between 43.312 and 43.687 °C. With the phone idle,
the 70 °C CPU trip cleared as the cluster sensors cooled to 52 and
50 °C. The battery reported 28.0 °C. Before the trial, EMUI 9 reported
34.0 °C at `system_h` with the battery at 30.0 °C. These readings were
taken at different temperatures and do not establish calibration accuracy
on the phone. The read-only Android 17 zone uses HKADC channel 7 through
the existing mailbox owner and has no periodic polling. There was no
score run on this build. The capture is under
`work/android-performance/mesa-26.3.1/board-temperature/`.

The 166-point Austin voltage table is identical in Huawei's EMUI 9
`hisi_ntc_tm_table.c` and HarmonyOS 4 `ntc_tm_table.c`, with SHA-256
`33b736f84ae7f7711a4f38b482234521d9a5bab070b286701d97120f34ec81a6`
and `183a10692eab5c0e8419d7030c6de1bcf760659780f53440d6dd58953160a830`.
The host test checked all 4,096 ADC codes, including values outside the
curve. The kernel leaves the independent CPU, GPU and battery limits in
place.

#### Experimental foreground power allocation

`LYA_STOCK_IPA=1` with `LYA_GPU_MAX_MHZ=720` builds two opt-in
power-allocator zones. Both start disabled. They use EMUI 9's two
trip pairs, 200/50 ms polling, equal actor weights and 4,500 mW
foreground budgets. The Energy Model uses the installed EMUI 9 CPU
and GPU dynamic-power coefficients and OPP voltages for all 47
operating points. The DT adds power estimates only. Voltage votes stay
with the firmware. The captured reference DT SHA-256 is
`c955011da0490d7db54d6840820c9d34ae76ee8a0259582fc336d096183d4088`.

The zones apply Huawei's 24/256 temperature filter, using `system_h`
for the board and the two available secure CPU readings and GPU
reading for the SoC maximum. The stock zone also includes the modem
sensor. This profile omits static leakage and the runtime board-budget
selector. The regular CPU, GPU and battery protections retain their
existing trips and cooling maps. `scripts/test_ack_gpu_thermal.py
--stock-ipa` verifies the compiled maps and operating-point powers.

On Android 17 boot `5ee2431e-4226-4341-962a-c2d42c05befe`, ACK
`22bece5bc8a476344d3cee57b47c3fa8be775f24`, both zones bound all
three CPU policies and Panfrost with weight 1,024. The trial selected
`power_allocator` in both zones and verified the SoC PID gains
184/368/10, the board gains 1/1/1 and both integral cutoffs of 8.
The control ran first on the same build with both zones disabled.
Both standard Sling Shot Extreme GLES 3.1 runs passed all three
workloads with the demo, boot logging, Perfetto, tracefs and GPU
profiling off. TrustedCore firmware logging was unregistered.

| Allocator | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Disabled | 29.1 / 44 °C | **2,646** | 2,580 | 2,907 | 17.77 | 8.20 |
| Enabled | 29.8 / 39 °C | 2,650 | 2,564 | 3,002 | 17.71 | 8.13 |

The first battery samples come from the result bundles. The control
GPU reading is from app launch. The four-point increase came from
Physics while both graphics tests slowed. The enabled run reported
31.7 °C battery through the final workload. At collection, `dumpsys
battery` reported zero capacity and temperature and USB offline.
Kernel reads of battery capacity, battery temperature, USB online and
the raw `system_h` zone returned `EIO`. The battery provider first
logged a sample failure at kernel uptime 664.926 seconds. The failure
persisted after disabling both trial zones. The verified EMUI 9 return boot
`c82f6e69-0897-4d2e-9207-3f35940148ca` reported USB online, 69% battery
at 31.0 °C and `system_h` at 46.066 °C. Both stock partition hashes
and the original benchmark preference were verified.

Result bundle SHA-256 values are
`9ec500a7b6af8bc26176abf802e142b669240287edfa5cab9b85334b00461e14`
and `31638143e26b2f8e32dfff39a32156aef55e5de213cf0a70037a08cf9d765038`.
The raw readbacks and results are under
`work/android-performance/mesa-26.3.1/stock-ipa/`.

#### GPU-weighted SoC allocation with Huawei EGL

The guarded KBase build now registers an Energy Model from the stock OPP
power table and uses devfreq utilization for the GPU cooling actor. KBase's
separate IPA model, temperature polling thread and model debugfs entries
are bypassed. The GPU clock and voltage still use the existing firmware
owner. With `LYA_STOCK_IPA=1`, both allocator zones start disabled.

Boot `499e0e17-ff9d-43b6-b280-07fe991277a8`, ACK build
`e993c9d4569935d508762c567d2d9dc8a946a847`, bound three CPU actors and
the KBase devfreq actor. The trial enabled the SoC allocator only at
4,500 mW and used a 65 °C filtered SoC target ahead of the independent
70 °C GPU guard and 85 °C shutdown. The first run used Huawei's boost
weights of 768, 256, 256 and 768 for the little, middle, big and GPU
actors. The second changed the GPU weight to 3,072 on the same boot.
[Linux power allocator](https://docs.kernel.org/driver-api/thermal/power_allocator.html)

| GPU weight | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 768 | 30.3 / 41 °C | 2,714 | 2,853 | 2,318 | 19.89 | 9.02 |
| 3,072 | 32.6 / 44 °C | 2,501 | 2,637 | 2,118 | 18.34 | 8.34 |

Both standard Sling Shot Extreme GLES 3.1 runs passed all three
workloads with the demo, ftrace, Perfetto, boot logging and HWUI
profiling off. Both ended with zero recorded hard-cooling fallbacks.
The respective measurement windows added 6.0 and 4.6 seconds of
nominal 720 MHz requests. Most non-idle request time was at 332 or
415 MHz. The devfreq table counts requested states. Starting
temperatures differed, and neither run beat the earlier 2,959 best.
The zones remain opt-in. Bundle SHA-256 values are
`c0252a11a18ab7a8d879c11da036f36fe1108321dbb414be2595f74455506202`
and `287995325c078fdbb406f076f164470058ba2cd4cbc5a0bfeae8c2e36cd9688e`.
Evidence is in `work/android-performance/mesa-26.3.1/kbase-window/weighted-soc-g9RHqV88/`.

After both allocator zones and the app settings were restored, Android
entered `Dozing` and the GPU device reported `runtime_status=suspended`.
The guarded power supplier still reported `enabled=1` with a last
128 MHz vote. The baseline KBase adapter holds its clock and regulator
references from probe to unbind, with stub runtime power callbacks.
Rooted EMUI 9 return boot `d81d3452-f408-4567-a0cd-c92497943dc3`
verified both stock boot hashes with USB online and 69% battery at 33.0 °C.

#### KBase runtime power release

Live EMUI 9 reported `control=auto`, runtime PM enabled and the Mali
device suspended at idle. The HarmonyOS 4 R18 driver calls
`kbase_platform_off` and `kbase_platform_on` from its runtime callbacks.
The SHA-256 of `platform/hisilicon/mali_kbase_config_hisilicon.c` is
`656f9dfd7f9db39dbeacf0ce0bd3a0d827997d4b2d33db219fa1bf260a530345`.

`scripts/start_android17.py --kbase-runtime-pm` selects the optional
KBase power path with `--kbase-android`. The launcher verifies it in
the kernel manifest before flashing and records the native wake checks
in the device report. The flag defaults to the guarded 720 MHz OPP
ceiling if the caller omits one. `LYA_KBASE_RUNTIME_PM=1` selects the
same build path. The power path releases the
guarded regulator and then the clock after the existing 100 ms
autosuspend delay. Wake reverses the order and resets GPU state if the
domain powered down. Failed resume keeps register access disabled.
Firmware still owns the voltage vote, and the thermal limits are unchanged.

On ACK boot `d4dbc6b8-6ff6-4240-b81e-3e8f66108057`, build
`1af9ba5a7b3043b1a2081cd7736c010f6411f271`, the native GPU supplier
turned off without a fault and woke twice with UFS read-only. Each
wake completed both the regular and Huawei scrambled writeback jobs
with exact CPU readback. The supplier powered off again after each job pair.
Android confirmed supplier power-off while dozing and continued rendering
after display wake. This boot used display doze with automatic system
suspend disabled.

The quiet standard Sling Shot Extreme GLES 3.1 run scored **2,755**
from 30.8 °C battery and 45 °C GPU. Graphics scored 2,780 and Physics
2,673. Both graphics tests and Physics passed with the demo, ftrace,
Perfetto, boot logging and HWUI profiling off. The feedback controller
recorded a hard-cooling fallback. The best Android 17 score at that
point was 2,959.
During 150 seconds of display-off cooling after the run, cluster1 fell
from 49 to 41 °C and the battery from 33.7 to 32.1 °C. The result bundle
SHA-256 is `1c87954d354aab8587a89681c28d45a1a52edfc3e7544a335653643137a3237f`.
Rooted EMUI 9 return boot `e5ade636-871d-4893-bfa5-d34fdee3fe0b`
verified both stock boot hashes and reported USB online with 70% battery
at 32.0 °C.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/runtime-pm-development/`.

#### Stock temperature range with independent GPU cooling

The stock counter run sustained 716 MHz with GPU readings through
81 °C while the SoC allocator targeted 80 °C. HarmonyOS 4 uses a
filtered maximum of the configured SoC sensors in `get_temp_value()`
in `drivers/thermal/hisi/ipa_thermal.c`, SHA-256
`a451d745a2fd9687022d5356f183f2bd49351a584f323358f2fb6e9aeb0124b6`.

`LYA_STOCK_GPU_COOLING=1` requires `LYA_STOCK_IPA=1` and real sensor
readings. It allows the stock operating points below 80 °C, caps
requests at 682 MHz from 80 °C and 586 MHz from 81 °C, and applies
the independent minimum vote at 82 °C until 77 °C. The kernel checks
the GPU every 100 ms while powered and on clock changes. The 75 °C
power-on limit, 85 °C shutdown, CPU limits and battery cooling still
apply. The normal profile uses the original 70 °C
GPU cooling trip. Host tests verified the thermal boundaries, vote
readback, shutdown path, exact DT changes and ARM64 compilation.

On boot `ea367171-f636-4fda-9674-75283228c6d1`, build
`dd29882a8eee1f37fe718a73fd322fc7728a191d`, both stock-style
power allocators showed 4,500 mW and four bound actors with equal
weights. The quiet standard Sling Shot Extreme GLES 3.1 run scored
**2,531** from 31.3 °C battery and 47 °C GPU. Graphics scored 2,496
and Physics 2,661. Both graphics tests and Physics completed with the
demo, ftrace, Perfetto, boot logging and HWUI profiling off. Median
Graphics Test 1 fps was 28.4 and 28.6 in the first two five-second
windows, followed by 6.4 in the third. The same windows on stock
scored 27.6, 28.0 and 27.4 fps. The quiet result bundle SHA-256 is
`387c2c3794e3e535a239870526dee8209e3836e2096aa6abbebd40bfd1c058a8`.

A same-boot replay sampled the aggregate firmware vote and both kernel
cooling inputs. The GPU requested 720 MHz for more than 92% of each
graphics workload. It spent 53% and 60% of the respective windows at
128 MHz. The supplier reported shared cooling without its independent
GPU limiter for 52.6% and 60.1% of the windows. The GPU peaked at
77 and 78 °C, the cluster1 sensor at 65 °C, and the battery below
36 °C. Cluster0 reached 72 and 71 °C, activating its 70 °C GPU
cooling map. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/stock-gpu-cooling-trial/`.

The revised option maps CPU heat to GPU cooling through separate
80 °C trips on both CPU sensors. The 70 °C CPU frequency trips,
105 °C CPU critical trips and 42 °C battery trip retain their cooling
devices. The unchanged filtered 80 °C SoC allocator can distribute
power across all four actors before the GPU fallback is needed.

On boot `70e60c7b-b439-4f4c-a30a-0e1aa5ca76cd`, build
`1284bc475d0d4446c49cb20093377167963cd1cd`, the device read back the
separate 70 °C CPU and 80 °C GPU trips with both 4,500 mW allocators
active. The quiet run passed all three standard workloads. It started
at 33.7 °C battery and 46 °C GPU and scored **3,106** overall, with
3,575 Graphics and 2,128 Physics. Graphics Test 1 and 2 averaged
24.42 and 11.40 fps. The third five-second window in Graphics Test 1
rose from 6.4 to 24.6 fps.

The app's Physics samples recorded a median 1.460 GHz and a maximum
1.594 GHz on the big cores, compared with 1.998 and 2.496 GHz in the
first trial and 1.959 and 2.600 GHz on EMUI 9. The source of the CPU
limit during the workload remains unisolated. The quiet result bundle
SHA-256 is `15c8ca4deae20863c1ce313e14d70938b654ec0fb98039d552bd82d40eada4a8`.
The original app settings were restored. Rooted EMUI 9 return boot
`513cb9cf-5034-47a4-b555-ad3da398c085` verified both stock boot hashes
and reported USB online with 68% battery at 35.0 °C.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/stock-shared-cooling-trial/`.

#### Graded CPU cooling for the stock profile

The 3,106 run's Physics medians of 830, 826 and 1,460 MHz match the
minimum CPU vote in each domain. The independent ACK clock guard
applies that vote to all three domains when either CPU sensor reaches
75 °C. The 70 °C step-wise cooling maps can also reach the minimum
votes. The result archive records clocks and battery temperature.

`LYA_STOCK_CPU_COOLING=1` adds graded CPU limits to the stock GPU
profile. The 70 °C CPU trips still cap all domains by one operating
point. At 75 °C the clock guard caps the little, middle and big
domains at 1.613, 1.594 and 2.304 GHz. At 80 °C both the clock guard and
the thermal framework apply the minimum votes. The independent guard
samples every 250 ms and enforces the minimum on sensor errors. The
105 °C CPU shutdown and the battery and GPU protections still apply.
Host tests verified the votes, hysteresis, error and shutdown
handling and the compiled cooling maps.

On boot `d738f641-b702-4d23-8ccb-ab8686f7e646`, build
`cc55a9aa0d49550fb3ca9c2308530b8e6a99ddd3`, both CPU zones bound
their CPU coolers to the 70 and 80 °C trips. The same 4,500 mW
allocators and GPU policy were active. The quiet run passed all three
standard workloads with the demo, ftrace, Perfetto, boot logging and
HWUI profiling off. It scored **3,283** overall and 3,586 Graphics
from 32.5 °C battery and 46 °C GPU. Physics rose from 2,128 to 2,533.
Its median big-core clock rose from 1.460 to 2.304 GHz and its
maximum sampled clock from 1.594 to 2.496 GHz. EMUI 9 still leads at
4,019 overall, 4,205 Graphics and 3,480 Physics. The new bundle
SHA-256 is `6f1483cd4ef6369657e1fceaf6f52dec9254daad0ed03bc7416ad41e1614110e`.
After scoring, 3DMark had access to CPUs 0–7 in Android's top-app
cpuset. The ACK build has utilization clamping disabled. After the
verified EMUI 9 return boot `81b1bc48-57d7-41fe-b5aa-4fcff52f4b74`,
the stock top-app group exposed a SchedTune boost of 3,
`prefer_idle=1` and `top_task=1`, with WALT CPU and task utilization
enabled. These are post-run and stock idle readbacks.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/stock-cpu-cooling-trial/`.

#### Foreground scheduler comparison

Live EMUI 9 placed 3DMark in the `vip` cpuset and SchedTune group.
It exposed CPUs 0–7, a boost of 20, `prefer_idle=1` and `top_task=1`,
with WALT enabled. HarmonyOS 4's `find_best_target()` prefers high
capacity for boosted tasks that prefer idle CPUs. The official file
`kernel/sched/fair.c` has SHA-256
`27a088d30d54626148014c216fcdee7392080e3596f482b02b86187889730c03`.

`LYA_FOREGROUND_SCHED=1` enables ACK utilization clamping and uses
the existing latency-sensitive cgroup flag on asynchronous wakeups.
It picks the highest-capacity available idle CPU that fits the task
within its affinity and root domain. Equal-capacity candidates prefer
the previous CPU and the standard scheduler handles an empty search.
Host checks covered affinity, CPU fit, domain isolation, idle state
and tie-breaking.

Android 17 reports first API level 28. Its foreground app joined the
top-app cpuset and stayed in the root CPU group. The live
`/etc/task_profiles/task_profiles_28.json` sends `MaxPerformance` to
the legacy SchedTune controller. For the trial the
process moved to the existing top-app CPU group with a 20% utilization
floor and the idle flag enabled. The effective task clamp read 205 of
1,024. The measured floor and wake rule cover two parts of the stock
policy. Stock's WALT utilization model and SchedTune boost formula
remain separate.

On boot `45c8b90c-5f01-43d5-9b44-c8154433ce27`, build
`e2129502902973869446b56830a12dd879216156`, the quiet run scored
**3,408** from 32.7 °C battery and 46 °C GPU. Physics rose from
2,533 to 2,873, Graphics from 3,586 to 3,600. All three standard
workloads passed with demo, tracing and profiling disabled. The
little-core Physics median increased from 1.373 to 1.613 GHz while
the big-core median went from 2.304 to 2.036 GHz. The result SHA-256
is `3fac303139e56a05ed4bfd0a6a5cffa6dd12b688954bf4e43dcaeecac04b7f64`.

The second quiet run kept the same CPU group and idle preference and
set the utilization floor to zero. It scored 3,131 with 3,369 Graphics
and 2,511 Physics from 34.7 °C battery and 46 °C GPU. The warmer start
leaves the floor's individual contribution unresolved. Its bundle
SHA-256 is `ccffa9878e32ee3507517592dd2788bcacaf8a166abc25349caab3d53a210aa4`.
The original CPU group and clamp values were verified after restoration.
EMUI 9 return boot `d21b71c1-bce3-4ecc-9d35-fe85d0e3abd9` verified
both stock boot hashes and reported USB online with 67% battery at
36.0 °C.
Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/top-app-scheduler-trial/`.
[Linux utilization clamping](https://docs.kernel.org/scheduler/sched-util-clamp.html)

#### Automatic foreground assignment

`scripts/start_android17.py --foreground-sched` builds the matched
kernel and vendor image together. The vendor task-profile override
restores the eleven modern Android definitions replaced by the
API-28 SchedTune profile. Vendor init sets the top-app utilization
floor to 20% and enables the idle preference before zygote starts.
Android moves tasks between the normal CPU groups as activities
change. [Android task profile overrides](https://source.android.com/docs/core/perf/cgroups)

The matched vendor files were verified on-device. Opening 3DMark
placed its process in `/top-app` with an effective clamp of 205.
Home moved the same PID to `/background` with a clamp of 0, and
reopening it restored both foreground settings.

On boot `a5531892-6b99-42aa-a1b6-2eee627c890e`, build
`92933300c7b8ec7ff6bb4938688c725dad05902d`, the quiet standard run
scored **3,407** overall, with 3,640 Graphics and 2,782 Physics. It
started at 33.2 °C battery and 45 °C GPU. All three workloads passed
with the demo, tracing and profiling disabled. The score is one point
below the manually configured foreground run. The bundle SHA-256 is
`7ae40b72dad8fdfac2cef80333042177369cc7d8b153930fac3cee5886dcdcf9`.

The separate replay started at 35.2 °C battery and 47 °C GPU. It
sampled the actual firmware vote, the independent guard and the
effective devfreq ceiling. Both graphics workload windows aligned
with the app markers. Firmware votes averaged 556 and 474 MHz.
The graduated temperature cap was active for 14.6 and 19.0 seconds,
and the 82 °C minimum-vote fallback for 4.2 and 6.6 seconds.
Each sampled fallback burst lasted one or two 200 ms intervals.
The effective devfreq ceiling was the first observed limit for
0.2 and 0.6 seconds. These measurements point to repeated raw
GPU cooling transitions as the main limit in the replay.
The sampled replay scored 3,140 and stays separate from the quiet
comparison. The app settings were restored and EMUI 9 return boot
`e895d574-ec05-4596-830c-c171d2d48430` verified both stock boot hashes
with USB online and 66% battery at 36.0 °C. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/integrated-foreground-trial/`.

#### Earlier GPU cooling steps

`LYA_STOCK_GPU_SMOOTHING=1` adds an opt-in curve to the stock-range
profile. The GPU clock caps at 682, 644 and 538 MHz at 78, 79 and
81 °C, with 2 °C hysteresis for each step. The caps use the existing
raw sensor callbacks. The 82 °C minimum vote, 77 °C release and
85 °C shutdown stay active. Huawei's stock allocator uses a filtered
SoC target, and stock sustained approximately 716 MHz with GPU
readings through 81 °C. These earlier steps test whether ACK can
avoid brief minimum votes within its independent limit.

On Android 17 boot `cf0efbba-06be-46ec-8081-1c41bcaa8a82`, build
`6bd72ff78783a2ca2035a009f303dfe323eb0869`, the quiet standard run
scored 3,405 from 32.8 °C battery and 46 °C GPU. Graphics rose from
3,640 to 3,718 while Physics fell from 2,782 to 2,629 against the
previous integrated foreground build from 33.2 °C battery and 45 °C
GPU. All three workloads passed with the demo, tracing and profiling
off. The quiet result bundle SHA-256 is
`77fe4f5799c010ddb8f121ed908bce50c54434a012783e1ea5858d785b07eba2`.
Host tests verified the callback thresholds and recovery, hard
fallback, shutdown and DT.

The separate replay started at 34.9 °C battery and 47 °C GPU. Compared
with the preceding replay at 35.2 and 47 °C, the 82 °C fallback fell
from 4.2 to 2.0 seconds in Graphics Test 1 and from 6.6 to 1.0 seconds
in Graphics Test 2. Mean firmware clocks changed from 556 to 552 MHz
and from 474 to 509 MHz. The devfreq ceiling became the first observed
limit for 11.7 seconds of Graphics Test 2, up from 0.6 seconds.
The sampled replay scored 3,292.

On the same boot, the SoC allocator used Huawei's GPU-boost weights
`768/256/256/768` in CPU-cluster then GPU order, with the 4,500 mW
budget and board policy held fixed. The quiet run scored 3,223
(3,459 Graphics and 2,602 Physics) from 35.6 °C battery and 47 °C
GPU. This warmer run did not show a gain. Keep the weights and
early steps opt-in. The weighted result bundle SHA-256 is
`a4a57eeb3f831d7731b2781609bd9cf782ad933ddcb26194c17385d2edb00a59`.
The EMUI 9 return boot `c1c93164-5b73-4c74-a217-286e05b062ba`
verified both stock boot hashes with USB online and 65% battery at
36.0 °C. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/gpu-smoothing-trial/`.

#### SoC power allocator recovery

The verified EMUI 9 boot reported an enabled 80 °C SoC allocator,
4,500 mW sustainable power, gains `184/368/10/0` and an integral
cutoff of 8. Both allocator zones had equal actor weights at idle.
HarmonyOS 4 and the older Huawei reference use the same fixed-point
integral cutoff. The controller integrates when the signed error is
below the cutoff in millidegrees and resets below the activation
region. Their `pid_controller()` source files have SHA-256 values
`599848b3e2a40ceb751d2d23ea30db8e38cee4d87e7c48ad8b97ebb76482eacc`
and `0fcc20e30028b4d789c52515849bd68727b6fab7af441a0b2c70ddad44462ac9`.

The separate Android 17 replay on boot
`485fb692-ad71-413b-a57c-43e26350471e`, build
`c6961c8d87654b8d98e8b8e3f98cbb90b43ee1d6`, paired each GPU
cooling state with its allocator's trace event and checked the
effective ceiling against a read-only clock sampler. Graphics Test 2
had 16.2 seconds of caps attributable to the SoC zone, including
7.2 seconds without an independent or shared raw thermal cap. The
board zone accounted for 0.2 seconds and 1.6 seconds could not be
attributed at the sampling boundary. In the last five seconds the
SoC allowance reached a median 1,310 mW with a 61 m°C undershoot.
The integral term carried a 3,199 mW penalty into Physics even as
the filtered SoC temperature fell several degrees below target.
The replay started at 34.5 °C battery and 48 °C GPU, passed all
three workloads and scored 3,284. The bundle SHA-256 is
`1427d6e863ff1b9c9134c37cf23df3f68707829d1f4e304f8c18186bded33de6`.

Two same-boot quiet runs retained the independent cooling trips,
4,500 mW sustainable power and 80 °C SoC target. With integral gain
2 instead of 10, the score was 3,195 (3,447 Graphics, 2,544 Physics)
from 35.5 °C battery and 46 °C GPU. With the stock gain and cutoff
set to the target's 1 °C hysteresis, it was 3,155 (3,431 Graphics,
2,463 Physics) from 36.1 °C battery and 47 °C GPU. All three
workloads passed with the demo, tracing and profiling disabled.
Both starts were warmer than the 3,405-point quiet reference, so
these trials do not isolate the effect of the settings. The stock
gain and cutoff were restored. The bundle SHA-256 values are
`4c1417f79e7dfca2dae7f1d9cd195ecade22bf9f2594434cc85e9754e5678d8c`
and `fd17d325baf88999fa6b627457816049c5c83b30fd42f6f8c5a573307b1e6147`.
EMUI 9 return boot `76241ad9-29e0-4fef-8177-144dcc0b9bd5` verified
both stock boot hashes with USB online and 63% battery at 37.0 °C.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/gpu-allocator-trial/`.

#### Cooler start with the stock-style profile

The phone reached 31.0 °C battery on sleeping EMUI 9 before launching
the matched Android 17 kernel and vendor. On Android 17 boot
`65acc204-9e80-4371-b1ed-7059e64589d5`, build
`41cf004f2a714c9f2ab74c2b37d31f55ea37beb3`, a display-off rest lowered
the GPU from 52 to 39 °C and the battery from 32.3 to 31.0 °C.
The benchmark started at 31.2 °C battery and 41 °C GPU. It used the
verified foreground profile, 2.133 GHz DDR floor, stock-range GPU
cooling and the stock-style allocator gains.

The quiet standard run scored **3,484** overall, with 3,764 Graphics
and 2,765 Physics. It passed all three workloads with the demo, tracing,
and profiling off. Graphics Test 1 averaged 26.18 fps against EMUI 9's
26.49. Graphics Test 2 averaged 11.90 against 13.96 fps, and EMUI 9
scored 3,480 Physics. The prior Android 17 best, 3,408, started at
32.7 °C battery and 46 °C GPU. The EMUI 9 reference scored 4,019 from
26.0 °C battery. Android 17 still started 5.2 °C warmer. The quiet
result bundle SHA-256 is
`c43f7f406fc3d635110319157cd308ae5afc3be7496af7e8bc3688bab7e45c29`.

The same boot temporarily voted a 1.244 GHz DDR floor. The hardware
readback fell from 2.133 to 1.244 GHz at idle. The quiet run started
at 32.2 °C battery and 41 °C GPU and scored 3,467 overall, with 3,771
Graphics and 2,704 Physics. Graphics Test 2 averaged 12.07 fps.
Both runs passed all three workloads. The 1.0 °C battery difference
limits the comparison. The original DDR floor and app settings were
restored. The lower-floor bundle SHA-256 is
`265e0c1f5ffec6efafa5a39ee2aba7cbf1b94f36202db70ca4fee59a6e8edcbf`.
EMUI 9 return boot `ae82b701-1c01-458f-9742-3d3c5306d62f` verified
both stock boot hashes with USB online and 62% battery at 34.0 °C.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/cool-start-trial/`.

#### Runtime GPU power-off with stock-range cooling

Live EMUI 9 again reported the Mali device suspended with runtime
control set to `auto`. On Android 17 boot
`6d161260-767c-45e4-84e3-b2dbf6e6e92f`, build
`ea9d90a1584d3dfa76253c6373ff849c116d4363`, the native supplier
powered off and woke twice with UFS read-only. Both wakes passed the
regular and Huawei scrambled writeback tests. Android display sleep
then reported `runtime_status=suspended`, `enabled=0` and `faulted=0`.
The 100 ms autosuspend delay and guarded thermal limits were active.

The quiet standard benchmark scored **3,606** from 31.5 °C battery
and 41 °C GPU. Graphics reached 3,815 and Physics 3,025, compared
with 3,764 and 2,765 on the preceding power-retained build from
31.2 °C battery and 41 °C GPU. Graphics Test 1 and 2 reached
26.35 and 12.10 fps. All three workloads passed with the demo,
tracing and profiling disabled. The supply returned to fault-free
idle power-off and the kernel log showed no GPU resume errors.
The benchmark bundle SHA-256 is
`c62a3ecbcab0491bc5d2deb4706640ddac5ccfbe310a337c8819070b12bdd9d2`.

The same build held the GPU supply on for a second quiet run from
32.1 °C battery and 42 °C GPU. The supplier stayed powered and its
runtime suspended-time counter stayed constant across the run.
It scored 3,492, with 3,733 Graphics and 2,849 Physics. All three
workloads passed. Runtime power-off led by 114 points, with the
control starting 0.6 °C warmer at the battery and 1 °C warmer at
the GPU. The control bundle SHA-256 is
`e08e74ae4cd175ae70331b377c25cf71a2166c67943895a3748828ce108bd3fb`.
The original bench settings and runtime `auto` were restored.
EMUI 9 return boot `5ab0d581-922f-4ced-a575-b3eee6e49c7b` verified
both stock boot hashes with USB online and 62% battery at 34.0 °C.

The captured GPU ID `0x72110000` selects the `tNOx_r0p0` feature
table and 1 ms scheduled suspend in Huawei's older driver. Its
`platform/hisilicon/mali_kbase_config_hisilicon.c` SHA-256 is
`456650a68b1136aec6d0c2b8b72ad06e78ed7f0cd199031627a73e91ac130b7b`.
The HarmonyOS 4 reference uses the same feature-dependent delay.
The benchmark above used KBase's 100 ms delay and the guarded
firmware supply. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/runtime-pm-current-trial/`.

#### Short GPU idle delay with warm suspend deferral

The KBase runtime path now keeps its supply powered when the raw GPU
sensor is 73 °C or warmer or a safe reading is unavailable. It retries
after a 100 ms delay. The existing 75 °C start limit and 85 °C shutdown
remain in effect. KBase also tracks physical power loss for its next
reset, including when Linux resumes the device before KBase requests it.
Host tests verified the 72/73 °C idle decision and sensor failure path
alongside the existing start and shutdown boundaries.

On boot `f0d1cadb-cb9b-494f-8257-bdad4c4dd82b`, build
`a59121a28314543e70cd64c0a264b6cc321d2a57`, the runtime-PM launcher
verified two native power cycles with both writeback jobs per wake.
With the delay set to Huawei's 1 ms value, Android powered off its
GPU supply in display sleep and woke to run all three scored workloads
with the demo, tracing and profiling disabled. It scored 3,503 from
30.5 °C battery and 41 °C GPU, with 3,761 Graphics and 2,824 Physics.
The benchmark bundle SHA-256 is
`2af90c4c9264a176a16572c76ae3e97849a679806df13b773fedc57967997fcb`.
The 100 ms control on the same boot scored 3,507 from 31.6 °C battery
and 41 °C GPU, with 3,735 Graphics and 2,890 Physics. All three
workloads passed with the same diagnostic settings. The shorter
delay gained 0.7% in Graphics and lost 2.3% in Physics. Keep the
100 ms default. The control bundle SHA-256 is
`512148d96554eb7d7fcc5ebf3d752778a93578a84d294019695c814f13491891`.

A separate warm-up reached 74 °C in 11.1 seconds and stopped before
scoring. Linux reported 243 successful GPU resumes during the 11.7
second capture. The median time from resume entry to active was
1.61 ms. Five successive suspend attempts returned to active
immediately after the 74 °C marker. The trace then recorded successful
power cycles as the sensor cooled. This timing matched the warm
deferral. The direct function probe did not emit an event.
Both result bundles and the trace are in
`work/android-performance/mesa-26.3.1/kbase-window/runtime-delay-trial/`.

For short GLES checks, F-Droid glmark2 2023.01 completed a two-second
`texture` scene on both systems with `--visual-config
red=8:green=8:blue=8:alpha=8:depth=16:buffer=1`. At 100 × 100 pixels,
Android 17 (R18) reported 1,608 fps and EMUI 9 (R16) reported 641 fps.
Each value comes from a single short run. The default RGB565
surface failed buffer allocation on Android 17. Perfetto tracebox
59.1 collected CPU scheduling and frequency data on both systems
and stopped after each two-second capture. After license acceptance on
both systems, GFXBench 5.1.1 failed to resolve `collector1.kishonti.net`
and `collector2.kishonti.net` during setup. EMUI 9 timed out twice and
Android 17 logged repeated handshake failures. The host also failed to
resolve both names. A host checkout of Kishonti's public source tree at
`89aa956f43836798d1eaaab8ec32d3dc8b02eead` contains 4,437 T-Rex,
1,843 Manhattan, 38 shared and four ALU2 asset files. Every file
matched its published Git blob hash. Offline execution on the phone
remains unverified. The packages and scene files are in
`work/android-performance/benchmark-tools/`.

#### Automatic suspend before scoring

Android 17 boot `b87c54fb-9510-41e1-b6c1-9e63789ccc9b`, build
`13e16a2950ff760b274b057679d76dc003140c21`, combined normal Android
suspend with the qualified 100 ms KBase runtime path. A 150-second
display-off rest temporarily inhibited USB charging and restored
Auto before scoring. The kernel completed one 20.6-second s2idle
interval and reported `appvcom5_rd_wake` as the wake source. The raw
GPU reading was 38 °C before display wake and 41 °C at score start.

The quiet standard run scored 3,489 from 30.9 °C battery, with
3,804 Graphics and 2,705 Physics. Both graphics tests and Physics
passed. The GPU start matched the earlier 3,606 run. The two stock
captures sampled the big cluster at 1.460 GHz throughout both graphics
workloads, while the 3,606 run sampled up to 2.600 GHz in Graphics
Test 1. These samples do not establish the stock mechanism.

About 2,000 successful display programming messages reached the kernel
log during this run even though ftrace recording was disabled. The
display driver now checks tracing state before that per-frame log, the
diagnostic fence walk and trace-only MMIO reads on the IRQ and direct
scanout paths. Host checks verified IRQ delivery and frame retirement
with the diagnostics off, and the diagnostic read and log with them on.
The score predates the display change. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/system-pm-cold-bYqR9aoH/`.
The result bundle SHA-256 is
`cff0a64c0d5ef9f14b64f2d98bb0921475785f1e8dee90c0b6690cb11bb7a368`.

The recorded brightness setting of 64 sent a panel level of 3,017
on Android 17. On the returned EMUI 9 boot
`4d6c8a79-6e93-44b5-a6ea-2332c2a07cce`, it sent 1,070 on the same
BOE panel with a 4,095 maximum. Use the panel command readback to
match this setting. Both stock boot partition hashes verified and the
original automatic brightness setting was restored.

Android 17 boot `7d887109-e625-4562-ae9a-e6f84a5ce9ce`, build
`bc8a58fb68ae1b7dd17cd38875513041c687af19`, verified the display change
and reported a 1,070 panel command before and after the benchmark.
The kernel log covered the scored interval and showed zero per-frame
display programming messages. The standard run passed all three
workloads from 32.5 °C battery and 42 °C GPU. It scored 3,526 overall,
3,761 Graphics and 2,893 Physics. The start was warmer than the
3,606 run. Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/display-quiet-rd9F3pUO/`.
The result bundle SHA-256 is
`63424cb78b394eb225fb376865693a3a26c977e797a712ab3346a9bf2c31b2c4`.

#### Stock CPU residency during graphics

EMUI 9 boot `7a06f4af-7c8f-4dd2-9460-79385d244859` held the big
cluster's policy maximum at 2.600 GHz throughout a short Graphics Test 1
capture. Over 19.7 seconds at a 720 MHz GPU request, both big cores
stayed at 1.460 GHz and accumulated zero busy ticks. The middle cores
accumulated 880 and 339 busy ticks. The raw GPU sensor rose from 54 to
80 °C. These readings establish idle residency during the sampled
window. The capture stopped before scoring.

Stock's VIP group reported task boost 20, frequency boost 0 and idle
preference enabled. The global EAS boost switch read both 0 and 1
outside the graphics capture. HarmonyOS 4's `find_best_target()` can
pick the smallest fitting idle CPU with the global boost inactive.
Its separate frequency boost is read by `boosted_freq_policy_util()`
in `kernel/sched/cpufreq_schedutil.c`, SHA-256
`f4571ae88da70f80011cdd8bd0b7038aca1c1670570eeaa576e283974ac4a6bf`.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/stock-cpu-policy-FqHf8gPe/`.

Android 17 boot `16febbce-c6de-4cca-af4c-6d38f7fad631`, build
`8de2c96196b14f7f4d8389d5cabe8fc0bc7087e1`, tested the smallest
fitting idle CPU preference and a zero foreground utilization floor.
The host test verified CPU class ranking, fit, affinity and domain
isolation. With the panel command at 1,070, the quiet standard run
passed all three workloads and scored 3,496 from 31.9 °C battery and
40 °C GPU. Graphics was 3,758 and Physics was 2,810. The previous
brightness-matched run scored 3,526 from 32.5 °C battery. Graphics
Test 1 still sampled the big cluster at up to 2.600 GHz. The previous
scheduler source and the 20% foreground floor were restored.

A separate 22-second Perfetto capture on the candidate used the
graphics interval after the first 644 MHz GPU request. Over the next
14.68 seconds the big cores recorded 4.38 seconds of non-idle time.
3DMark's workload process accounted for 2.87 seconds, including
2.41 seconds on threads named `GLThread`. SurfaceFlinger accounted
for 830 ms. The big-cluster schedutil worker used 263 ms. The trace
recorded 3,521 distinct big-cluster frequency transitions, or 240 per
second, alongside ACK's 3,000 µs schedutil limit. Tracebox exited and
tracefs was disabled after collection. The scored run had no trace
session or per-frame display programming messages.

After the guarded return, EMUI 9 boot
`b8b937f6-4f9e-416a-b961-4f6e06e5ddb9` verified both stock boot hashes.
Its little, middle and big clusters exposed minimum sample times of
59, 19 and 19 ms. The big cluster exposed above-hispeed delays of
19, 79 and 39 ms. All three raw up/down rate-limit attributes read
2,000,000 µs. HarmonyOS 4's optimized schedutil path uses the separate
frequency-dependent dwell checks in `sugov_time_limit()`. Verify the
effective EMUI 9 cadence against the timed workloads.

Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/smaller-idle-trial-Io4waGvf/`.
The quiet result bundle SHA-256 is
`ba3878269a74412589737de4f204b81cd3224decda748dca59347e7aa7fc7b6e`.

On the verified EMUI 9 return boot, a separate Perfetto recording
aligned CPU frequency and idle transitions to all three workload
windows with at most 17 ms of marker disagreement. The big cluster
changed frequency 17 times in 27.94 seconds of Graphics Test 1 and
never changed in 33.42 seconds of Graphics Test 2. It spent 98.4% and
100% of those windows at 1.460 GHz, while the policy maximum remained
at 2.600 GHz for 97.7% and 80.7%. The two cores recorded 0.42 and
0.23 combined seconds outside CPU idle, respectively.

Physics recorded 610 big-cluster transitions in 23.09 seconds.
Of 609 inter-transition intervals, 476 were shorter than 19 ms.
49 transitions were within 2 ms of a distinct policy-limit change.
The big-cluster ceiling spent 72.9% of Physics at 1.460 GHz. This
capture scored 3,624 overall, 4,214 Graphics and 2,433 Physics from
30.0 °C battery and 31 °C GPU. It is a diagnostic run. The stock
scoring reference remains 4,019. The recorded cadence varies sharply
with the workload and includes the effect of stock cooling limits.
The trace SHA-256 is
`d503864fab9a3e4d669f673aada684c9e695149117c1c8b82311548b2bdeeb5c`.
The trace, result and analysis are under
`work/android-performance/mesa-26.3.1/kbase-window/stock-cpu-cadence-6C677mVR/`.

Android 17 boot `3771decd-410a-4470-8094-1b60aaa47060`, build
`9539ce2afa3dd58a60de0f393974e46338d59633`, tested a global 19 ms
schedutil interval against the standard 3 ms setting. Both quiet
runs passed the three standard workloads in the same order with
panel command 1,070 and a 41 °C GPU start. Boot logging, Perfetto,
ftrace and HWUI profiling were off. The kernel logged zero per-frame
display programming messages in both runs.

| Interval | Start battery | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 19 ms | 31.6 °C | 3,513 | 3,785 | 2,806 | 25.76 | 12.09 |
| 3 ms | 32.5 °C | 3,508 | 3,766 | 2,829 | 26.04 | 11.94 |

The longer interval raised the big-cluster mean in 3DMark's
one-second samples during both graphics tests. It yielded a
five-point change overall with a 0.9 °C cooler battery start.
Keep the 3 ms default. The quiet bundle SHA-256 values are
`f4bcb0ff8a836025c8ecba66e942fecc4b82f5e1cb86dcb69546735a5d12c895`
and `2559a22ac9047fb03762b8c4b7d000ecb47f7cac20d08320a538c03d566dce45`.
Evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/schedutil-cadence-fcmtRZxM/`.

#### Stock big-core admission during 3DMark

On EMUI 9 boot `50272ff2-5db6-42cc-a356-6b7881288fb2`, a graphics
capture found the workload process leader in the VIP group. All eight
sampled GL threads belonged to top-app and reported affinity to CPUs
0–7. The live big-cluster core controller allowed zero to two active
CPUs, with a 19 ms update interval, 90 ms removal delay, busy/idle
thresholds of 75/40 and open/close thresholds of 80/30 in units of
1/128 of a runnable task.

A separate complete run recorded the controller's active count. The
four little and two middle cores stayed available throughout all timed
workloads. The columns below show seconds of elapsed workload time.

| Workload | Neither big core available | One available | Both available |
| --- | ---: | ---: | ---: |
| Graphics Test 1 | 27.47 | 0.01 | 0.31 |
| Graphics Test 2 | 18.30 | 11.51 | 3.54 |
| Physics | 0.00 | 0.00 | 25.30 |

The private trace retained all 27,244 events. Workload boundary anchors
differed by up to 0.49 seconds. The diagnostic scored 3,488, with 4,174
Graphics and 2,214 Physics. Tracing was off again after collection.
In both the HarmonyOS 4 `core_ctl.c` (SHA-256
`91afde401531e69a37b91ba175699eff616c75193ac0d434e087f30fc54363a4`)
and EMUI 9 `hisi_core_ctl.c`, `update_running_avg()` transfers excess
runnable demand between clusters. Replaying the runnable and busy count
branches of `apply_task_need()` reproduced 7,899 of 7,910 requested
big-core counts. The remaining 11 decisions require additional inputs.

In the earlier 14.68-second Android 17 graphics trace, six or fewer
non-idle threads were running or ready for 93.7% of the interval. Of
4.38 combined big-core CPU-seconds, 2.72 occurred in those intervals.
This count does not measure individual thread capacity requirements or
affinity. Stock evidence and query scripts are
in `work/android-performance/mesa-26.3.1/kbase-window/stock-affinity-XuvMF8qj/`.

Android 17 boot `b3838d8c-0470-4387-9081-b6361b9d28cb`, kernel
`50367de85ee58b8e0d765ee56099e986246c2b2a`, tested a narrower
placement change on asynchronous foreground wakes. When the original
policy selected a big CPU, the trial preferred an idle, fitting
little or middle CPU if neither middle CPU reported a misfit and
their combined runnable demand was at most 2 + 80/128 tasks. Other
wakeups and load balancing kept their original behavior. All three
quiet runs used R18, the same display and thermal settings and a
3 ms schedutil interval. Boot logging, Perfetto, ftrace and GPU/HWUI
profiling were off. All three scored workloads passed.

| Policy in run order | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 30.0 / 41 °C | 3,610 | 3,832 | 3,000 | 26.51 | 12.15 |
| Trial | 31.3 / 40 °C | 3,585 | 3,860 | 2,870 | 26.44 | 12.29 |
| Original repeat | 31.6 / 40 °C | **3,633** | 3,839 | 3,060 | 26.75 | 12.13 |

The trial lost 48 points overall and 190 in Physics against the
temperature-matched repeat. Keep the original scheduler policy.
The repeat trails the 4,019 stock result by 386 points. Its Physics
sections ran at 32.60, 35.43 and 18.10 fps, against 50.55, 33.04 and
21.55 fps on EMUI 9. The stock battery started 5.6 °C cooler. The
repeat result SHA-256 is
`d9ed731609d8310dac00f8fb5267297d8ca6fe0a468205fcda9cf7593f636727`.
All three bundles, the trial patch and build manifest are under
`work/android-performance/mesa-26.3.1/kbase-window/big-admission-18Mk3A17/`.

Separate Perfetto recordings on the original ACK policy and EMUI 9
return boot `f4ee6caf-d1fc-4083-9359-07b94f65e1d0` covered the full
timed Physics windows (20.91 and 25.69 s). The eight busiest threads
on each system shared the GLThread name. Of their combined running
time, ACK spent 54.5% on little CPUs, 23.1% on middle and 22.4% on
big. Stock spent 43.2%, 28.0% and 28.7%. Stock's time-weighted clocks
were only 832, 830 and 1,463 MHz in this warm recording, against
1,322, 1,363 and 2,225 MHz on ACK. These captures establish different
worker placement under load. Their Physics scores of 2,174 on stock
and 2,801 on ACK do not explain the cold stock score of 3,480.
Both recordings passed the trace loss checks. Perfetto and ftrace
stopped on both systems, the stock boot partitions verified and
the original benchmark preferences were restored.

On the same EMUI 9 boot, a diagnostic from 28 °C battery and 30 °C
GPU scored 3,930 overall, 4,174 Graphics and 3,264 Physics. In the
18.25-second Physics window the eight workload threads spent 41.4%,
28.7% and 29.9% of running time on little, middle and big CPUs.
Time-weighted cluster clocks were 1,381, 1,345 and 1,891 MHz. This
reproduced the placement difference with stock performing close to
its scoring reference. Physics sections reached 47.55, 35.07 and
18.95 fps. Section one accounts for the largest frame-rate deficit
against the Android 17 best.

Between 0.5 and 3.5 seconds into timed Physics, the eight workers
accumulated 8.35 CPU-seconds on little cores on ACK and 3.47 on the
28 °C stock run. At least one middle or big CPU was idle during 5.55
and 0.92 of those CPU-seconds, respectively. These intervals covered
all eight CPUs in both traces. The corresponding elapsed times when
both conditions held were 1.83 and 0.56 seconds. The ACK trace came
from the separate 2,801-point Physics diagnostic.

On ACK boot `d9142885-2714-4aad-87f7-3520d2d41c57`, ten samples
inside timed Physics found all nine `GLThread` threads in the
workload process in both the top-app CPU group and top-app cpuset.
All 90 readings allowed CPUs 0–7, with priority 120 and an effective
utilization floor of 205/1,024. The main app process moved to the
background as the workload process took the foreground. The separate
diagnostic sampled 1.58–15.79 seconds into timed Physics.

On ACK boot `2b238a15-498d-4081-9a07-056b456a0cad` (kernel
`a75869c47e61c4742691df43e46e9131b2716517`), a quiet same-boot pair
tested the EMUI 9 background CPU masks observed during 3DMark. Both runs
kept CPUs 0–7 available to the foreground and top-app groups. Effective
masks confirmed that SurfaceFlinger and the hardware composer followed
the system-background group.

| Background / system-background CPUs | Start battery / GPU | Overall | Graphics | Physics |
| --- | ---: | ---: | ---: | ---: |
| 2–3 / 0–3 (EMUI 9 masks) | 31.0 / 39 °C | 3,609 | 3,865 | 2,929 |
| 0–7 / 0–7 (original) | 30.9 / 39 °C | 3,629 | 3,868 | 2,984 |

Both passed all three standard workloads. The narrower masks gained
3.16 fps in the first Physics section but lost 55 Physics points overall.
Keep the original masks. Result bundles and settings are in
`work/android-performance/mesa-26.3.1/kbase-window/stock-background-cpus-VDfkJEjT/`.

#### L3 cache requests during 3DMark

The same stock run sampled the L3 controller and the three CPU
memory-latency clients every 0.54 seconds. The table shows the highest
request reported by those four clients at each sample. Graphics Test 2
uses the interior of its timed window because its monitoring CSV
wraps at deinitialization. All 144 samples reported four active DSU
cache portions. Client requests do not measure the physical cache clock.

| Highest L3 request | Graphics Test 1 | Graphics Test 2 | Physics |
| ---: | ---: | ---: | ---: |
| 554 MHz | 40 | 56 | 0 |
| 830 MHz | 11 | 2 | 6 |
| 999 MHz | 0 | 0 | 6 |
| 1,095 MHz | 1 | 0 | 3 |
| 1,287 MHz | 0 | 0 | 17 |
| 1,632 MHz | 0 | 0 | 2 |

The live board tree assigns the L3 governor the low byte of PMCTRL
offset `0x250`. Three adjacent fields hold CPU-client votes, and bits
16–23 of offset `0x2e0` report the aggregate vote in 16 MHz units.
The EMUI 9 and HarmonyOS 4 implementations of
`l3c_devfreq_set_target_freq_hv()` submit the selected OPP through the
hardware vote driver. The HarmonyOS 4 file SHA-256 is
`64bfa639c1893df24c06b2abe0cfd7bec6121641e5c8563a9f556da8edd582cf`.
An earlier idle ACK capture recorded aggregate code `0x50` (1,280 MHz).
Stock evidence is under
`work/android-performance/mesa-26.3.1/kbase-window/stock-cold-physics-oez3t7dA/`.

On Android 17 boot `d9142885-2714-4aad-87f7-3520d2d41c57`, kernel
`8fab7adb5a0609baa233c62482231344ad5324d1`, the governor field and
aggregate read back 80. Changing only that field to 34 moved the
aggregate to 34. In a separate dependent-read test on CPU 4, the
median over four 2 MiB passes rose from 23.79 to 30.21 ns. The CPU
reported 1.920 GHz at each pass endpoint in both configurations.

Two quiet Sling Shot Extreme GLES 3.1 runs used the same boot,
renderer, stock-style thermal policy and 20% top-app utilization
floor. Boot logging, Perfetto, ftrace and HWUI profiling were off.
All three workloads passed with the demo disabled.

| L3 vote in run order | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 544 MHz (code 34) | 31.6 / 40 °C | 3,506 | 3,864 | 2,648 | 26.18 | 12.37 |
| Original 1,280 MHz (code 80) | 31.6 / 39 °C | 3,632 | 3,845 | 3,043 | 26.48 | 12.21 |

Both runs reached 32.08 fps in Physics section one. Section three
fell from 18.44 to 14.40 fps under the low request. A fixed low vote
cost 126 points overall. Keep the original request. Bundles and
readbacks are in
`work/android-performance/mesa-26.3.1/kbase-window/l3-votes-fwK2sveC/`.

The same boot tested a 32% top-app utilization floor with the original
L3 vote. Its effective floor of 328 exceeded the little cores' reported
capacity of 317. The quiet run passed from 31.8 °C battery and 40 °C
GPU. It scored 3,528 overall, 3,774 Graphics and 2,873 Physics, with
26.82 and 11.82 fps in the graphics tests. Physics section one improved
from 32.08 to 34.67 fps against the 20% control, but sections two and
three fell to 31.03 and 17.30 fps. The verified original 20% setting
scored 104 points higher overall. The quiet runs did not sample CPU
placement with the raised floor.

#### Display resolution and composition during Sling Shot Extreme

The 4,019-point EMUI 9 and 3,633-point Android 17 result archives
record the same graphics render width of 2,560 and Physics width
of 1,280 in standard mode. UL specifies 2,560 × 1,440 for both
graphics workloads and 1,280 × 720 for Physics.
[Sling Shot Extreme workload specification](https://support.benchmarks.ul.com/support/solutions/articles/44002136652-overview-of-3dmark-sling-shot-extreme)

Separate captures during each graphics test on ACK boot
`d9142885-2714-4aad-87f7-3520d2d41c57` and EMUI 9 return boot
`8784e4e1-9677-4ee2-a2ce-66d22cc0d899` showed the same 1,080 × 2,340
logical display override and 1,440 × 3,120 physical output. SurfaceFlinger
reported different layer crops and composition paths.

| During both graphics tests | EMUI 9 | Android 17 |
| --- | --- | --- |
| Workload SurfaceView source crop, in panel coordinates | 1,080 × 2,146 | 984 × 2,340 |
| Workload layer handling | Hardware composer, `Device` | SurfaceFlinger GPU composition, `CLIENT` |
| Full-panel client-target frame counter, first to second sample | 32 → 35 | 10,946 → 11,574 |

Both stock graphics captures reported internal format `0x200000002`
for the RGBX workload, internal format 1 for the navigation bar and
AFBC decoding on display channel D2. The later hardware-scaled ACK
capture listed linear, uncompressed RGBX workload buffers with usage
`0xb00`. Compression of the benchmark's internal render targets and
the bandwidth cost of the different display paths remain unmeasured.

Stock also assigned the navigation bar to its hardware composer. Android
17 composed the taskbar, activity window and SurfaceView into a full-panel
target. Its vendor profile forces client composition and its single DRM
plane requires an unscaled, full-panel linear buffer. Matching the logical
size therefore still leaves an extra GPU pass on ACK. The captures do
not isolate its score cost. The two stock partition hashes verified.
Both sets of dumps and the render settings from the scoring archives
are in `work/android-performance/mesa-26.3.1/kbase-window/l3-votes-fwK2sveC/`.

On the same EMUI 9 return boot, a matched pair used the normal hardware
composer and then SurfaceFlinger's GPU-composition switch. Both started
at 32 °C battery and 34 °C GPU. One compositor dump 44 seconds after
each launch confirmed the workload layer changed from `Device` to
`Client` with identical source crop and display frame. The vendor
composer reported online composition in the first run and GPU composition
in the second. Both runs passed all three standard workloads with the demo off.

| EMUI 9 display path | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: |
| Display hardware | 2,866 | 3,134 | 2,207 | 27.59 | 9.05 |
| GPU composition | 2,773 | 2,961 | 2,270 | 25.91 | 8.57 |

GPU composition cost 5.5% in Graphics in this warm stock pair. The
3,633 and 4,019 quiet results remain the scoring references. A direct
Android 17 comparison still requires a working hardware display path.
Stock reported a 1,080 × 2,340 ROG size. A host replay of both Huawei
V501 `hisi_dss_post_scf_config()` functions with the installed panel
tree (1,440 × 3,120, sharpness supported, cascade IC disabled) produced
horizontal and vertical increments of `0xc000`, an input DBUF size of
2,527,200 pixels and initial scaler mode `0x3e`. Both versions of the
following `hisi_arsr1p_set_rect()` preserved those values for a full
frame. The driver can then apply user effect settings to the low mode
bits. The active register value remains unmeasured. Both the compositor
switch and app preferences were restored and verified. Stock evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/stock-composition-ab-GpNUFkwe/`.

On ACK boot `2b238a15-498d-4081-9a07-056b456a0cad`, SurfaceFlinger
reported that only a 96 × 2,340 strip of the 1,080 × 2,340 activity
layer was outside the app's transparent region. Its default
`disable_transparent_region_hint=true` still assigned the activity layer
the entire 1,440 × 3,120 output. The workload SurfaceView had a separate
984 × 2,340 buffer. A compositor restart on the same boot verified that
the flag switched to false. Both quiet runs used the original CPU masks.

| Transparent-region cropping | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Off (original) | 30.9 / 39 °C | 3,629 | 3,868 | 2,984 | 26.41 | 12.34 |
| On | 32.3 / 40 °C | 3,577 | 3,824 | 2,916 | 26.83 | 12.05 |

Both passed all three standard workloads. The cropped run started
1.4 °C warmer at the battery and scored 52 fewer points. This pair
does not establish an overall gain from enabling the hint.

Separate diagnostic runs verified that the activity's output rectangle
shrank from 1,440 × 3,120 to 128 × 3,120. The SurfaceView and taskbar
kept their output rectangles. Both Graphics Test 2 screenshots showed
the rendered station and HUD with the same visible image bounds.
SurfaceFlinger collected eight seconds of timing inside each workload.
Every sampled frame used client composition.

| Workload | Original mean / completion samples | Cropped mean / completion samples |
| --- | ---: | ---: |
| Graphics Test 1 | 4.08 ms / 191 | 3.54 ms / 187 |
| Graphics Test 2 | 4.84 ms / 104 | 3.40 ms / 100 |
| Physics | 7.43 ms / 152 | 6.05 ms / 135 |

These are histogram means from RenderEngine submission to completion,
including queue delays. The diagnostic runs started at 34.4 / 49 °C
and 35.4 / 50 °C (battery / GPU). The temporary property was cleared,
the original benchmark settings restored and both stock boot partitions
verified on return. Bundles, layer dumps, screenshots and scaler replay
are in `work/android-performance/mesa-26.3.1/kbase-window/stock-background-cpus-VDfkJEjT/`.

On boot `7a310882-8687-458d-8af7-5bcf9ce74a41`, unified kernel
`b96eb6bcf4f365e8e61daea6738657118ca82147` used the BOE post-scaler
to expand a 1,080 × 2,340 client target to the native panel. Both stock
and this trial used GLES 3.1 with the same 2,560-pixel graphics and
1,280-pixel Physics render widths. The Android 17 run passed all three
standard tests with the demo, boot logging, Perfetto, ftrace, GPU
counters and HWUI profiling off. The panel command was 1,070.

| Quiet run | Start battery / GPU | Overall | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EMUI 9 stock high score | 26.0 °C / unrecorded | 4,019 | 4,205 | 3,480 | 26.49 | 13.96 |
| ACK native-size target, previous best | 31.6 / 40 °C | 3,633 | 3,839 | 3,060 | 26.75 | 12.13 |
| ACK hardware-scaled target | 29.7 / 38 °C | 3,679 | 3,984 | 2,902 | 27.88 | 12.56 |
| ACK hardware-scaled target and transparent-region cropping | 30.8 / 39 °C | **3,706** | 3,998 | 2,951 | 27.79 | 12.65 |

The scaled run raised the Android 17 best by 46 points. It started
1.9 °C cooler at the battery, which limits attribution to the display
change. Its Physics sections ran at 31.42, 33.73 and 17.09 fps against
50.55, 33.04 and 21.55 on EMUI 9. Quiet bundle SHA-256
`65ffe9c87eec2e9fadb67b768be0f8650de56f16a51cdd754c4fb9a0529d208d`.

A separate diagnostic from 33.3 / 48 °C found four full-size
RenderEngine output buffers at 1,080 × 2,340. The workload SurfaceView
kept its 984 × 2,340 source and mapped one-to-one onto the target. The
captured graphics frame showed the station and HUD. Every sampled frame
still used client composition. Mean RenderEngine completion times were
3.04, 4.08 and 5.40 ms for GT1, GT2 and Physics across 209, 106 and 161
completion samples. The native-size diagnostic above started 1.1 °C
warmer at the battery and 1 °C warmer at the GPU.

Setting `debug.sf.disable_transparent_region_hint=false` and restarting
SurfaceFlinger on the same boot raised the quiet score to 3,706. All
three workloads passed. This run started 1.1 °C warmer at the battery
than the 3,679 run. Compared with the native-target 3,629 run above,
hardware scaling and cropping together gained 77 points at matching
39 °C GPU and within 0.1 °C battery. The new best is 313 points below
stock. Bundle SHA-256
`1eea279b85d934a0b6d24b3fdfa134dd5f0620eccea6e6bbc9e002408e1328c3`.

With cropping active, a separate diagnostic verified the activity layer
covered only 96 × 2,340 pixels. The workload and navigation retained
their rectangles. Mean graphics completion times were 2.15 ms (GT1)
and 3.58 ms (GT2) from 34.2 / 49 °C. Both GT2 screenshots showed the
same visible image bounds.

During 0.5–3.5 seconds of timed Physics in that diagnostic, the
workload thread waking the most GL peers slept **1.275 seconds** inside
`dequeueBuffer → waitForBufferRelease` before SurfaceFlinger woke it.
The 11-second Perfetto capture included graphics spans, scheduler events
and Binder transactions and reported no data loss. Workload boundary
uncertainty was 0.55 seconds. An earlier Android 17 scheduling capture
attributed 0.527 seconds of sleep to SurfaceFlinger wakeups in the
corresponding interval. Stock's capture had no direct SurfaceFlinger
wakeups of its leading worker in that window. The stock capture lacked
graphics spans. These observations identify presentation backpressure
in early Physics on ACK. They do not measure its effect on the quiet score.

A quiet follow-up kept scaling and cropping enabled and set the one-boot
`ro.surface_flinger.min_acquired_buffers` to 2 before restarting the
compositor. All workloads passed with 3,157 overall, 3,376 Graphics and
2,574 Physics from 36.4 / 55 °C. Physics section one reached 33.79 fps.
The 3,706 run started at 30.8 / 39 °C and reached 32.11 fps in that
section. Devfreq reported 2.80 seconds at 720 MHz from launch to result
collection for the warm trial, versus 31.92 seconds for the 3,706 run.
The start temperatures prevent a buffer-depth comparison. Keep the
original buffer setting for the scoring reference.

After restoring the benchmark preferences and display and power settings,
EMUI 9 returned on boot `60ce242b-555d-4f5b-990c-a426780f7344`.
Root, boot completion, kernel build ID and full kernel/ramdisk hashes
verified. The battery reported 64% at 37.0 °C.

Build, result bundles, panel photo and compositor captures are in
`work/android-performance/mesa-26.3.1/kbase-window/fhd-scanout-bA4QhYRl/`.

#### Display-driver waits during Physics

The scaled, cropped configuration repeated at **3,682** (3,949 Graphics
and 2,977 Physics) from 30.9 °C battery and 39 °C GPU. Its prior 3,706
run started at 30.8 / 39 °C. Both quiet runs passed all three workloads.
On the repeat boot `a5b3d1d9-0b8d-4f1b-ba11-b777a3feb1fc`, kernel
`26c38be9ff9739c665f41b41845cebdf37ebbc96`, SurfaceFlinger's
`getMaxAcquiredBufferCount` returned one for application buffer queues.
After a compositor restart with `ro.surface_flinger.min_acquired_buffers=2`,
the same call returned two. The quiet runs started at identical temperatures
and completed the same workloads with the 1,070 panel command.

| Application buffer setting | Overall | Graphics | Physics | GT1 fps | GT2 fps | Physics part 1 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original (1) | 3,682 | 3,949 | 2,977 | 27.74 | 12.43 | 31.53 |
| Minimum 2 | 3,692 | 3,940 | 3,024 | 27.38 | 12.46 | 35.01 |

Two buffers gained 10 points in this pair. Both ran above 35 seconds at
the 720 MHz devfreq state between launch and result collection. The
3,706 run with the original setting remains the highest score.

A separate run from 34.6 / 54 °C recorded graphics spans and kernel
scheduler blocking sites. In 0.5–3.5 seconds of timed Physics the
primary worker slept 1.348 seconds in `waitForBufferRelease` before
SurfaceFlinger woke it. The compositor made 98 display submissions
and deferred 83 frame updates. Its counters marked 86 of 181 deadlines
as GPU misses and zero as hardware-composition misses. Workload boundary
uncertainty was 0.55 seconds.

Across the 11-second Physics capture, 288 nonblocking DRM submits took
2.862 seconds. The composer spent 2.829 seconds of this in kernel sleep
at `lya_kms_direct_live`, woken by display workers. The driver's plane
check takes the same mutex the preceding update holds through verified
frame completion and DMA read retirement. Graphics Test 2 showed a
different limit. Its 118 submits took 9.9 ms combined. The render
thread slept 8.19 seconds waiting for the Mali job dispatcher and
1.47 seconds waiting for SurfaceFlinger. Both traces reported no data loss.

The two-buffer diagnostic also started at 34.6 / 54 °C. The corresponding
early Physics buffer wait fell to 1.261 seconds, and the compositor
still deferred 83 updates. In the GT2 capture the render thread completed
117 swaps without entering `waitForBufferRelease`, but spent 9.72 seconds
in the EGL producer's fence wait. During 9.80 seconds of timed GT2,
at least one Mali job was between hardware submission and driver completion
for 99.92% of the interval. This measure of queue occupancy includes job
resubmissions.

The stock compositor dump reports 2 ms application and compositor
vsync phase offsets. The ACK dump reports 1 ms for both. The Android 9
framework reference skips a pending-present-fence deferral after GPU
composition. Android 17 enables this deferral by default. Switching off
`debug.sf.enable_gl_backpressure` removed all 83 early Physics deferrals
in the two-buffer diagnostic. The composer then spent 1.257 seconds in
`WaitPriorFramePresented` and 1.487 seconds in DRM submission in that
three-second interval. The leading worker still waited 1.281 seconds for
a buffer. This run started at 35.8 / 49 °C and scored 3,078 with
diagnostic capture. Keep the original scheduling setting.

The demo preference, power and display settings were restored before
EMUI 9 returned on boot `1dcb6ba7-f9c3-4020-88c4-c4e38ef16fc2`.
Root, boot completion and both stock boot partition hashes verified.
Bundles and traces are in
`work/android-performance/mesa-26.3.1/kbase-window/app-buffer-depth-dfXTIVyV/`.

#### Overlapping DRM submission and display-buffer retirement

On unified boot `8cdfafd9-d5db-4c78-98fc-29990ff98de9`, build
`53e456e71e1e9d83d1e1788696e44dd36f38ca7d`, the opt-in display path
let DRM finish submission while the previous scanout buffer remained
protected. A separate scroll trace verified completed-frame and drain
ordering for 46 real display-read fences.
[Display-driver evidence](ack-display-reliability.md)

With two application buffers and gesture navigation, the quiet run
scored **3,773** overall, **3,981** Graphics and **3,190** Physics.
GT1 and GT2 ran at 27.76 and 12.58 fps. The three Physics sections
ran at 39.63, 35.81 and 18.68 fps. All three standard workloads passed
with the demo and diagnostic recording off. Screen scanout was
1,080 × 2,340 at panel level 1,070. The score archive and the 4,019
stock reference reported identical GLES versions and render widths.
This run started at 29.4 °C battery and 38 °C GPU, against 30.9 / 39 °C
for the previous two-buffer score of 3,692. The cooler start limits
attribution of the 81-point gain. Result SHA-256
`f1a742f5eca7dcc18361459637fd99acf4d293dff9aa4e6500aeb06db1d604ed`.

The stock screenshot showed three-button navigation. Enabling Android 17's
three-button overlay on the same boot resized the workload SurfaceView
from 984 × 2,340 to 1,080 × 2,148, close to stock's 1,080 × 2,146.
The internal render widths stayed at 2,560 and 1,280. The quiet run
started at 29.9 / 38 °C and scored **3,708**, with 3,967 Graphics and
3,017 Physics. GT2 was essentially unchanged at 12.60 fps. Physics
sections ran at 43.99, 26.89 and 19.20 fps. Result SHA-256
`345bc7ab4e5fef8140a6a551549bcd013b68543981eb29cdbdcdfa4f45972e04`.

Separate 11-second Physics traces with two application buffers and
gesture navigation measured 2,510.41 ms across 314 DRM nonblocking
submits on the synchronous build, versus 23.53 ms across 342 on the
overlapped build. The scheduler recorded no live-state mutex sleep in
the new submits. In seconds 0.5–3.5 of Physics the leading worker
waited 685 ms for a released buffer, down from 1,261 ms. Both recorded
zero Perfetto data loss. The old diagnostic started at 34.6 / 54 °C
and the new one at 35.8 / 57 °C.

With three buttons the corresponding 348 submits took 23.09 ms and
the worker waited 681 ms. This diagnostic started at 33.8 / 54 °C.
During GT2, gesture navigation drew 92 region samples alongside 115
primary display frames. Three-button navigation drew 121 primary frames
and zero region samples, although its sampling thread still woke. The
time with at least one outstanding Mali hardware submission was 99.92%
with gestures and 99.91% with three buttons. Gesture navigation was
restored. The guarded stock return verified boot completion, root and
the kernel and ramdisk hashes on EMUI 9 boot
`9f12ec3d-1a4e-4494-bdc3-5ece2da1ab7a` (58% battery at 36.0 °C).
Bundles, display dumps, traces and physical screen capture are in
`work/android-performance/mesa-26.3.1/kbase-window/stock-present-policy-te3ppp5m/`.

An offscreen replay on the same two boots paired the captured GT2 vertex
shader `VS_e384df` with fragment shader `FS_0cacec`. Both ran the same
256 blended draws into two 256 × 256 attachments. Each of three lighting
settings ran twice in reverse order. Every output byte matched across
both systems and repeats. All 29 cold stock frequency samples and all
18 ACK samples read 208 MHz. The three median wall times per draw were
0.937, 0.934 and 1.129 ms on EMUI 9 and 0.885, 0.910 and 1.096 ms
on ACK. GPU temperatures at the start of each replay were 30–32 °C on
stock and 55 °C on ACK. This shader pair ran faster on ACK with the test
inputs. Its share of the complete GT2 frame is unknown.

On stock, allocating a 1,080 × 2,146 RGBX buffer with the recorded
workload usage `0xb00` reproduced the display dump's private format
`0x200000002` (AFBC split blocks). Adding frequent CPU reads selected
linear format `2` at the same 1,088-pixel stride. The exported buffers
were 9,547,776 and 9,351,168 bytes respectively. Small 64 × 64 buffers
were linear even with workload usage. A compression timing comparison
therefore needs a workload-sized buffer and verification of its format.

At 27–28 °C GPU temperature on stock, two 12-frame render-and-sample
batches took 46.62 and 54.91 ms with split AFBC and 61.80 and 65.19 ms
with CPU-readable linear buffers. Each output matched the expected
2,317,680 pixels. ACK's R18 driver also rendered to split AFBC once
its native buffer carried the pixel fd and a separate 4 KiB Huawei
attribute fd. At 56 °C its two split batches took 64.74 and 61.37 ms
and the linear controls took 68.36 and 78.97 ms. Both split batches
changed all 9,180 AFBC block headers and all four outputs matched.
GPU clocks varied in these offscreen measurements. A separate R18 consumer process
then imported the producer's pixel and attribute fds into a new EGL
context. It verified all 2,317,680 pixels in both layouts, and both
processes observed all 9,180 AFBC headers changed after the split render.

The experimental LYA gralloc property `vendor.gralloc.lya.afbc=1`
selects split RGBX buffers for GPU-rendered, GPU-sampled composer
layers on the forced-client profile. It exports the modifier and carries
the shared R18 attribute fd across buffer imports. CPU-accessible
surfaces and the display client target retain their existing layouts.
On ACK boot `7f6c17a0-ac1e-4de0-a523-b0e6053d6b49`, both ARM
and ARM64 builds were installed from `v-kbase-16fb2adba0d0.img`.
An ARM64 producer allocated a 1,080 × 2,146 Android hardware buffer
and sent it to a separate process over a Unix socket. Both processes
read the split modifier `0x0800000000000071` with three fds, and
the consumer verified every pixel. The linear control passed with
two fds. During a separate 3DMark graphics workload, SurfaceFlinger
imported four compressed 984 × 2,340 RGBX workload buffers and four
linear 1,080 × 2,340 display targets. A screenshot showed the rendered
scene. With the demo and recording off, the compressed path scored
**3,581** overall (3,881 Graphics, 2,819 Physics) from 31.3 °C
battery and 40 °C GPU. Graphics ran at 27.44 and 12.18 fps.
The same-boot linear control scored **3,711** (3,959 Graphics, 3,043
Physics) from 30.4 / 40 °C, with 27.56 and 12.51 fps. Both passed
all workloads. The 0.9 °C battery difference limits attribution.
Linear remains the default. Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/afbc-display-GMdhDUdP/`.

#### Completed system downloads holding a wake lock

On ACK boot `1a532200-b60f-45b6-a3f9-2388c9fb24ba`, the screen was
off and automatic suspend enabled, but JobScheduler still held a partial
wake lock for Download Manager. Job 1766 completed its 33,644-byte
system transfer in 246 ms. A second worker for that ID logged
`Already finished; skipping` 153 ms later. The download row showed
success while JobScheduler still considered that worker active more
than three minutes later. Job 1767 repeated the same failure on the
same boot. Expiring only those completed jobs released their scheduler
slots without changing their successful database status.

The installed provider APK matched the retained build byte for byte.
In its source the duplicate worker returns before notifying its job
service. The [Download Provider patch](../patches/android-downloads/0001-finish-jobs-for-completed-downloads.patch)
declines completed rows at service entry and reports completion if
the worker races with a successful download. The service also retains
a replacement worker if its predecessor finishes late. The patched
APK built against provider revision `bde34d877dfbab0bdca190e2916f0e5ef10fa07a`
has the original signing certificate and changes only `classes.dex`.
The isolated regression test built separately. Package Manager refused
an in-place update because the stock APK declares a permission in the
obsolete `android.permission-group.NETWORK` group. The matched ART
system preparer now installs the signed update into a fresh image,
checks its original signer and resources, and verifies the mounted
payload hash at handoff. The prepared `s-art-97602de593af.img` passed
filesystem and payload readback. That ACK boot then loaded the expected
APK from its privileged system path. On the subsequent quiet build,
the instrumentation runner used the running framework's boot classpath.
`ThreadingTest#testAlreadyCompletedDownloadFinishesJob` passed on the
handset in 0.555 s, and Package Manager removed the test APK. The initial
provider and image evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/cold-present-8btmgesp/`.

The same boot completed three s2idle cycles over a 750-second screen-off
interval. The kernel reported one early wake abort and nine warnings from
the Huawei Wi-Fi host software watchdog. Its CPU0 feeder runs every two
seconds and its timer warns when the feeder misses two deadlines. The
GPU recorded no fault. Battery and GPU temperatures were 29.1 and 33 °C
on wake, and 29.4 and 40 °C at the scored launch. With compositor GL
backpressure disabled, the three workloads passed at **3,699** overall
(3,937 Graphics, 3,054 Physics). Optional recording was off and the
kernel recorded no new warning during scoring. The best 3,773 run
started at the same battery temperature and 38 °C GPU. This trial
provides no score advantage for disabling GL backpressure. The same-boot default
backpressure control scored 3,473 (3,800 Graphics, 2,669 Physics)
from 30.9 °C battery and 39 °C GPU. Its first Physics section rose
from 37.47 to 42.57 fps, but its last two fell from 35.83/17.46 to
26.70/15.74. Both quiet scores passed all workloads. The 1.5 °C
battery difference prevents assigning the score difference to that flag.
In separate traces covering seconds 0.5–3.5 of Physics, disabling
backpressure spent 2.686 s in 127 waits for the preceding display
frame. The control made 126 present calls in 37.9 ms. Both recorded
an outstanding Mali submission during at least 99.9% of sampled GT2.

The unified Wi-Fi staging now selects the vendor's disabled startup
path for this optional host diagnostic. A build of the actual driver
object with the qualified kernel flags verified that the default
changed from 0 to 1 for `g_disable_wdt_flag`. Its startup override
is read-only after initialization, since both init and teardown use
that flag to determine ownership of the workqueue. Clean regeneration
matched all 579 staged Wi-Fi files. Both published
Huawei platform Wi-Fi `disable_wdt_flag` parameters read 1 on the
verified EMUI 9 return boot. On the following ACK build
`e3f3e6473dcc719812f7120a61d3b7a01c68cb36`, the HI1103 platform
parameter read 1 with mode 0444, kernel taint was zero and wlan0
received gateway ping replies. Kernel taint remained zero after 720 seconds
screen-off and through the compressed-buffer score. The cooldown
recorded one successful suspend and five early aborts. The linear
control's 840-second cooldown added four suspends and one abort.
Across the two cooldowns SystemSuspend attributed all five wakes to
the SoC RTC and two of six aborts to `wifi_pm_wakelock`. The other
four abort reasons were generic. The handset returned to EMUI 9 on
boot `45013415-f4f7-4918-94ba-d284ba8addda` with both stock partition
hashes verified and 53% battery at 33 °C.
The kernel still emitted 84 Wi-Fi transmit-queue publication messages
in the 115 seconds from timed launch to collection. The unified
builder now places those messages and per-packet management tracing
behind `LYA_WIFI_PACKET_TRACE=1`. Rebuilding five affected translation
units with the qualified flags verified all ten checked diagnostic
strings absent by default and present in the opt-in objects. From
the linear run's launch through collection, 1,158 additional kernel
messages had the PCIe prefix, 990 the HI11XX prefix and 396 the
platform prefix. The kernel command line also enabled `initcall_debug`,
which initializes per-device PM timing output. Stock exposed
`initcall_debug=N`.

The benchmark launcher option `--quiet-runtime` stops the boot logger
and Perfetto services, disables trace recording and the kernel's
`trace_printk` argument packing, and selects warnings and errors on
the Wi-Fi transport. It also disables PM callback timing. These
controls affect the running boot. The launcher saves the readbacks
in its work directory. On unified build
`2918f46f30c4f0db1f90c56317b4269b33c947f2`, the device reported the
packet trace compiled out, returned gateway replies, and verified the
Wi-Fi warning levels, disabled trace formatting and disabled PM
timing. Boot `2ee1ce64-1c7b-4104-87f8-1e0fb2b6bd91` completed
43 suspend cycles during 25 minutes with the screen off and Wi-Fi
associated. At scored launch the battery was 26.2 °C and GPU 31 °C.
The previous Android 17 best started at 29.4 / 38 °C, so this run
cannot isolate the effect of quieting the driver.

| Standard Sling Shot Extreme GLES 3.1 | Android 17 | EMUI 9 |
| --- | ---: | ---: |
| Overall | 3,984 | 4,019 |
| Graphics | 4,299 | 4,205 |
| Physics | 3,170 | 3,480 |
| Graphics tests 1 / 2 (fps) | 28.70 / 13.86 | 26.49 / 13.96 |
| Physics sections 1 / 2 / 3 (fps) | 46.11 / 34.91 / 18.14 | 50.55 / 33.04 / 21.55 |

Both bundles verified GLES 3.1 and widths 2,560 / 2,560 / 1,280.
Android 17 verified the hardware upscaler at 1,080 × 2,340 and
effective density 640. The stock run started at 26.0 °C. All workloads
passed with the demo, boot logger, Perfetto and trace recording off.
Result SHA-256 `61840d282672bc32c9e91efb988f9d33ef702eefe36017bc9743c9d8c33afca6`.
Run `python3 scripts/compare_sling_shot_scores.py EMUI9.zip ANDROID17.zip`
to check the app version, workload settings, render widths, completion and
overall result against the two exports. Verify scanout and recorder state
from the corresponding handset captures.

A separate warm diagnostic started at 31.0 °C battery and 49 °C GPU.
KBase R52 exposed one front end, one tiler, two L2 slices and ten
shader cores. Hardware counter samples covered 97.7% of GT1 and
98.6% of GT2. They measured 600 and 558 million GPU-active cycles
per second, versus 709 and 716 in the separate 29 °C stock diagnostic.
Estimated active cycles per GT2 frame were 45.1 million on Android 17
and 52.9 million on stock. The active-cycle rate gives a lower bound
on the clock. The diagnostic did not produce a CPU profile.
The stock kernel and ramdisk verified on return boot
`1c944ac5-c9c8-4ff6-b127-749b13b5d3f8`. Evidence is in
`work/android-performance/mesa-26.3.1/kbase-window/retained-wifi-cold-m__e771i/`.

#### Boot logging and quiet runtime

The winning build's quiet-runtime readback showed that DRM trace recording,
`trace_printk`, PM callback timing, `initcall_debug`, and `ignore_loglevel`
were enabled before the helper disabled them. The driver also started at
more verbose Wi-Fi log levels. Both the ACK USB init action and the
early-filesystem action start `lya_ack_bootlog`. The service copies selected
Android log buffers into the kernel log. The helper applies after Android
boot completion, so the benchmark verifies quiet scoring only.

The signed kernel's quiet build initializes the HI1103 PCIe, global OAL,
per-component OAL and BFGX log thresholds to warnings. This applies the
winning trial's runtime settings before driver initialization. The Huawei
`oal_util.h` defaults to info in HarmonyOS 4
(`9c9665d913cb309197173f99ae909ce4099ddac3d9d224212b377788454c7276`)
and EMUI 9 (`9bdd8e77e8e6b312b00182bf9ac4077922cce82c0b1e1003b9752b5eaf35d39e`).
Four ARM64 objects verified the warning-level initializers in the quiet
profile and the info-level initializers in the diagnostic profile. Both
signed image archives set the fresh-userdata Perfetto default to off.
Check runtime tracing and recurring messages at boot, idle and resume on
the installed builds before measuring startup and benchmark performance.

#### Stock vsync timing at matched display resolution

On boot `9ca41927-f1dd-498f-8299-12c501c11327`, unified kernel
`1e93235d1a94c86f92ad4f083918e0238d47f86d`, SurfaceFlinger
reported 2,000,000 ns for the app and compositor in its normal, early
and GL-early modes. EMUI 9 used that same offset. The Android 17
trial kept the preceding run's linear buffers, two acquired app
buffers, overlapping display retirement and stock-style thermal
limits. Both Android 17 runs started at 26.2 °C battery and 31 °C
GPU after 25 minutes with the screen off. EMUI 9 started at 26.0 °C
battery. The display pipeline used 1,080 × 2,340 on both systems.
The handset's panel has 1,440 × 3,120 physical pixels.

| Standard Sling Shot Extreme GLES 3.1 | EMUI 9 | Android 17, 1 ms | Android 17, 2 ms |
| --- | ---: | ---: | ---: |
| Overall | 4,019 | 3,984 | **4,028** |
| Graphics | 4,205 | 4,299 | 4,293 |
| Physics | 3,480 | 3,170 | 3,313 |
| Graphics tests 1 / 2 (fps) | 26.49 / 13.96 | 28.70 / 13.86 | 28.65 / 13.84 |
| Physics sections 1 / 2 / 3 (fps) | 50.55 / 33.04 / 21.55 | 46.11 / 34.91 / 18.14 | 41.18 / 37.40 / 19.34 |

3DMark 2.5.4969 a1 completed both graphics tests and Physics, with
identical workload settings in both OS exports. The Android 17 result
screen and the export agree. Result ID
`35b76566-78ad-4450-ad98-e51b647b1620`, export SHA-256
`db625ed092d34876b955c372d346ac00f8605de6fe507bb944b7dfac05333bca`.
The launcher used `--quiet-runtime`. Perfetto, kernel and HWUI
profiling, and boot logging were off for scoring. The handset finished
at 31.2 °C battery temperature with Android thermal status 0.
The 9-point margin (0.22%) establishes a single-run win. Run-to-run
variation with this configuration has not been measured. After the trial,
the phone booted EMUI 9.1.0.358 with the reference kernel and ramdisk
hashes verified, battery at 50% and 30.0 °C.

Under `work/android-performance/mesa-26.3.1/`, the Android 9 export
is `zink-isolated/stock-demo-off-result.zip`. The winning trial is
in `kbase-window/stock-vsync-Nrl90viv/`. Its `launch.sh` records the
build options, `session.sh` applies the runtime settings, and
`compositor-setup.txt` and `linear-start.txt` contain their readbacks.
`linear-result.zip` and `linear-result.png` are the original export
and handset screenshot. Compare the two exports with
`scripts/compare_sling_shot_scores.py`.

#### Signed R18 graphics trials

The internal Vanilla and GApps `user/release-keys` trials package the
benchmark's Huawei R18 renderer and compatibility libraries in both ABIs.
Android's existing `mesa` EGL suffix selects the unified adapter in
`/vendor/${LIB}/egl`. The adapter loads the R18 renderer. Its private
EMUI 12 `libc_secshared` copy has a separate SONAME from TrustedCore's.
The trial vendor images use the standard SELinux GPU device and SP-HAL
file types. The first R18 trials used the paired camera system images.
The display trials re-sign each system image with the evaluated R18
display properties and preserve the matching vendor image, first-stage
init and build identity.

Run `python3 scripts/stage_ack_signed_r18.py --stage-product` to stage the
verified libraries for Soong. Select `LYA_ACK_GPU_BACKEND=kbase` for either
standard LYA `user` product before building its target files. This selects
the unified R18 adapter and its two-ABI dependencies. The system properties
select full HWUI updates, two acquired app buffers and 2 ms app and
compositor phase offsets. The R18 validation requires the LYA 4 KiB kernel.
The paired signed KBase boot enables overlapping display retirement with
the driver's existing scanout latch and bus-drain checks.

Soong's vendor LLNDK stub for `libnativewindow` carries unversioned symbols.
Only the Huawei renderer needs the build-time undefined-symbol allowance.
Signing checks that both real system libraries export the five required
`LIBNATIVEWINDOW` buffer symbols. The full ELF checks also passed on both
ABIs when run with the actual system implementation.

The packaged inputs loaded with `RTLD_NOW` under the signed Bionic
linkers for ARM32 and ARM64 in an isolated SP-HAL namespace on the
host. Both passed AVB verification and replayed from their compact
image deltas with identical SHA-256 digests. The guarded handoff
requires the Mali platform binding and `/dev/mali0`. The matched ACK
build selects the pinned R52 JM source with runtime PM and the guarded
720 MHz ceiling. The installer checks that the packaged kernel uses the
same GPU backend as its signed handoff. VINTF checks against reference
kernel `50d84aa5` cover the framework and vendor declarations. Kernel and
handset validation for the R18 pair are pending.

[Vanilla R18 display trial](../work/ack-fingerprint/release-integration/vanilla-r18-display-test/verified-package.json) ·
[GApps R18 display trial](../work/ack-fingerprint/release-integration/gapps-r18-display-test/verified-package.json)

#### Rooted-to-signed benchmark comparison

Use the retained 3DMark 2.5.4969 and PCMark 3.1.4119 APKs for both signed
products. The rooted references are `linear-result.zip` from the 4,028-point
run above and `work/android-performance/android17-rgbx490-pcmark-result.zip`
from the 9,591-point run. Export the complete results from the signed build.

```sh
python3 scripts/compare_sling_shot_scores.py --signed-user vanilla ROOT_3DMARK.zip VANILLA_3DMARK.zip
python3 scripts/compare_pcmark_scores.py --signed-user vanilla ROOT_PCMARK.zip VANILLA_PCMARK.zip
```

Use `--signed-user gapps` for the other product. Both tools check the app
version, workload settings, completion, run IDs and the build types reported
by the exports. The tools show the overall score and subscores. Capture the
live build ID, renderer, display mode, brightness, charge source, starting
battery and GPU temperatures, WebView version and diagnostic state alongside
each export. Match those conditions with a new rooted control if the saved
references differ. Repeat under the same conditions before judging score
variation.

#### EMUI 9 R16 renderer on ACK

The installed EMUI 9 arm64 renderer has SHA-256
`b345fc1c9d3bd36f9a784198e483315214e813ba5abc994c9ab9def853599fae`.
An isolated bundle paired it with the Android 17 linker, the API 28
vendor compatibility libraries, and stock native window and call-stack
libraries. On EMUI 9 it negotiated KBase 11.13, initialized EGL 1.4
and read back the expected magenta pixel from a 16 × 16 pbuffer.

The identical bundle on native ACK boot
`a3ed0328-b251-4dcd-8d71-953cc792e1cc`, kernel
`07ee2fbdbdb7867ee2c432059075d39f0edcb5ed`, initialized EGL 1.4.
Context creation failed with `EGL_BAD_ALLOC`. During that call R52
rejected eight executable allocations of 8,192 pages because the GPU
program-counter range was 4,096 pages. On the verified stock return
boot a separate trace observed R16 reserving 8,192 pages, committing
one, with zero extension and flags `0x2017`. The pixel test passed
again. A framework benchmark with R16 requires a renderer allocator
compatible with the 16 MiB executable range. Keep the R52 range check.
The loader bundle and stock measurements are in
`work/android-performance/mesa-26.3.1/kbase-window/schedutil-cadence-fcmtRZxM/stock-r16/`
and the native trial is in `work/user-android17-261202135902634972/`.

An isolated arm64 R16 copy reduced the allocator's executable reservation
and maximum single request to 16 MiB. On stock it requested 4,096 pages,
committed one and returned the expected pixel. The test binary's renderer
SHA-256 was `f7b8916c5f78f65651f5f0e3ad4c0829bc2a1d78faccdc19e3411f59641640c4`.
On native ACK boot `2a08cb9e-2013-4b59-879b-6cb239a8cff0`, kernel
`126698ae5f011f47c4df7b0a6c2ce21df7fa4f2c`, EGL initialized. R52 then
rejected a 48-byte job submission stride and the probe aborted before
pixel readback. The standalone modern and 11.16 write-value controls
passed.
The stock allocator observation and native results are under
`work/android-performance/mesa-26.3.1/kbase-window/r16-heap-8m6G4Bs3/`
and `work/user-android17-261202140922239204/`.

The EMUI 9 job record ends immediately after the 32-bit core requirements
at offset 44. R52 now accepts this 48-byte stride for API 11.13, clears
the superseded fields, and submits the job via its existing dispatcher.
On native ACK boot `8572086f-c3c0-4614-9cf5-a8f9bd7d268b`, kernel
`330ead6f650759b266565172114acc921182cb2f`, the 16 MiB R16 renderer
returned the expected magenta pixel. Both write-value controls passed
and EMUI 9 returned with verified kernel and ramdisk hashes. Reproduce
the arm64 userspace copy with `scripts/prepare_ack_r16_renderer.py`.
The hardware results are in `work/user-android17-261202142107793664/`.

Native ACK boot `c8470056-acb9-4975-bcd3-95a848c9aedd`, kernel
`cbc348416a6e1ac68f86f15a0228b2181dabc550`, ran the same GLES 3
integer fragment probe in the order R16, R18, R18, R16. The GPU supplier
selected 208 MHz. Every pass checked five pixels against the CPU
reference at each resolution. Mean wall time per frame includes
`glFinish` and excludes readback.

| Renderer | 1280 × 720, 32 frames | 640 × 360, 48 frames |
| --- | ---: | ---: |
| R16 first / last | 18.635 / 18.633 ms | 4.938 / 4.936 ms |
| R18 middle pair | 18.622 / 18.617 ms | 4.924 / 4.925 ms |

R16 showed no throughput advantage on this shader. Keep R18 as the
framework baseline. The GPU job probe, renderer outputs and stock return
verification are in `work/user-android17-261202142623434548/`. The
identical fragment executable and loader bundles are in
`work/android-performance/mesa-26.3.1/kbase-window/r16-atom-NryjyYdQ/`.

#### Shared ADC recovery

Battery thermometry on channel 10 and `system_h` on channel 7 share
the same HKADC transport. Before this change, the first unresolved
request latched both channels off for the rest of the boot. The
HarmonyOS 4 and EMUI 9 mailbox drivers both describe the receive
mailbox's Source state as part of the HiIPCV230 state machine. ACK
now waits for Destination when LPM3 owns Source. If a reply arrives
late, the existing owner drains it only after verifying the sender,
destination, header and pending channel. It discards the old sample
and verifies idle before starting another request. The fault tests
covered both channels, 102 transport cases, and 393,216 decoded words.
The newer `ipc_mailbox_dev.c` and older `hisi_mailbox_dev.c` SHA-256
values are `453010b8547f7a79324ff3d642fbc5f8a0c3e235b7e0b5c2bd1d39ffdaa61feb`
and `98af4c422eb6ad8cf2eea2a7190f07f3aeeb070d6310e23777fc25cc14f4c8c8`.

Android 17 boot `594aa696-b89a-4bb4-8e15-9a9be77d3599`, ACK
`6eeb749a9163b335d03c92da3672a71ae9c1b5ea`, repeated the quiet
standard benchmark with both allocator zones enabled. It scored
2,560 from 30.8 °C battery and 45 °C GPU. All three workloads
passed. Battery, USB and raw `system_h` remained valid after the
run, at 69%, 33.2 °C, USB online and 49.5 °C board temperature.
There was no logged ADC or battery sampling error. This was one
successful repeat. The original failing mailbox state was not
captured. The allocator remains disabled by default. The verified
EMUI 9 return boot `3aab80b6-18af-4bfe-a6d5-a3b0660f3298` reported
USB online and 69% battery at 32.0 °C. Both stock partition hashes
and the original benchmark preference were verified. Result bundle
SHA-256 `0a19ec662b517d641a509add46f4a851c540926b65e0c2b95f33f6694158ed8a`.
Evidence is in `work/android-performance/mesa-26.3.1/adc-recovery/`.

## USB charging and the warm comparison

On Android 17 boot `0145e2e9-1ed4-4b78-8383-8292542283b4`, ACK
`9fabe97d6f67b90fc712a7594ef127455789f455`, the existing Hi6523
`charge_behaviour` interface cleared the hardware charge-enable bit
while USB stayed online with the 470 mA input limit. Auto restored
the enable bit and 400 mA charge setting. Both runs used Mesa 26.3.1,
the guarded 720 MHz ceiling and 20 ms polling. Cooldown used a
temporary partial wakelock, released before each scored test.

Charge Inhibit scored **2,053**, with 1,986 graphics and 2,329
physics. The same-boot Auto control scored **2,121**, with 2,038
graphics and 2,472 physics. The GPU zone started at 46 °C in both.
Battery temperature went from 35.4 to 37.6 °C with charging
inhibited and from 35.2 to 37.3 °C in Auto. The Coul counter
measured net battery discharge in both test windows. Both runs
passed the three scored workloads with the demo, boot logging,
Perfetto, tracefs and GPU profiling off. Inhibit offered no score
gain in this pair. Auto and the original benchmark settings were
restored.

Result bundle SHA-256 values are
`90b3d1744fd727328d408d1505d9071ed402eabd9a74f069b8f8d90435bf7811`
and `6b6f323639c9d042c5d4052eedeb44774f05c1504aded27f2fdc3d702ab61e5a`.

The warm EMUI 9 reference on boot
`5f138704-42be-4d5f-941c-1de602aefe0b` and kernel
`ca2af5b7bcf5abfad4c633551c2e56d20d0793f2` scored **2,205** with
2,189 graphics and 2,263 physics. It ran the same three workloads,
with the demo off, on USB from 34.0 to 36.0 °C battery. Two brief
offscreen draws preceded the timed run to bring the stock GPU
closer to Android 17's 46 °C start. Stock went from 44 to 48 °C
GPU. Its governor and GPU limits stayed at the stock settings.
Result bundle SHA-256
`dec44a0c03c253e9b144ea666c2a63908092b773d2d65b6d2e27caf4606c6363`.

Android 17 Auto finished 84 points below this closer-temperature
stock reference. Stock reached 25.95 fps in the first graphics
test and 5.83 fps in the second, compared with Android 17's 14.43
and 6.40 fps. Stock's cold reference at 26.0 °C reached 26.49 and
13.96 fps. The warm comparison narrows the overall gap and shows
the first graphics test still has a substantial gap. The start
temperatures differ by 1.2 °C battery and 2 °C GPU. Stock demo,
brightness and timeout preferences were restored and both stock
boot partition hashes verified.
Raw evidence is under
`work/android-performance/mesa-26.3.1/charge-heat/`.

## Small indexed draws at the 490 MHz step

The offscreen GLES 3.1 probe updated a uniform and submitted 256
indexed quads per frame, finishing each of 120 frames before the next.
All 262,144 final-frame RGBA pixels matched, with checksum `83bbbdc5`.
On the EMUI 9 boot recorded above, direct draws took **3.32–3.87
ms/frame** at 34 °C GPU. On Android 17 boot
`878ab7c1-fbe7-4388-b69b-ce93f74dc6bc`, ACK
`6310bbf452cf6b131eb0ad6ef61b434b2cd12192`, Mesa 26.3.1 direct
draws took **1.77–1.84 ms/frame** at 46 °C GPU. Both governors reported
490 MHz and cooling state zero. The ACK hardware vote read 480 MHz.
The stock probe used the default vertex array. The corrected probe
bound a vertex array object as required for indirect submission and
used it in both Panfrost modes.

Panfrost took **2.82 ms/frame** with a static indirect command buffer
and identical pixels. Mesa implements indirect draws on this GPU
generation on the CPU. Requesting `mesa_glthread=true` created
zero Mesa GL workers. Mesa requires thread-safe unsynchronized buffer
mapping, a capability Panfrost leaves disabled. A separate 3DMark
replay with Panfrost performance messages enabled stalled before any
workload started and produced no result. Clearing the property and
restarting the app still showed a black screen on that boot. The
indirect path's contribution to 3DMark remains unmeasured.
The benchmark's `lib3dmark_arkan.so` contains the Sling Shot scene
identifier and imports direct and instanced draws, compute dispatch,
and transform feedback setup and execution. Its import table and
embedded entry-point names show no indirect draw calls. This static
inspection cannot establish which calls Graphics Test 1 executes.
Panfrost emits transform feedback as a compute job on Mali-G76,
which provides a separate path to measure.
Raw evidence is under
`work/android-performance/mesa-26.3.1/draw-thread/`.

## Transform feedback at the 490 MHz step

The same native GLES probe ran on EMUI 9 boot
`4a86ddee-34c1-4586-aaff-4e1dfa73cd90` with kernel
`ca2af5b7bcf5abfad4c633551c2e56d20d0793f2` and Android 17 boot
`b7746a6d-ab28-482c-8a7c-711e1d68c7eb` with ACK
`2ce18c64659aced2f53789f0b3632335c62cf679` and Mesa 26.3.1.
Each round made 16 dependent captures, alternating the input and
output buffers with rasterization disabled. Three runs per system
verified all 4,096 or 131,072 final output words.

| Vertices per capture | EMUI 9 round time | Android 17 round time | Output checksum |
| --- | ---: | ---: | --- |
| 1,024 | 0.799–2.624 ms | 0.227–0.243 ms | `db3a25c5` |
| 32,768 | 3.345–3.425 ms | 1.562–1.781 ms | `c0c99dc5` |

Stock started at 37 °C GPU and 33.0 °C battery. Android 17 started at
55–56 °C GPU and 35.1 °C battery. Both reported the nominal 490 MHz
step without sampled cooling. ACK's aggregate hardware vote read
480 MHz. The probe verifies the tested capture-only path, including
input/output ordering. Time spent in other transform feedback modes
during 3DMark is unknown.

A separate EMUI 9 diagnostic on boot
`7c60450d-7da3-48b6-85aa-0137a8b9f768` tested a temporary
490 MHz maximum with the stock governor and cooling active. The
limit read back correctly before launch, then returned to 720 MHz
during 3DMark. The 2,887 score and 26.90/9.23 fps characterize
the stock ceiling. The run started at 31.0 °C
battery and 46 °C GPU. All three samples inside timed Graphics
Test 1 showed a 720 MHz devfreq request, GPU temperatures of
60, 73 and 80 °C, and cooling state zero. Graphics Test 2 sampled
81 °C at cooling state one before falling to 277 MHz at state nine.
These are stock requests. The aggregate firmware vote was
unavailable through the stock interfaces checked.

The stock `soc_thermal` zone reported passive trips at 55 and
80 °C. ACK applies an independent GPU limit at 70 °C and reduced
the vote before then in prior diagnostic runs. This documents a
difference in thermal behavior during the timed workloads. The
scope of its effect on the score is still unresolved. The stock
GPU maximum, app preferences and display settings were verified
after the run. Result bundle SHA-256
`ba424cf21f31053acc9f6cbbc3b5e747687f11f4ed9252c5d26271da89d35b62`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/transform-feedback/`.

## Lower DDR floor comparison

On Android 17 boot `f9ebe28a-0d5d-4980-a52c-29cd6fb792dc`,
ACK build `5c786af2ee1189dde1266025d6f1a16402e62bd3` and Mesa
26.3.1, the 830 MHz DDR floor reached 2.133 GHz during the
32 MiB alternating-buffer copy and returned to 830 MHz at idle.
All 8,388,608 words matched at each floor. The original 2.133 GHz,
1.244 GHz and 830 MHz floors reached 16.90, 16.22 and 16.54 GB/s,
respectively, from 52–53 °C GPU and 33.6 °C battery. The
GPU vote was 480 MHz across the three copies with zero sampled
cooling.

The 830 MHz floor scored **2,224** in standard Sling Shot Extreme
OpenGL ES 3.1, with 2,125 graphics and 2,657 physics. The same-boot
1.244 GHz control, run second, scored **2,257**, with 2,144 graphics
and 2,770 physics. Graphics Test 1 ran at 14.43 and 14.45 fps,
respectively. Both runs started at 33.5 °C battery, ended at
35.6 °C, and completed all three scored workloads with the demo,
boot logging, Perfetto, tracefs and GPU profiling off.
The early rollback signal left the temporary DDR vote set. Explicit
restoration and readback recovered the original vote before the
control, and again after the control. The original app and display
settings and GPU polling interval were restored.

Result bundle SHA-256 values are
`b8e977c84e9ce2c463f7832eb8b3b99a880563d9e9d92d28068616464b3f7377`
and `ea11327ca5aca08af9aa3b8775369a593092dd1f26af0658c78390d352850560`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/ddr-floor-830/`.

## Mali counters during the graphics tests

On Android 17 boot `4349fd0c-071a-4dc7-8db8-f6a4350c8d6f`,
ACK build `a1e59d7c7a6f7dcc1824d4d07c4277c5d2604206` and Mesa
26.3.1, the Mali-G76 bank-zero hardware counters distinguished idle,
an exact-output compute copy and a native fragment probe. The initial
Java fragment smoke probe aborted and was replaced by the native one.
The benchmark replay used half-second device-wide counter intervals
and aligned them with the standard Sling Shot Extreme GLES 3.1 timed
markers. The retained graphics windows were 29.5 and 33.0 seconds.

| Counter | Graphics Test 1 | Graphics Test 2 |
| --- | ---: | ---: |
| Tiler active, share of active GPU cycles | 13.47% | 5.09% |
| Fragment active, share of active shader-core capacity | 68.89% | 87.05% |
| Non-fragment active, same denominator | 26.08% | 10.67% |
| Execution engine starvation, same denominator | 41.13% | 34.63% |
| External access, share of texture read beats | 46.61% | 34.18% |
| External read address stalled, share of L2 slice capacity | 6.48% | 2.42% |

Starvation counts cycles with work waiting and no instruction ready
to issue. It can overlap shader activity. GPU counters include
compositor work, and sampling requests a cache clean. The replay
completed all three workloads and produced a diagnostic score of
2,082 from 34.5 °C battery. Counter access was disabled and the
temporary binaries were removed. The app and display settings were
restored. The preceding quiet run scored 2,447.
Result bundle SHA-256
`06895716bdc531acfa5815aba589d5e6584220372b8f8b0b138d215ad9718a1f`.

The matching EMUI 9 diagnostic used KBase 11.13's 6,912-byte
Mali-G76 counter layout on boot `8f98b8fa-8923-48a4-908c-9820b4a5998f`
and stock kernel `ca2af5b7bcf5abfad4c633551c2e56d20d0793f2`.
The stock kernel configuration selects the primary counter bank.
Its native fragment smoke probe timed out after the reader collected
samples. The full replay completed all three workloads from
33.0 °C battery and 35 °C GPU, and scored 2,807. The stock governor,
clock limits, app and display preferences were verified after cleanup.

| Timed workload | Counter estimate | Android 17 | EMUI 9 |
| --- | --- | ---: | ---: |
| Graphics Test 1 | Active GPU cycles/s | 422 million | 703 million |
| Graphics Test 1 | Active GPU cycles/frame | 30.22 million | 25.65 million |
| Graphics Test 1 | External texture read beats/frame | 8.35 million | 8.43 million |
| Graphics Test 1 | Full-width load/store reads/frame | 22.71 million | 0.47 million |
| Graphics Test 1 | External load/store read beats/frame | 3.09 million | 3.84 million |
| Graphics Test 2 | Active GPU cycles/frame | 62.74 million | 51.94 million |
| Graphics Test 2 | Rasterized quads/frame | 18.67 million | 15.11 million |
| Graphics Test 2 | Tile unit write beats/frame | 6.19 million | 4.32 million |
| Graphics Test 2 | Full-width load/store reads/frame | 22.10 million | 0.48 million |
| Graphics Test 2 | External load/store read beats/frame | 2.77 million | 3.15 million |

Per-frame estimates use retained counter intervals and the reported
FPS. The Android 17 replay used about 18% more active cycles per frame
in Graphics Test 1, with similar external texture reads per frame.
Graphics Test 2 showed about 43% more tile unit writes per frame.
The load/store counters show many more full-width cache reads
without more external load/store traffic. They aggregate shader-core
activity, so they cannot identify the responsible shader or buffer.
The replays started at different temperatures and the readers use
different kernel interfaces. The active cycle rate combines time
spent active with frequency. The stock result bundle SHA-256 is
`b2717f14db458a8ee0693525e2b2d714111a5306b83b4a12cbfa511938bffe70`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/sling-shot-counters/`.

In the retained Graphics Test 2 counter windows, Android 17
processed about 140,528 `FRAG_PTILES` per reported frame against
113,840 on EMUI 9. `BEATS_WR_TIB` per processed tile was 44.06
versus 37.98. `FRAG_TRANS_ELIM` per 100 processed tiles was 0.65
versus 1.32. The replay shows differences in both processed tile
count and write traffic per tile.

## Pending framebuffer stores

The [Panfrost invalidation patch](../patches/mesa-android/0004-panfrost-discard-from-pending-writer.patch)
uses the resource's pending writer when deciding which attachment
store to discard. The previous callback looked up the current draw
framebuffer, which could miss the pending writer or create a batch
that submitted it. The patch retains the existing resolve-mask and
attachment matching rules. It built for both Android ABIs and passed
ELF dependency verification.

On Android 17 boot `6f3d10bc-a131-41e5-8289-46534394a642`,
ACK build `909e028c2fa85b189420ffda4d4a1b2e6d5de06f`, the integrated
candidate was compared with the original Mesa 26.3.1 library in a
private mount namespace. Each case rendered 256 frames into two
framebuffers with three patterned 1024 × 1024 color attachments.
The discard case invalidated the first attachment through the read
framebuffer while the other framebuffer was bound for drawing.
Readback matched all 3,145,728 checked pixels per case, including
the untouched sibling, the other framebuffer and the rewritten
attachment. The aggregate GPU vote read 480 MHz at each endpoint,
with cooling inactive and starting GPU temperatures of 51–56 °C.

Keeping all attachments took about 727,000 tile write beats per
frame on both builds. With invalidation, the original took about
728,000 and the candidate took about 494,000, a 32% reduction.
External write beats fell by a similar amount. Counter access and
GPU vote limits were restored before the scored run.

The integrated quiet run scored **2,210** from 32.8 °C battery, with
2,113 graphics and 2,634 physics. Graphics Test 1 and 2 ran at 14.41
and 6.74 fps. All three standard workloads passed with the demo,
boot logging, Perfetto, tracefs and GPU counters disabled.

A separate counter replay from 34.7 °C battery recorded 5.79 million
tile write beats per frame in Graphics Test 1 and 6.17 million in
Graphics Test 2. The original Panfrost replay from 34.5 °C recorded
5.81 and 6.19 million. The differences were below 0.5%, so the
cross-framebuffer store reduction in the probe left the benchmark's
tile-write gap substantially intact. The app and display settings,
GPU polling interval and counter access were restored.

The quiet and diagnostic result bundle SHA-256 values are
`c1d9eea7691c809d0cb2834cb0f953e939dfb1d4d01694e6f49c421a2bfc9aaf`
and `a3286bdce9bdcde977a281bb4c3dbe833f05c73e55a14b951a017701acf65661`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/attachment-discard/`.

### Framebuffer traffic in Graphics Test 2

An opt-in Mesa diagnostic on ACK boot
`09efe46f-cef9-4890-84f8-b6db726347ee`, build
`676b01636f3707e1bdc50d97539d373a01dd83c9`, classified framebuffer
descriptors across 32.611 of the 33.213 timed seconds. All 3,808
sampled fragment batches had full draw extents and tiles of at least
16 × 16 pixels. All 476 depth/stencil preloads covered the full
framebuffer. The blitter received 952 full-destination color blits.
The submitted descriptors accounted for 11.74 GB of logical color
preloads and 33.67 GB of logical color stores, 87.0% of those stores
to AFBC targets. The estimates use the draw extents and attachment
formats. They precede compression and hardware transaction elimination.
The diagnostic result is excluded from the score comparison.

The matching RGBA8 offscreen probe passed 64 exact pixels across two
successive coherent draws on each driver. Android 17 exposed
`GL_EXT_shader_framebuffer_fetch` and EMUI 9 exposed
`GL_ARM_shader_framebuffer_fetch`. The EMUI 9 probe also verified the
ARM per-sample switch and the MRT capability query on boot
`f93d22b6-b7d9-4102-ae67-b447ae00fdd2`. Sling Shot's library
contains the ARM extension name, and four captured fragment sources
contain a guarded `gl_LastFragColorARM` path with that branch disabled
on Android 17. The shader compiler inserts the ARM directive only when
its own feature 4 is enabled and the source contains both the encoded
color define and the fetch built-in. In a separate offscreen ES 3.1
context on stock boot `c2c82e20-39a2-47fe-9634-8c50816cd113`, the engine's
feature query returned false with the optional features all enabled or
all disabled and all four combinations of constructor mode flags. The
stock driver advertised the extension in the same context. The probe
used the identical ARM64 engine library from both installed APK sets.
Its SHA-256 is `7de74347dab1309d8fd2c773904af651598ff3c089a1ddb518de485571f302cc`.
The probe and disassembly are under
`work/android-performance/mesa-26.3.1/arm-color-fetch/`.
[ARM specification](https://registry.khronos.org/OpenGL/extensions/ARM/ARM_shader_framebuffer_fetch.txt) ·
[EXT specification](https://registry.khronos.org/OpenGL/extensions/EXT/EXT_shader_framebuffer_fetch.txt)

The diagnostic patch, scoped logs, probe and bundle are under
`work/android-performance/mesa-26.3.1/fb-traffic/`. Result bundle
SHA-256 `9fe90ab18d419c26a10301f32940ddbd4fd8f8463d49349f422527ca0adfd0b0`.

An opt-in preload candidate marks a complete single-sample color
blit at the first draw of a render batch. Submission checks actual
damage-clipped coverage before dropping the old destination preload.
Imported buffers, aliased storage, partial rectangles and destination
blending retain the existing path. Both Android ABIs built and
matched the prepared driver's ELF dependencies. The offscreen fixture
matched all 262,144 pixels in each of four cases on both operating
systems, including partial copies and a write after a full blit. On
Android 17 boot `e7d4c56d-d9af-413d-9d4a-33d86d89f0c6` with ACK build
`7dde0228c302927e7130b1140108d337fc9a8ead`, the median for 160 blits was
22.11 ms with the flag off and 22.75 ms with it on, across four trials
per mode at a sampled 480 MHz GPU vote with cooling inactive. The ranges
overlapped. In a separate instrumented probe, the submitted descriptors
omitted all 96 MiB of logical destination loads over 96 consecutive
full blits. The resolved AFBC color store volume was unchanged.
[Experimental preload patch](../patches/mesa-android/experimental/panfrost-skip-preload-before-complete-color-blit.patch)

The paired standard Sling Shot Extreme GLES 3.1 runs used the same
boot-staged driver, compact fragment scheduling, a guarded 720 MHz
ceiling and 20 ms polling. The demo, boot logging, Perfetto, tracefs
and GPU profiling were off. TrustedCore firmware logging was
unregistered before and after each run.

| Blit preload elimination | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| On | 32.8 / 45 °C | **2,490** | 2,401 | 2,861 | 16.47 | 7.64 |
| Off | 32.9 / 44 °C | 2,388 | 2,326 | 2,632 | 16.31 | 7.33 |

All three scored workloads passed. The candidate ran first. Graphics
Test 2 gained 4.2% and the Graphics score gained 3.2%. Physics also
varied by 8.7%. The offscreen trial showed overlapping timings. Keep the
candidate opt-in. The result bundle SHA-256 values are
`b5e17e9dfa9770197a66d3232a1976b36ca9bf2881e93ea6bf35bf314cf14b6e`
and `4fe0528f08f04a94bea4a84757565f3e3ebc992419167eebc45d2609d69285cf`.
The trial restored app, display and polling settings and verified the
EMUI 9 kernel and ramdisk after the return boot.
Raw evidence is under
`work/android-performance/mesa-26.3.1/full-blit-preload/`.

### Downscale passes in the benchmark

On ACK boot `fbf8ac81-6b39-41dd-86f5-502fcf358a01`, build
`6b3d96a9cd1821ebe0630424b7d760a10b03b077`, a diagnostic replay
counted submitted preloads with full-blit elimination enabled. In
32.064 of the 33.133 timed Graphics Test 2 seconds, 896 full color
blits skipped 1.113 GB of logical destination reads. The other
submitted color loads accounted for 9.938 GB. The skipped bytes were
10.1% of the combined total before compression and cache effects.

Each of the 28 sampled copy sequences of Graphics Test 2 used four
single-sample, linear-filtered AFBC RGB10A2 blits. The sizes were
2560×1440, 1280×720, 640×360, 320×180 and 240×135 in order. Each
sampled destination matched a one-draw fragment pass with its
preload omitted. These copies accounted for four of the 16 fragment
passes per sampled frame. The captured part of Graphics Test 1 used the same
four downscales and omitted 1.540 GB over 20.398 of 29.629 timed
seconds. Four serial passes still write and read intermediate
surfaces. A fused implementation must preserve the format conversion
at each intermediate level and any later reads of those levels.

The PID-filtered stream captured the app UI process. Retained log
snapshots supplied the workload records. The package UID filter was
verified to include the UI and both workload processes still present
in the log. The diagnostic result is excluded from score comparisons.
Its SHA-256 is `77715df3ed08da0d84307d89cc7cf5839aa20e3437de22e1c7e1d60f19208277`.
The trial restored the app and display settings and verified the
EMUI 9 kernel and ramdisk after the return boot.
The driver patch, result bundle and raw evidence are under
`work/android-performance/mesa-26.3.1/render-pass-profile/`.

An offscreen GLES 3.1 probe reproduced the four downscale sizes on ACK
boot `a824d0c6-1272-4f8e-90ca-c481305252a0`, build
`1c4e6bc581d30ce242d10bca1db1432f52a0f742`, with the same Mesa stack.
It fused the first three 2× downscales in one compute dispatch,
stored all intermediate levels and kept the final 4:3 blit. The
packed-integer prototype cut the median from 1.737 to 1.263 ms per
chain, but changed pixels in both randomized inputs. Half-step ties
in the existing blit follow floating-point interpolation before
fixed-point rounding. A fused prototype that reproduced that rounding
matched all 6,210,000 checked pixels across five cases and all four
levels. Its median was 2.086 ms per chain, 20.1% slower than four
blits. Each median used four interleaved samples of 24 chains. The
GPU voted at 480 MHz at both endpoints with cooling inactive.
The probe did not change the driver or produce a 3DMark score.
Source and raw results are under
`work/android-performance/mesa-26.3.1/downscale-chain/`.

### Fullscreen triangle color loads

The retained render-pass trace attributes 829.4 MB of the 1.242 GB
of sampled Graphics Test 2 color preloads to single-draw passes
without a depth attachment or destination reads. Graphics Test 1
has 1.199 GB of 1.775 GB in that class. These are upper bounds for
the sampled passes. The trace did not record complete pixel coverage.

An opt-in Panfrost experiment proves coverage for a direct, three-vertex
oversized triangle and finds color stores present on every shader exit.
It checks viewport, scissor, rasterization, coverage, blending and
attachment state before omitting old color. Both Android ABIs built and
passed ELF dependency verification.
[Fullscreen triangle preload patch](../patches/mesa-android/experimental/panfrost-skip-preload-before-fullscreen-triangle.patch)

The native probe on ACK boot `b2cc3b21-ace2-4b4d-9604-3c88cbd05475`,
build `22175d59eb9fa6ab0bcd971be643bf970748bfbc`, bound the candidate
in a private mount namespace. It matched 49,152 expected pixels,
including partial coverage, culling, discard, blending, depth rejection
and a later draw blending with the overwritten color. The diagnostic
confirmed four omitted attachment loads. In eight warmed timing
samples per mode, the median for a series of three solid-color
fullscreen passes was 1.049 ms with preloads and 1.025 ms without
them. Logging was off during timing and the sampled vote stayed at
480 MHz with cooling inactive.

The boot-staged build on ACK boot
`d7827ccc-7b84-44be-b0e3-e6a54ce1ef2d` and kernel
`d212567a14addf5a26d1fcf5dbf5667e92ec9a1a` matched 98,304 expected
pixels per mode across RGBA8 and RGB10A2. The probe counted four
omitted loads in each format, including both targets of a two-target
draw and the initial overwrite before a later additive blend.

The quiet same-boot pair used compact fragment scheduling, full-blit
preload elimination, a guarded 720 MHz ceiling and 20 ms devfreq
polling. The demo, boot logging, Perfetto, tracefs, GPU profiling and
fullscreen preload logging were off. TrustedCore logging was
unregistered. All three scored workloads passed.

| Fullscreen preload elimination | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | --- | --- | --- | --- | --- | --- |
| On | 32.7 / 46 °C | 2,433 | 2,377 | 2,650 | 16.49 | 7.53 |
| Off | 32.6 / 43 °C | 2,451 | 2,400 | 2,649 | 16.44 | 7.64 |

The candidate ran first from a 3 °C warmer GPU. This pair showed no
score gain, so the change stays opt-in. The result bundle SHA-256 values
are `70c788115f89f9d0dff4ceaba229b6d2f5df13c233a9b2c088cce5e02abb087c`
and `55361e92997ab923280c93d4f08ac17d8d083ec92c6f6bbdf3a42dd910b222bf`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/fullscreen-preload/`.

## Panfrost batch flushing

The existing flush routine can allocate empty compute and render
batches. Two variants either drained pending batches without
allocating new ones or returned early when no batches were active.
Both built for both Android ABIs and passed the ELF ABI and
dependency checks.

On Android 17 boot `11463da3-92c8-4f8a-8d9c-bfa1e26e5207` with
ACK build `3c366028dbbbf5c53a334c15534ba31f4e3270aa`, both variants
cut the mean empty image barrier from 27–28 µs to under 0.1 µs.
The warmed graphics and compute probe checked 196,608 pixels per case
with exact matches. At a sampled 480 MHz GPU vote with cooling
inactive, draining pending batches increased mixed frame time by
about 7–8%. The empty-only variant increased it by about 20% in its
own paired comparison. Each comparison used private mount namespaces
and tested baseline, candidate, candidate, baseline.

The integrated drain variant scored **2,194** from 33.4 °C battery
with the demo, boot logging, Perfetto, tracing and GPU counters off.
All three standard workloads passed. Graphics scored 2,096 and
physics scored 2,625, with 14.35 and 6.68 fps in the two graphics tests.
The empty-only variant was tested in the offscreen probe. The slower
mixed workloads ruled out both variants for the benchmark build.
The result bundle SHA-256 is
`4911d323372b0f2c6b6b52681f77eff36d74f75fb5e842c93ddf57bb7f9858c4`.
Raw evidence and the experimental sources are under
`work/android-performance/mesa-26.3.1/flush-pending/`.

## Depth loads during Sling Shot

A Mesa diagnostic counted depth loads at render-batch submission without
changing rendering. It classified a load as avoidable only when every
enabled depth test was unconditional, no draw wrote depth, and the final
descriptor needed neither a depth store nor a shared stencil load.

The demo-off replay on Android 17 boot
`db45aaf2-5443-4097-a073-218ebb26f49a`, ACK build
`e368dce6f555c4d1fb101741fa2884505f05b0d3`, completed all three
workloads. Graphics Test 1 loaded depth in 870 of 6,528 sampled
fragment batches. Graphics Test 2 did so in 432 of 3,456.
Neither test had an avoidable load by that definition. The intervals
between the first and last samples covered 98.8% and 97.9% of the
respective timed graphics workloads. Physics also had zero avoidable
loads out of 480 depth loads across 1,920 sampled batches. These
results ruled out this shortcut for the dominant render passes.

The temporary accounting was enabled for the replay and its
2,215 score is excluded from the comparison. The bundle SHA-256 is
`a4d5f55005b1ec41b69d6716029c7eb56798c8663610105822cc815654c8d6e4`.
Raw evidence and the diagnostic source are under
`work/android-performance/mesa-26.3.1/depth-preloads/`.

## Alpha overdraw

The Mesa 26.3.1 alpha-overdraw predicate checked blend properties on
bound targets with color writes disabled. The candidate tests active
targets and requires their blend state to support the corresponding
alpha-zero or alpha-one shortcut. Both Android ABIs built and passed
ELF dependency verification.

On Android 17 boot `fbf69b6d-24be-42e4-99b0-9959ed386262`, ACK
`817c8f5a4a82d8cf3e9fd5c902de0f57d6c87d0f`, the ARM64 candidate ran
in a private mount namespace. Each baseline and candidate case
matched all 5,242,880 checked pixels with a 480 MHz aggregate vote,
52–54 °C GPU temperature and cooling inactive. At 24 fullscreen
layers per frame, baseline blending took 1.645–1.690 ms and the
candidate took 1.660–1.693 ms. Opaque timings and timings with a
zero color mask on the second target also overlapped. The build
used for scored runs keeps the original predicate. Raw evidence
is under `work/android-performance/mesa-26.3.1/alpha-overdraw/`.

## Compiled Sling Shot shaders

The demo-off diagnostic replay on Android 17 boot
`585f2f99-618d-4699-8aca-662b0d6db8cc`, ACK build
`c75fd2f6d504603a0267f8a6effe7910a1e1f345`, used Mesa's GLSL and
Bifrost dumps. Four snapshots retained 153 unique sources and 109
distinct compiled binaries across all three completed workloads.
Modification times associate compilation with workload intervals.
Runtime draw frequency requires a separate measurement.

Graphics Test 1 produced 34 fragment variants with no backward
transfers. Graphics Test 2 produced 35, including eight with
backward transfers. Mesa's host compiler reproduced the largest
Graphics Test 2 fragment binary byte for byte. It used 52 work
registers with no spills and selected half thread occupancy on
the G76. Disabling pressure scheduling raised usage to 58
registers. Counting the pinned branch inputs in the pressure
scheduler generated the same 52-register binary.

The replay score of 2,098 is diagnostic. Its bundle SHA-256 is
`f9ea9ba3c952e7de70bcc168544024179e56d58ea6c23596bb510836acc79c1e`.
The shader dumps and compiler checks are retained locally under
`work/android-performance/mesa-26.3.1/sling-shot-shaders/`.
Temporary shader properties and files were cleared from the phone.

## Submitted fragment variants

A separate replay on Android 17 boot
`eeac44b2-bf16-400a-89c7-a554e868070f`, ACK build
`387c4fe08345e99143f30acc502813d77e21f161`, counted direct draws that
required a fragment shader. Binary CRC and length matched all
counted draws to the captured inventory. The counter reports the
32- or 64-register allocation tier. Its summed clip area describes
the viewport and scissor footprint before rasterization and depth
rejection. Shader time and actual coverage require GPU measurements.

| Timed workload | Covered interval | Draws | Half-occupancy draws |
| --- | ---: | ---: | ---: |
| Graphics Test 1 | 26.60 of 29.58 s | 45,440 | 0 |
| Graphics Test 2 | 30.25 of 33.21 s | 17,664 | 5,775 |
| Physics | 18.58 of 21.48 s | 25,472 | 0 |

One 5,344-byte Graphics Test 2 binary accounted for 5,183 draws,
or 90% of the half-occupancy draws. The 6,656-byte variant from
the compile inventory had zero draws in the measured interval.
The host compiler reproduced all eight Graphics Test 2 variants
with backward transfers. Restricting if-conversion lowered the
5,344-byte variant from 50 to 42 used registers. Both limits tested
kept all eight variants in their original occupancy tiers and
increased code size. The scored build retains the original policy.

The temporary counter keeps the Gallium base context at offset zero,
enforced by a compile-time assertion. The corrected build counted
all 128 host smoke draws and passed the handset's 5,242,880-pixel
smoke test. The logging replay scored 2,098 and is excluded from
the comparison. Its result bundle SHA-256 is
`e4ab2502e1c10f778f065948ecedd9c15044c13e9d96a695e1906617242a4b2d`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/fragment-usage/`.

The host compiler reproduced the three most frequently submitted
Graphics Test 1 binaries byte for byte, representing 32,134 of the
45,440 counted draws. It also reproduced the dominant half-occupancy
Graphics Test 2 binary. Fusing float compares with single-use selects
left the three Graphics Test 1 variants' register counts, sizes and
estimated instruction costs unchanged. The Graphics Test 2 variant
grew by 64 bytes.

A separate host-only compile allowed direct reads from application
uniform buffers to use Bifrost fast uniforms. All 18, 7 and 3
load/store instructions disappeared from the three Graphics Test 1
variants, respectively, and all 36 disappeared from the Graphics
Test 2 variant. That Graphics Test 2 binary fell from 5,344 to
4,688 bytes and from 50 to 40 work registers, preserving the
half-occupancy tier. Panfrost currently fills fast uniform slots
from CPU-backed data. Application buffers can be written by the
GPU, so a runtime implementation needs ordered GPU-side staging
with correct buffer ranges. The compiler experiment was kept on
the host. It did not measure execution time or score. Evidence is
under `work/android-performance/mesa-26.3.1/gt1-fcmp-mux/` and
`work/android-performance/mesa-26.3.1/gt1-ubo-host/`.

A host replay reproduced the 5,344-byte Graphics Test 2 binary byte
for byte. Combining fast uniforms with restricted if-conversion used
35 registers and zero spills. The Mali-G76 needs the 32-register
allocation tier for full occupancy. Sweeping the preliminary SSA
register budget from 30 to 40 with both scheduler tie orders found a
30-register allocation with three scratch stores and three loads.
The scratch values were two conditional lighting channels and the
coverage input used by the final alpha test. A useful device
comparison needs to time that scratch trade-off against the
35-register variant with identical rendered pixels. The compiler
inputs, binaries and sweep are under
`work/android-performance/mesa-26.3.1/gt2-occupancy/`.

The [runtime prototype](../patches/mesa-android/experimental/bifrost-gather-fragment-uniforms.patch)
uses a Bifrost compute job to gather the selected words into fast
uniforms, with a dependency in the render job chain. An isolated
driver comparison on Android 17 boot
`c17febe1-cfe7-46aa-98ec-fba4e2d896e3`, ACK build
`835816146b0e7549e28882b0be87e2948ac5b6ac`, matched all 4,096
readback pixels after CPU updates, buffer-range changes and a
GPU write followed by a uniform barrier.

At a recorded 480 MHz hardware vote, the median time for 240
512 × 512 blended draws fell from 67.9 to 27.6 ms with stable
bindings and from 68.8 to 28.5 ms with alternating buffer ranges.
At 32 × 32 with alternating ranges, the median rose from 5.37 to
11.89 ms. At the reported 128 MHz cooling step, the large-draw
speedup also held. The small-draw overhead makes the amount of
fragment work important for this approach.

Both drivers completed all three scored workloads in standard
Sling Shot Extreme GLES 3.1 with the demo, GPU profiling, Perfetto,
ftrace and boot logging disabled. Both ran on USB with a 720 MHz
ceiling and 20 ms polling.

| Same-boot trial | Start battery / GPU | Score | GT1 fps | GT2 fps |
| --- | --- | ---: | ---: | ---: |
| Uniform-staging file bind | 31.8 / 43 °C | 2,344 | 15.29 | 7.15 |
| Base driver | 31.6 / 42 °C | 2,352 | 15.31 | 7.22 |

The app's mapped file in the bind trial was the base driver. Its
device and inode were the same as the mapping inherited from zygote.
The file visible by path in the app's mount namespace was the
experimental library. The probe launched directly from the shell
verified the experimental driver independently. The bind and control
bundle SHA-256 values are
`6b0104f8e45b3d6f16c6c916f9d96e42bf9c5621ae4a941cfb6c0cfeb6b1036f`
and `08f2a8911c81ef79c285d7ee196e615d9fd6393dfcff48965d05ec94a6064172`.
The prototype test and raw evidence are under
`work/android-performance/mesa-26.3.1/gt1-ubo-gpu/`.

The [batched variant](../patches/mesa-android/experimental/bifrost-batch-fragment-uniforms.patch)
builds on the gather patch. It shares a bounded table across draws
and keeps per-draw staging for buffers with a preceding writer in
the render batch. On Android 17 boot
`92dfeba8-4d7a-434b-9f91-b87820422149`, ACK build
`4befe8039819f1d90ade1cf9f4e2c61c8a3561e1`, all three drivers
matched 9,216 checked pixels per case, including 80 disjoint draws
with changing buffer ranges and distinct expected colors.

At the recorded 480 MHz hardware vote, six measurements per driver
and mode gave these medians for 240 blended draws.

| Draw size and uniform bindings | Base | Per-draw gather | Batched gather |
| --- | ---: | ---: | ---: |
| 512 × 512, stable | 67.96 ms | 28.40 ms | 28.47 ms |
| 512 × 512, alternating | 68.85 ms | 29.45 ms | 29.24 ms |
| 32 × 32, alternating | 5.70 ms | 5.06 ms | 4.75 ms |

The previous small-draw regression did not reproduce on this boot.
The batched variant kept the large-draw speedup and cut the small
mode's median by another 6% compared with per-draw gathering.

A 3DMark run with the batched driver visible by file bind scored
**2,151** from 32.1 °C battery and 48 °C GPU. All three scored
workloads passed with the demo and optional recording off. The
run verified the driver path and hash. The mapped device and
inode were unrecorded, so the score cannot be attributed to the
batched driver. The result bundle SHA-256 is
`24f9d1666299f2a11309e15a9b55dc4a8fa741c408b0bb29675bb690816c6e1f`.
Raw evidence is under
`work/android-performance/mesa-26.3.1/gt1-ubo-batch/`.

The EMUI 9 Mali r16 driver on verified stock boot
`737ffd4a-75a7-42dc-a76a-533a6d365d6d` exported and reloaded
program binaries for the GLSL pairs that reproduce the 2,816-byte
Graphics Test 1 and 5,344-byte Graphics Test 2 Panfrost variants.
The host copies match the device SHA-256 digests. The stock
fragment sections contain distinct render and preparation binaries.

| GLSL pair | Panfrost render UBO loads | Stock render UBO loads | Stock preparation UBO loads / stores |
| --- | ---: | ---: | ---: |
| Graphics Test 1 | 18 | 0 in both render variants | 19 / 28 |
| Graphics Test 2 | 36 | 0 | 32 / 43 |

The render binaries execute the blend instructions and read fast
uniforms. The separate preparation binaries load application UBOs
and issue stores of several widths, including 96 and 128 bits.
This confirms where the stock compiler puts the loads for these shader
pairs. The exports do not identify which render variant ran in the
benchmark or how often preparation was dispatched. The exported
programs, extracted Bifrost binaries and instruction counts are in
`work/android-performance/mesa-26.3.1/gt1-ubo-batch/`.

The [paired-copy variant](../patches/mesa-android/experimental/bifrost-vector-fragment-uniform-copies.patch)
builds on batched staging. It combines adjacent values only when
both source and destination are eight-byte aligned. The host
compiler reproduced the two captured base fragment binaries. Their
push layouts allowed 65 scalar copies to become 39 entries in
Graphics Test 1 and 85 to become 55 in Graphics Test 2. The Android
compute kernel disassembly contains 64-bit loads and stores.

On Android 17 boot `822e59a4-c19c-4c6a-a138-075bb54b2ac0`, ACK
build `b8ddc2b9c3e5c137380d605b2c66b1f082932c32`, the base, scalar
and paired-copy drivers matched all 9,216 checked pixels per case.
At the recorded 480 MHz GPU vote, the medians of six elapsed GPU
timer measurements for the scalar and paired-copy variants were
26.71 and 26.80 ms for 240 large draws with stable bindings, 27.04
and 26.98 ms with alternating ranges, and 2.91 and 2.82 ms for
32 × 32 draws with alternating ranges. The wall-clock medians
without timer queries were within 0.11 ms across the two variants.

The app mapping audit on this boot reproduced the discrepancy.
`/proc/PID/root/vendor/lib64/libgallium_dri.so` showed the candidate
SHA-256 and device/inode `07:02/164157`. The app's executable mapping
and zygote64 both used the base file at `07:01/499`. The vector-path
counter replay cannot establish the effect of vector staging. App-level
trials require both ABIs staged before zygote starts and the mapped
device/inode matched against the hashed candidate file. Use
[`check_ack_graphics_mapping.py`](../scripts/check_ack_graphics_mapping.py)
for that check. The mapping audit and isolated measurements are in
`work/android-performance/mesa-26.3.1/gt1-ubo-vector/`.

The boot-staged paired-copy driver scored **2,188** on Android 17
boot `4991ef7d-c22b-4511-ad56-4e24a9656624`, ACK build
`c57e130e4e405e7b9023ae82e24f7f135000e71a`. Both zygotes and
3DMark mapped the verified driver. The app mapping matched again
after the run. Graphics Test 1 ran at 14.85 fps, Graphics Test 2 at
6.57 fps, and physics scored 2,587. All workloads passed with the
demo, counter interface, GPU profiling, Perfetto, ftrace and
boot logging off. The battery and GPU started at 33.9 and 50 °C.
The best Android 17 run started at 29.9 °C battery, so these runs cannot
isolate the driver change. The quiet result bundle SHA-256 is
`57dd7e19c1256955ae54cc75c035a3326d4ba0a9aeb4f285a9aeca24e7f31598`.
Evidence is in `work/android-performance/mesa-26.3.1/gt1-ubo-vector/cold/`.

The [per-context staging switch](../patches/mesa-android/experimental/bifrost-select-fragment-uniform-staging.patch)
builds on the paired-copy variant. A newly created Bifrost context
reads the setting once and includes it in the fragment shader cache
key. With staging off, the host replay reproduced the four captured
Panfrost fragment binaries byte for byte. With staging on, the
same four inputs compiled without uniform-buffer loads. This makes
it possible to compare the two policies with one mapped driver and
one Android boot.

On boot `cbc63bd9-a6c2-40ba-b6e4-6cbb84563bf9`, ACK build
`5c5541ff010c255fd437963658a0eeacffc1924c`, 3DMark reported each
policy at context startup. Verification logging was cleared before
the timed tests. Both runs mapped the same driver before and after,
completed all three workloads, and ran with the demo, counters, GPU
profiling, Perfetto, ftrace and boot logging off.

| Fragment uniform staging | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Off | 33.1 / 45 °C | 2,269 | 2,181 | 2,642 | 15.24 | 6.88 |
| On | 33.3 / 44 °C | 2,324 | 2,254 | 2,605 | 15.98 | 7.07 |

This pair measured a 2.4% overall gain and a 3.3% graphics gain.
It used one run per policy, with staging second. The benchmark
bundles and mode evidence are in
`work/android-performance/mesa-26.3.1/gt1-ubo-toggle/`. The bundle
SHA-256 values are
`fb729861c96fd045e9a379cbe336a4d97433703ec79ff2a70af4ec21d39d00fa`
and `6e3d9c0823d02870727b24b2d315732820082236037eb47828712668b90b6743`.

## Bifrost fragment occupancy trial

The [occupancy patch](../patches/mesa-android/experimental/bifrost-test-fragment-occupancy.patch)
follows the per-context uniform staging patch. Its optional restricted
if-conversion and register allocation settings are included in the
fragment shader cache key. The 33-register preliminary budget applies
to Bifrost fragment shaders with estimated demand of 34 registers.
The ARM and AArch64 candidates use the same policy. The host replay
reproduced the 35- and 30-register fragment binaries byte for byte.

On Android 17 boot `ef2c6d1b-6898-4cc3-a69d-1064fbeb63f8`, ACK build
`a4c3ae074d700e59910cd6e0d8325433df08789e`, both zygotes and 3DMark
mapped the staged driver. Both runs held uniform staging and restricted
if-conversion on, used the guarded 720 MHz ceiling with 20 ms polling,
and completed all three scored workloads. The demo, GPU counters,
profiling, Perfetto, ftrace and the boot log collector were off.

| Full occupancy policy | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| On | 31.6 / 44 °C | **2,480** | 2,391 | 2,852 | 16.44 | 7.60 |
| Off | 32.2 / 43 °C | 2,412 | 2,345 | 2,680 | 16.49 | 7.38 |

Graphics Test 2 improved by 3.0% in this pair. Starting temperatures
differed by 0.6 °C at the battery and 1 °C at the GPU. The result
was the Android 17 best at the time, against a stock target of 4,019.

A separate GLES replay of the captured shader rendered two
256 × 256 blended attachments. Both policies matched all 131,072
pixels across eight interleaved runs. At the 480 MHz aggregate
hardware vote, with both cooling indicators clear at the sampled
endpoints, full occupancy raised the median wall time for 160 draws
from 66.60 to 78.16 ms.
The shader compiler reported 12 bytes of scratch, three spills and
three fills. The tighter budget remains opt-in. Favor reducing live
ranges without scratch for the next compiler candidate.

Result bundle SHA-256 values are
`7d5aed692f0177e9c86d5ed9d1c55fe3def271cb98372e6c6590bae6a6ba284d`
and `41b7cfdd08bd364d78f7d619dbc58f1215f77aaf3081887b7bd6282b8b88cd7c`.
The trial restored app and device settings and verified the reference
kernel and ramdisk after the phone booted back into EMUI 9.
Evidence is in `work/android-performance/mesa-26.3.1/gt2-occupancy/`.

## Bifrost uniform rematerialization

The [rematerialization patch](../patches/mesa-android/experimental/bifrost-rematerialize-fragment-uniforms.patch)
uses the existing experimental occupancy switch to rebuild short
uniform-only expressions near their uses. It replaces the forced
spill budget. The pass is limited to scalar moves, adds and
multiply-adds with a total cost of at most two instructions and a
fragment shader near the full-occupancy register limit.

A host replay covered 11 captured shader pairs. Three reached full
occupancy with zero spills, representing 5,379 of the 5,775
half-occupancy draws in the earlier Graphics Test 2 capture. The
most-used variant
went from 35 to 29 registers and from 4,784 to 4,928 bytes. Its
estimated arithmetic issue cost rose from 14.625 to 14.917 cycles.
Six binaries were byte-identical across policies, including every
input that already fit the full-occupancy tier. Both Android ABIs
built and passed ELF validation.

On boot `f559acb9-daf9-4841-bc28-bdb1696ce8bc`, ACK build
`0345ab9ea980f3370d86943a1f947c8667046fdf`, the handset compiler
also reported 29 registers and zero scratch. At the 480 MHz aggregate
vote the median time for 160 blended draws rose from 66.69 to 81.27 ms,
68.00 to 83.76 ms and 84.25 to 103.31 ms across three lighting inputs.
All 131,072 pixels matched for each input. The shader IR had four
extra multiply-adds and four extra moves in the volume loop. The
rematerialization policy remains opt-in.

Both standard Sling Shot Extreme GLES 3.1 runs on that boot used
the same mapped driver with uniform staging and restricted
if-conversion on. All scored workloads completed with the demo,
GPU profiling and optional recording disabled.

| Rematerialization | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| On | 31.7 / 42 °C | 2,428 | 2,343 | 2,779 | 16.95 | 7.28 |
| Off | 32.2 / 43 °C | 2,376 | 2,315 | 2,615 | 16.48 | 7.25 |

Graphics Test 2 gained 0.4% in this pair. The candidate ran first
and started 0.5 °C cooler at the battery and 1 °C cooler at the GPU.
Android 17 had reached 2,480 in an earlier run. The result bundle
SHA-256 values are
`9a11a31580a744cdc1ac5b5cb19f5951a7233821b36d67ed3af84a7e39432080`
and `5cb51b650bfd7a2922a6c93dc6f60c376a8d1c48d556f25cbc84d5cabdd997fd`.

A separate compiler estimate placed the results of ten uniform-only
expressions in ten additional fast-uniform words. The dominant
fragment used 29 registers with zero scratch and shrank to 4,672 bytes.
Its estimated arithmetic issue cost fell to 14.208 cycles, below the
35-register control's 14.625. The estimate uses placeholder values.
A runtime candidate needs to compute the values during uniform staging
with the shader's floating-point semantics and buffer ordering. The
host scripts and binaries are in
`work/android-performance/mesa-26.3.1/gt2-no-scratch/`.

## GPU preparation of fragment uniforms

The [preparation patch](../patches/mesa-android/experimental/bifrost-prepare-fragment-uniforms.patch)
computes short uniform-only FP32 expressions in the existing staging
job. It reads resource-backed operands directly and evaluates chained
results in order within one work item. The driver submits a separate
preparation job with a barrier when a source has a preceding writer.
The default control retains the original copy kernel. Rebuild the
native Panfrost compiler when changing the
shader metadata before regenerating GPU programs for either Android ABI.

The dominant captured shader used 100 fast-uniform words and compiled
to 4,672 bytes with 29 work registers and zero scratch. On boot
`4d2fd6ac-d8ff-4c50-812c-9be8fa19614b`, ACK build
`acc2757622d75c13bee11018a7a2c750ced90c1c`, the handset matched all
4,096 pixels after buffer range changes, a GPU write to a bound UBO
and a CPU update. In the 480 MHz replay, precomputation with full
occupancy raised the time for 160 blended draws by 12.8–14.1% across
three lighting inputs. With the lighting buffer rebound before every
draw, the medians rose from 2.67 to 3.38 ms at 8 × 8 and from 67.66
to 76.85 ms at 256 × 256. All replay attachments matched exactly.

The standard demo-off benchmark scored 2,434 from 32.1 °C battery
and 46 °C GPU. Graphics scored 2,347 and Physics 2,798. Graphics Tests
1 and 2 ran at 16.15 and 7.46 fps. All three workloads passed with
optional recording and profiling off. The candidate mapped before
and after the run. The result bundle SHA-256 is
`f35f4e985e307744f41c8ba9b5ca04b5f305b4e0a8006c6b65a1bf544e8966fc`.

A private-mount replay compared the control and both prepared
allocation settings at the 480 MHz vote. The 64-register renderer
descriptor used the same prepared shader binary as the 32-register
descriptor, verified byte for byte. All 131,072 pixels matched for
each lighting input. Entries below are median wall times for 160 draws.

| Lighting input | Original shader | Prepared, 32 registers | Prepared, 64 registers |
| --- | ---: | ---: | ---: |
| 0 | 66.58 ms | 75.08 ms | 64.02 ms |
| 1 | 68.01 ms | 77.62 ms | 65.60 ms |
| 2 | 84.19 ms | 94.98 ms | 81.51 ms |

The prepared 64-register mode took 3.2–3.8% less time than the
original control. This comparison isolated the allocation decision
from both the shader binary and its staging job. The replay and
its binaries are in `work/android-performance/mesa-26.3.1/gt2-prepared-uniforms/`.

The [allocation patch](../patches/mesa-android/experimental/bifrost-use-64-registers-for-prepared-fragments.patch)
requests the 64-register hardware allocation for prepared Bifrost v7
fragment shaders that fit the 32-register tier. The shader instructions
and register assignment are unchanged. Both Android ABIs built, and a
host replay of 11 shader pairs reproduced the prior binaries for both
the prepared and unprepared policies.

On boot `0f99e484-ec27-455d-9e3f-b8fe9cce6092`, ACK build
`ddcabf9ba0d75c4f35fbc83601c1377389ed7eee`, both policies used the
same boot-staged driver, uniform staging, restricted if-conversion and
guarded 720 MHz ceiling with 20 ms polling. Both completed the three
standard Sling Shot Extreme GLES 3.1 workloads. The demo, boot logging,
Perfetto, tracefs and GPU profiling were off. TrustedCore firmware log
reads returned `ENODATA` before and after each run.

| Fragment policy | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prepared, 64-register allocation | 33.5 / 45 °C | 2,358 | 2,297 | 2,598 | 15.85 | 7.29 |
| Unprepared control | 33.4 / 45 °C | 2,278 | 2,242 | 2,416 | 15.87 | 7.03 |

The candidate ran first and improved Graphics Test 2 by 3.7% in
this pair, with nearly unchanged Graphics Test 1. The 3.5% overall
gain includes a 7.5% difference in Physics. Android 17's earlier
2,480-point run started at 31.6 °C battery, and the 4,019-point
EMUI 9 reference started at 26.0 °C. The result bundle SHA-256 values
are `14e648833e63a4acb3ebeb54ce100bdbe8e4dbe74cbddb758c4cf6e4b9b0baf2`
and `ea04b51fbef52992e313aaba1f936c7cc4351cb95ee348a3644abec51930bdde`.

The captured stock renderer encoded work in both Bifrost slots in 146
of 344 static tuples. The prepared Panfrost binary paired 103 of 348.
The stock volume loop used 71 tuples, with 28 paired. Panfrost used 78,
with 24 paired. Stock emitted a floating-point conditional back edge.
Panfrost emitted a separate compare near the loop header and an
unconditional back edge. These are disassembly counts. Runtime
measurements are needed to quantify the scheduling cost. The
disassemblies and counting script are in
`work/android-performance/mesa-26.3.1/gt2-prepared-allocation/`.

The fingerprint HAL startup previously registered the TrustedCore
firmware log even with the quiet session marker. Verification on ACK
boot `4296b560-d6a4-4172-8eb1-22a08c33611d` read a byte from the
registered log. The firmware retains the buffer for that boot. Quiet
startup now skips registration while keeping Gatekeeper and the
fingerprint HAL available. Older scores remain measured observations
with this diagnostic enabled wherever the boot used that startup path.

## Graphics Test 2 loop experiments

The host compiler reproduced all 22 prior control binaries across
11 shader pairs and two uniform policies. The experimental
[FP32 branch patch](../patches/mesa-android/experimental/bifrost-fuse-fp32-break-tests.patch)
reduced the prepared volume loop from 78 to 77 tuples. The compiler
only reversed comparisons that did not require NaN preservation.
The rotated form kept a separate back edge and used 79 tuples.
A scheduler trial that preferred
legal FMA partners among equal-cost ADD candidates changed seven of
the 22 binaries and left the dominant shader's tuple counts unchanged.

On ACK boot `1aafe449-13fd-4227-953e-7293c28a6cfc`, build
`ea6a5a98221e40fad8798ba417ba765a9e12c456`, the handset replayed
160 draws per case at the 480 MHz aggregate GPU vote. Each mode
ran four times per lighting input. Both color attachments matched
byte for byte across modes and the cooling indicators were clear
at the sampled endpoints. Entries are median wall times.

| Branch policy | Lighting 0 | Lighting 1 | Lighting 2 |
| --- | ---: | ---: | ---: |
| Control | 64.027 ms | 65.541 ms | 81.284 ms |
| Fused comparison and branch | 63.716 ms | 65.285 ms | 80.951 ms |
| Loop rotation | 64.856 ms | 66.384 ms | 82.055 ms |
| Loop rotation with fused branch | 64.667 ms | 66.095 ms | 81.675 ms |

A separate experiment hoisted fixed-offset uniform-buffer reads
using NIR's loop-invariant code motion. ALU-only hoisting produced
the same dominant shader binary. Adding uniform loads reduced the
loop to 74 tuples and raised the reported work-register count from
29 to 34. Both policies used the 64-register renderer allocation.
The same fixed-vote replay matched both color attachments in every
case.

| Hoisting policy | Lighting 0 | Lighting 1 | Lighting 2 |
| --- | ---: | ---: | ---: |
| Control | 64.079 ms | 65.510 ms | 81.258 ms |
| ALU only | 64.054 ms | 65.522 ms | 81.304 ms |
| ALU and fixed-offset uniform reads | 64.109 ms | 64.696 ms | 79.718 ms |
| ALU, uniform reads and fused branch | 63.705 ms | 64.285 ms | 79.276 ms |

The uniform-read test used the probe's bound buffers. A guarded
candidate kept the initial exit check before the rotated body and
hoisted loads only when their original block dominated the loop
exit or NIR allowed speculation. That candidate moved no work in
the dominant shader without rotation. With rotation it reduced the
loop to 74 tuples and matched both attachments, with median time
changes of +1.1%, −0.4% and −1.1% versus the control over the three
lighting inputs. Adding branch fusion changed those deltas to
+1.5%, 0.0% and −0.6%. Late Bifrost hoisting of moves and arithmetic
using immutable fast uniforms also left the dominant shader
unchanged in the host compile.

The trial patches, compiler matrices, readbacks and timings are in
`work/android-performance/mesa-26.3.1/gt2-loop-rotation/`,
`gt2-paired-scheduling/`, `gt2-licm/`, `gt2-licm-guarded/`,
`gt2-fau-hoist/` and `gt2-fau-alu/` under the same directory.

### Bifrost uniform slots and block scheduling

Repacking fast-uniform pairs after preparation changed eight prepared
shader binaries across 11 captured shader pairs. The 11 control
binaries matched byte for byte. The main volume shader kept the same
instructions and schedule under a bijective remap of eight uniform
words. This layout change stayed on the host.

A host sweep of 65 post-register-allocation tie orders kept the
scheduler's dependencies and encoding checks. Its shortest volume
loop used 75 tuples against the control's 78. A second candidate
tried 12 orders per eligible block and selected the lowest combined
tuple and clause cost. Across the 11 prepared binaries, static tuple
counts fell from 2,732 to 2,683. The main shader went from 348 tuples
with 103 paired to 337 with 114 paired. Its loop used 76 tuples.

On ACK boot `2ef0c396-ac6f-4b6d-a44a-c221d856a6f2`, build
`19b55aa4b06a32d93c828ad3e20726bec88b50c9`, an isolated ARM64 candidate
matched both 256 × 256 color attachments across three lighting inputs,
a fourth lighting case and all four zero-trip cases. The device
compiled the main fragment to 4,528 bytes against the control's 4,672.
At the 480 MHz aggregate GPU vote with cooling inactive at the sampled
endpoints, median times for 160 draws were 62.842, 64.322 and 79.539 ms
against controls of 64.068, 65.602 and 81.347 ms. Each median used four
runs per policy. The candidate took 1.9–2.2% less time. The compiler
inputs, binaries, disassembly and raw readbacks are under
`work/android-performance/mesa-26.3.1/gt2-pair-prepared-fau/`,
`gt2-post-ra-search/` and `gt2-block-scheduling/`.

The per-context experiment includes the scheduler setting in the
fragment shader cache key. Both Android ABIs built and matched the
prepared driver's ELF dependencies. With the switch off and on, all
11 host shader binaries matched their respective independent builds
byte for byte. [Experimental Mesa patch](../patches/mesa-android/experimental/bifrost-select-compact-fragment-schedules.patch)

On ACK boot `cb079a77-700c-4d72-be64-c6015dc4d201`, build
`f875ae0dcca5f68f11c078fdef6da929863aa75c`, the boot-staged driver
matched both color attachments with scheduling off and on across
five replay inputs, including a zero-trip loop. Both standard Sling
Shot Extreme GLES 3.1 runs used the guarded 720 MHz ceiling and 20 ms
polling. All three workloads passed with the demo, boot logging,
Perfetto, tracefs and GPU profiling off. TrustedCore firmware logging
was unregistered before and after each run.

| Compact scheduling | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| On | 32.6 / 44 °C | 2,450 | 2,395 | 2,662 | 16.41 | 7.62 |
| Off | 32.8 / 44 °C | 2,436 | 2,390 | 2,613 | 16.35 | 7.62 |

The candidate ran first from a 0.2 °C cooler battery start. The
overall score rose 0.6%, with Graphics up 0.2% and Physics up 1.9%.
Both recorded the same Graphics Test 2 frame rate. The scheduler
remains opt-in. The Android libraries, readbacks and score bundles
are in `work/android-performance/mesa-26.3.1/gt2-block-score/`.
Bundle SHA-256 values are
`0ece2ee222dc2b071dd1a468323137c076b843b23690af70684f2ce742e0c2a0`
and `2a4e1c4c9cea4b1314b762962cec9fdef6755ccec4d155fbe9934efd9ba458f4`.

## Graphics Test 2 uniform loop specialization

The [experimental specialization patch](../patches/mesa-android/experimental/bifrost-specialize-uniform-fragment-loops.patch)
clones the volume loop after its initial exit check and selects
a version using a fixed-offset uniform read. Each
selected version simplified the corresponding branches and
selects. The two-version build compiled the captured loop to
71 and 72 tuples. The three-version build folded a second
selection and reached 71, 62 and 71 tuples. Its full binary grew
from 4,672 to 6,752 bytes.

On ACK boot `f7f68be1-20f2-48f1-9459-7347eb146132`, build
`6cd9ea3e3ab0dddecf1206bc8478c8b3a1dbe7b0`, four runs per
case at the 480 MHz aggregate GPU vote matched both color
attachments exactly. An additional light value used the fallback
path. For light values 0–3, setting the maximum volume distance
below the minimum produced zero-trip loops with exact readback.
Entries are median wall times for 160 draws.

| Loop layout | Lighting 0 | Lighting 1 | Lighting 2 |
| --- | ---: | ---: | ---: |
| Control | 64.048 ms | 65.620 ms | 81.354 ms |
| Guarded hoisting | 64.815 ms | 65.349 ms | 80.395 ms |
| Two specialized versions | 65.530 ms | 65.754 ms | 80.893 ms |
| Three specialized versions | 65.529 ms | 66.005 ms | 74.450 ms |

The three-version shader reduced time by 8.5% for lighting input 2.
Inputs 0 and 1 took 2.3% and 0.6% longer. A separate two-path
prototype retained the 62-tuple specialization and shared a
74-tuple fallback. On the same boot it took 65.842, 66.078 and
74.110 ms against controls of 64.063, 65.533 and 81.299 ms.
That is +2.8%, +0.8% and −8.8%. It also passed the fallback and
zero-trip readbacks. The performance impact in the full graphics
test depends on the distribution of light values and the time
spent in this shader.

The compiler matrices, Android libraries and raw readbacks are
in `work/android-performance/mesa-26.3.1/gt2-loop-unswitch/` and
the adjacent `gt2-loop-unswitch-three/` and `gt2-loop-unswitch-fast/`.

### Same-boot comparison in 3DMark

The [per-context patch](../patches/mesa-android/experimental/bifrost-select-uniform-loop-specialization-per-context.patch)
adds the specialization flag to the fragment shader cache key. It
tries the transformation on a NIR clone and keeps the original
compile path when no eligible loop can be specialized. With the
flag off, all 22 host shader binaries matched the earlier control.
Enabling it changed only the two prepared volume variants in that
matrix. The dominant shader kept the 71-, 62- and 71-tuple paths
from the replay. Both Android ABIs built.

On ACK boot `95471a08-d754-4149-87f5-75e53827c94f`, build
`b6a8444058b4707f8b2b3131d1f30f13de830313`, the boot-staged
driver matched both color attachments with specialization off and
on for each of five fixtures, including fallback and zero-trip
cases. The dominant fragment compiled to 4,672 bytes in the
control and 6,752 bytes in the candidate.

Both scored runs held uniform preparation, restricted
if-conversion and the 64-register renderer policy fixed. They used
the 720 MHz guarded ceiling with 20 ms polling and completed all
three workloads in standard Sling Shot Extreme GLES 3.1. The demo,
boot logging, Perfetto, tracefs and GPU profiling were off.
TrustedCore firmware logging was unregistered before and after each
run.

| Loop specialization | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| On | 32.4 / 44 °C | 2,384 | 2,323 | 2,628 | 16.07 | 7.36 |
| Off | 32.9 / 44 °C | 2,418 | 2,360 | 2,646 | 16.26 | 7.50 |

The candidate ran first and started 0.5 °C cooler at the battery.
It scored 1.4% lower overall, with Graphics Test 2 down 1.9%.
Keep specialization experimental. The raw readbacks and score bundles
are in `work/android-performance/mesa-26.3.1/gt2-loop-score/`.
Bundle SHA-256 values are
`14f1a5dc51ea22eb6c2b0ab9bb4634bbda359b55c8343c52a72561a860db3b42`
and `0f312455ccea20d2e5b18910972920c6bdf8e8e666bcb28039cbc95b7ff53a77`.

## CPU budget during mixed graphics load

The official LYA HarmonyOS 4 `ipa_weights_cfg_init()` and
`dynipa_get_weights_cfg()` load normal and GPU boost power weights
from the DT. The source is `drivers/thermal/hisi/ipa_thermal.c`,
SHA-256 `a451d745a2fd9687022d5356f183f2bd49351a584f323358f2fb6e9aeb0124b6`.
The installed EMUI 9 DT, SHA-256
`04e0b247b1bc3ece9845afb0f2d3e420a9571d414868a89c473bee03bdb3a779`,
orders the CPU clusters before the GPU and defines weights
`<768 256 256 256>` for normal operation and
`<768 256 256 768>` for GPU boost. The live configuration includes
a power allocator and an 80 °C SoC target. Earlier device samples
recorded 720 MHz requests into Graphics Test 1.

ACK's opt-in CPU budget uses the existing GPU thermal poll to add
a 2.112 GHz CPUFreq QoS maximum to CPUs 6–7 when their shared
cluster sensor reaches 63 °C and GPU devfreq requests at least
538 MHz. It removes its request at 59 °C or a GPU request of
415 MHz or lower. GPU power-off, sensor failure and a disabled
policy also release the request. This uses ACK's existing CPU
and GPU votes. The existing GPU limits and shutdown paths still
apply. The policy starts disabled and exposes its request through
`/sys/devices/platform/lya-gpu-power/cpu_budget`.

On ACK boot `88722d91-a5eb-460d-9f54-77887f0da89d`, build
`189aea5b9261fbf1e9202acfff7e0c116383f886`, a mixed probe ran the
same 1,600 draws with two CPU workers pinned to CPUs 6–7. The
disabled control started at 33.8 °C battery and 50 °C GPU and
completed at 66.7 fps. The enabled run started at 34.2 and 51 °C
and completed at 116.2 fps. Both produced RGBA checksum
`4417f45e`. With a high GPU request, the control sampled twelve
128 MHz votes out of 19. The enabled run sampled zero out of
eleven, applied the 2.112 GHz CPU policy for ten samples and
released it after the GPU request returned to idle. The CPU
workers completed about 9% fewer iterations. The p95 draw time
fell from 28.835 to 9.792 ms. Sampling was confined to the probe.

The quiet same-boot 3DMark pair used the prepared Mesa driver,
guarded 720 MHz ceiling and 20 ms polling. All three workloads
passed in standard Sling Shot Extreme GLES 3.1 with the demo,
boot logging, Perfetto, tracefs and GPU profiling off. TrustedCore
firmware logging was unregistered before and after each run.

| CPU budget | Start battery / GPU | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| On | 33.4 / 45 °C | 2,374 | 2,321 | 2,580 | 16.07 | 7.35 |
| Off | 33.5 / 45 °C | 2,404 | 2,333 | 2,689 | 16.02 | 7.42 |

The candidate ran first and scored 1.25% lower overall. The
graphics subscore fell 0.51% and Physics fell 4.05%. The policy
was enabled for the candidate and reported no active cap at
collection. The data do not resolve when the cap engaged during
the scored workload. Keep the CPU budget opt-in. The raw samples
and result bundles are in
`work/android-performance/mesa-26.3.1/gt2-cpu-budget/`.
Bundle SHA-256 values are
`d94ab063139eadf841963fe441e8742a6b749625422f33a8ad8872b0179d55e2`
and `117617892ad6f830ea468cfd869f04bc7f8e7a774b2b75893f95e4b6eed5da4a`.

## GPU thermal polling near the 415 MHz step

HarmonyOS 4's `hotplug_check_work()` in `drivers/thermal/hisi/ipa_thermal.c`
selects a shorter polling delay after the hotplug thresholds are crossed
(SHA-256 `a451d745a2fd9687022d5356f183f2bd49351a584f323358f2fb6e9aeb0124b6`).
EMUI 9's live DT selects 200 ms normal and 50 ms passive polling for
`soc_thermal` with its power allocator (SHA-256
`04e0b247b1bc3ece9845afb0f2d3e420a9571d414868a89c473bee03bdb3a779`).
The opt-in ACK trial sampled every 200 ms at the 490 or 415 MHz cap
while GPU demand exceeded 415 MHz, and every second elsewhere.
It moved the 415 MHz step to 69 °C with release at 67 °C. The
70 °C hard limiter, shared cooling votes and 85 °C shutdown retained
precedence. An independent hard limit would latch the original
thresholds and cadence until the policy was toggled again.
Host policy, cooling callback, DT and ARM64 checks passed.

On ACK build `b38ffb6f4e4ef7f2758a517694e62d44318e766e`, boot
`8511c07f-c8d7-4be1-b655-b30f8ee62c2c`, the same 4,160-frame
fragment probe produced checksum `87631674` in both modes. The
control ran first from 33.7 °C battery and 49 °C GPU. It sustained
112.6 fps, with a 450 MHz average sampled GPU vote under load. The
candidate ran from 34.3 °C battery and 50 °C GPU, sustained 115.2 fps
and raised the mean vote to 465 MHz. Sampled GPU peaks were 68 and
69 °C, respectively. Neither mode sampled an independent hard cut or
shared cooling vote. The CPU budget was disabled in both cases.

Both standard Sling Shot Extreme GLES 3.1 runs started at 33.9 °C
battery and 46 °C GPU. All three workloads passed with the demo, boot
logging, Perfetto, tracefs and GPU profiling off. TrustedCore firmware
logging was unregistered before and after each run.

| Fast GPU polling | Score | Graphics | Physics | GT1 fps | GT2 fps |
| --- | ---: | ---: | ---: | ---: | ---: |
| On | 2,370 | 2,333 | 2,511 | 16.04 | 7.42 |
| Off | 2,371 | 2,298 | 2,669 | 15.91 | 7.28 |

The candidate ran first and finished without latching its fallback.
Graphics rose 1.5% and Physics fell 5.9% in this pair. The overall
score was effectively unchanged. The unified kernel retains the
original polling policy. The trial patch, samples and bundles are in
`work/android-performance/mesa-26.3.1/gt2-fast-thermal/`.
Bundle SHA-256 values are
`d225206c32a73fe8b19ae8802775121f410bbe9eee555c38b0899752bc1de708`
and `91bc6cd85d45ae5f64b3948dcb83035f52928ecf96e739940ca8af878fb796a5`.
