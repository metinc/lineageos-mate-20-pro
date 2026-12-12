# Android 17 display reliability

The display reliability goal is accepted on the unified ACK6.18 baseline, with
Wi-Fi, UFS and real battery support retained. Device evidence covers visible UI
updates, scrolling, screen off/on and short Android-managed suspend/resume
without observed stale frames, corruption, kernel faults or PC recovery. Default
latch-time presentation is separate from completed-frame/NoC read retirement.
Native panel and D2 reconstruction pass after wake. The normal launcher now
arms WLAN transport PM before handoff and enables automatic sleep only after
matched Android/USB readiness; two consecutive cycles passed with unchanged
SurfaceFlinger, taint0 and storage/network/USB recovery. A separate no-options
default launch also passed early off/on while the WLAN guard was active, with
Settings return, stable SurfaceFlinger PID3034, taint0 and working traffic. No
machine suspend occurred while that guard was held, as expected. Its display
sources and kernel configuration match the repeated-sleep build.
[Early off/on evidence](../reports/ack-automatic-pm-early-guard-v1-device.json).
[Acceptance audit](../reports/ack-display-goal-acceptance-v1.json),
[automatic startup evidence](../reports/ack-automatic-pm-startup-v1-device.json).

The repeated startup trial used kernel image
`2d7661d760759d07cef1090b16c59dec5ee83f0847f37fd2a56d7bc15d8871fc`,
build ID `fc51caf8919e3200e924c72b0cc67241aa8d5851`, boot UUID
`817f8a48-6c0e-4633-87a3-672eb5badb47`. Its explicit automatic-PM option now
selects the same branch as the default parser; host checks verify enable/opt-out.
The permissive, ART-skip diagnostic profile and return watchdog remain. Full DSS
power-domain release and shared-rate reconfiguration are separate power work;
required dependencies currently remain pinned. Results are bounded functional
acceptance, not exhaustive workload or endurance proof. The sections below
retain the implementation findings and earlier stage limitations.

One guarded cellular boot exposed a separate responsiveness failure.
WindowManager held its global lock in `captureLayersSync` while
SurfaceFlinger waited in `sync_wait`. A PackageManager broadcast then
held the ActivityManager lock while waiting on WindowManager. The modem
reported LTE, but the blocked framework could not restart the phone
process. Restarting SurfaceFlinger on that boot led to repeated crashes in
`SurfaceFlinger::configureLocked()`. The guarded return recovered Android 9
and verified both stock partition hashes. Boot
`d5463def-5669-43d1-9b7e-4d40fb7c75bd` and the watchdog trace are retained
under `work/ack-sim1-call/`.

## Client-target release dependency

The slim Mali vendor profile omitted `vendor.hwc.drm.lya_release_sync`, although
the active SurfaceFlinger contains the release-fence export/merge implementation.
Enabling it at runtime yielded 16 saved samples with a pending `lya-dss` member
in both the reservation and merged client-target release fence; SurfaceFlinger
remained PID 3038 and kernel taint remained zero. The profile source now enables
the property for subsequent image assembly. The selected vendor image is still
unchanged. See [the device evidence](../reports/ack-display-client-release-v1-device.json).

## Atomic teardown

During screen off the composer clears the CRTC mode and connector routing but
leaves its previously used plane attached. DRM rejects this with `EINVAL`:
`Cannot update plane of a disabled CRTC`. Its fallback clears the plane while
the old CRTC remains enabled, producing `primary plane missing`. Panel power
callbacks therefore cannot fix this first failure on their own.

Graphics patch 017 detaches the prior planes in the same request as the CRTC
teardown, clears only the candidate frame state's plane list, and rejects a
contradictory nonempty composition. A failed property addition rejects the
request without modifying committed ownership. The focused host test compiles
the actual patched method and injects every property failure. The Android
composer module built with 24 jobs. A temporary executable bind mount and
service restart in the same unified boot verified an accepted atomic teardown
at kernel uptime 900.160748 seconds, including the CRTC disable callback.
SurfaceFlinger remained PID 5531 after the subsequent wake, with taint zero.
The wake photo shows the lock screen again. Wake still logged framebuffer-import
failures (`-22`): a bounded live kernel trace identifies a 72-pixel-high buffer
and a 1920-pixel-wide buffer rejected by the fixed 1440x3120 framebuffer-object
bounds. The composer imports off-screen layers as well as its client target;
those errors alone do not establish failed presentation. Object size limits
need separating from the full-screen scanout validator. Neither full wake
correctness nor panel shutdown is established. See
[the teardown device evidence](../reports/ack-display-atomic-teardown-v1-device.json).

## Framebuffer objects and unified source ownership

The unified build now stages the maintained `lya-dss-display.c` and its DSS
helpers under the existing build lock. It restores the generated checkout inputs
afterward and embeds their original/staged hashes and source hashes in the
per-image manifest. This makes subsequent retirement and panel changes enter the
same Wi-Fi/UFS/battery/GPU baseline without rerunning a historical image generator.
The staging test covers restoration after partial staging and preservation of
unexpected concurrent edits.

Framebuffer-object limits now allow dimensions 1..4096. The mode helper and
direct-plane validator still require 1440x3120 full-screen scanout. A new kernel
boot (`ea1865349d2085f8bd8b2ea8eae501d59d95f5f5`) accepted 1440x72, 1920x128
and 1440x3120 RAM framebuffer objects and rejected 4097x1. The native probe only
creates/removes objects; it never programs a plane. The host plane test continues
to reject the small and wide geometries for scanout. Inspected camera captures
show the launcher and Settings, with Panfrost rendering and taint zero. The
composer fix and release-sync property were applied at runtime; the selected
vendor image remains unchanged. See
[the framebuffer bounds evidence](../reports/ack-display-framebuffer-bounds-v1-device.json).

## Hardware-backed replacement retirement

The unified default now stops LDI after an ordered replacement frame, gates the
DSS IRQ, and requests DSS NoC idle through the existing serialized PMCTRL owner.
It requires request, acknowledgement and idle-status bit 13 to agree, withdraws
only its request, verifies bus restart, then restores LDI and IRQ delivery.
Only this successful path releases completed predecessors; current and pending
buffers stay pinned. Timeout or restart uncertainty stops updates and keeps
buffers; an unavailable bus also prevents further DSS IRQ MMIO. The older delayed
policy remains an explicit diagnostic fallback.

During the fingerprint framework restart, the `retire-frame-end` wait saw
the end counter advance by 62 while it waited for ordered completion. A
retirement stall now gets one LDI stop/restart on the same pinned address
and stride. The driver clears pending IRQs and requires a fresh ordered
frame before the usual NoC drain and predecessor release. A failed retry
retains the buffers and faults the display. HarmonyOS 4 and EMUI 9 both
request a single command-mode frame by setting `LDI_FRM_MSK_UP` before
enabling `LDI_CTRL` in `hisi_dpe_utils_dssv501.c:single_frame_update`
(SHA-256 `e77f1472ac304cb051efbf5fa4af4113eb80328f93ef13d90547d3f92f277a79`
and `dcd5c4c2a1897e14a258ab58fcc8b1d803aa96edce922f03b40fe63902c5d9f2`).
The bounded retry combines that sequence with ACK's existing IRQ gate,
ordered completion and DMA lifetime checks.

Host tests cover a successful retry, continued loss of ordered completion,
and stride mismatch. The unified Android 17 trial, boot
`ceb6eb78-e77b-4157-adc6-23c70b30f04e`, build
`b93e4d09701eb9a68afe0df05259977d7c05648d`, passed the fingerprint
framework restart and a screen-off/wake cycle. Inspected screen captures
show the lock screen before and after wake, with the same SurfaceFlinger
PID and zero kernel taint. The hardware retry was not invoked in this trial.

Newer official HarmonyOS 4 and EMUI 9 use this handshake during display power
transitions. The per-update adaptation passed the native two-buffer Panfrost
recycle test, including six redraws, old-ready/current-pending fences and GPU/CPU
pixel readback. A complete trace contains 16 drains followed by 16 DSS fence
signals. The guarded default unified build reached Android, displayed Settings
in an inspected photo, and retained zero kernel taint. Its overlay preserves the
generated diagnostic IRQ probe gate and the shared PMCTRL owner's CPU/GPU/ADC
interfaces. See [device evidence](../reports/ack-dss-bus-drain-v1-device.json),
[trace analysis](../reports/ack-dss-bus-drain-trace-v1.json) and
[source contract](../reports/ack-dss-bus-drain-reference.json).

Low-exposure camera recordings show color changes and diagonal dark bands;
optical aliasing versus actual display corruption remains unresolved. The
early trials used runtime composer/property overrides; the matched default pair
now carries both changes.
Retained-rail BOE sleep/resume is now enabled in the unified default after
its opt-in device test. `LYA_BOE_SLEEP=0` keeps the historical diagnostic behavior. Before sleep a driver-owned immutable black framebuffer goes
through the normal ordered update/drain; UI buffers retire while the configured
park remains pinned. The installed 21-command initialization sequence runs on
wake before LDI restoration, and the next update refreshes park rather than a
released producer buffer. Transfer failures stop updates and keep references.

The inspected Android video shows a dark interval, wake to Settings and changed
rows after scrolling, with the same SurfaceFlinger PID and zero taint. A native
Panfrost probe verifies both UI buffers become writable on disable, GPU redraw
works during sleep, and pending/current versus retired fences remain correct
through two resume cycles. See [panel device evidence](../reports/ack-panel-sleep-v1-device.json)
and [source contract](../reports/ack-panel-sleep-reference.json).

The initial command path retained rails/reset/PHY/DSC and restored default
brightness. Native brightness, panel rail power and reset are now integrated
below. Native DSC reconstruction is now integrated below; full cold host/PHY
setup is unfinished.
The normal launcher now selects a new read-only vendor image with the tested
composer and release-sync property, plus its regenerated hash-matched native
handoff and mount template. The prior image remains preserved. Staging verified
a fresh inode, full hashes and encryption-policy ENODATA; launcher preflash now
checks ENODATA for system/vendor/data. The integrated default boot visibly woke
to Settings and scrolled with unchanged SurfaceFlinger PID and zero taint,
without runtime graphics overrides. See
[integrated baseline evidence](../reports/ack-display-integrated-v1-device.json).

## Retained storage ownership

The NoC path now shares one pending read fence across ready submissions with
the same reservation identity. Each state owns a separate membership and GEM
reference. Successful drain removes completed predecessors, while current or
prepared aliases keep the shared fence pending. Cancellation removes only its
membership; uncertainty retains references and stops updates. Legacy delayed
retirement still rejects aliases.

Host tests exercise 100 ready resubmissions without accumulating slots/epochs,
distinct GEM wrappers sharing a reservation, cancellation and preparation racing
with a different buffer's drain. On the device, twelve alternating original/alias
framebuffer presents kept the prior exported DSS fence pending; a different
buffer released it successfully. Two native disable/resume fence cycles also
passed. A clean normal boot visibly woke to Settings and scrolled, with unchanged
SurfaceFlinger PID and zero taint. See
[retained-buffer evidence](../reports/ack-dss-retained-v1-device.json).

Stopping SurfaceFlinger for the native probe left stale framework SurfaceControl
sessions (`DEAD_OBJECT`) and invalidated that boot's UI check. The successful UI
capture used a fresh normal boot with no graphics-service interruption.

