# LineageOS bring-up roadmap

Deliver two Android 17 firmware builds for Huawei LYA using one
`android17-6.18` kernel. Both use `user/release-keys`. Vanilla omits Google
Apps and GApps bundles them. Preview and `userdebug` artifacts support
internal validation. Preserve working hardware, recovery, calibration and
userdata.
[Unified baseline](ack-unified-baseline.md) ·
[Recovery and persistent data](ack-persistent-data.md)

## Verified milestone · Slot 1 data and two-way calls

Android 17 on the unified ACK 6.18 kernel received three public IPv6 ping
replies through Slot 1's `rmnet0` with Wi-Fi disabled. On the Huawei S1
receiver route, a subsequent Slot 1 call stayed active for 84 seconds
until the local hangup. The user confirmed two-way audio. A prior
guarded return verified both stock partition hashes.
[Cellular data](ack-cellular-data.md) · [Outgoing call](ack-cellular-data.md#slot-1-voice)

The standard launcher selects the prepared Android 17 cellular profile when
available. A guarded boot loaded both physical SIM cards as distinct
subscriptions with dual SIM dual standby enabled. Both cards also loaded
on the Android 9 reference boot.
[Dual-SIM startup and evidence](ack-cellular-data.md#dual-sim-diagnostic-profile)

Supporting reference work: keep rooted EMUI 9 as the boot and recovery base
and qualify an image-backed Android 10 / EMUI 12 boot with separate persistent
data. [EMUI 12 reference and acceptance](huawei-driver-reference-policy.md#emui-12-on-device-reference)

## Verified milestone · USB file transfer

Android 17's File Transfer selection exposed internal shared storage over the
normal USB data cable. Nautilus browsed Download and copied a test file in and
back with matching SHA-256. ADB reconnected on the same unified ACK boot after
switching into and out of File Transfer. [USB evidence](ack-unified-baseline.md#usb-file-transfer)

The user confirmed that stock EMUI `11.0.0.200` restored USB data on the
reference handset after the EMUI 10 regression.
[Stock USB result](huawei-driver-reference-policy.md#stock-packages-for-local-extraction)

Both release products use pinned Huawei downloads for C432 EMUI 9.1.0.358
and EMUI 12.0.0.170. The .170 extraction matched all 28 pinned EMUI 12
files, including the 24 Huawei Camera APKs. The camera profile still uses
the verified EMUI 9 ISP partition.
[Build inputs](build.md#extract-huawei-inputs)

## Working on the unified baseline

The unified diagnostic build has verified Android setup and persistent data,
Wi-Fi, graphics and display, short sleep and wake, UFS, touch, CPU frequency
control, battery telemetry, conservative USB charging and native speaker
output. Both physical volume buttons now change Android's media volume.
[Device evidence](ack-unified-baseline.md)

The user felt three PMIC vibrator pulses on Android 17 using the unified
kernel's diagnostic control.
[Vibrator evidence](ack-vibrator.md#verified-on-the-phone)

The diagnostic launcher enables the framework speaker path by default.
After a guarded restart into the GNSS profile, LineageOS Music played
`/Music/test.mp3` through the phone speaker. The user heard it and a
microphone recording matched the track.
[Playback evidence](ack-speaker-playback.md#music-app-playback)

A diagnostic Android 17 profile exposes the HI1103 receiver through the
framework GPS provider. An app received a standalone fix using eight
satellites, 11.9 m from the reference position.
[GNSS bring-up](ack-gnss.md)

The Android 17 Bluetooth profile found an unpaired SHIELD under
**Settings → Connected devices → Pair new device** on the unified kernel.
Classic and LE scans returned results. [Bluetooth bring-up](ack-bluetooth.md)

The Android 17 NFC profile detected a physical NFC-A tag through the
framework reader callback. The NFC Quick Settings tile switched the PN80T
off and on, and the app detected the tag again. [NFC bring-up](ack-nfc.md)

The diagnostic flashlight profile drives the rear MP3331 from Android
Quick Settings. The user confirmed the LED turned on and off, matching
the Android state and the controller readback. [Flashlight bring-up](ack-flashlight.md)

The Android 17 camera profile exposes the calibrated rear IMX600 in
Aperture. The handset showed a live preview that responded to lighting,
saved a readable `1440 × 1080` JPEG, and opened it in Glimpse. The
user confirmed rear photo capture and forced still flash. Paired JPEGs
showed the illumination from the MP3331 pulse. The adapted Huawei
Camera from EMUI 12 also showed live rear preview and saved a verified
`1440 × 1080` Photo-mode JPEG. A cold Android 17 trial verified Huawei
Photo capture with the IMX350 ultra-wide, OV08A10 3× telephoto and IMX600
main camera. The IMX350 adjusted exposure after the ISP's hotplug
sequence. Huawei Beauty saved an IMX576 front JPEG, then Huawei Photo
reopened the rear camera and saved another ultra-wide JPEG.
[Camera bring-up](ack-camera.md)

Both standalone alpha system variants contain the adapted Huawei Camera
and its 23 feature splits. Offline checks verified all APKs, the normal
system-app labels and the expected Google Apps contents of each variant.
Standalone capture still needs the matched HISP200 kernel and vendor
provider from the camera trial. [Firmware preinstall](ack-camera.md#firmware-preinstall)

## Verified milestone · Android 17 beats EMUI 9 in 3DMark and PCMark

On the same Mate 20 Pro, Android 17 scored **4,028** against **4,019**
in standard 3DMark Sling Shot Extreme OpenGL ES 3.1, a 9-point lead
(0.22%) in one run. Android 17 led in Graphics (4,293 vs. 4,205) and
trailed in Physics (3,313 vs. 3,480). Both completed the same three
workloads at the same internal render resolutions, with 1,080 × 2,340
display output, the demo off and optional recording stopped. Battery
temperature at launch was 26.2 °C on Android 17 and 26.0 °C on EMUI 9.

The winning Android 17 trial used stock 2 ms app and SurfaceFlinger
vsync offsets, overlapped DRM submission, two application buffers,
transparent-region cropping, Huawei R18 EGL, KBase, scene 0 at 20 ms,
stock-style thermal allocation with graded cooling, foreground scheduling
and automatic GPU runtime power-off. The preceding 1 ms trial scored
3,984 at the same starting battery and GPU temperatures. The previous
native-size Android 17 best was 3,633. PCMark Work 3.1 also completed
on both systems, scoring **9,591** on Android 17 and **8,092** on EMUI 9.
[Winning 3DMark configuration and result](ack-performance.md#stock-vsync-timing-at-matched-display-resolution)

The previous Mesa best was 2,730 from 30.4 °C with a
1.244 GHz DDR floor and both shared allocator zones disabled.
With the demo included, the best runs scored 1,993 on EMUI 9 and 1,988
on Android 17.

Android 17 reached the 70 °C hard trip in a separate sustained shader
probe. At the same nominal 490 MHz OPP it matched or exceeded stock in
short texture and four-target rendering probes. A fixed-OPP integer
fragment probe with matched pixels and no active cooling scored
81.8 fps on Android 17 against 113.7 fps on EMUI 9. An isolated Mesa
candidate grouped small counted Bifrost fragment loops and cut GPU
time on that shader from 11.9 to 8.9 ms with exact full-frame output
across seven loop counts. The integrated candidate scored 2,268 in
3DMark from 33.8 °C. Android 17 also ran the independent two-pass
FFT faster than EMUI 9 with matched pixels. The kernel's 415 MHz
step at 68 °C sustained 90.0 fps in the shader probe, up from
85.3, with zero sampled hard cuts. Under mixed load, the cluster1
70 °C trip asserted shared GPU cooling to 128 MHz even with the GPU
zone below 70 °C. A temporary 2.112 GHz big-core cap reduced hard
cuts and improved 3DMark from 1,996 to 2,081 at similar starting
temperatures. A GPU-demand and CPU-temperature gated 2.112 GHz
cap raised the mixed probe from 66.7 to 116.2 fps and eliminated
sampled 128 MHz cuts under high GPU requests. In quiet 3DMark it
scored 2,374 against 2,404 at matched GPU temperature and within
0.1 °C battery. Keep the cap opt-in. Android 17 held DDR at
2.133 GHz even at idle.
A temporary 1.244 GHz floor restored idle scaling and preserved
2.133 GHz under GPU copy load. It scored 2,343 against a same-boot
control of 2,227 at similar temperatures. With compact fragment
scheduling and full-blit elimination, the 1.244 GHz floor scored 2,458
against 2,401 at identical starting temperatures. Graphics Test 2 rose
from 7.30 to 7.53 fps while Graphics Test 1 fell from 16.38 to 16.11 fps.
Keep the lower floor experimental. With that DDR floor and the
grouped-shader Mesa candidate, the 2.112 GHz CPU cap scored
2,294 against 2,312 at the default CPU ceiling. Both started at
34.1 °C. Timed graphics workloads requested 720 MHz almost
continuously, with aggregate hardware votes averaging 464 and
402 MHz. Releasing the near-trip cooling step 1 °C sooner raised
the first test's average vote and left the second effectively
unchanged. The overall diagnostic score fell. Linear scaling to a
sustained 720 MHz projects 22.68 and 11.48 fps, about 14% and 18%
below the recorded stock rates. With stock's Physics score of 3,480,
[UL's scoring formula](https://support.benchmarks.ul.com/support/solutions/articles/44002136682-how-is-the-3dmark-sling-shot-extreme-score-calculated-)
puts that projection at about 3,500 overall. At the best Android 17
Physics score of 3,065, reaching 4,020 requires roughly 4,413 Graphics
points, 26% above the sustained-720 MHz projection. Graphics Test 2
accounts for 65% of the reciprocal frame-rate sum at stock throughput.
Prioritize validating a higher sustained GPU vote within the existing
hard thermal limits. The new opt-in policy uses more of the stock OPP
steps before the hard trip and falls back on any hard cooling event.
It raised the short shader probe from 109.7 to 115.3 fps with matching
pixels and zero sampled hard cooling. Both runs still recorded 18
samples at 400 MHz. A quiet same-boot pair scored 2,456 with the latched
policy against 2,415 with it disabled. It finished latched in fallback
after the hard-cooling readbacks had cleared. The opt-in timed recovery
scored 2,497 against 2,380 with latched fallback on the same boot.
Graphics Test 2 gained 7.2% and the kernel counted two re-entries
by collection. The timed run started 2 °C cooler at the GPU and
0.2 °C warmer at the battery. The feedback run scored 2,722 against
2,691 on the previous timed-recovery build, with a 3 °C cooler GPU
and a 0.5 °C warmer battery at the start. Keep both modes opt-in. EMUI 9
uses shared CPU/GPU power allocation with a
live board budget that moved from 4,500 mW to 1,000 mW during a
foreground diagnostic and reported 200 mW in the headless probe.
Android 17 reads the calibrated `system_h` board sensor and has an
opt-in 4,500 mW foreground allocator for the three CPU policies and
GPU. In the first same-boot pair it scored 2,650 against 2,646, with
both graphics tests slightly slower. Battery, USB and raw board
telemetry failed around the end of the enabled run. The shared ADC
transport now handles LPM3's Source state and can drain a verified
late reply. One repeat with the allocator enabled passed with all
telemetry valid and scored 2,560. Keep the allocator disabled by
default. The scene 0 GPU governor scored 2,466 against 2,434 in a
same-boot pair. Nominal 720 MHz requests fell from 79.8 to 2.2 seconds
with similar graphics throughput. Keep it opt-in and prioritize the
aggregate GPU vote and per-frame rendering cost. EMUI 9's PerfGenius
has a dedicated board-budget writer and a compiled 4,500 mW default.
Two stock diagnostics tied the 1,000 mW step to PowerGenie requests
through iAwarePerf. The installed default policy selects this step
from the 40 °C `shell_frame` level. The live budget returned to
4,500 mW immediately after screen-off while `board_thermal` was still
rising. The Android 17 handset read all six calibrated inputs and
reported the frame estimate through an opt-in, on-demand thermal
zone. The stock-style selector moved the board budget from 4,500 to
1,000 mW before collection. It scored 2,647 against 2,730 with both
allocator zones disabled on the same boot. Nominal 720 MHz request
time fell from 78.5 to 46.3 seconds. Keep both zones disabled by
default. The guarded native ACK kernel booted with the Mali R52 Job
Manager and verified GPU memory allocation, a hardware job and an
exact offscreen pixel from the archived Huawei renderer at 208 MHz.
The renderer also passed linear minigbm DMA-BUF and bridged native
image imports with exact GPU and CPU reads. KBase requested 490 MHz
through devfreq and the firmware reported 480 MHz. The opt-in
Android 17 handoff loaded Huawei R18 EGL into SurfaceFlinger and
switched KBase to the stock-style scene 0 governor at 20 ms.
Window creation succeeded. Partial damage failed and, with partial
updates disabled, swap still failed with a rejected Huawei scrambled
allocation. The ACK driver reproduced stock GPU writeback and exact
CPU readback natively and in Android using the renderer's negotiated
API 11.16. The EGL image imports still passed. On-screen presentation
now reaches the R18 window-buffer gralloc validator, which rejects
the minigbm private handle. The EGL window translation passed
two native buffer swaps, signaled both fences and produced exact
CPU readbacks from the original allocations. Android presented the
home screen and complete benchmark UI with the same translation.
The first Huawei EGL score improved on Mesa by 229 points. The
same-boot CPU budget test scored 2,821 with a warmer start.
With the Huawei renderer and scene 0 at
20 ms, a separate sampled run requested 720 MHz for about 95% of the
graphics workloads. Firmware votes averaged 379 and 375 MHz, with
128 MHz cuts occupying 23.5% and 12.1% of those runs. The first
five seconds of Graphics Test 1 were within 1.2 fps of EMUI 9.
Stock hardware counters give a 716 MHz lower bound over 31 seconds
of Graphics Test 2 with raw GPU readings of 71–81 °C. Both stock
graphics tests kept the 4,500 mW board budget. The 1,000 mW step
arrived in Physics. The primary difference to address is sustained
GPU throughput as the protected ACK profile approaches 70 °C.
KBase now joins the optional SoC allocator through the stock OPP
energy model without a separate counter or polling client. At a 65 °C
SoC target and 4,500 mW, stock graphics weights scored 2,714. Raising
the GPU weight on the same boot scored 2,501 from a warmer start.
Both avoided recorded hard-cooling fallbacks. Most non-idle request
time was at 332 or 415 MHz. Keep the allocator disabled
for the performance baseline.
The opt-in KBase runtime power trial matched stock's idle power-off.
Native jobs passed across two power cycles, and Android displayed
3DMark after waking from doze. The quiet run scored 2,755 from
30.8 °C battery and 45 °C GPU and still encountered hard cooling.
The opt-in stock temperature range scored 2,531. Its replay confirmed
that the cluster0 70 °C trip drove most of the full-speed GPU requests
down to 128 MHz. The GPU's independent cooling trip remained clear.
Separating the GPU fallback at 80 °C from the CPU's 70 °C clock
control raised Graphics from 2,496 to 3,575 and the overall score
to 3,106. Physics fell to 2,128 with sampled big-core clocks at or
below 1.594 GHz. Graded CPU cooling raised Physics to 2,533 and
big-core median clocks to 2.304 GHz while Graphics held at 3,586.
The foreground CPU-group trial adapted stock VIP wake preferences and
raised Physics to 2,873 and the overall score to 3,408 at similar
starting temperatures. The integrated foreground profile now follows
Android activity transitions and scored 3,407 without a manual task
move. Its separate warm replay found frequent short 128 MHz cuts
from the raw GPU trip and substantial time at the graduated caps.
Earlier steps with hysteresis reduced Graphics Test 2 fallback
from 6.6 to 1.0 seconds in a separate replay and raised its mean
GPU vote from 474 to 509 MHz. The quiet score was 3,405 as higher
Graphics was offset by lower Physics. A warmer same-boot run with
Huawei's SoC GPU-boost weights scored 3,223. The per-zone replay
attributed 16.2 seconds of Graphics Test 2 GPU devfreq caps to the
SoC allocator. Its integral penalty persisted into Physics. Lower
gain and a wider recovery cutoff produced 3,195 and 3,155 in warmer
quiet runs, so both settings were restored. A cooler run of the
original policy scored 3,484 from 31.2 °C battery and 41 °C GPU.
Graphics Test 1 averaged 26.18 against EMUI 9's 26.49 fps.
Graphics Test 2 and Physics still account for most of the gap.
The lower DDR floor restored idle scaling and reached 3,467 from
1.0 °C warmer at the battery. The current stock-range profile with
runtime GPU power-off scored 3,606. Holding the supply on scored
3,492 on the same boot with a 0.6 °C warmer battery. Use the
verified runtime profile for further Graphics Test 2 and Physics
work. The warm suspend guard passed native power cycling and both
quiet runs. Huawei's 1 ms delay scored 3,503 against 3,507 at 100 ms
on the same boot. Keep the 100 ms delay.
Normal suspend reached s2idle for 20.6 seconds before a modem wake.
The GPU still started at 41 °C and the quiet run scored 3,489.
The old display path logged about 2,000 frames during that run even
with trace recording off. The new display gates eliminated those
messages in a 3,526 run with the panel command matched to EMUI 9.
Stock's policy maximum stayed at 2.600 GHz while its big cores were
idle during a 19.7-second graphics window. Preferring smaller fitting
idle CPUs and clearing the foreground frequency floor scored 3,496.
The previous scheduler policy is restored. A separate trace assigned
most big-core activity to 3DMark's graphics threads and recorded 240
big-cluster frequency transitions per second. The stock trace recorded
0.61 and zero big-cluster changes per second in the two graphics tests,
and 26.4 per second in Physics. A global 19 ms interval scored 3,513
against 3,508 on the same boot at 3 ms, with a 0.9 °C cooler battery
start. Keep 3 ms. Graphics Test 2 and Physics remain the largest
deficits.
An EMUI 9 controller trace found both big cores excluded for 98.8% of
Graphics Test 1 and 54.9% of Graphics Test 2. Both were available
throughout Physics. On ACK, steering asynchronous foreground wakes
away from the big cores under light middle-cluster load scored 3,585
against 3,633 with the original policy at a matched 40 °C GPU start.
Keep the original policy. Graphics Test 1 reached 26.75 fps against
stock's 26.49. Graphics Test 2 reached 12.13 against 13.96 fps, and
Physics scored 3,060 against 3,480. Separate warm Physics traces
placed 54.5% of the eight busiest threads' running time on little cores
on ACK, against 43.2% on stock. Stock reproduced the placement at
28 °C battery with 41.4% on little CPUs and a 3,930 diagnostic score.
Its highest L3 request was 554 MHz in 56 of 58 Graphics Test 2 samples
and at least 1,287 MHz in 19 of 34 Physics samples. A fixed 544 MHz
L3 vote on ACK scored 3,506 against 3,632 with the original 1,280 MHz
request at the same battery temperature. Keep the original request.
Early in Physics, workers accumulated 5.55 CPU-seconds on little cores
while a faster core was idle on ACK versus 0.92 on stock.
All nine sampled ACK Physics threads had access to CPUs 0–7 in the
top-app group. Raising its floor from 20% to 32% improved early Physics
but scored 3,528 against the 3,632 same-boot control. Keep 20%.
Applying EMUI 9's background CPU masks scored 3,609 against 3,629
with Android 17's original masks at 39 °C GPU. Keep the original masks.
Both scoring archives used 2,560 × 1,440 graphics. At matched logical
and physical display sizes, stock hardware-composed the workload while
ACK used the GPU to compose a full-panel target. Forcing GPU composition
on EMUI 9 reduced Graphics from 3,134 to 2,961 at matched 32 °C battery
and 34 °C GPU. On ACK, cropping a mostly transparent window reduced
Graphics Test 2 compositor completion time from 4.84 to 3.40 ms.
The quiet run scored 3,577 against 3,629 with a 1.4 °C warmer battery.
The fixed 1,080 × 2,340 scanout build verified hardware upscaling to
the native panel. With cropping enabled it scored 3,706 overall, 3,998
Graphics and 2,951 Physics at 30.8 °C battery and 39 °C GPU. Graphics
Test 1 reached 27.79 fps against 26.49 on stock. Graphics Test 2 reached
12.65 against 13.96 fps, and Physics remains 529 points behind. The
overall gap on that build was 313 points. At matched 30.9 / 39 °C the original application
buffer setting scored 3,682 and one extra buffer scored 3,692. Early Physics
improved from 31.53 to 35.01 fps. Separate traces linked the compositor's
Physics stall to the display driver's live-state check, which waits for the
preceding update's commit mutex. Two buffers still left the leading Physics
thread waiting 1.261 of three seconds for a release. In GT2 at least one
Mali job was outstanding for 99.92% of a 9.80-second sample. Disabling
GPU-composition backpressure moved the wait to the preceding present
fence. The new driver verified 46 flips with independent read-fence
retirement. Its quiet run scored 3,773 (3,981 Graphics, 3,190 Physics),
246 points below stock. It started 1.5 °C cooler than the preceding
two-buffer test. The Physics trace reduced cumulative DRM submission
time from 2.510 s to 0.024 s. Three-button navigation eliminated GT2's
gesture-color sampling draws and closely matched the stock layer crop,
but scored 3,708 at 29.9 / 38 °C. Qualify hardware composition and
compare the compressed stock workload buffer with ACK's linear one.
A matched 208 MHz replay of one captured GT2 shader pair produced
identical pixels and slightly lower draw times on ACK in all three
lighting settings. Stock AFBC and linear allocations can be reproduced
at the same workload dimensions by changing CPU-read usage.
ACK also rendered and sampled a split AFBC workload-sized buffer with
exact pixels. Both gralloc/EGL ABIs build with an opt-in compressed
application-buffer path. Android hardware-buffer sharing with a separate
R18 consumer passed exact pixels. 3DMark imported four compressed
application buffers into SurfaceFlinger during the GPU workload.
That path scored 3,581 from 31.3 / 40 °C. Its same-boot linear
control scored 3,711 from 30.4 / 40 °C. Keep linear as the default.
Two completed Android system downloads kept JobScheduler wake locks
after duplicate workers exited. The provider fix and its regression
test build with the original media signing certificate. The installed
provider passed its completed-download regression on Android 17.
After a 750-second cooldown, disabling GL backpressure scored 3,699.
The host Wi-Fi software watchdog warned nine times during s2idle.
The unified driver now builds with this optional CPU0 diagnostic
disabled by default. The new unified build verified the disabled
readback matching stock, a clean kernel through scoring and Wi-Fi
gateway replies. The remaining per-transmission printk is now gated
in normal builds after 84 messages during score and result collection.
The 3,984 run verified the quiet profile and started within 0.2 °C
of the EMUI 9 reference. Matching the stock compositor timing then
produced the 4,028 result at the same starting temperatures.
[Download wake lock](ack-performance.md#completed-system-downloads-holding-a-wake-lock)
[Overlapped submission](ack-performance.md#overlapping-drm-submission-and-display-buffer-retirement)
[Display comparison](ack-performance.md#display-resolution-and-composition-during-sling-shot-extreme)
[L3 cache requests](ack-performance.md#l3-cache-requests-during-3dmark)
[Stock core control](ack-performance.md#stock-big-core-admission-during-3dmark)
The original EMUI 9 R16 renderer passed an isolated pixel test with
the Android 17 linker on the stock kernel. Its 32 MiB executable heap
reservation exceeded R52's 16 MiB program-counter range on ACK.
A 16 MiB R16 copy passed the stock pixel test and rendered the same pixel
on native ACK after the dispatcher accepted its 48-byte job records.
At 208 MHz on the same ACK boot, both renderers took about 18.6 ms
per 720p integer fragment frame with matching pixels. Keep R18 for
hardware scoring. [R16 comparison](ack-performance.md#emui-9-r16-renderer-on-ack)
[Stock-range cooling evidence](ack-performance.md#stock-temperature-range-with-independent-gpu-cooling)
[Graded CPU cooling evidence](ack-performance.md#graded-cpu-cooling-for-the-stock-profile)
[Foreground scheduling evidence](ack-performance.md#foreground-scheduler-comparison)
[Automatic foreground assignment](ack-performance.md#automatic-foreground-assignment)
[Earlier GPU cooling steps](ack-performance.md#earlier-gpu-cooling-steps)
[SoC power allocator recovery](ack-performance.md#soc-power-allocator-recovery)
[Cooler start](ack-performance.md#cooler-start-with-the-stock-style-profile)
[Runtime GPU power-off](ack-performance.md#runtime-gpu-power-off-with-stock-range-cooling)
[Warm GPU suspend](ack-performance.md#short-gpu-idle-delay-with-warm-suspend-deferral)
[Automatic suspend and display diagnostics](ack-performance.md#automatic-suspend-before-scoring)
[Stock CPU residency and scheduler trial](ack-performance.md#stock-cpu-residency-during-graphics)
A 332 MHz feedback step eliminated sampled hard cuts in Graphics
Test 1, but the quiet overall score fell from 2,940 to 2,888 at
similar starting temperatures. The original 415 MHz floor is
restored. Live EMUI 9 counters verified per-core and cluster idle
residency on the middle cluster and coupled idle on the big cluster.
The guarded ACK trial matched the stock SP804 broadcast timer,
tickless idle and menu governor. PSCI rejected the ACK per-core
resume address. With the deeper states disabled, the tickless
build scored 2,828. The aligned identity-mapped entry still returned
`INVALID_ADDRESS`. An executable entry reached a different failure
with the CPU 4 wake task stalled between the low-address checkpoint
and the first identity-map checkpoint. Moving `IDMAP_TEXT` into
executable text as in Huawei's linker qualified individual and
concurrent wakes on all six eligible cores. This build uses stock
timer broadcast IPI 3 and skips primary diagnostics on idle resume.
With those states enabled, quiet Sling Shot Extreme scored 2,937
versus 2,828 on the earlier tickless WFI run. The native tests and
benchmark verified continued core-sleep residency. The opt-in
big-cluster profile qualified both
coupled wakes and recorded more than 1,300 successful requests per big
core without rejections around the scored run. Its 2,883 score started
3 °C warmer at the GPU than the per-core-only trial. Stock cluster
states for the little and middle clusters remain unported.
[Huawei EGL clock residency](ack-performance.md#clock-residency-with-huawei-egl)
[Stock CPU idle states](ack-performance.md#stock-cpu-idle-states)
[GPU clock and stock policy evidence](ack-performance.md#aggregate-gpu-votes-during-the-graphics-tests)
[PowerGenie board-budget selection](ack-performance.md#powergenie-board-budget-selection)
[3DMark allocation trial](ack-performance.md#stock-style-allocation-in-3dmark)
[Frame-temperature estimator](ack-performance.md#ack-frame-temperature-estimator)
[Combined timed recovery and DDR floor](ack-performance.md#combined-timed-recovery-and-ddr-floor)
[GPU thermal headroom feedback](ack-performance.md#gpu-thermal-headroom-feedback)
[Huawei renderer compatibility](ack-performance.md#huawei-renderer-compatibility)
[Native Mali job and EGL probe](ack-performance.md#guarded-mali-job-manager-probe)
[Huawei EGL display-buffer imports](ack-performance.md#huawei-egl-display-buffer-imports)
[Latched headroom and recovery](ack-performance.md#latched-headroom-in-3dmark)
[Shared ADC recovery and repeat](ack-performance.md#shared-adc-recovery)
[Scene 0 governor](ack-performance.md#scene-0-gpu-requests)

Sampling at 200 ms near the 415 MHz step and entering that step at
69 °C raised sustained fragment throughput by 2.3% without sampled
hard cuts. At matched temperatures, quiet 3DMark scored 2,370 against
2,371. Graphics rose 1.5% and Physics fell 5.9%. Keep the original
policy. [Thermal polling trial](ack-performance.md#gpu-thermal-polling-near-the-415-mhz-step)

Charge Inhibit scored 2,053 against 2,121 in the same-boot Auto
control, with similar warming. A warmer demo-off EMUI 9 run
scored 2,205 from 34.0 °C battery against the 35.2 °C Android 17
Auto result. Stock was still faster in Graphics Test 1
(25.95 versus 14.43 fps). The 4,019 stock result from 26.0 °C
remains the acceptance target.
At the nominal 490 MHz step, Panfrost rendered 256 small direct
indexed draws per frame in 1.77–1.84 ms against stock's 3.32–3.87 ms
with matching pixels. Mesa's GL worker stayed inactive with the
override enabled. Indirect submission took 2.82 ms on Panfrost.
The Sling Shot GLES library imports transform feedback calls and has
no identifiable indirect-draw entry points. Panfrost completed a
32,768-vertex transform feedback probe in 1.56–1.78 ms per round at
the 490 MHz step, against stock's 3.35–3.43 ms with all output words
matching. The capture-only comparison favors Panfrost.
Stock replaced a temporary 490 MHz ceiling during 3DMark. Three
Graphics Test 1 samples showed a 720 MHz request and cooling state
zero as the GPU rose from 60 to 80 °C. ACK limits the GPU earlier.
Compare how the stock and ACK policies budget GPU power during timed
workloads while preserving the ACK thermal safeguards.
An 830 MHz DDR floor preserved 2.133 GHz under GPU copy load. In a
same-boot 3DMark pair at 33.5 °C battery, it scored 2,224 versus 2,257
at 1.244 GHz, with nearly identical Graphics Test 1 rates.
Mali counters from a separate Android 17 replay put Graphics Test 1
fragment activity at 69% of active shader-core capacity, tiler activity
at 13% of active GPU cycles and execution engine starvation at 41% of
active shader-core capacity. About 47% of texture read beats required
external access. The matching stock replay recorded 703 million
active cycles per second in Graphics Test 1 against Android 17's
422 million, with similar external texture reads per frame.
Android 17 used about 18% more active cycles per frame in that test.
It also issued about 43% more tile unit writes per frame in Graphics
Test 2. The pending-writer invalidation patch reduced tile writes
by 32% in the cross-framebuffer probe with exact readback. The quiet
candidate scored 2,210. A separate replay changed benchmark tile
writes by less than 0.5%. Two batch-flush variants reduced empty
barrier cost but slowed a warmed graphics and compute probe. The
integrated drain variant scored 2,194. A depth-load replay found
zero loads attributable solely to unconditional, read-only
depth tests across about 98% of each timed graphics test. An
alpha-overdraw candidate matched render output and showed no
repeatable throughput gain on the opaque, blended or masked probes.
The framebuffer replay found 952 full-destination color blits and
11.74 GB of logical color loads over 32.611 seconds of Graphics
Test 2. All observed depth preloads covered the whole framebuffer.
An offscreen probe verified coherent color fetch through EXT on
Android 17 and through ARM on EMUI 9. Sling Shot includes an ARM
color-fetch branch. Its ES 3.1 engine feature query returned false in
all eight configurations tested on the stock driver. An opt-in driver
skips the destination preload when a full color blit defines the first
draw in a batch. The Android 17
probe matched stock pixels and confirmed removal of the logical loads.
The offscreen timing ranges overlapped. In a quiet same-boot pair,
the candidate scored 2,490 against 2,388 and raised Graphics Test 2
from 7.33 to 7.64 fps. Physics varied by 8.7%, and the candidate ran
first. Keep the change opt-in. The workload trace verified 1.113 GB of
logical destination loads removed in Graphics Test 2. Four serial
RGB10A2 downscales still account for a quarter of its sampled fragment
passes. An offscreen fused prototype was 27.3% faster and changed
pixels in randomized inputs. The version that preserved all checked
pixels was 20.1% slower than four blits.
[Framebuffer traffic and extension evidence](ack-performance.md#framebuffer-traffic-in-graphics-test-2)
In the sampled passes, 66.8% of the remaining Graphics Test 2 logical
color loads came from single-draw passes without depth attachments
or destination reads. An opt-in fullscreen-triangle preload candidate
omitted four attachment loads in a native probe with exact readback.
Its median across three simple fullscreen passes improved by 2.2%.
The quiet same-boot pair scored 2,433 enabled and 2,451 disabled.
The enabled run started 3 °C warmer at the GPU. Keep it opt-in.
[Fullscreen triangle trial](ack-performance.md#fullscreen-triangle-color-loads)
The benchmark shader capture found no backward transfers in 34
Graphics Test 1 fragment variants. The draw replay saw only the
full-occupancy register tier in Graphics Test 1. In Graphics Test 2,
a single 5,344-byte shader accounted for 90% of the half-occupancy
draws. Restricting if-conversion reduced its static register use
from 50 to 42 and preserved the half-occupancy tier. A host compile
that promoted application uniform-buffer reads eliminated the load
instructions in the three most submitted Graphics Test 1 shaders
and in the dominant half-occupancy Graphics Test 2 shader. Combining
the changes used 35 registers. A tighter compiler budget reached
30 registers with three scratch stores and three loads. In a quiet
same-boot pair with the tighter budget first, the score rose from
2,412 to 2,480 and Graphics Test 2 from 7.38 to 7.60 fps. The candidate
started 0.6 °C cooler at the battery and 1 °C warmer at the GPU.
A fixed-vote replay matched both color attachments and showed that
the scratch variant took 17% longer. Rematerialization reached 29
registers with zero scratch and matched all pixels. It took 22–23%
longer in three fixed-vote lighting inputs and added work inside
the volume loop. It scored 2,428 against the same-boot control's
2,376 with a 0.5 °C cooler battery start and a 0.4% gain in Graphics
Test 2. Computing uniform expressions in GPU staging passed the
buffer-update probe and scored 2,434 with the 32-register allocation.
It slowed the fixed-vote shader replay by 13–14%. Switching only the
prepared shader's hardware allocation to 64 registers matched all
pixels and ran 3.2–3.8% faster than the original shader across three
lighting inputs. With firmware logging also disabled, the prepared
64-register candidate scored 2,358 against 2,278 on the same boot.
Graphics Test 2 improved from 7.03 to 7.29 fps. The starting GPU
temperature was 45 °C for both, and battery temperatures differed by
0.1 °C. The captured stock volume loop used 71 tuples with 28
paired. The prepared shader used 78 tuples with 24 paired. Branch
fusion removed one tuple and sped up the fixed-vote replay by
0.4–0.5%. Loop rotation slowed the replay. A uniform-buffer hoisting
probe with known bound buffers reduced the loop to 74 tuples.
Combining it with branch fusion cut replay time by up to 2.4%
with identical attachments. The variant preserving conditional
reads gained 1.1% on one lighting input and lost 1.1% on another.
Moving the light-type decision outside the guarded loop cut one
path to 62 tuples and sped up that replay by 8.5%, with exact
fallback and zero-trip output. The other inputs were 0.6–2.3%
slower. A shared fallback preserved the fast path and also slowed
the other inputs. A quiet same-boot pair scored 2,384 with the
three-version policy and 2,418 with the current prepared driver.
Graphics Test 2 fell from 7.50 to 7.36 fps. Keep specialization
experimental and prioritize sustained GPU throughput within
the existing thermal safeguards.
Selecting a compact post-register-allocation schedule trimmed the
main volume loop from 78 to 76 tuples. Its fixed-vote replay took
1.9–2.2% less time across three lighting inputs with exact output.
The quiet same-boot pair scored 2,450 with the scheduler enabled and
2,436 with it disabled. Both recorded 7.62 fps in Graphics Test 2.
The candidate started 0.2 °C cooler at the battery, and most of the
overall difference came from Physics. Keep the scheduler experimental.
[Block scheduling trial](ack-performance.md#bifrost-uniform-slots-and-block-scheduling)
Prototype GPU-side uniform staging
preserved exact output and accelerated
large blended draws, while the 32 × 32 changing-range probe slowed
at the 480 MHz hardware vote. Batching cut the small-draw median by
6% compared with per-draw staging on a second boot and preserved
exact pixels. A process-mapping audit found that 3DMark inherited
the base driver from zygote despite seeing the candidate file
through a bind mount. A boot-staged driver with a per-context switch
made a quiet comparison possible at similar starting temperatures.
Staging scored 2,324 against 2,269 on the same boot, a 2.4% gain.
The diagnostic captures show roughly 46–48 times as many full-width
load/store reads per frame on Android 17 as on EMUI 9, with fewer
external load/store read beats. The stock compiler moved the UBO
loads for two matched GLSL pairs to separate
preparation binaries that use vector stores. Compare preparation
dispatch cost and shader-core read counters on the same Android 17
boot before changing the base driver's uniform policy.
PanVK's available features limited ANGLE to GLES 2.0 and prevented
Zink initialization.

Android 17 beat EMUI 9 in PCMark Work 3.1, scoring **9,591** against
**8,092** with all five workloads complete. The guarded image combines a
matched ART boot image, corrected CPU topology, the AVC gralloc fixes
and a bit-exact RGBX conversion. The Mesa 26.3.1 build that scored 2,143
in 3DMark also scored **9,577** in PCMark on the same boot.
The RGBX change reduced a 180-frame 1080p synthetic
export from 23.3 s to 5.70 s. The hardware codec paths still need ACK
integration.
[Benchmark setup and results](ack-performance.md)

## Verified milestone · Standalone Android 17 installation

The Mate 20 Pro booted Android 17 without a host launcher or return
watchdog, then booted again after the EMUI OS partitions were erased.
USB ADB, the launcher, writable Android 17 data and Google Play services
verified on the installed image. The stock backup hashes matched the
partitions before erasure. Old data cleanup freed 97 GiB, with some unreadable encrypted
EMUI entries still on the F2FS backing partition. The optional boot logger
and Perfetto were stopped after reboot.

Android 17 now mounts the full 108-GiB physical userdata partition as
`/data`. System, vendor and the radio extension occupy separate physical
partitions. Migrated data retained installed apps, and deleting the
duplicate on-phone images left 103 GiB available.

[Standalone boot and recovery](ack-persistent-data.md#standalone-android-17-boot) ·
[Boot and runtime logging](ack-performance.md#boot-logging-and-quiet-runtime) ·
[Google Apps](google-apps.md)

## Remaining milestones

### First on-device check · Reliable charging

Verify net charge gain on the installed signed build with the Huawei wall
adapter and the display off. Record the kernel, battery temperature, source
limit, battery current and charge-counter change. Check PC USB separately.
If the wall test stalls below the taper range, compare the detected source
and charge-control state before changing the kernel. Repeat on the matching
Vanilla and GApps builds. [Charging evidence](ack-charging-thermal.md)

### Qualify a shareable LYA-L29 alpha

The tracked source tree excludes lab data and firmware binaries. The
camera-deferred extraction verified 132 shared inputs against the EMUI
9.1.0.358 and EMUI 12.0.0.142 references. A fresh Soong output directory reproduced all 14 R18
libraries byte for byte. The two user products share that bootstrap.
Both build commands include the Huawei Camera app and capture provider
when the verified EMUI 9 ISP partition is available. The pinned downloads
supply the APKs and tuning libraries. Both product configurations selected
the camera packages and all five firmware and tuning files. A targeted
Vanilla build installed the 24 rebuilt APKs and verified the capture
provider in the build output. Rebuild and sign both target-files packages,
then qualify capture and a fresh installation with each handset's own
factory calibration.
[Build guide](build.md)

Qualify the shortest install path from stock LYA-L29 C432 without the
prototype's private backup. Huawei's official HiSuite rollback from
EMUI 12.0.0.142 to 11.0.0.200 booted successfully through the Linux client.
The handset reached the Huawei setup wizard and ADB confirmed the new build.
Qualify the return to EMUI 9 before choosing a stock baseline.
The installation trial must reach the LineageOS setup wizard with a confirmed
normal bootloader unlock. Use the same release package per variant for each
matching handset.
Read the required factory records from the handset's NVME partition and
qualify Wi-Fi, battery readings and motion sensors with that handset's data.
The signed Vanilla and GApps kernels built and passed VINTF checks with the
read-only NVME path. An offline reader check matched the 19 WLAN records
from four archived NVME images to the verified EMUI capture. Boot and
hardware qualification on a handset remain open.
[Reference preflight](ack-alpha-preview.md#reference-for-the-first-install-trial)
[Verified rollback offer](huawei-lya-l29-firmware-urls.md#query-older-releases)

Remove the ISP readback requirement by adapting the HISP200 reset window
and shared parameters to the EMUI 12.0.0.170 download. Require ISP startup,
live preview and a saved JPEG with the downloaded firmware before making
it the build input. [ISP firmware preparation](ack-camera.md#firmware-preparation)

The internal key-free, Google Apps-free system preview derives from the verified
standalone full-storage image and passes offline EXT4 and content checks.
A personalized in-place trial reached the LineageOS welcome screen on the
prototype with fresh app data and the full physical userdata partition.
The quiet previews override AOSP's automatic Perfetto start on fresh userdata.
The local Google Apps variant reached Google Setup Wizard with Play Store and
Play services registered, the full userdata mount, and tracing off from first boot.
Assemble kernel, vendor, and radio from each tester's verified firmware and
calibration. The prototype returned to boot-complete EMUI 9 after restoring
the stock images on the existing layout and resetting userdata. Qualify fresh
installation and stock restoration on a second matching LYA-L29 before
releasing a flashable package.
[Alpha preview and preflight](ack-alpha-preview.md)

### Qualify the installed image for regular use

The Vanilla and GApps `user` products now share the ACK Mali hardware
configuration, Huawei Camera, vendor policy and quiet tracing defaults.
The release signer validates the selected variant and its Google package
selection. Verify encrypted userdata, KeyMint, enforcing SELinux, normal
ART settings and signed updates for both builds.
Check credential unlock, update data retention, calls, data, Wi-Fi, charging
and resume on the installed images. Check Google Apps in the GApps build
and record CTS/VTS results for both.

Use the verified rooted ACK profiles as the hardware and stability reference.
Qualify each working feature on the signed builds, including cold boot and
resume for features with a power-state dependency. Compare the same 3DMark
and PCMark workloads at matching display settings and starting temperature.
Record the actual kernel and renderer for each comparison. The export checks
cover the rooted reference and both signed user variants.
[Benchmark procedure](ack-performance.md#rooted-to-signed-benchmark-comparison)

The signed Vanilla and GApps graphics trials pair the Huawei R18 EGL
runtime from the 4,028-point root benchmark with the guarded KBase path.
Both compact trials passed AVB and the 32-bit and 64-bit load checks with
Android's Bionic linker in an isolated SP-HAL namespace on the host.
Both standard `user` products can select the R18 profile with the reference
compositor settings. The Vanilla module build installed all 14 verified
EGL files and the expected properties and SELinux labels. GApps resolved
the same modules and properties. The tuned compact trials carry those
properties in their signed system images. Installation preflight checks
each kernel's GPU backend against its handoff. Mesa and Panfrost remain
the default pending handset results. Build the matched KBase kernels
after fresh recovery calibration. Qualify EGL startup under enforcing
SELinux, window presentation and suspend and resume. Compare against the
root build with matched GPU and compositor settings.
[Signed graphics trials](ack-performance.md#signed-r18-graphics-trials)

Both signed products select the PN80T reader HAL, Android's NFC feature XML
and the standard enforcing NFC service domain. The signed handoff manifest
selects the matching driver at ACK build time. The normal Vanilla build
compiled the HAL and its file labels, and its generated NFC declaration
passed VINTF against the signed Vanilla WLAN and USB test metadata and
kernel `50d84aa5`. Both signed products now select host card emulation over
NFC-A, NFC-B and NFC-F with the stock PN80T listen mask. Verify physical
NFC-A detection, an NDEF write and readback, host emulation and the NFC
Settings switch on both products.
[NFC bring-up](ack-nfc.md)

Both signed products select the HI1103 Bluetooth HCI service and advertise
classic Bluetooth and BLE. The service uses the regular Bluetooth HAL
domain and the matched ACK handoff enables BFGX UART4. Vanilla compiled the
HAL, device rules and file contexts. GApps resolves the same Bluetooth inputs.
The Bluetooth, NFC and Sensors declarations passed the combined VINTF
check against reference kernel `50d84aa5`. Both signed test packages
can now apply the device's factory Bluetooth address after HCI reset.
Verify the address, discovery, coexistence with Wi-Fi, pairing, audio
and resume on both signed products.
[Bluetooth bring-up](ack-bluetooth.md)

Both signed products select the same speaker, microphone and cellular voice
routes. The Vanilla `user` build compiled the Audio APEX, the init-managed
brokers and enforcing vendor policy. GApps resolves the same audio inputs.
Both compact audio trials passed AVB, vendor EXT4, SELinux, Audio APEX
signature and native dependency checks. VINTF passed with reference ACK
kernel `50d84aa5`. Each handoff reuses its verified GNSS first-stage init
after matching the ART parent, fstab and signed system hash. Build the
matching audio-enabled ACK kernels after a fresh recovery calibration
capture. Verify Music playback, Recorder capture and microphone privacy,
and a two-way Slot 1 call with mute on both products, including after cold
boot and resume.
[Vanilla audio trial](../work/ack-fingerprint/release-integration/vanilla-audio-test/verified-package.json) ·
[GApps audio trial](../work/ack-fingerprint/release-integration/gapps-audio-test/verified-package.json) ·
[Signed audio integration](ack-speaker-playback.md#signed-user-builds)

Both signed products select the AIDL vibrator service. The handoff enables
the HI6421v700/RT5112 driver and its timed-output attribute. The Vanilla
`user` build compiled the HAL and its file label, and GApps selects the same
inputs. Both compact trials add the vibrator to the signed audio packages
and passed AVB, vendor EXT4, SELinux, native dependency and VINTF checks.
VINTF used reference ACK kernel `50d84aa5`. Build the matched kernels after
a fresh recovery calibration capture. Qualify timed pulses, cancellation,
touch haptics, notification patterns and resume through Android's vibrator
manager. Verify NFC detection on the shared I2C4 controller.
[Vanilla vibrator trial](../work/ack-fingerprint/release-integration/vanilla-vibrator-test/verified-package.json) ·
[GApps vibrator trial](../work/ack-fingerprint/release-integration/gapps-vibrator-test/verified-package.json) ·
[Vibrator bring-up](ack-vibrator.md#signed-user-builds)

Both signed products select the HISP200 capture provider and the MP3331
torch and still-flash driver. The Vanilla `user` build compiled the
provider, the JPEG allocator and enforcing vendor policy. GApps selects
the same inputs. Both compact trials passed AVB, vendor EXT4, SELinux,
native dependency and VINTF checks with reference ACK kernel `50d84aa5`.
The dependency check covered the minigbm allocator. The trials use
the verified ISP firmware and four Lite-On tuning files. Build the matched
ACK kernels after fresh recovery calibration. Qualify Huawei Camera,
front and rear JPEG capture, the three rear focal lengths, shutter flash,
the Quick Settings torch and resume on both products.
[Vanilla camera trial](../work/ack-fingerprint/release-integration/vanilla-camera-test/verified-package.json) ·
[GApps camera trial](../work/ack-fingerprint/release-integration/gapps-camera-test/verified-package.json) ·
[Signed capture and flashlight](ack-camera.md#signed-capture-and-flashlight)

Both user products now select the ACK USB port HAL and FunctionFS setup.
The HAL uses the managed BC1.2 source to recognize a data cable while ADB
is off. ADB defaults to off and uses Android's regular host authorization.
The normal Vanilla `user` build compiled the USB port service, HI1103
initializer and enforcing policy, and installed the LYA USB init file.
The USB VINTF fragment passed the host compatibility check. Verify that
File Transfer appears with ADB off, that a file survives an MTP round trip,
and that enabling USB debugging requires host authorization under both
signed builds.

The private signed Vanilla and GApps hardware trials combine WLAN, USB,
the Sensors HAL, adaptive brightness, NFC, Bluetooth and GNSS. Both image
sets passed filesystem, AVB, payload and enforcing policy checks. The GApps
trial preserves its original Google APKs byte for byte and retains its CAS
APEX. GNSS uses the pinned EMUI 9 receiver runtime. The signed Runtime APEX
preserves its contents apart from the updated linkerconfig for the two GNSS
executables. Signing preflight checks the linkerconfig path selected by
Android init. Both sets of declarations passed VINTF with reference kernel
`50d84aa5`. Each handoff selects the PN80T driver and BFGX UART and requires
sensor calibration. Both image sets can be reconstructed byte for byte from
their compact deltas and local signed bases. Build the matching ACK kernels
after a fresh recovery calibration capture. Qualify a physical GNSS fix,
location off and on, coexistence with Wi-Fi and Bluetooth, and resume on both.
The common kernel now exposes the PMIC time counter used by the stock GNSS
daemon. Verify that time aiding improves reacquisition after suspend.
[Vanilla test package](../work/ack-fingerprint/release-integration/vanilla-gnss-test/verified-package.json) ·
[GApps test package](../work/ack-fingerprint/release-integration/gapps-gnss-test/verified-package.json) ·
[GNSS bring-up](ack-gnss.md)

On the 62-GiB build host, a 24-job release build exhausted RAM and swap while
running R8. For both variants, apply the
[release build](../device/huawei/lya_ack/patches/release-build-series.json) and
[KeyMint compatibility](../device/huawei/lya_ack/patches/keymint-compat-series.json)
patch series using `scripts/apply_patches.py --series`. Set
`NINJA_HIGHMEM_NUM_JOBS=3`. Keep `-j24` and run the build in a
`systemd-run --user --scope` scope with `MemoryHigh=38G`, `MemoryMax=40G`
and `MemorySwapMax=4G`.

The paired Vanilla and GApps TrustedCore `user/release-keys` archives ending in
`-trustedcore-libteec-path-target-files.zip` passed host AVB and payload checks.
The internal Vanilla follow-up verified the journaled TrustedCore store and
reached the KeyMint process with the linker and loop-device fixes under
enforcing SELinux. Vold still waited for Keystore maintenance. The service
log from the subsequent process-policy trial confirmed that `teecd` can
read the KeyMint caller's context and rejects it at the Huawei native client
allowlist. EMUI 9 passed a hardware-backed AES-GCM control through Huawei's
Keymaster 3.0 service. Host checks on both signed metadata sets accept that
service at device FCM 7 with kernel FCM 202604 and the ACK kernel. Signed
Vanilla has since generated and used a boot-level key through Huawei
Keymaster. Credential-bound keys and signed GApps still need device tests.

LineageOS 24.0 `lineage_lya_ack_mali_gapps-aosp_current-user` compiled with
`target-files-package` and `otatools`. The earlier GApps archive is
`work/ack-signed-user/lineage-24.0-lya-android17-user-signed-target-files.zip`.
Offline verification confirmed the system and vendor AVB hashtrees, the
framework and 43 APEX container signatures, unchanged Google-signed APKs,
`user/release-keys`, and Perfetto off by default. The `user` target omits the
debug software KeyMint service. A handset boot trial needs a matched boot
handoff, a working KeyMint provider and enforcing SELinux policy.

The Camera update is in
`work/ack-signed-user/lineage-24.0-lya-android17-user-camera-signed-target-files.zip`.
The rebuilt `user/release-keys` archive passed both AVB hashtree and EXT4
checks. All 24 Huawei Camera APKs in `system.img` matched the locally
signed inputs. The archive's vendor image still needs the camera provider
for hardware capture. [Camera preinstall](ack-camera.md#firmware-preinstall)

Google Play's built-in check returned `Labels: []` on the installed Android 17
GApps `userdebug/test-keys` build, and the Play Store reported the device as
uncertified. The installed build uses software KeyMint. Google's
`MEETS_STRONG_INTEGRITY` verdict on Android 13 and later requires a certified
manufacturer image, hardware-backed proof of a locked bootloader, and security
updates within the last year across the device partitions.
[Google Play device integrity requirements](https://developer.android.com/google/play/integrity/verdicts)

### Finish power and display qualification

The unified ACK source now implements LYA hardware power-off through the
stock protected POWER_HOLD line. The staged driver and DT passed host checks.
The installed alpha fell from 52% to 7% after a user-requested shutdown.
Verify low unplugged off-state current, cold power-key boot and the
charger-connected shutdown path. [Shutdown evidence](ack-charging-thermal.md#standalone-hardware-power-off)

The signed Vanilla and GApps suspend trials now pair USB cold re-entry,
UFS hibernation and the WLAN transport handshake. A boot wake lock holds
suspend until the Android services are ready. Both retained Wi-Fi packages
use the vendor supplicant overlay and the ordinary Android power-save
request. They passed AVB and the offline checks of the enforcing SELinux
policies. Qualify boot, resume and retained Wi-Fi wake on the handset
with the paired kernels after fresh recovery calibration.
[Signed suspend trials](ack-persistent-data.md#system-suspend-in-the-signed-user-trials)

The guarded, source-managed trial detected a physical USB data port to wall
charger swap, gained battery charge during four RTC-woken sleep intervals,
and woke from unplugged suspend when USB was attached. A follow-up fixed
Wi-Fi reopen after consecutive sleeps with the PCIe port off. The same
boot recovered Wi-Fi, USB ADB and UFS. Opt-in station power save also let
Android sleep with Wi-Fi enabled. The saved network rejoined on wake, with
Internet traffic verified after clearing a stale Android routing owner.
A separate wall adapter delivered net charge at the guarded 470 mA input
limit, but the battery never reached the taper threshold in the capture.
The wall adapter also woke an unplugged s2idle through the PMIC. Android and
Wi-Fi ADB returned on the same boot, and the owner saw the screen wake.
The opt-in 900 mA DCP input and the 470 mA suspend downgrade passed on the
handset. A wall-powered connected cycle restored Wi-Fi routing and UFS.
Ordinary idle exposed repeated pre-suspend association teardown and Android's
screen-off rejoin limit. On the guarded WoWLAN build the station kept its
association, address and route across two machine-suspend intervals, woke on
a LAN packet through the WLAN GPIO, and handled two early GPIO events after
PCI resume. The same build kept Wi-Fi reachable during wall charging and
frequent debug-packet wakes. The `--retained-wifi-standby` launcher selection
passed guarded startup with its Wi-Fi settings live. The handset held the
new five-second charge-settling intervals and completed four wall-powered
s2idle cycles. Hi6523 reached hardware DONE at about 4.373 V with the Android
dual-SIM retry loop paused. The matched framework retry fix then reached
hardware DONE and Android Full on the USB data port and wall adapter at the
default 470 mA input setting with the phone service running normally. The
wall trial recovered through an RTC wake and fresh taper after a screen-wake
load reset EOC. Unplugged s2idle recovered on USB attach with Wi-Fi retained.
The same-epoch DCP recheck preserved DONE across RTC-woken machine suspend.
The USB ONLINE resume fix addressed a false Android plug-in wake on the
unchanged wall adapter. The combined build held hardware DONE through
repeated wall-powered standby, including temporary battery draw and input
current limiting after resume.
Verify voltage-droop fallback and autonomous recharge on the handset.
The installed full-storage build now enables USB source management and can
request standalone handoff without a UDC. On the prototype it classified the
PC port as SDP, kept USB ADB, and gained charge at the 470 mA input limit.
The physical wall-adapter swap classified DCP and gained charge at 470 mA.
The guarded 900 mA input mode also passed on that boot. Qualify cold boot on
the adapter. The calibrated Hi6523 ADC now confirms 5 V operation on the
installed baseline. A live FCP trial on Android 17 held 8.619 V at the
1,600 mA input setting, delivered 1.732 A net to the battery and
returned to 5.044 V on the same wall attachment. Verify automatic FCP
entry and cold boot on the default-enabled build. The shared source now
keeps 5 V while a battery sample is outside the FCP window and can enter
9 V on the same attachment when the battery qualifies. Host tests passed.
A reboot on the Huawei wall charger reached Android on the preceding build.
The next handset trial can use `source_rescan` renegotiation to verify SCP
hardware and return to FCP on the same wall attachment.
The unified build stages the BQ25970 and RT9748 with both power paths
inhibited. Both inhibit states and the BQ25970 protection profile
passed handset readback on PC USB. The archived Huawei SCP verifier
registered on Android 17 as the system user. The tested wall adapter
reported legacy low-voltage SCP with 3.4–5.5 V and 0.5–5 A ranges.
Qualify the RT9748 path on this adapter and the BQ25970 path with a
switch-capacitor adapter.
The low-voltage trial now checks RT9748 identity, protection readback
and ADC measurements with the switch off. The battery-current scale
uses the factory 2 mΩ value. A separate low-voltage SCP trial requests 4.7 V
with both stages inhibited, compares adapter and Hi6523 readings, and
returns to 5 V. Verify the readbacks and transitions on the handset.
The installed build returned three successive BQ25970 voltage samples
with the pump inhibited on PC USB.
Verify that BQ25970 VAC remains a reliable adapter-side reading while the
normal path is isolated. Use that result to qualify the return to 5 V
before reconnecting the normal path, then test direct-charge current control.
[Fast-charge references and VBUS measurements](ack-charging-thermal.md#huawei-fast-charging)
The RTC-backed watchdog woke the handset from s2idle at expiry and
returned to rooted EMUI with both stock partition hashes verified.
The owner confirmed Power-button wake and unlocked with the existing
pattern. The matched Gatekeeper service stayed registered through standby
and USB reconnection near the end of the guarded trial.
Later connected standby exposed a firmware wake timeout on an existing
5 GHz link. With the HCC transfer ordering fix, the handset kept its
association through wired and wall-powered standby, including WLAN GPIO
and RTC wakes. Wi-Fi ADB still responded past the previous failure uptime
after 86 successful suspends on the same boot.
Verify DSS cold release and display, input, Wi-Fi, USB and UFS recovery
after sleep. Finish Wi-Fi regulatory handling, power management and P2P.
[Charging and thermal management](ack-charging-thermal.md) ·
[Display reliability](ack-display-reliability.md) · [Wi-Fi](ack-wifi-bringup.md)

### Complete phone hardware integration

Beauty and Documents saved JPEGs and rear Video
saved a short silent H.264 clip. Qualify continuous recording with sound,
Huawei specialty modes, Huawei shutter flash, low-light Auto flash and
flash white balance.
[Camera bring-up](ack-camera.md)

The default Android 17 profile captures stereo from the built-in MIC4 and
MIC3 in LineageOS Recorder, including after reopening the app. The Android
microphone privacy switch silenced capture and restoring access resumed it.
Audible speech remains to be qualified.
[Microphone bring-up](ack-speaker-playback.md#built-in-microphone-capture)

The Android 17 motion profile delivers calibrated LSM6DSM accelerometer
and gyroscope samples through SensorManager at approximately 50 Hz.
The rest readings match EMUI, and both streams reopen on the same boot.
Qualify a controlled physical tilt and turn. [Motion sensors](ack-motion.md)

Android 17 with Google Apps now reads calibrated APDS9253 lux through the
Sensors HAL and shows Adaptive Brightness in Display settings with the stock
BOE panel curve. The panel dimmed and brightened in a physical cover and
uncover test, and Android resumed automatic brightness after screen sleep
and wake. The same image now configures the TMF8701 with factory calibration
and delivers wake-up proximity through SensorManager. Physical cover and
uncover produced 0 cm and 5 cm readings and blanked and restored the panel
under Android's proximity wake lock.
[Sensor evidence](ack-motion.md#ambient-light-and-proximity)

Both signed `user` products now select the same Sensors AIDL v3 HAL and
the BOE automatic-brightness overlay. The HAL starts the integrated hub
as the system user with confined access to its sysfs and event interfaces.
The normal Vanilla build compiled the HAL, overlay and enforcing policy.
The assembled sensors declaration passed the VINTF check against ACK
kernel `50d84aa5`, which contains the matching calibration records and
mailbox wake IRQ. GApps resolves the same build inputs. Verify the four
streams through SensorManager on both signed products, including brightness
after wake and proximity display blanking and wake from suspend.

Android 17 still needs these sensors and motion events on the unified baseline.

- **AKM AK09918 magnetometer.** The hub driver and Sensors HAL now support
  the calibrated magnetic-field stream. Capture the saved `msensor` record
  and verify field samples and compass headings during controlled turns
  before advertising the feature. [Magnetometer bring-up](ack-motion.md#ak09918-magnetometer)
- **Bosch BMP380 barometer.** The hub driver and Sensors HAL now support a
  calibrated pressure stream in both products. Capture AIRDATA from the
  handset and verify pressure readings and derived altitude change against a
  reference. [Barometer bring-up](ack-motion.md#bmp380-barometer)
- **Semtech SX9323 capacitive proximity.** The unified kernel can load the
  stock chip and radio tables when supplied with the handset's factory
  calibration. Capture `Csensor`, verify the MCU acknowledgements, then
  compare near and far modem indications with EMUI before enabling the
  profile by default. [Radio proximity](ack-motion.md#sx9323-radio-proximity)
- **Step counter, step detector, and significant motion.** The hub driver
  and Sensors HAL now support all three through the shared signed builds.
  Verify that a measured walk advances the cumulative count and produces a
  detector event per step. Check that significant motion wakes the phone
  from suspend once per activation and can be rearmed.
  [Motion events](ack-motion.md#step-events-and-significant-motion)

Qualify IMS/VoLTE, Bluetooth pairing and audio, assisted GNSS and GNSS
across suspend, camera/ISP and codecs, NFC writes and
card emulation. [Hardware audit](kernel-ack-hardware-audit.md)

Stock EMUI confirms the Goodix 1204 optical fingerprint sensor and BOE
R66451 panel. On Android 17 the opt-in ACK driver bound, verified power
readback and exposed the IRQ controls. Android 17 identified the panel as
VN2, submitted the matching illumination commands and restored normal
brightness on cancel and timeout. The stock readiness ioctl now succeeds
after two hardware TE interrupts. The stock TrustedCore agents ran alongside
the Goodix driver with temporary secure storage and the modem off. The stock
fingerprint and Gatekeeper HALs linked in that guest on Android 17. The
sensor-hub firmware reached full-MCU ready with the stock fingerprint and
touch dependencies. It read the Baikal SPI ID and accepted the Goodix
configuration once the under-display application was loaded. The hub device
delivered a response to the stock finger-up query and a local cancellation
record. The stock Synaptics configuration resolved the firmware stop timeout.
The stock HAL opened both device nodes and passed the signed sensor-info
application load. The HAL read the real Goodix 1204 sensor ID and opened
the selected signed Baikal application. The separate storage-agent reply
completed initialization and the HAL opened the Goodix module in the
temporary storage guest. A private stock panel-name view selected the BOE
fallback illumination level, and the HAL stayed live after the secure
panel-info error. Both stock HIDL fingerprint interfaces registered. The
stock Gatekeeper generated a token for a real Goodix challenge with
isolated storage. The HAL started enrollment with that token and canceled
before taking a sample. The maintained fingerprint session registers the
real HIDL provider in Android 17 and Settings reaches credential setup.
SystemUI's overlay diagnostic switched on the panel illumination and
restored it on release. The physical trial hit a DRM frame-retirement
timeout during framework restart. The driver now retries the stalled frame
with its buffers pinned. The next Android 17 trial passed framework restart
and screen-off/wake. The next physical enrollment reached the sensor-hub
finger-down event, then timed out waiting for optical readiness and failed
secure enrollment. With the HIDL acknowledgement, a physical retry
reached Goodix image preprocessing and hit the TrustedCore preemption
limit. With 100,000 entries the next physical attempt spent 16 seconds
in secure enrollment before failing. ACK now polls and resumes pending
userspace calls within the existing deadline. The physical retry reached
Goodix preprocessing with below-threshold raw brightness, then the
fingerprint HAL exited after the secure timeout. Android remained running
and unlocked. The RMI4 status-read error is rate-limited to preserve timeout
diagnostics. The v5 framework waits for the white dot to appear on the
panel and for two fresh TE interrupts before acknowledging Goodix. The v5
physical trial passed the secure image check with raw brightness above
threshold. Enrollment still failed after about 15 seconds in secure
preprocessing, and Android stayed up. A second v5 trial preserved the
kernel's enrollment command timeout and showed a touchscreen I²C IRQ
storm beginning on contact. A stock EMUI physical enrollment completed,
with secure processing returning in 120–201 ms on CPUs 6 and 7. The
ACK failures ran on CPU0. The masked IRQ backoff cut failed callbacks
from about 100,000 to 148 per five seconds. The same secure command timed
out with zero wakes after a bright sample. Resolve the secure execution
and wake path and restore the AP touchscreen bus after contact. Routing
Baikal calls to CPU6 stalled command `0x29` before HAL registration in a
guarded boot. Restoring CPU0 recovered HAL startup. The current build
holds the verified touchscreen semaphore across read retries, restores
EMUI's I²C7 pin handoff and checks the secure reply ring at the final
deadline. A guarded smoke boot verified HAL registration and the
TrustedCore counters at idle and found the physical touchscreen with both
pin states present. The physical retry stayed on the same boot and the
touchscreen interrupt burst ended. Secure processing still timed out after
a bright capture. The IRQ delivered one shadow event, and firmware
published zero wakes. The HAL used the live charger value in a second
physical retry and the same command timed out. Routing only Baikal
enrollment processing to CPU6 retained HAL startup and optical capture,
but the first touch timed out before the secure app logged enrollment.
Moving TrustedCore's power and clock transitions to the command CPU
reproduced the timeout before enrollment. The notification shade opened
and closed on the same boot after the timeout. Routing both capture and
enrollment to CPU6 caused the timeout to move to capture, before the
secure app logged entry. The build restores CPU0, which previously
reached enrollment preprocessing, and passes the TrustedCore host checks.
The phone returned to verified EMUI. Installed EMUI uses a 16-byte
receive interrupt threshold on I²C7. The ACK fingerprint profile now
uses that threshold with short-read draining and receive FIFO flow
control. The physical test reduced I²C7 interrupts per touchscreen IRQ
from about 112 to 11. With a bright capture, secure enrollment still
timed out in preprocessing after the raw-data check. Moving I²C7 IRQs to
CPU1 cut TrustedCore preemptions from 701 to 186. The same secure stage
still timed out without a completion wake. ACK now handles FIQ shadow
requests synchronously in the notification worker, matching the installed
EMUI kernel. The instrumented build distinguishes FIQ from ordinary
shadow requests and records the first secure-call outcome. Hardware
validation reproduced the timeout with one ordinary shadow request and
zero FIQs. The request was already visible about 15 seconds before the
timeout. The diagnostic build records the ordinary queue result, worker
startup and entry into the first SMC. The test window opens after the
settings framework finishes drawing.
ACK now forwards the opaque ordinary shadow target as stock EMUI does.
The diagnostic HAL starts on CPU0 so its secure calls can run in the
calling thread, as they do on EMUI. A guarded boot verified all three
HAL threads pinned to CPU0, both HIDL interfaces and Gatekeeper. A
physical test completed enrollment and saved one fingerprint. All 30
ordinary shadow targets were zero and queued successfully. Settings
crashed on a graphics allocation failure after confirmation. A prepared
fingerprint bundle handles failed EGL surface recreation. A guarded
reboot retained the secure fingerprint template and verified the patched
renderer and notification shade. Reopening an expired session restored
Gatekeeper, and the original Android 17 pattern unlocked the phone. On
relock the HAL started authentication with the retained template. A
physical v6 trial completed another enrollment after ten non-matching
attempts. Opening Screen lock Settings reproduced an `ENOMEM` allocation
failure and a RenderThread abort with no native surface. The v7 bundle
requests a relayout and skips the frame when the drawable surface is lost.
The user verified Screen lock Settings and unlocked the phone with the
enrolled finger on v7. Android stayed locked on the preceding non-match,
and illumination returned to normal after capture. Confirm rejection
using a known unenrolled finger. A v8 adapter fix completes single
fingerprint removal when other templates remain. Host checks passed.
Verify removal and the next lock-screen authentication on the phone.
[Fingerprint bring-up](ack-fingerprint.md)

The shared ACK sources incorporate the optical framework patches and Mali
panel permissions. A unified kernel with Goodix and the calibrated sensors
compiled successfully. The Huawei-backed Gatekeeper AIDL adapter compiled
and its manifest passed FCM 202604. The stock fingerprint, Gatekeeper and
Keymaster HIDL declarations failed their compatibility checks. The
preserved Huawei secure-storage partition mounted read-only on ACK. The
Huawei-backed KeyMint AIDL V1 adapter compiled and passed FCM 202604 with
Gatekeeper. The Goodix AIDL V3 service and shared panel framework compiled.
All three AIDL declarations and the stock libteec endpoint passed FCM 202604.
The stock Keymaster C module relocated in a private VNDK 28 namespace.
A journaled EXT4 store backed by userdata retained a test write on remount.
Both `user` configurations select the verified OEM runtime and all three
AIDL providers. The shared signed handoff starts the TrustedCore kernel
driver after binding private modem NV. Init verifies the store, starts the
agents and KeyMint, then starts Gatekeeper and Goodix at the boot event.
Both release-signed `user` bundles passed host verification and now use
SP805 watchdog ownership. Native recovery stayed up through 19 watchdog
reloads. Vanilla installed with verified partition readback and booted
past the former reset point, then waited for the Keystore maintenance
service. Both signed bundles include the corrected TrustedCore loop
backing-path check and passed host verification. The Vanilla startup log
identified denied loop-device relabeling and missing libraries in all three
early authentication processes. With the linker and loop fixes, Vanilla
reached the relocated KeyMint process under enforcing SELinux. The
client-list service log identified a denied read of the KeyMint process
context. With the targeted `process getattr` fix installed, the recovered
Vanilla log confirms the context was read and the Huawei native allowlist
rejected the caller. The shared `user` configuration now wraps the original
Keymaster 3.0 service through HwBinder and leaves the TrustedCore session in
Huawei's process. Both metadata sets pass at device FCM 7 with kernel FCM
202604 derived from the Android 17 ACK release string. In the first signed
Vanilla boot, `teecd` also rejected the relocated original service in its
stock SELinux domain. Both `user` configurations now install the service at
its original path and scope the legacy linker section to that executable.
The signed Vanilla trial and matched ACK kernel passed host compatibility
checks. Synced startup logs from the installed trial show that the
stock-path service finds Huawei's module and then fails to open the
Keymaster session with result `0xd`, origin `1`. `teecd` also rejects the
caller. The EMUI 9 client returns that result before issuing the session
ioctl. ACK now handles the stock Keymaster resident-app lookup in the EMUI
request layout. The follow-up Vanilla boot opened a hardware session and
registered Keymaster over HwBinder. Its AIDL KeyMint instance remained
absent. The signed Vendor image had stale init paths for all three LYA
authentication HALs. Signing and handoff now check those paths. The
repacked Vanilla Vendor let Keystore2 register and use the TrustedCore
backend for its boot-level key. Recovery retrieved 32 matching
SurfaceFlinger crash reports. The signed images select Mesa EGL with
Panfrost, while the trial kernel and its startup guard expected Huawei
KBase. Signed handoffs now select Panfrost in both early readiness checks.
Vanilla reached the LineageOS animation with the corrected setup and
Panfrost kernel, then stayed in the animation without Android ADB.
Recovery retrieved 155 framework crashes showing that `BiometricService`
could not obtain the system Gatekeeper service during `system_server`
startup. The next capture confirmed that init starts the vendor Gatekeeper
and Goodix processes and that both exit with status 1 before registering.
Separate service logs showed both packaged binaries still used the old
private linker namespace, where their Huawei modules could not find
`libc.so`. Signed packaging now requires the existing exported-namespace
loader for both providers. Vanilla boot `5f766e0d` loaded both Huawei
modules, then SELinux blocked `teecd` from reading the callers' process
contexts. Both providers exited and the missing Gatekeeper service caused
`system_server` to restart. The shared vendor policy grants the context
lookup for these two domains under enforcing SELinux. The signed Vanilla
trial passed AVB and VINTF checks, installed and reached the LineageOS
animation without Android ADB. Boot `aff09167` confirmed that Huawei's
daemon read both process contexts and rejected both AIDL providers at its
native client check. The original Gatekeeper and Goodix HIDL declarations
pass VINTF at device FCM 7 with kernel FCM 202604, and both stock binaries
link with their legacy dependencies on the host. Both `user` products now
select the original Huawei Gatekeeper at its stock path. In Vanilla boot
`d747f7d8` it stayed running, and Android passed BiometricService startup.
In that trial, Huawei Keymaster rejected the AES-GCM import for
LockSettings' synthetic-password protector, including the retry without
rollback resistance. EMUI 9 boot `c74fa7d7` passed hardware
AES-256-GCM generation and all three raw import controls, including
decrypt-only AES-128 and AES-256. Stock Keymaster also accepted both the
Android 9 and Android 17 authorization orders for the same AES-256 input.
Adding Keystore2's `CREATION_DATETIME` reproduced the same TrustedCore
failure for both AES import and HMAC generation on EMUI 9. The shared
adapter now omits this informational tag for those two requests. The
signed Vanilla trial passed AVB, handoff and VINTF checks and installed
with kernel `ecba72b6`. In boot `171978b0`, both protector attempts stopped
in the Keymaster session loader with `0xd`, origin 1, before the hardware
import command. Boot `5e364a48` with kernel `4a339c0e` reproduced the
loader failure. The corrected capture from boot `5e6dabda` showed an
earlier Keymaster import-mismatch reply quarantining the mailbox because
its operation metadata changed. ACK preserves the original allocation
for that reply and propagates the import-mismatch error. The matching
host regression passed. Kernel `0f2902af` reached the Vanilla setup wizard
with the previous signed System and Vendor. Native recovery `8f71739e`
retrieved the reported setup crash. `NetworkSetupActivity` opened after
language selection, then Settings dereferenced a null `WifiManager` in
airplane mode. The signed image contains the Wi-Fi APEX but omits the
Wi-Fi feature declaration and vendor integration. The Settings controller
now treats an unavailable manager as Wi-Fi off. Recovery `8f71739e`
installed the corrected, release-signed Settings APK with kernel `06f3daea`.
The recorded boot reached the language list. The one-shot test stopped at
the regional `English (Germany)` entry because it matched only `English`.
The operator selected that entry and reproduced the return to Welcome.
Recovery `82f0f27d` retrieved four Settings crashes from boot `4bc6f019`.
The second dereference is `InternetUpdater.updateInternetType()` when
airplane mode is active and there is no active network. Both checks are
present in the new Settings DEX. The signed System passed AVB and the
recalibrated kernel `50d84aa5` passed VINTF. Recovery `9b0ee0f5`
installed the pair. The regional English test opened the Internet page
in airplane mode, with the offline Skip action available. The operator
then reported completing offline setup. The installed kernel includes
the HI1103 driver and managed USB charging. The installed setup-fix
target-files omit the LYA USB gadget setup and port HAL. Native recovery
enumerated on the PC before Android boot. Linux saw no USB device after
the operator enabled Android USB debugging. The operator also reported that
the USB Settings page crashed before file transfer could be selected. The shared
release patch guards Settings against a port disappearing between enumeration
and status lookup. The reported crash still needs a stack trace from native
recovery and a retest with the USB payload installed. The recovery collector
reads only Settings crash reports from the read-only userdata mount.
[Settings crash collector](../scripts/capture_lya_usb_settings_crash.py)

The earlier Vanilla and GApps
target-files include the framework Wi-Fi APEX and omit the Wi-Fi feature
declaration, vendor HAL, supplicant, firmware and board init from the private
Wi-Fi bring-up profile. The shared user product now includes those inputs
and a one-shot HI1103 initializer. Its SELinux domain can trigger only the
two driver initialization endpoints. The signing step checks the Wi-Fi
payload and the reference firmware hashes for both products. The private
combined Vanilla test includes the built WLAN initializer, USB port HAL
and FunctionFS setup. The signed System and Vendor passed filesystem,
file-label, ELF, SELinux, AVB and VINTF checks against kernel `50d84aa5`.
The System uses the regular release init configuration with ADB off by
default. Both current trials carry the device-tested supplicant country
fallback and the Android Wi-Fi overlay. Their signed Settings APK includes
the USB port guard. Both compact packages passed AVB, EXT4, exact image
reconstruction and VINTF against kernel `50d84aa5`. Pair the updated
handoffs with freshly calibrated kernels for handset testing.
[Vanilla test package](../work/ack-fingerprint/release-integration/vanilla-r18-usb-settings-test/verified-package.json) ·
[GApps test package](../work/ack-fingerprint/release-integration/gapps-r18-usb-settings-test/verified-package.json)

Demonstrate the selected country, association, DHCP and traffic on both
products. The handset trial uses its own embedded WLAN
calibration. A distributable image needs a way to load the receiving
device's calibration.
[Combined Vanilla test handoff](../work/ack-signed-user/vanilla-wlan-usb-test-boot/signed-handoff-manifest.json)
Live Android ADB and hardware
key checks remain open. Verify the timestamp fix on ACK, Gatekeeper
registration and credential handling, then integrate the original Huawei
Goodix service.
Verify Goodix lockout, credential and fingerprint unlock, and hardware-backed
authentication-bound keys across reboot on both signed builds.
[Signed firmware integration](ack-fingerprint.md#signed-firmware-integration)

An interrupted fingerprint session left Gatekeeper stopped and caused
a black screen during repeated framework restarts. Restarting Gatekeeper
restored the lock screen on the same boot. The session now waits for its
Binder service before restarting the framework. A controlled stop after
the physical retry restored Gatekeeper and the lock screen on the same
boot. The interrupted-transport path passed host checks.