Queued producers now receive an independent future read epoch. If an implicit
producer becomes pending during alias reservation, the code drops only the
temporary old-read membership and publishes a fresh read under the reservation
lock. The intervening replacement can then release the old read and let its
GPU writer finish; hardware submission still checks the original producer
fences. Ready unchanged aliases continue sharing their read.

A real Panfrost server wait on the exported old DSS read, an independent bounded
B render, and a queued blue A render exercise A/B/A. The trace records future-read
preparation before B completes and drains, then old DSS retirement and GPU
completion 4.19 ms later. New A remains write-blocked until its subsequent
replacement; retired-buffer GPU/CPU pixel readback passes. A clean UI/off-on
capture passed before the native graphics interruption. See
[queued-producer evidence](../reports/ack-dss-queued-producer-v1-device.json) and
[trace ordering](../reports/ack-dss-queued-producer-trace-v1.json).

ACK 6.18 reports `detached-driver` after a fence signals: identify the pending
sync_file, retain that descriptor, then check completion and timestamps.
Panfrost's CPU mapping wait includes READ fences, so native readback must follow
scanout retirement. Acceptance of the queued probe also requires its
`lya_retain new_producer_read` trace marker; A/B/A can otherwise finish without
exercising preparation while the old read is active.

## Android brightness

The unified kernel exposes `lya-panel` through the standard backlight class.
The existing drm_hwcomposer controller consumes it; the launcher grants its two
controls to system/graphics before Android handoff. Matching ueventd rules are
also maintained for future vendor assembly. The selected vendor/handoff images
remain the integrated pair. No separate Lights HAL is needed for this route.

Brightness updates share the panel commit lock, acquire the retained host clock
only while awake, and send the installed BOE big-endian DCS `0x51` long write.
The range is 0..4095 with nonzero requests clamped to the installed minimum 121.
Sleeping updates cache the requested level without MMIO; wake restores it after
the panel command sequence. Transfer uncertainty faults updates and retains
buffers. `actual_brightness` records successful commands, not measured luminance;
the scale stays unknown because no photometric curve has been established.
Newer HarmonyOS 4 and EMUI 9 source agree with the installed command encoding.

A clean default build accepted Android brightness 0.02 → 0.6 → 0.02, producing
native levels 1003 → 3708 → 1003 through the composer's nonlinear mapping. Sleep
reported power 4 and actual level 0; wake restored 1003. Inspected camera frames
show the brighter high setting, dark sleep, low-level wake and different Settings
rows after scrolling. SurfaceFlinger stayed PID 3068, boot remained complete and
taint stayed zero. Original brightness and automatic mode were restored. Host
checks compile the actual update and resume paths, including sleeping writes,
packet packing and failure retention. See
[brightness device evidence](../reports/ack-panel-brightness-v1-device.json).

## DSI lane sleep and reinitialization

The unified BOE sleep default now enters four-lane DPHY ULPS after DCS sleep
with LDI stopped and immutable park retained. Data lanes must reach stop state
before HS/automatic clock requests are withdrawn; data ULPS acknowledgement
precedes the clock request. Wake requests both lane exits, verifies active state
and PLL lock, waits 1 ms, clears requests, verifies stop state, restores the
saved clock policy and resets the packet engine for 5 us before panel commands.
Lane transitions have bounded 1 ms polls. Unlike Huawei's timeout-and-continue
paths, any uncertainty stops updates and preserves buffers. Host clocks, PHY
timing and DSC setup remain retained. The native power owner below now controls
panel rails/reset; full cold host initialization remains unfinished.
`LYA_BOE_ULPS=0` retains the earlier command-only sleep path.

Official HarmonyOS 4 `hisi_mipi_dsi_v501.c` and the working EMUI 9 version agree
on the selected four-lane masks, data-before-clock ordering and packet-engine
reset. The ACK adaptation keeps the shared host clock gates enabled and does not
copy their direct CRG/PCTRL gating. The independent power owner below follows the installed BOE sequence for GPIOs
and supplies. It does not substitute shared later-board defaults for installed
resource assignments.

An opt-in unified build reached Android and completed two requested off/on
cycles with SurfaceFlinger PID 3093 unchanged and taint zero. Sleep logged
`PHY_STATUS=0x1` (all lanes in ULPS); wake logged `0x1fb9`/`0x1fbd` with lane
active bits restored. A brightness request changed from 0.02 to 0.06 while
asleep; wake applied native level 1737. Inspected video frames show the first
sleep/wake and Settings scroll. The recording ended before the second wake;
that cycle has software/kernel evidence only. Original brightness and automatic
mode were restored. Host tests exercise delayed acknowledgements and every
lane-transition timeout, including the actual resume function's refusal to
restart LDI or send panel commands after a failed exit. See
[ULPS device evidence](../reports/ack-panel-ulps-v1-device.json).

## Native BOE power and reset

The unified default now owns AOD GPIO0, reset GPIO54, VCI GPIO180 and Hi6421V700
LDO4/1.85 V and LDO25/1.25 V. Dedicated GPIO gate leaves use W1-set/readback;
installed mux/pad settings use pinctrl. The secure SPMI regulator map permits
only the two enable and two voltage-selector registers. Before registration,
the owner validates inherited output directions, high reset/VCI, enabled rails
and matching selectors. Exclusive regulator handles adopt one existing enable
vote per rail, preventing unused-regulator cleanup from switching off the panel.
The built-in owner keeps those handles and rejects a second display claimant.

After immutable park retires UI storage, AOD goes high before DCS sleep and
checked ULPS entry. Power-down then asserts reset for 10 ms, disables VDD for
5 ms, lowers VCI for 1 ms and disables IOVCC for 1 ms. Wake lowers AOD for 1 ms,
enables IOVCC for 5 ms, raises VCI for 5 ms, releases reset for 5 ms and enables
VDD for 5 ms. Regulator off/on timing can extend these minimum delays. Checked
ULPS exit, the installed command stream and requested brightness precede LDI
restart. Every GPIO/rail transition is read back; failure stops the sequence
and faults updates without releasing retained storage. `LYA_BOE_POWER=0` selects
the earlier retained-rail path; power control requires checked ULPS.

HarmonyOS 4 common/adaptation code confirms the GPIO/regulator stage split.
The actual resource numbers, voltage tables and stage delays come from the
working EMUI 9 source and installed BOE DT. The matching generated PMIC DTS was not found under its working-source filename
in the newer archive; no newer table or EMUI 12 instruction-level
corroboration is claimed. Reference Android independently reported LDO4 at
1.85 V, LDO25 at 1.25 V and GPIO0 owned by the panel path.

The opt-in unified trial reached Android. During both requested off intervals,
regulator sysfs reported both rails disabled and backlight actual level zero;
wake reported both enabled and restored level 1003, then 1737 after changing the
request while off. Individually inspected video frames cover dark sleep, both
wakes and scrolling to different Settings rows in both directions. SurfaceFlinger
stayed PID 3050, boot completed and taint stayed zero. Original brightness and
automatic mode were restored. Host checks cover the real transition/readback
callback, exact stage ordering, every power-stage failure and resume refusing
to restart LDI after a power-on failure. See
[panel-power evidence](../reports/ack-panel-power-v1-device.json).

This establishes DDIC initialization after panel rail power-down while the host
PHY/DSC configuration remains retained. It does not prove native cold host setup,
system suspend/resume or complete corruption/stutter acceptance.

## System-PM state ownership

The display now uses ACK's standard DRM mode-config suspend/resume helpers.
They retain an atomic snapshot of the framebuffer/mode state and run the normal
panel park/power-down and restore callbacks. The PM wrapper takes no commit
mutex around the helper, whose atomic callbacks acquire it. It rejects duplicate
suspends and resumes without a saved state. Because hardware callbacks are void,
it also checks the driver's fault latch: uncertain suspend keeps the snapshot
pinned and refuses restore; uncertain resume returns an error. HarmonyOS 4 and
EMUI 9 framebuffer suspend paths likewise blank the panel; ACK keeps DRM state
ownership and propagates hardware errors rather than copying fbdev hooks.

A unified PM/pstore diagnostic boot completed a serial `pm_test=devices` attempt
with Wi-Fi actually closed. DRM logged suspend `ret=0 saved=1 faulted=0`, then
resume `ret=0 saved=0 faulted=0`. The complete test returned an error because
`lya-usb2-glue` deliberately rejects suspend with `-EBUSY`; no full system sleep
is established. Additional unmarked attempts in the same saved log also completed
the display callbacks. Camera frames inspected after return show Settings,
changed rows after scrolling, a later dark off interval and fresh rows after
wake. SurfaceFlinger stayed PID 3067, boot UUID stayed unchanged and taint stayed
zero. Original PM, Wi-Fi and brightness settings were restored. See
[system-PM evidence](../reports/ack-display-system-pm-v1-device.json).

The older DBI SError in the saved pstore capture is already addressed by
`21df860`; later trials pass that point. The initial system-PM trial then stopped
at the USB guard. The opt-in USB lifecycle below now passes that callback and
exposes the next UFS guard.

## USB cold re-entry prerequisite

The opt-in USB parent now drops its final PHY references after DWC3 has stopped
DMA/IRQs and released its own references. The PHY owner verifies zero remaining
references, reset assertions and clock-off readback without accessing controller
MMIO. Resume obtains PHY/clock ownership, checks readiness, validates the same
core ID and restores GUCTL1's USB2 clock setting before the child resumes. An
unexpected remaining owner aborts with the parent's votes restored; uncertain
exit/re-entry latches failure and retains resources. The adopted LDO23 supply
remains physically enabled; only this owner's supply vote is released.

The unified overlay stages both USB sources and their headers. For now,
`LYA_USB_SYSTEM_PM=1` requires `LYA_PM_DIAGNOSTIC=1`; the launcher arms bounded
`pm_test=freezer` before Android handoff. Explicit device-stage tests use a
one-second delay. Freezer staging avoids automatic USB cold-cycle loops while
Android boots; select deeper stages only after establishing stable access.
The ordinary default retains its USB guard. That USB-only trial had no RTC wake
device; its only advertised memory sleep mode was s2idle. The verified RTC wake
path below now permits explicit actual-sleep tests.

In the USB-only trial, suspend returned zero with PHY exit/clock/reset verification.
The overall attempt advanced to the UFS variant's deliberate `-EOPNOTSUPP`
guard. During unwind, PHY cold start
and USB2 core clock restoration completed before DWC3 resume; DRM restored its
saved state. Inspected camera frames show resumed Settings, changed rows after
scrolling, a subsequent dark interval and fresh rows after wake. SurfaceFlinger
stayed PID 3070, boot UUID stayed unchanged and taint stayed zero. User settings
were restored and the devices-test limit remained armed until controlled return.
See [USB-PM evidence](../reports/ack-usb-system-pm-v1-device.json).

## UFS sleep and reference-clock gating prerequisite

`LYA_UFS_SYSTEM_PM=1` requires the bounded USB-PM profile above. ACK's UFS core
quiesces SCSI, puts the device into sleep and the link into Hibern8, and owns
host IRQ suspend/resume. The variant retains VCC and SoC clock votes, gates
SYSCTRL reference enable bit24, waits 10 us, then gates PMIC `0x43` bit0.
Resume restores the saved PMIC frequency selection, enables the reference,
waits at least 250 us and verifies SYSCTRL before the core exits Hibern8.
This follows HarmonyOS 4's Kirin980 `ufs-cancer` sequence and the working EMUI 9
driver; partial SoC power gating is not enabled. A failed gate operation restores
the reference before returning to the core's automatic UIC rollback. Unconfirmed
restoration stops rather than letting SCSI resume with uncertain clocks.

Compare only defined PHY_CLK_CTRL fields: frequency[7:0], source[9:8], pad[16]
and enable[24]. Hardware reads reserved bit25 as one while active and zero in
Hibern8 (`0x03000226` → `0x01000226`). Comparing the whole word first caused a
repeatable error, then a fail-stop when rollback verification made the same
incorrect comparison. Preserve reserved bits in RMWs; exclude them from the
configuration snapshot and readback comparison. The host test compiles the actual
callbacks and covers that transition, retained reserved bits, write failures,
rollback and unconfirmed-clock fail-stop paths.

The corrected unified image passed two one-second `pm_test=devices` cycles:
one explicit request returned zero; Android screen-off triggered another.
USB, UFS and DRM suspend/resume completed, SurfaceFlinger stayed PID 3088,
boot UUID stayed unchanged and taint stayed zero. Aligned direct reads matched
CRC32 `15d59234`; a small userdata write/sync/read and both full reference-image
hashes passed afterward. Inspected video shows dark intervals, Settings recovery,
changed rows after scrolling and redraw after screen off/on. Wi-Fi must actually
close before this test; a framework-disabled state alone did not satisfy its
existing driver guard. [UFS-PM evidence](../reports/ack-ufs-system-pm-v1-device.json).

Those device-stage PM tests do not enter s2idle or exercise late/noirq suspend.
The RTC trial below advances those checks. Keep the default USB/UFS PM guards
while physical wake and connected-WLAN sleep remain incomplete.

## SoC RTC wake and actual s2idle

The unified build includes the native SoC RTC at `0xfff04000`, GIC SPI46
(hardware IRQ78), using the live firmware DT and installed reference driver.
`LYA_RTC_WAKE=0` opts out. HarmonyOS 4's `rtc_hisi_pmic_spmi.c` uses the same
DR/MR/LR/CR/IMSC/RIS/MIS/ICR interface and enables the SoC IRQ for wake. ACK's
port uses managed RTC and wake-IRQ APIs, clears stale pending state, checks
match/mask readbacks and masks one-shot alarms before acknowledgment. It adopts
the running firmware counter; it does not access PMIC time/alarm or Huawei NV.
The host test compiles actual callbacks, including failed readbacks and IRQ
mask failure handling.

Two awake alarms advanced IRQ count 0→1→2 and cleared normally. A one-second
`pm_test=platform` cycle passed late/noirq callbacks, including PCIe, UFS and
display restoration. An explicit six-second RTC alarm then woke actual s2idle:
`machine_suspend[1]` spanned 862.387651→867.504888 seconds (5.117237 seconds),
IRQ count advanced 2→3 and the wake reason was `13 lya-soc-rtc`. The request
returned zero, aligned storage reads still matched, SurfaceFlinger stayed
PID3061 and taint stayed zero. Inspected video shows a dark interval, Settings
recovery, changed rows after scrolling and subsequent screen off/on.
[RTC wake evidence](../reports/ack-rtc-wake-v1-device.json).

Leaving the bounded device-stage
test armed with Android asleep causes automatic repeat cycles that disconnect
USB faster than ADB can reattach. Host USB events and kernel logs confirmed
this; an authenticated transient ADB window switched to `freezer`, then waking
the UI and temporarily extending its timeout recovered stable access. Keep the
UI awake between explicit PM tests and restore its timeout before returning.
Wi-Fi initially failed to reopen after late/noirq despite reporting link up;
endpoint version and PCI_COMMAND read as all ones. The native PCI power-state
fix below now restores reopening and traffic. Physical power-key wake,
connected-WLAN sleep, cold DSS/DSI/DSC setup and visual bands/stutter remain
required for final Android acceptance.

## PCIe state across native WLAN power cycles

Huawei's newer `pcie_save_rc_cfg`/`pcie_restore_rc_cfg` and working EMUI 9
equivalents keep a private `pci_store_saved_state` image and reload it before
restoration. ACK now does the same, rather than treating `pci_dev`'s mutable
working state as a permanent image. The unified overlay stages both maintained
PCI host/state files automatically and restores frozen inputs after the build.
Save validates live identity/routing;
allocation failure leaves the controller powered and the prior image intact.
Power-on reloads the private image, reconciles D0 through `pci_set_power_state`
while native clocks are on, restores configuration and checks bus/command
readback before publishing the port to WLAN. An unconfirmed restore takes the
existing link-stop/clock-off error path.

The root port also has `PCI_DEV_FLAGS_NO_D3`: native clock/reset ownership
controls its physical power cycle, so standard PMCSR D3 transactions are not
supported while the controller is gated. Without this policy, an inaccessible
PMCSR read becomes cached D3cold; generic bridge resume sees no downstream link
and marks the intentionally closed endpoint permanently disconnected. A private
snapshot alone did not prevent that failure. Without D0 reconciliation, one
reopen passed but left the live root cached as D3cold. The host tests compile
the actual helper and ACK PCI transition/bridge-loss functions to cover both
failure mechanisms and failed allocation/load/readback paths.

Consecutive closed-WLAN sleeps exposed another route to D3cold. PCI resume
can sample the gated root even with `NO_D3`, then mark the endpoint
disconnected on a later wake. That trial recovered a trained Gen2 link and
valid root config, but endpoint command and revision reads returned all ones.
HarmonyOS 4 `pcie_suspend_noirq` and `pcie_resume_noirq` leave a user-closed
port powered off. The installed EMUI 9 path does the same in
`kirin_pcie_suspend_noirq` and `kirin_pcie_resume_noirq`. Source SHA-256 values
are `cbecb26726b91eb9f78190808ff3749735f21ce2efc0095baf81b2fb5361dbb6`
and `21298f771d3fac405d974d02beb37daa35f87a6c1e1d6839d03c6b499e9a6179`,
respectively. ACK's native host now excludes the already-off Huawei 3680
root and HI1103 endpoint from system PM between its prepare and complete
callbacks. It pins both PCI functions and prevents native power transitions
through that window. An active WLAN keeps the normal PCI callbacks.
The host test covers repeated closed cycles, rollback and missing or
unexpected devices. Guarded build
`d8905738ba4db1e2056ff8a2595699ced0024314`, boot
`50e6fd6e-ec36-44e1-9fd2-5d7f933bb681`, completed two consecutive
RTC-woken s2idle intervals of 12.825 and 10.974 seconds with WLAN closed.
Wi-Fi reconnected and regained IPv4. Both PCI functions reported D0,
USB ADB returned, UFS direct reads matched CRC `15d59234`, and taint
stayed zero on the same boot. The capture is under
`work/ack-power-qualification/repaired-resume/`.

The earlier native-PCI trial passed two RTC-woken s2idle cycles (5.361258 and
4.965843 seconds). After each, WLAN reopened, DHCP supplied IPv4, and gateway
plus Internet ICMP probes each returned 2/2 packets. Both PCI devices reported
D0 afterward; SurfaceFlinger stayed PID3080, taint stayed zero and aligned
storage reads matched CRC32 `15d59234`. Generic resume still emitted protected
off-controller PMCSR notices; no new kernel warning, panic or SError occurred.
The default USB/UFS PM guards remain; connected-WLAN sleep is still guarded.
[PCIe PM evidence](../reports/ack-pcie-native-pm-v1-device.json).

Inspected video confirms dark intervals, UI return and changed Settings rows.
The 30-second scrolling capture also contains duplicated text; its cause is
unresolved. This verifies PCIe reopening, not corruption-free display acceptance.

Connected standby still needs work. A 30-second connected window reached
screen-off without a new suspend entry. The vendor WLAN power lock was
active during a separate screen-off sample. Opt-in station power save let
the Wi-Fi-enabled trial enter s2idle and restored the saved association and
DHCP on wake. On guarded build `5cc5ac83a89805924152c487d84b9a6dd130e745`,
boot `5321daa7-25ff-4bce-84a7-02b57cb4f12d`, the 27.946-second cycle
exposed a routing failure. The fingerprint session's framework restart left
`wlan0` assigned to the old `netd` network. The new network's interface add
returned `EBUSY` and its route adds returned `ENOENT`.

After removing the confirmed stale owner and reconnecting once, a second
26.138-second cycle restored the association, DHCP and the default route
automatically. Gateway and Internet probes each returned 2/2 packets.
Gatekeeper and `system_server` kept the same PIDs across both cycles and
USB ADB returned. These were opt-in tests with host USB attached and charge
inhibited to allow suspend. The matched fingerprint trial now stops `netd`
after the old framework and waits for `netd` and Gatekeeper to register
before starting the new framework. On the same guarded boot, the updated
session created, assigned and routed the first Wi-Fi network normally and
Android validated Internet access. A further 27.668-second s2idle cycle
with the updated session restored Wi-Fi routes and passed both probes
without manual intervention. USB returned, UFS direct-read CRC remained
`15d59234`, and kernel taint stayed zero. Evidence is under
`work/ack-power-qualification/connected-eoc/`.

The wall-powered combined trial exposed a different failure. Guarded build
`878ba2d99ac587cdd7a5483c62ba890b76d011aa` had already resumed twice on the
same boot. On the third cycle, an early WLAN GPIO event queued the asynchronous
vendor wake worker 219 ms before the PCI endpoint's ordinary resume callback.
The worker timed out waiting for its firmware ACK and entered HCC recovery,
which raised kernel taint 512. The subsequent wiphy wake got an ACK while HCC
was still disabled, and the next scan timed out. The device stayed booted and
USB returned when the normal cable was attached. Rooted reference recovery
later exported the same files byte for byte. Capture under
`work/ack-power-qualification/wall-adapter-only/`.

HarmonyOS 4's `oal_pcie_gpio_irq` delivers the ACK before deciding whether to
queue a device-initiated wake. Its `wlan_pm_wakeup_host` and the older EMUI 9
`wlan_pm_wakeup_host` both acquire a wake lock and submit transport work.
The source SHA-256 values are
`14179e5572b031c93155dd8688a16dfc847a6124b84570ac3a8691b0883767df`,
`dcfdac16c4ce87400a3086791f4815390c060c528f885d82c7b65f059f37ba92`, and
`363b62a777994f1b0550296b74769c1b8c5d8c70c0f900aa5abcbb7c54e9b5b1`.
ACK now reserves transport wake ownership after confirmed cfg80211 quiesce.
An early GPIO can still wake the system and ACK completion still runs. The
ordered wiphy resume owns the firmware transaction and releases ownership
on completion or failure. Host checks cover events before and after the
handoff and failed resume cleanup.

Guarded build `b05c39d606640afab9d9434a48688db6c3e3bf58` completed four
wall-powered connected intervals, spending 26.459 s total in machine suspend.
All woke through the SoC RTC, including a window with a short burst of LAN
ICMP. Wi-Fi restored the route and both gateway and Internet ICMP returned
2/2 packets after each window. UFS direct-read CRC matched and taint stayed
zero. The host reopened its stale TCP ADB connection without restarting the
handset daemon. Three attempts in the first window aborted at pending
alarms. All recorded resumes reported `deferred_gpio=0`. cfg80211 deliberately
left the access point before suspend because this port lacks WoWLAN. In the
second window the screen-off scan found the same BSS, but Android's normal
connection-attempt limit skipped the join. Screen wake triggered a scan and
successful rejoin. The ordinary-idle dropout followed the same locally
generated disconnect and background rejoin limit. Three screen-off scans
skipped the join. USB attach generated a screen-on event, and the same boot
restored Wi-Fi about 1.3 s later. The suspend success counter
reached 46 and taint remained zero. The earlier GPIO sequence remains to be
exercised on the handset.

The HarmonyOS 4 HI1105 `hmac_do_suspend_action` and EMUI 9 HI1103
`hmac_do_suspend_action_etc` both send `SUSPEND_ACTION_SYN` (2008) with a
screen-state bit and a conditional ARP offload bit. Their source hashes are
`ed5fa0b861c8ea0867901ea12e7ac1b016dc73aafcd966920d34aac2863cf8c4` and
`d88308c2c8d1b3318483eef9ed062632c61631710c790f5235e50f7ed2b5961d`.
That vendor message supplies a path to evaluate retained association. The
current wiphy rejects WoWLAN queries and the vendor WLAN GPIO is registered
with `IRQF_NO_SUSPEND`. Rooted EMUI 9 accepted `SETSUSPENDMODE 1` while its
framework reported the screen asleep and the station was associated. On ACK,
`SETSUSPENDMODE 0` returned `EOPNOTSUPP`. The port still registers `ndo_do_ioctl`,
while ACK routes device-private commands through `ndo_siocdevprivate`.
A retained-association trial must verify actual
packet-triggered SoC wake and distinguish it from a GPIO during RTC resume.
Evidence is under `work/ack-power-qualification/ordered-wlan-resume/`.

The guarded `LYA_WLAN_WOWLAN=1` build exposes the standard `any` trigger
for a single associated station. `iw phy phy0 wowlan enable any` selects
retained association. The trial reuses the Huawei suspend action and checks
the existing transport sleep handshake before committing suspend. The
WLAN GPIO uses the IRQ core's wake-arm API. The resume callback wakes
the transport and restores normal firmware mode. Unsupported interface
combinations use cfg80211's disconnect path. The host checks cover
failed IRQ arming, a failed firmware request and a failed sleep handshake.
On guarded build `a0c05263559a41b2a058a8f6dc17990a94cf2852`, the station,
IPv4 address and route persisted during a 30-second screen-off window.
All seven suspend attempts aborted before machine suspend because the
driver's own screen-state command activated `wlan_hmac_wakelock`.
During device PM this local command now uses the existing counted activity
path and must drain before suspend, while the WLAN GPIO still reports
physical wakes independently. Capture in `work/ack-power-qualification/retained-wlan/`.

Guarded build `0dd1910e1443dd8245ebfd3abd1c90b6405d5ab8`, boot
`fa7975f3-5596-48ba-a65d-477c4d18e139`, kept the same association and IPv4
lease across 1.357 s and 19.719 s of machine suspend on the normal USB
cable with charging temporarily inhibited. LAN ICMP coincided with the
first wake on IRQ85 (`wifi_gpio_intr`). The ordered resume handled two
deferred GPIO events, and all five LAN packets got replies. The second
interval woke through the SoC RTC. The trace shows no supplicant disconnect
in the test window. The default route, gateway and Internet probes, and UFS
direct-read CRC passed afterward with kernel taint zero. An immediate later
attempt aborted at a pending alarm. Wi-Fi remained associated. The test
restored Auto charging and disabled WoWLAN and the station-PM override.
The saved trace and packet timings are under the same evidence directory.

On guarded build `a22b3b5ce929458dec62743fdda6e16a73904a4c`, the
station was associated at 5180 MHz when a WLAN GPIO wake was followed
by a three-second firmware wake ACK timeout during wiphy resume. The
trace shows another firmware wake after successful wiphy quiesce and
before PCIe suspend, followed by a second firmware sleep command as the
GPIO woke the system. HCC recovery then disabled the interface and the
supplicant recorded a locally generated disconnect. Re-enabling Wi-Fi
rejoined the same 5 GHz network and restored ADB on the same boot.

Huawei's HarmonyOS 4 EDMA and ETE ring-reclaim callbacks and ordinary HCC
TX can all request a firmware wake under the transfer lock. The system
suspend handoff now parks these paths under that lock. Pending work stays
queued, a newly enqueued packet can wake the system, and ordered wiphy
resume kicks the HCC worker after releasing ownership. GPIO and firmware
ACK delivery retain their own paths. Guarded build
`634adc12d132c54f65ab60a2cd83b3bbfe065c2b`, boot
`2b939df8-af22-4b86-aa2a-a701f44219eb`, kept its association and IPv4
address across six cable-connected sleeps with charging temporarily
inhibited. The ordered resumes showed no transport wake between quiesce
and the wiphy resume callback. Gateway ICMP returned 2/2 replies after
the test. On the wall adapter, IRQ89 woke the handset, two early GPIO
events were deferred, and wiphy resume completed normally. The saved 5 GHz
network still carried ADB after 86 successful suspends on the same boot.
The phone stayed undisturbed on the wall adapter for over eight minutes
between final checks and passed the earlier failure uptime of 1124 seconds.
The trace includes suspend aborts from pending timers and USB or battery
wake sources. Kernel taint stayed zero. Evidence is under
`work/ack-power-qualification/retained-wlan/`.

## Separating buffer content from optical motion artifacts

`scripts/build_ack_kms_capture.py` builds a read-only GETFB2/PRIME diagnostic
without DRM master, modesets or plane updates. It validates the linear layout
and allocation size, waits for DMA-BUF CPU read access, copies with the actual
pitch and reports copy/resample CRCs. GETRESOURCES array capacities must be
reset for arrays without storage on the second query.

On the default unified image, the inspected static Settings capture is clean
(ABGR8888, pitch 5888, matching CRCs). A moving capture changed during sampling;
it cannot certify a coherent displayed frame. CPU access does not publish a
reader fence, and GETFB2 reports software state rather than hardware latch.
Briefly stopping only Settings also produced clean stationary software and
physical frames. A matched working EMUI 9 control, after dismissing its USB
dialog, also shows duplicated moving text at 5 ms camera exposure and strong
diagonal bands at 0.3 ms. These optical appearances are not ACK-specific evidence
of corruption. The software, theme and brightness differ between the controls;
this does not prove all ACK motion is clean or satisfy scrolling acceptance.
Prioritize cold initialization and remaining PM integration, then validate scrolling with
timing evidence that accounts for camera artifacts.
[Capture evidence](../reports/ack-kms-capture-device.json).

## Native power-key IRQ path

The unified default includes the HI6421v700 key (`LYA_POWER_KEY=0` disables it).
The newer Huawei
`pmic_irq_prc` masks unclaimed sources and clears stale status before adopting
the parent IRQ. Its `pmic_power_key_irq_handler`, like working EMUI 9's
`hisi_irq_handler`, explicitly delivers press before release when both bits
are pending. The installed DT confirms SID9, two main and two extended IRQ
banks, and key-down/up hardware IRQ7/6.

ACK uses the existing secure SPMI provider and a restricted IRQ regmap. Its
regmap-IRQ domain orders the press/release pair first, adopts all four banks,
and unmasks only the key pair. All four mask readbacks must match before wake
is advertised. GPIO22.1 is a low-level parent with a managed wake IRQ. An
internal `KEY_POWER` input device uses Android's standard key layout; hardware
long-press reset policy and rail/thermal thresholds are untouched. Other PMIC
IRQ consumers must join this owner before their sources are unmasked.

The image builds with checked INPUT_MISC/REGMAP_IRQ dependencies and probes
successfully on the phone. Android discovers the key and wake is enabled.
Host checks exercise actual callbacks and ACK's nested dispatch order, including
coalesced press/release and failed mask readbacks. A physical trial recorded four
short press/release pairs, parent IRQ count 0→8 and press/release counts 0→4 each.
Inspected video shows two button-driven dark intervals and lockscreen recovery;
the user also confirmed off/on. SurfaceFlinger remained running and taint was
zero. A subsequent PM-enabled trial used the first physical press to trigger
sleep and the second to wake it. Boot-clock `machine_suspend` spanned
1057.103238→1060.036673 seconds; wake reason was `21 lya-pmic`, with no RTC IRQ
increment. Inspected video confirms the dark interval and lockscreen return;
storage reads still matched and SurfaceFlinger remained PID3092 with taint zero.
PM async stayed enabled. USB automatically recovered after host descriptor
timeouts and re-enumeration about 27 seconds after disconnect. WLAN reopened
after the first RTC cycle, but the IPv4 reconnect check timed out after two
subsequent cycles with WLAN kept closed. Keep the normal USB/UFS guards until
these integration issues and connected-WLAN sleep are resolved. A user-space
partial wakelock isolated the manual test from Android autosuspend and was
released before return. Diagnostic PM startup now uses freezer to avoid
automatic cold USB cycles; actual-sleep tests must preserve output in detached
workers because USB transport is expected to disconnect.
[Power-key evidence](../reports/ack-pmic-powerkey-v1-device.json).

The current native-MIF baseline passed two consecutive detached RTC cycles with
Wi-Fi explicitly closed before sleep. Boot-clock sleep residency was 7.159543
and 7.639751 seconds; both woke on IRQ13. USB configured within 1.4 seconds
of the returned suspend request without host reset; the second return enumerated
twice. Wi-Fi reopened with IPv4 and Internet traffic, aligned direct storage
reads matched CRC15d59234, and SurfaceFlinger stayed PID3078 with taint0.
Inspected video shows Settings returning after both dark intervals. The earlier
27-second enumeration delay did not reproduce; this is validation, not a USB fix.
Those trials do not validate Wi-Fi-enabled or automatic suspend; normal USB/UFS
PM guards stay enabled. The maintained detached runner pins boot/kernel identity and
the aligned direct-I/O helper and retains logs locally across USB disconnect.
[Integrated resume evidence](../reports/ack-integrated-resume-v1-device.json).

ACK binds wiphy to the actual HI1103 PCI endpoint, ordering cfg80211 teardown
before PCI suspend and PCI restoration before cfg80211 resume. The Huawei
registration path left wiphy unparented. Clean staging, runtime sysfs and PM
logs verify the binding and order.
[Wiphy/PCI ordering evidence](../reports/ack-wiphy-pcie-parent-v1-device.json).

Paired cfg80211 PM callbacks now flush the normal vendor sleep work after
teardown, then require the firmware sleep state and inactive transport wake
locks under the HCC transfer lock. Resume uses the normal GPIO wake/ACK path.
Failed acknowledgments or held locks abort; the adapter never fabricates sleep
state or releases wake locks. With transport PM enabled and station PM disabled,
one RTC trial slept 7.682787 seconds and woke on IRQ13. Wi-Fi stayed enabled;
cfg80211 disconnected the association and Android reconnected automatically.
Internet traffic and direct storage CRC15d59234 passed, SurfaceFlinger stayed
PID3078 and taint0, and inspected video confirms Settings after wake. A preceding
imminent-alarm EBUSY abort was preserved and retried without disabling alarms.
USB still needed descriptor retries and configured about22 seconds after return,
without host reset. Keep normal USB/UFS guards and the transport-PM opt-in until
automatic/repeated recovery is reliable. No WoWLAN or retained-association claim.
Host checks cover failed/racing ACKs, busy work and wake locks, closed WLAN and
the required callback pair. The first unpaired callback preflight warned before
suspend; the corrected build verified taint0.
[WLAN quiesce evidence](../reports/ack-wlan-quiesce-v1-device.json).

USB trace comparison narrows the descriptor delay to reconnect ordering: a fast
trial rebinds FunctionFS before the first host reset, while the delayed trial
rebinds after connection-done and before its first completed setup request.
An explicit diagnostic paused one verified adbd PID across a 6.851617-second
RTC sleep, retaining its open descriptors. The host configured the cold core
within0.36 seconds of the suspend request returning, before adbd was released.
The ensuing FunctionFS restart also configured within1.25 seconds, with taint0,
matching storage, traffic and visible Settings. This supports a lifecycle race;
it does not prove a general USB fix. The bounded probe and trace analyzer are
maintained; generated bytes match the executed probe.
[USB lifecycle evidence](../reports/ack-usb-resume-lifecycle-v1-device.json).

The implemented reconnect policy uses the gadget child's system-suspend callback,
after task freezing and before controller suspend. It closes pullup through the
existing UDC connection lock and blocks reconnection until a successful fresh
binding. DWC3 therefore honors the disconnected state during cold resume; Android
adbd consumes DISABLE, republishes its descriptors and init binds the ready gadget.
Both Huawei references also honor requested pullup state on resume; their older
gadget stack does not establish the ACK/Android17 FunctionFS lifetime contract.
No hardware reconnect delay or daemon pause is added.

`/sys/class/udc/<controller>/rebind_after_suspend` defaults to0. Value1 requires
a descriptor owner which closes and republishes descriptors on DISABLE. Only a
configured, connected, started gadget is disconnected; other states retain their
ordinary resume behavior because no DISABLE event may be delivered. Changing the
policy while awaiting rebind returns EBUSY. The Android launcher opts in only
with `LYA_USB_SYSTEM_PM=1`, after root/boot/build checks. Freezer-only staging
does not run the device callback; native diagnostic gadgets retain the default.

Two consecutive RTC cycles on the guard-corrected unified build slept 7.483714
and 6.894264 seconds with Wi-Fi enabled. USB configured 1.24 and 1.27 seconds after
request return, with one clean host enumeration each and no descriptor timeout.
Both passed direct storage CRC15d59234 and Internet traffic, with SurfaceFlinger
PID3056 and taint0. Inspected video shows Settings before and after both cycles
and changed rows after the swipes. Host tests cover default-off and unconfigured
states, driver suspend failures, disconnect/restore failures and the pending-rebind policy gate.
The unconfigured-state guard has host coverage; physical unplugged-cable suspend
and unrestricted automatic suspend remain unverified. Keep normal USB/UFS guards
and WLAN transport PM opt-in pending those checks.
[UDC reconnect evidence](../reports/ack-usb-rebind-suspend-v1-device.json).

The bounded Android-managed probe writes neither suspend nor wakeup-count nodes
and releases only its own framework wakelock. Its initial failure reached wiphy
suspend, where cfg80211 disassociation raised WAL/HCC wake events and left six TX
buffers pending. That attempt aborted before machine sleep.
[Initial automatic-suspend evidence](../reports/ack-android-autosuspend-v1-device.json).

With transport PM enabled, cfg80211 teardown now records balanced software
activity after task freezing and device preparation. WAL/HCC/bus/transport work
retains its reference counts without reporting local work as wake events. The
unsolicited WLAN GPIO callback still reports a real event. POST_SUSPEND, including
abort, promotes any remaining activity to runtime wake locks; runtime acquisition
racing thaw also promotes outstanding references. Timeout promotion samples the
clock once to avoid subtraction underflow at expiry. Other sources and the
normal default-off transport profile retain their wake behavior.

Quiesce still requires firmware sleep acknowledgment, inactive transport wake
sources and no draining software activity. It retries final TX reclamation at
the vendor 20ms cadence within a one-second retry window; an individual vendor
ACK wait retains its existing timeout. It neither forces firmware state nor
clears held references. Host checks cover mixed reference ownership, abort/thaw,
timed expiry, real-event bypass and failed/delayed drain. Regeneration checks all
578 staged WLAN inputs against maintained sources.

The final corrected unified build passed a bounded Android-managed cycle with
13.333826 seconds between machine-suspend trace markers. SystemSuspend thread5102
(TGID2589) initiated it; RTC IRQ13 woke it. Quiesce completed after two attempts,
USB configured 1.32 seconds after the observer recorded resume, direct storage
CRC15d59234 and two Internet pings passed, and SurfaceFlinger PID3066 stayed stable
with taint0. The host recorded one clean enumeration without reset or descriptor
timeout. Inspected video shows Settings, dark frames, UI return and changed rows
after the swipe. Two preliminary cycles also passed before timeout arithmetic
hardening; they are identified separately in the report.

The existing station power-management timer prevents host sleep for about 120
seconds after association. An initial bounded window with that runtime lock held
reached no kernel suspend entry; this does not exercise teardown. Preserve that
policy rather than forcing its lock inactive. Unrestricted repeat sleep,
physical unplugged-cable behavior and ordinary default-profile acceptance remain
open. Independent GPIO wake during teardown has host coverage only.
[WLAN activity-accounting evidence](../reports/ack-wlan-pm-activity-v1-device.json).

## Native D2 channel reset

`LYA_CHANNEL_RESET` follows native AIF/MIF/RDMA/DFC enablement; `0` retains the
earlier path. Both Huawei RDMA writers pulse CH_REG_DEFAULT1→0, reconstruct
linear RDMA, copy buffer policy and program DFC. The native combined owner uses
the pinned immutable XRGB park buffer and checks physical address ownership,
security, linear format, CSC bypass and SMMU mode before reset, under the
stopped/drained IRQ/commit/resource gates and MCTL mutex. Programming-bank
address/module clears and CH_CTL0xf000 must establish that reset took effect;
request-register readback alone is insufficient. Buffer policy now comes only
from the freshly reset block, checked against observed LYA default0xc. An old
boot/frame buffer-control value is neither copied nor used to authorize setup.

The initial reset trial passed two explicit off/on cycles with stable
SurfaceFlinger, taint0 and Wi-Fi traffic.
[Initial channel-reset evidence](../reports/ack-boe-channel-v1-device.json).
The final buffer-policy build also passed an Android-managed s2idle interval of
2.091891 seconds with WLAN/USB/UFS PM enabled. D2 reset/rebuild and post-frame/
fresh-drain checks passed after wake, storage CRC15d59234 and two Internet pings
passed, SurfaceFlinger PID3061 stayed stable and taint0. USB configured 1.27
seconds after the observer recorded resume, without host reset or descriptor
timeout. Camera inspection shows Settings, dark frames and UI return/changed
rows. This is bounded automatic recovery, not unrestricted repetition.

Host checks use both actual source writers with reset-value fixtures and a
distinct inherited buffer-control value, covering reset-without-effect,
unexpected reset defaults, corrupted restoration, bank/mutex and ownership
failures. A separate scrolling capture paired 194 retirements with matching frame
completion and NoC drain. TE/frame-end intervals have median16.164ms, while new
latches have median32.329ms; the latest120 unflagged gfxinfo samples show
median29.441ms dequeue waiting and98.685ms intended-to-complete latency. These
observations do not prove optical FPS or the safety of removing a wait. Resolve
presentation pacing and repeat automatic recovery before broader acceptance;
shared AXI credits and full DSS reset/resources also remain open.
[Reset-buffer and integrated-PM evidence](../reports/ack-boe-reset-buffer-v1-device.json).

The opt-in `LYA_PORCH_WINDOW=1` experiment offers programming within500us of the
actual frame-end IRQ, after matching completion and successful drain. Samples
identified VBP0x4 in179/192 rejected attempts, with median age320us; requiring
VFP0x40 missed these opportunities. Both Huawei sources also define VSW0x2.
Exact VSW/VBP/VFP states are now eligible, retaining address/sequence continuity,
pending-IRQ and stopped-LDI checks. VACTIVE and WAIT_TE stay rejected. This is an
ACK experiment; retirement requirements remain unchanged.

The unified build accepted199 opportunities, but each first active-start still
showed the prior RDMA address and required the existing retry. Median new-latch
spacing remains32.325ms. All207 captured latch/retirement pairs follow matching
completion and drain; one leading retirement's latch precedes capture and is
excluded from paired timing. Two visible off/on cycles passed with stable
SurfaceFlinger and taint0. Keep this short-window option disabled; the stopped
handoff below supplies the next programming path without its first old-address
TE. [Initial experiment](../reports/ack-dss-porch-window-v1-device.json) and
[blanking/latch-retry evidence](../reports/ack-dss-blanking-window-v1-device.json).

The unified default (`LYA_STOPPED_HANDOFF=1`) retains disabled LDI after the
completed-frame NoC drain,
with the current buffer pinned. The next commit checks address/drain continuity
and sole stopped-window ownership under IRQ/commit locks before programming.
The panel black-frame update opts out of retaining another window, preserving
shutdown/resume. This follows both Huawei sources' stopped programming/explicit
refresh principle, adapted to ACK's retirement proof. Host stale-owner/failure,
black-frame and native active-check cases pass.

All210 captured claims latched without the old-address retry; TE continued at
16.162ms while LDI was stopped. All209 complete latch/retirement pairs follow
matching completion and drain, and209 park/claim pairs preserve ownership.
Two camera-verified off/on cycles passed with stable SurfaceFlinger and taint0.
UI latch spacing measured32.324ms: park-to-next-claim had median9.896ms.
[Stopped-handoff evidence](../reports/ack-dss-stopped-handoff-v1-device.json).

The unified default also enables `LYA_LATCH_PRESENT=1`, sending the eligible
atomic event under the
event lock at the verified new-address/stride latch. The caller retains the
atomic state and vblank reference until update returns; modesets retain existing
handling. Frame-end is snapshotted before notifying userspace, preventing
notification preemption from missing the first end. DSS read-fence release still
requires a separate matching completed frame and successful NoC drain. Host
checks cover event/ref ownership, pre/post-latch failures and notification races.

The corrected build captured285 actual present/read fence pairs: DRM signals
followed latch by median0.008ms, and predecessor DSS signals followed15.116ms
later, all after matching frame completion/drain. Median latch spacing improved
to16.164ms (p90 32.337ms); four updates used the bounded latch retry. Latest120
unflagged gfxinfo frames had median dequeue10.444ms and intended-to-complete
70.563ms, versus27.266ms/105.464ms in the preceding trial. Timing includes startup,
gesture gaps and idle, and is not optical FPS or end-to-end latency. Two
camera-verified off/on cycles passed with SurfaceFlinger PID3087 and taint0.
Both options are now unified defaults. `LYA_STOPPED_HANDOFF=0` disables both
unless presentation is explicitly overridden; `LYA_LATCH_PRESENT=0` disables
only early event delivery. The ordinary build, with PM_DEBUG disabled and no
PM opt-ins, captured288 complete actual fence pairs at median16.165ms latch
spacing. Three latch retries remained; two camera-verified off/on cycles and
launcher/Settings transitions passed with SurfaceFlinger PID3091, taint0 and
Wi-Fi traffic. Read retirement followed presentation by median15.110ms.
[Default-profile evidence](../reports/ack-dss-latched-present-default-v1-device.json).
[Latched-present evidence](../reports/ack-dss-latched-present-v1-device.json).

The root-only `overlap_retirement` parameter lets a subsequent ordinary DRM
update pass its live-state check while the preceding worker finishes a verified
flip. It defaults off. Both Huawei V501 online paths (EMUI 9 and HarmonyOS 4,
`hisi_overlay_online.c`) create separate release and retire fences before
requesting the single-frame update. On ACK the worker publishes DRM hardware
completion after the address/stride latch, retains its display lock and device
reference, and releases the previous DMA buffer only after the matching frame
completion and NoC drain. The next worker waits before programming hardware.
Modesets and panel parking use the synchronous path.

On unified boot `8cdfafd9-d5db-4c78-98fc-29990ff98de9`, build
`53e456e71e1e9d83d1e1788696e44dd36f38ca7d`, a Settings scroll produced
46 complete latch, present, hardware-completion and display-read fence pairs.
Every matched read fence followed frame completion and drain. The median
hardware-completion to read-fence interval was 15.117 ms. The kernel trace
retained all 1,391 entries, SurfaceFlinger kept its PID and kernel taint was
zero. An external camera and Android screen capture both showed Settings.
Evidence is in `work/android-performance/mesa-26.3.1/kbase-window/stock-present-policy-te3ppp5m/`.

The combined PM build passed281 more present/read pairs at median16.168ms latch
spacing. SystemSuspend TID5121/TGID2608 then entered9.289298 seconds of actual
sleep and woke on IRQ13 with the RTC fallback armed. Storage CRC15d59234, two
Internet replies, SurfaceFlinger PID3060 and taint0 passed afterward; USB was
already configured0.21 seconds after the observer resumed, with its first setup
0.728173 seconds after machine-suspend end. Camera evidence confirms UI return;
no host reset or other PC recovery occurred during this trial. WLAN PM used a
real close/reopen and the normal station guard, and freezer was restored after
the bounded automatic check.

On the same build, the queued GPU A/B/A probe prepared the independent read
before replacement completion/drain. Its original DSS read fence completed
before the GPU producer by4.189583ms; the newly current read remained pending
until replacement. The trace includes the required `new_producer_read` path.
Native DRM master required intentionally stopping Android graphics services,
which restarted the framework; a subsequent photo shows clean Settings. This
is not seamless graphics-service restart acceptance. Default display pacing, repeated automatic PM recovery and early off/on during
the initial WLAN station guard now pass; see the acceptance audit above.
[Combined device evidence](../reports/ack-dss-latched-present-integrated-v1-device.json).

## Native AIF routing

Both V501 bandwidth handlers select AXI1 for a single full-screen linear layer on
OVL0. Physical D2 maps to AIF0 channel6 at DSS+0x70c0 in both module tables. Native
resume now stages that route bit under the MCTL mutex, with LDI stopped, a fresh
DMA drain and the IRQ/commit/resource gates held. It restores the active read
selector and checks the route again after a completed frame and another drain.
Readback/bank/mutex failures remain sticky and retain buffers/resources.

The source initializer and writer preserve AIF credit fields; this implementation
also leaves those fields and unused AIF1 unchanged. It does not reconstruct all
AXI policy or establish retirement from an AIF register. Host checks execute both
actual bandwidth/configuration/writer bodies with distinct inherited seeds, then
exercise programming/active views, dropped writes and guard failures.

The unified default (`LYA_AIF` follows `LYA_MIF`) passed two explicit display
off/on cycles. Programming and post-frame/drain checks passed, SurfaceFlinger
PID3064 stayed stable, taint0 and Wi-Fi traffic passed. Inspected video shows both
dark intervals, Settings return and changed rows after swipes. Initial and final
ACK reads matched control0xf001 and credit fields0x1ff7f0/0x1ff7f0. This validates
explicit routing writes and resume integration; it does not test a cleared AIF
bank, full system suspend or broad scrolling/corruption acceptance. Full
channel/buffer cold setup and DSS reset remain open.
[AIF evidence](../reports/ack-boe-aif-v1-device.json).

## Native DSC profile reconstruction

The unified default now includes `LYA_BOE_DSC=1`. The installed BOE mode uses
1440×3120 RGB8 at 8 bpp, dual 720×30 slices. Actual HarmonyOS 4 `init_dsc` plus
`lcd_kit_vesa3_config` and working EMUI 9 callbacks produce identical register
images for that geometry. The native profile derives rate-control timing from
those parameters and uses the matching RC tables; it does not save/replay MMIO.

Adoption checks all configuration fields. After immutable black retirement,
LDI stop and DCS/ULPS sleep, the driver clears compression fields and interface
routing with readbacks. Wake reconstructs the full profile and checks it before
panel commands or LDI enable. Reserved bits are preserved. Any mismatch follows
the existing fatal fault path and retains buffers. Host tests compare actual
Huawei callbacks, reject active-LDI writes and exercise dropped writes and
resume failure boundaries.

The device matched the profile at adoption and passed two explicit clear/rebuild
cycles: inspected video shows dark intervals, Settings recovery and changed rows
after scrolling. SurfaceFlinger stayed PID3062, taint stayed zero and captured
dmesg has no new BUG/WARNING/Oops/SError/panic signatures. This removes retained
DSC parameter dependence; DSS clocks and DSI/PHY configuration remain inherited.
[DSC evidence](../reports/ack-boe-dsc-v1-device.json).

The native BOE DPHY calculator now matches every calculated field from actual
HarmonyOS 4 and EMUI 9 callbacks at the installed 480/500 MHz bit-clock rates.
The preserved installed DT supplies normal LP11, 10 MHz escape clock, clock-post
adjustment 230 and signed LPX adjustments −64. PLL, lane timings and transitions
are host-verified.
[PHY calculation evidence](../reports/ack-boe-dphy-profile-host.json).

The cold PHY building block now reproduces all 276 test-interface writes from
both Huawei versions at both installed rates. It requires host-off/reset entry,
checks control writes, programs PLL/lane parameters and bounds lock/all-lane-stop
waiting to 500 ms. Failures hold PHY reset; success leaves the packet engine off
and HS requests disabled. Simulated dropped writes and delayed/missing readiness
pass. Native PHY sleep/restart is now integrated and enabled in the unified
default. Adoption accepts exact source transition waits or the installed
firmware’s paired +8 byte-clock LP-to-HS variant; cold restart programs the full
source-derived 500 MHz profile. Two explicit off/on cycles and scrolling are
camera-verified, with unchanged SurfaceFlinger PID3045, zero taint and no kernel
fault signatures. The packet engine is disabled and PHY held reset during rail
off; wake checks PLL/lane readiness before restoring packets and panel commands.
Shared clock/voltage ownership and cold DSS initialization remain inherited.
[Device evidence](../reports/ack-boe-dphy-v1-device.json).
[Cold PHY host evidence](../reports/ack-boe-dphy-host.json).

The unified default now reconstructs 21 defined DSI host fields from the installed
BOE configuration and Huawei `mipi_init`/`on_sub2`: DPI/command/video packet
settings, horizontal/vertical timing, timeout and auto-ULPS delays. Both source
versions match at 480/500 MHz; installed DT inputs are checked. During sleep,
the fields are cleared only with packets off, HS requests disabled and PHY held
reset. Wake reconstructs and checks them before native PHY/packet restart.
Two explicit cycles and scrolling are camera-verified, SurfaceFlinger PID3064
stayed unchanged, taint stayed zero and no kernel fault signatures appeared.
This removes retention of those source-owned fields; unrelated DSI bits,
external clock/reset ownership and cold DSS setup remain to be addressed.
[DSI host evidence](../reports/ack-boe-dsi-host-v1-device.json).

Native LDI initialization is now a unified default (`LYA_BOE_LDI=0` disables it).
Its22 timing, TE, command/frame-mask and pixel-division fields match both Huawei
`init_ldi` implementations. Device probing established selector0 reads the active
bank and selector1 the programming bank. Initialization checks programming
writes, restores active reads and checks the active profile after the first
completed wake frame. Sleep follows Huawei `deinit_ldi`: stop LDI_CTRL without
clearing timing/work-mode/pixel gates.

The corrected revision passed startup and two explicit off/on cycles: inspected
video shows two dark intervals, Settings recovery and changed rows after scrolling.
All three wake paths logged successful post-frame active checks; SurfaceFlinger
remained PID3082, taint0 and no kernel fault signatures appeared. Earlier field-
clearing revisions failed and required recovery; the second stall cause remains
unknown. This result establishes LDI reconstruction, not complete cold DSS or
suspend/resource ownership.
[LDI host comparison](../reports/ack-boe-ldi-v1-host.json),
[corrected device evidence](../reports/ack-boe-ldi-v1-device.json).

Native DPP/DBUF initialization is now a unified default (`LYA_DPP_DBUF=0`
disables it). All16 DPP size and DBUF frame/SRAM/QoS/flux/DFS fields match both
actual Huawei primary non-FPGA initializers at installed DT inputs. Only mapped
DPP/DBUF windows are written, with commits serialized, IRQ delivery excluded,
LDI stopped and completed DMA drain established. The guard requires the checked
DSS CCF tree as well as parent power/voltage, refusing a power-only profile.
Programming selectors return to active reads on every path. A later active-bank
comparison requires a successful new NoC drain after initialization, identified
by a counter that never advances on failed drain/IRQ restoration. Fields are
reconstructed on wake; there is no destructive sleep-time zeroing.

The calibrated24-job image passed programming and active checks on startup and
two camera-verified off/on cycles/scrolling, with SurfaceFlinger PID3095 unchanged,
taint0 and Wi-Fi traffic. Host checks cover source values, dropped writes,
selectors, fresh-drain requirements, stopped LDI and missing clock/voltage leases.
Remaining cold work includes routing/post-processing and full DSS reset,
followed by integrated PM/stutter acceptance.
[DPP/DBUF source comparison](../reports/ack-boe-dpp-dbuf-host.json),
[device evidence](../reports/ack-boe-dpp-dbuf-v1-device.json).

The V501 low-power module/memory policy is now a unified default
(`LYA_DSS_LP_POLICY=0` disables it; its default follows DPP/DBUF selection).
Both platform headers define `CONFIG_DSS_LP_USED` directly; the captured firmware
config selects V501. This selects `dss_lp_set_reg` plus the primary
`dss_inner_clk_pdp_enable` branch rather than the normal/FPGA SRAM policy.
The native helper reproduces all63 writes to56 registers in source order,
including repeated FBCD0→0xc writes. Its allowlisted DSS window covers global,
AIF, CMDLIST, SMMU/MIF/MCTL, channel, overlay and primary output clock policy.
It runs under the existing stopped/drained, IRQ/commit and clock/power/voltage
guards before DPP/DBUF initialization; each write is checked and failures retain
faulted state. Final policy values are checked after a completed frame/drain.
These clock/PM readbacks are not claimed to share DPP/DBUF shadow semantics.

The calibrated24-job image passed startup and two camera-verified off/on cycles/
scrolling with policy readbacks, DPP/DBUF active checks, SurfaceFlinger PID3088
unchanged, taint0 and Wi-Fi traffic. Both actual Huawei implementations produce
the same trace; host faults cover all63 dropped writes and56 final fields.
There is no new CRG gate, PLL, memory reset, LUT, routing or fence release path.
Post-processing/routing, full DSS reset and integrated PM/stutter remain open.
[LP-policy evidence](../reports/ack-boe-lp-policy-v1-device.json).

Native CSC10B and dither initialization is now a unified default
(`LYA_POST_COLOR=0` disables it; the default follows DPP/DBUF). The installed
sharpness/dither flags select both source CSC matrices and dither: 78 fields
(34 CSC,44 dither). Four EMUI9 dither controls differ; pinned EMUI12 MMIO
instructions corroborate the newer HarmonyOS4 settings. Both actual source
implementations are exercised against their own register headers in host checks.

The helper runs after DPP initialization under the existing resource/drain and
IRQ/commit guards, checks masked programming writes and restores active reads.
The initial trial passed programming checks but failed the first active CSC
precision check at DSS+0x70340; buffers were retained and recovery remained
available. Both Huawei first-block paths request low-nibble0xd in
MCTL_OV0_FLUSH_EN. The corrected path requests that pipeline flush under the
existing MCTL mutex on the first reconstructed frame, preserves upper bits and
clears its pending flag only after active checks. This passed all78 active fields
on startup and two camera-verified off/on cycles/scrolling, SurfaceFlinger PID3078
unchanged, taint0 and Wi-Fi traffic. The failed revision remains separate evidence.
Gamma/XCC/HIACE/filter calibration, routing, full DSS reset and integrated
PM/stutter acceptance remain open.
[CSC/dither device evidence](../reports/ack-boe-post-color-v1-device.json),
[EMUI12 four-control comparison](../reports/ack-emui12-dither-analysis.json).

Native post-scaler initialization is now a unified default (`LYA_POST_SCF=0`
disables it; the default follows DPP/DBUF). Both actual Huawei initializers and
coefficient loaders produce the same127-write trace against their own headers:
72 public filter words followed by55 controls, full-size edges/increments and
source-defined bypass mode1. The installed1440x3120 inputs and V501 module
support are checked. These are public filter constants, not panel calibration.

The helper runs between LP policy and DPP initialization under the existing
stopped/drained LDI, IRQ/commit and resource guards. The additional LUT mapping
permits only the72 coefficient addresses; programming checks and sticky faults
apply. The first completed frame requests the existing MCTL pipeline flush;
all fields are checked again after a fresh NoC drain with active reads restored.
Coefficient SRAM is not asserted to have separate shadow banks.

The calibrated24-job image passed startup and two camera-verified off/on cycles/
scrolling, unchanged SurfaceFlinger PID3078, taint0 and Wi-Fi traffic. Host faults
cover every dropped write/final-field mismatch and selector/readiness failures.
Dynamic sharpening/scaling is not enabled or validated. Gamma/XCC/HIACE panel
calibration, routing, full DSS reset and integrated PM/stutter acceptance remain
open. [Post-scaler evidence](../reports/ack-boe-post-scf-v1-device.json).

The unified build accepts `LYA_FHD_SCANOUT=1` for a fixed 1,080 × 2,340
DRM mode. The D2 channel, overlay and display buffer use this source size.
The post-scaler expands it to the panel's native 1,440 × 3,120 timing.
Replays of the EMUI 9 and HarmonyOS 4 online paths agree on both
`0xc000` increments and scaler mode `0x3e`. Before allowing a smaller
framebuffer, the driver switches to its native-size black buffer, pins it
through the mode change, then verifies active geometry after a completed
frame and display-bus drain. It repeats the checks on panel resume.

On Android 17 boot `7a310882-8687-458d-8af7-5bcf9ce74a41`, kernel build
`b96eb6bcf4f365e8e61daea6738657118ca82147` logged successful checks at
78.23 and 82.52 seconds. DRM and Android both reported 1,080 × 2,340.
A USB camera capture showed the 3DMark home screen filling the panel.
[Benchmark evidence](ack-performance.md#display-resolution-and-composition-during-sling-shot-extreme)

The remaining color port must preserve the installed gamma curves. A root/boot/
kernel-identity-checked, read-only V501 `HISIFB_EFFECT_INFO_GET` capture through
auxiliary fb2 returned all13 configured gamma/degamma/GMP/XCC chunks. All match
the EMUI9 BOE panel header exactly. HarmonyOS4's gamma/degamma tables are linear
and differ; its GMP/XCC constants match. Installed DT `gamma-cal-support=0`
excludes the optional reserved-memory gamma replacement. Preserve the verified
installed curves while adapting newer initialization sequencing. The GET API
returns panel-info inputs, not live LUT SRAM or dynamic runtime gamma. Raw LUTs
remain ignored under `work/`.
[Configured color-input evidence](../reports/ack-boe-color-inputs-reference.json).

Native gamma/degamma/GMP/XCC initialization is now a unified default
(`LYA_COLOR_LUT=0` disables it). The generated10621-write profile preserves those
verified curves, uses the source-defined identity XCC and leaves GMP disabled as
both Huawei initializers do. Both actual initializers match the native values
and order for either selector seed. Six257th-entry endpoints own only their low
16 bits; device reads expose unrelated upper bits, which are preserved.

LUT SRAM does not share the DPP control read-bank contract. Early trials found
that immediate GMP readback fails during upload, and both DPP views return the
same mismatching LUT data after selection. The accepted path checks all774 1D
words during programming and all9826 GMP words after the complete upload, before
changing its selector. Active selectors are sampled before switching the DPP
read view. After a completed frame and fresh NoC drain, check enables, selectors
and XCC, with exact verified-word counts required. This establishes programming
contents plus selected controls, not a direct read of selected SRAM after the
frame. Existing stopped/drained, IRQ/commit and resource leases apply; uncertain
failures remain sticky and retain buffers. No sleep-time clearing is added.

The calibrated24-job device build passed startup, an additional Settings wake,
two camera-verified off/on cycles and scrolling. All four programming/active
checks passed with selectors alternating1/0, SurfaceFlinger stayed PID3026,
taint0 and Wi-Fi traffic passed. Earlier failed readback assumptions are retained
separately. Dynamic color effects, HIACE, routing, full DSS reset, integrated PM
and final stutter acceptance remain open.
[Color initialization evidence](../reports/ack-boe-color-lut-v1-device.json).

Native HIACE initialization is now a unified default (`LYA_HIACE=0` disables
it). Both actual V501 initializers emit45 writes; the newer helper moves geometry
setup earlier and changes local-histogram shift2 to3. With half-block120x260,
maximum local-bin count499200 becomes62400 at shift3, fitting16 bits; the old
shift2 yields124800. Installed DT enables HIACE. LCDkit has no assignment to
`noisereduction_support`, so its zero-initialized panel info selects the source
NR-bypass path. ACE/NR remain bypassed; this does not enable dynamic effects.

The source-order helper runs within existing stopped/drained, IRQ/commit and
resource guards, masks the HIACE interrupt before starting and keeps it masked
because ACK has no histogram consumer. Gamma-init completion has a500ms bounded
sleeping poll; timeout faults the transaction rather than logging and continuing
as Huawei does. Stable fields and source AB-shadow selections are checked during
initialization and again after completed frame/fresh drain. Self-clearing update
requests and W1C status are not treated as stable fields. HDR software-table
allocation has no MMIO and is not copied into this native initializer.

The calibrated24-job image passed startup and two camera-verified off/on cycles/
scrolling, all three programming/readiness and completed-frame checks, unchanged
SurfaceFlinger PID3064, taint0 and Wi-Fi traffic. No new clock/domain release,
sleep-time clearing or dynamic HIACE/NR/HDR processing is implemented. Routing,
full DSS reset, integrated suspend and final stutter acceptance remain open.
[HIACE initialization evidence](../reports/ack-boe-hiace-v1-device.json).

MCTL0 routing reconstruction is now a unified default (`LYA_MCTL_ROUTE=0`
disables it). Both actual Huawei constructors and register writers produce the
same19-write direct command-panel sequence. The native helper owns18 writes:
controller enable/interface/debug/top, DBUF/OV mutexes, physical D2's channel6
assignment to MCTL0 with its MCTL1..5 assignments cleared, OVL0 route and flush
requests. It preserves the unused eighth-layer selector, which the source reads
and writes back unchanged. D2 OV_OEN owns overlay bits8..11 only; inherited low
bits remain unchanged, including observed bit1 (`0x102`). Both V501 writers
leave STARTY unchanged despite constructing its software value.

Initial adoption requires the installed single-layer selector `0xffffff6e`;
later wakes reconstruct that known route. Existing stopped/drained, IRQ/commit
and resource guards apply. Controller-on precedes the hardware mutex; the packet
is written/read back under the mutex, then unlock is checked even on failure.
The source TOP transition1→2 is preserved. Stable routing controls are checked
after completed frame/fresh NoC drain; flush requests are not asserted to be
stable status. Faults remain sticky and preserve existing buffer/lease ownership.

The corrected calibrated24-job image booted Android and passed two camera-
verified off/on cycles/scrolling with programming and active route checks,
SurfaceFlinger PID2991 unchanged, taint0 and Wi-Fi traffic. The first trial also
passed, but was superseded to leave the unused selector untouched. Host checks
cover both actual source mappings/constructors, lost-field repair, dropped owned
writes, active corruption, mutex failures and unused-selector preservation.
OVL/RDMA/DFC and memory-interface cold initialization, full DSS reset, integrated
suspend and final corruption/stutter acceptance remain open. No cold-reset claim
is based on these retained-topology trials.
[MCTL routing evidence](../reports/ack-boe-mctl-v1-device.json).

Native OVL0 initialization is now a unified default (`LYA_OVL=0` disables it;
it follows MCTL routing/DPP enablement). Actual HarmonyOS4 and EMUI9 base/layer
constructors and register writers produce the same40-write sequence for the
1440×3120 opaque primary: module reset pulse, geometry/background/block controls,
layer0 opaque FIX_PER17 blending and disabled unused layers1..7. This preserves
the existing opaque primary-plane contract; alpha-blended/multiple planes are
not introduced. Initialization follows MCTL adoption, under stopped/drained LDI,
IRQ/commit/resource guards and the existing MCTL mutex. It selects programming
reads after reset, checks deassertion and all38 stable fields, restores active
reads and checks mutex release. The first frame uses the existing pipeline flush;
all38 fields are checked again after completed frame/fresh NoC drain. Uncertain
state faults sticky and retains buffers/resources.

The first trial rejected reset assertion readback at0x60358. Its error value was
sampled after cleanup, so it does not distinguish self-clearing from read-as-zero
request semantics. Both vendor writers pulse without asserting readback. The
corrected helper treats assertion as a request while retaining checked deassertion
and stable-field checks. Host tests cover that request model, stuck deassertion,
nonredundant dropped writes, active-field corruption, mutex/view failures and
sticky faults; redundant writes are not independently observable.

The corrected calibrated24-job image passed two camera-verified lit→off→on cycles
and scrolling: brightness1003→0→1003 twice, SurfaceFlinger3082 unchanged, taint0
and Wi-Fi traffic. Both wakes passed programming and completed-frame/drain checks.
An earlier capture began dark and a subsequent lit-start guard rejected another
already-dark attempt; neither is counted as this accepted pair. RDMA/DFC and
memory-interface setup, full DSS reset, integrated PM and final scrolling
acceptance remain open. No complete cold-reset success is claimed.
[OVL initialization evidence](../reports/ack-boe-ovl-v1-device.json).

D2 DFC initialization is now a unified default (`LYA_DFC=0` disables it; it
follows MCTL routing/DPP enablement). Actual HarmonyOS4 and EMUI9 constructors
and register writers agree on ten full-register writes for all four supported
RGB formats: 1440×3120 geometry, single-pixel input, format/swap, zero clipping,
clip enable, module enable, no DFC dithering/padding and bit expansion3. The newer
constructor makes expansion conditional on `csc_needed`; its actual online
composition initializer sets that flag true, matching the old online result.
The native helper reconstructs these controls while retaining the validated
current format. It uses the existing D2 mapping and MCTL owner under the same
stopped/drained/IRQ/commit/resource guards, selects channel programming reads,
checks all ten fields, restores active reads and verifies mutex release.
After the first completed frame/fresh NoC drain, it checks nine fixed controls
and the current DFC/RDMA format pair. The first frame may change both format
registers, so the active check permits all four supported pairs. Faults are
sticky and retain buffers/resources. No channel reset is issued while RDMA and
memory-interface setup remain inherited.

The calibrated24-job trial passed two camera-verified lit→off→on cycles and
scrolling, with brightness1003→0→1003 twice, unchanged SurfaceFlinger3118,
taint0 and Wi-Fi traffic. Both wakes passed programming/active DFC checks.
Host checks execute both actual source constructors/writers and cover all four
formats, format changes on the first frame, dropped writes, active corruption,
bank/mutex failures, readiness and sticky faults. RDMA/memory-interface cold
setup, full DSS reset, integrated PM and final scrolling acceptance remain open.
[DFC initialization evidence](../reports/ack-boe-dfc-v1-device.json).

Linear D2 RDMA reconstruction is now a unified default (`LYA_RDMA=0` disables
it; it follows DFC/MCTL/DPP enablement). Both actual Huawei linear assignment
bodies and register writers agree on the13 owned writes: offsets/masks/stretch,
RGB control, tile disable, address/stride/stretch stride and channel control.
The source harness supplies explicit calculated full-screen geometry/address
fixtures; it does not execute the entire vendor composition/calculation path.
Both sources pulse channel reset, restore the read selector and copy inherited
DMA buffer control. The native helper defers that shared reset, manages the
programming/active read selector explicitly and leaves DMA buffer control
untouched. Inherited channel upper bits must still match `0xf000`; no complete
channel/DSS cold-reset claim follows from these writes.

Resume requires the driver-owned immutable black framebuffer, its physical
address matching the software scanout tracker and current hardware address,
nonsecure channel state and global/stream21 SMMU bypass. Buffer size, alignment,
32-bit range, pitch and RGB control are checked before writing. Under existing
stopped/drained, IRQ/commit/resource guards and the existing MCTL mutex, all13
fields are programmed/read back, then active reads and mutex release are checked.
The direct path records its validated submitted frame under the same commit
lock. After its completed frame/fresh NoC drain, RDMA checks all13 fields against
that frame, including changed address/pitch/format. No framebuffer/fence is
released or replaced by this helper; uncertainty stays sticky and preserves
existing pinned ownership. DFC reconstruction follows RDMA.

The calibrated24-job image passed two camera-verified lit→off→on cycles and
scrolling, brightness1003→0→1003 twice, unchanged SurfaceFlinger3081, taint0
and Wi-Fi traffic. Startup and both wakes passed programming and exact active
frame checks. Host checks cover both assignment/writer traces, inherited buffer
control, dynamic frame replacement, malformed/unowned park, dropped writes,
active corruption, read-bank/mutex failures and sticky faults. Shared channel/
memory-interface reconstruction, full DSS reset, integrated suspend and final
scrolling acceptance remain open.
[RDMA initialization evidence](../reports/ack-boe-rdma-v1-device.json).

Physical-address MIF reconstruction is now a unified default (`LYA_MIF=0`
disables it; it follows RDMA/DFC/MCTL/DPP enablement). Actual HarmonyOS4 and
EMUI9 init/config/writer/on functions agree. Both V501 module maps place physical
D2 at MIF channel6, independently of historical logical enum names. The native
helper takes the eight owned writes from the19-write source sequence: shared
enable bit0, channel6 enable bit0, CMD_RELOAD request, and five channel controls
`0x20,0,0,0,0`. It does not write other channels, shared memory/clock policy or
reserved enable bits. Physical mode requires current linear RGB RDMA, no tile
and global/stream21 SMMU bypass. Virtual/YUV configuration is outside this path.

Reuse the existing single MIF mapping/owner, previously available only for opt-in
trace observation. Under existing stopped/drained, IRQ/commit/resource guards
and the MCTL mutex, select MIF programming reads, write the source sequence and
check seven stable fields, then restore active reads and check mutex release.
Request readback is not stable status or completion proof. After the first
completed frame/fresh NoC drain, check the seven stable fields in active view.
Uncertain state faults sticky and keeps buffers/resources pinned. MIF values do
not signal fences or alter the existing DMA retirement gate.

The calibrated24-job image passed two camera-verified lit→off→on cycles and
scrolling, brightness1003→0→1003 twice, unchanged SurfaceFlinger3063, taint0 and
Wi-Fi traffic. Startup and both wakes passed programming/active MIF checks.
Host checks execute both actual source paths and cover owned-field repair,
request read-as-zero, reserved-bit preservation, dropped stable writes, stale
active state, active corruption, physical-mode guards, read-bank/mutex failures
and sticky faults. No dropped-request detection, injected hardware state loss,
full channel/DSS reset or releasable shared-resource success is claimed. AXI/AIF,
channel/buffer cold setup, integrated PM and final scrolling acceptance remain.
[MIF initialization evidence](../reports/ack-boe-mif-v1-device.json).







The display clock contract now resolves51 installed clock nodes, including
friend/DVFS links, with no differences from the compiled EMUI9 clock/DVFS DT.
Thirteen leaf gate descriptors and DSI0 external reset match HarmonyOS4 register
headers. The DSI0 resource transition core reproduces both actual Huawei on/off
orders, checks clock latch/status and reset completion, and rejects missing APB
before inspecting the host. Uncertain transitions pin dependencies and fault
state. DSI0 is now integrated into the sole PERICRG CCF owner and enabled in the
unified default (`LYA_DSI_RESOURCES=0` disables it). Private REF/CFG/APB clocks
explicitly adopt a quiet, drained client, hold real parent references for their
lifetime, freeze the live cfgbus divider and check each gate/reset transition.
No public clock aliases or second raw gate owner are introduced. Panel sleep
stops/drains scanout and holds the PHY reset before clock release; wake checks
power/voltage, restores clocks before DSI MMIO, then reconstructs the host/PHY.
The final sleep status read occurs before APB shutdown. LPCLK restoration writes
only the installed low-bit policy rather than replaying cached unrelated bits.

The calibrated24-job image booted Android and passed two camera-verified off/on
cycles and scrolling with SurfaceFlinger PID3061 unchanged, taint0 and Wi-Fi
traffic working. Logs confirm all three clocks off/reset asserted during sleep,
then successful clock/reset, host/PHY and completed-frame LDI restoration.
Cfgbus measured118571428Hz. Full cold DSS and pipeline
initialization and integrated suspend/stutter acceptance remain open.
[Clock contract](../reports/ack-dss-clock-contract.json),
[resource source comparison](../reports/ack-dsi-resources-host.json),
[DSI0 device evidence](../reports/ack-dsi0-resources-v1-device.json).

PCTRL stop-count reconstruction is now a unified default (`LYA_DSI_PCTRL=0`
disables it). A private composite CCF clock explicitly adopts the installed live
320m mux/always-on gates, /5, PTP divider and PCTRL leaf; it retains the selected
PLL parent, freezes mux/divider and refuses missing gates. It neither changes a
shared rate nor gates PCTRL off. Before LDI restarts, the stopped/drained panel
client writes/checks PERI_CTRL29 using both Huawei sources' command-panel formula:
`(12+12+12+5) * pclk / 320000000`. The denominator is the panel's uncompressed
pixel rate, not the divided LDI clock. Actual pclk82999999Hz gives count10,
matching the inherited value. Startup and two camera-verified cycles/scrolling
passed with unchanged SurfaceFlinger PID3074, taint0 and Wi-Fi traffic. This is
live-branch adoption with native timing, not a cold gate/mux transition.
[PCTRL clock/timing evidence](../reports/ack-dsi0-pctrl-v1-device.json).

The firmware power chain is media1(id0) → vivobus(id2) → DSS(id4). The native
lifetime broker is now a unified default (`LYA_DSS_POWER=0` disables it). It uses
the existing hwspinlock29 provider and SCTRL0x438 AP bits0/2/4, preserving
sensorhub bits1/3/5, newer TEE parent votes30/31 and unrelated bits. MEDIA1 and
VIVOBUS use Huawei's AOD vote/ATF enable protocol; VIVOBUS also holds a real
PPLL0 CCF reference and the manual-ACK firmware DVFS request. Its autodown change
matches both actual source implementations: gate clear, bypass set, power enable,
bypass clear, gate enable. Only after these parent leases does the broker read
MEDIA1CRG0x38 reset bits6/7 and adopt already-powered DSS. Negative lock errors
propagate; uncertain power/clock transitions fault the broker and retain leases.

Before each panel wake it checks the AP votes, DSS reset state and current PPLL0
rate before restoring any display fields. The24-job calibrated image logged ATF
success for both parents, held mask0x15 and preserved votes0x415. Startup and two
camera-verified off/on cycles passed the parent checks and LDI active checks;
scrolling changed Settings rows, SurfaceFlinger stayed PID3063, taint stayed0 and
Wi-Fi IPv4 traffic passed. No domain power-off/release or cold DSS reset is
implemented; cold DSS reset and pipeline initialization stay open.
[Power broker evidence](../reports/ack-dss-power-chain-v1-device.json),
[boot-adoption source comparison](../reports/ack-dss-power-vote-host.json).

DSS clock ownership is now a unified default (`LYA_DSS_CLOCKS=0` disables it).
After the power chain is held, the MEDIA1 broker lazily registers one private CCF
tree for the PPLL0 media gate, AXI/peripheral NoC branches, MMBUF and its peripheral/
AXI/configuration leaves, and EDC. Shared branches have one node; SYSBUS is a
consumer handle to the existing PERICRG node. Mux/dividers are read once, frozen
and checked on each pin; unsupported PLL selections fail without reconfiguration.
Physical gates are adopted without pulses or enabled with checked W1S/hiword
writes in source dependency order. Every child keeps an extra real parent pin;
uncertain failures fault the tree and retain dependencies. There is no gate-off,
rate-change or cold DSS reset path.

All13 gate descriptors match the installed clock graph and HarmonyOS4 headers;
common MMBUF→AXI→PCLK order matches newer and older Huawei sources. The calibrated
24-job device build passed startup and two camera-verified off/on cycles/scrolling,
per-wake checks, unchanged SurfaceFlinger PID3071, taint0 and Wi-Fi traffic. Live
rates were EDC331999999Hz, MMBUF103749999Hz and PCLK237142856Hz. The kernel's
`clk_summary` debug file was unavailable; no claim relies on that failed read.
Remaining post-processing/routing and cold DSS reset are open; this validates
owned/pinned running clocks rather than complete cold DSS recovery.
[DSS clock evidence](../reports/ack-dss-clocks-v1-device.json).

The parent power review also found `clk_vivobus`, an interactive firmware clock:
installed enable/disable packets are `{0x000d0002,12}`/`{0x000d0102,12}`. Both
Huawei clock drivers share command12 references and require synchronous manual
ACK. The existing PMCTRL/IPC owner now supports a serialized lifetime pin for
that exact enable packet (also selectable alone with `LYA_VIVOBUS_DVFS=1`); it keeps the AP IRQ
masked and polls the firmware ACK, clears AP pending state and releases only the
completed channel. Uncertain delivery faults the pin without retransmission or
shared disable. No second IPC owner or arbitrary command API is added.

The24-job calibrated kernel received a manual ACK at native display probe and
booted Android. Two camera-verified off/on cycles plus scrolling passed with
SurfaceFlinger PID3054 unchanged, three successful LDI active checks and taint0.
Host checks cover missing ACK, source loss, premature IDLE, stuck release and
pre-send contention; existing voltage tests pass. This establishes the firmware
clock request, not VIVOBUS power, rate or leaf-clock ownership. The full parent
broker now supplies the parent power/autodown sequence above; releasable leaf
CCF integration remains required.
[Evidence](../reports/ack-vivobus-dvfs-v1-device.json).
