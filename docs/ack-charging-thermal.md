# Charging and thermal management

Target: Android 17 on the unified ACK 6.18 Wi-Fi/graphics/storage/battery kernel.
Acceptance criteria and priorities remain in [the roadmap](project-roadmap.md).

## Standalone hardware power-off

On 2026-12-03, the installed Google Apps alpha (kernel build ID
`0c3956e9f29f51dfb7511d76526bc5e02178c6e0`) recorded an Android shutdown at
03:23 CET. Battery history showed 52%, 3.664 V and 2,053 mAh immediately
before it, then 7%, 3.369 V and 322 mAh on the next boot at 10:36 CET.
Early boot voltage briefly fell to 2.891 V under load. There was no retained
kernel shutdown log or off-state current measurement.

The installed alpha uses legacy `arm,psci` over HVC. ACK's PSCI 0.1 probe
leaves hardware power-off unregistered, so Linux falls back to
`machine_halt()` and the boot CPU spins with IRQs disabled.

HarmonyOS 4 `hisi_pm_system_off()` clears the power-hold protection, drives
the GPIO low, and falls back to `chargereboot` after one second. Its source
hash is `b75febb6c2aed873b80482c31212472550f80ba6005909d07eda611124b1956b`.
EMUI 9 uses the same sequence in `drivers/hisi/mntn/hisi_poweroff.c` (SHA-256
`f488e9396e1512b2da5e531e6be6561180207351de70507fcde39057a8563796`). The
captured LYA `/powerhold` selects PL061 GPIO176 and SCTRL `SCPERCTRL7` bit 15.
[Installed reference boot log](../work/kernel-early-diag/stock-control/boot-logs/early/dmesg.txt#L3222)

The unified ACK build with the GPIO22 provider now registers a hardware
power-off callback. It writes the stock cold-boot reason to PMIC HRST13,
clears and reads back the protection bit, then releases the active-low
POWER_HOLD line through the existing PL061 driver. It requests the line
without changing its boot state. If execution continues, the board restart
handler uses the stock `chargereboot` reason `0x06`.

The staged driver compiled to ARM64 and passed 33 mock cases for restart,
power-off, probe failures and fallback. The generated DT matches the
GPIO bank, pin and protection register from the EMUI 9 capture. Handset
qualification requires an unplugged off-state current measurement and
cold power-key boot, followed by charger-connected shutdown.

## Implemented telemetry corrections

USB input presence now reads Hi6421V700 STATUS0 register `0x006`, bit 1,
through the existing SID9 SPMI/Coul provider. The installed reference DT's
`hisilicon,hisi-pmic-vbus` is exactly `<6 1>`. Both official HarmonyOS 4 and
working EMUI 9 Kirin980 `pmic_interface.h` headers agree. EMUI 9's
`hisi_pmic_get_vbus_status()` uses this DT address/bit. The host provider test
pins both header hashes and the installed DT, and checks all 256 register values,
read errors and invalid arguments. There is no PMIC write or second owner.

Hi6523 `buck_ok` describes converter operation, so it no longer determines
cable presence. OTG still excludes USB input online. Charging/Full require the
buck to operate and the corresponding hardware phase; rounded SOC alone cannot
report charge termination. Read failures publish errors without invented values.
This does not classify SDP/CDP/DCP, Type-C advertised current or PD contracts.

The current host suites pass 37 power property cases, 371 refresh/control/PM
cases, 30 Coul-provider cases and five charger API cases. Both charge-control
settings passed the full battery DT check and compiled three ARM64 objects
against the retained unified configuration. The VBUS, conversion and SPMI
read suites passed 260, 30,000 and 60 cases. The candidate boot below includes
the telemetry corrections.
LeakSanitizer is disabled for the sandbox's ptrace restriction; ASan/UBSan remain
enabled. Reports are `kernel-ack-battery-{power,provider}-host.json` and
`kernel-ack-coul-observer-host.json` under `reports/`.

## Starting hardware observation

Android 17 boot `d8186e40-38fe-4e51-9af1-5ad70d01def9`, kernel build ID
`35b994c3c958b1e0c3afd4e4b48e899d656565e6`, was checked through root ADB.
The existing observer reported Hi6523 chip ID 2, status bytes `0x80/0x03`,
USB online, phase 0 and Not charging. Battery telemetry was 99%, 4,303,403 uV,
34.7 C and current into the battery -401 uA. This establishes a connected
noncharging starting state, not a charge-control test.

## Conservative charger control candidate

`LYA_CHARGE_CONTROL=1` selects the explicit battery-consumer DT property in the
unified build; the ordinary launcher now enables it with the matched USB system.
Standalone builds retain explicit selection. The same Hi6523 I2C owner
implements masked control with readback, restricted to installed chip ID 2:

- DWC3's existing `usb-psy-name` callback supplies the USB current allowance.
  Input is rounded down to 100 mA or 470 mA; below 100 mA the input is isolated
  with Hi6523 HIZ. Charge current is bounded to 100/400 mA. CV is 4.40 V in the normal
  temperature range and 4.20 V when derated; every 4.40 V transaction checks
  both revision bytes and accepts only the measured installed `0x0200`.
  Cable presence never raises source allowance. The ordinary path uses USB
  configuration; the opt-in BC1.2 owner below adds source classification.
  Type-C/PD negotiation remains unimplemented.
- Huawei's `set_input_current`, `set_charge_current`, `set_terminal_voltage`,
  `set_terminal_current`, `set_term_enable`, `set_charge_enable`,
  `set_watchdog_timer`, `reset_watchdog_timer` and `set_charger_hiz` in both `schargerV300` releases
  provide the register behavior. Their headers/functions are hash-pinned in
  [the control host report](../reports/ack-charging-control-host.json).
  The chip's termination-current erratum requires at least 400 mA, above the
  installed battery's 160 mA termination setting. EOC therefore requires 30 seconds
  of fresh instantaneous and Coul-counter average current below 160 mA,
  above Huawei's CV-minus-100 mV boundary, in Hi6523 fast-charge phase with
  the buck good and outside input limiting. Qualified hardware DONE may
  relax to CV minus 100 mV without toggling EOC. Recharge starts a fresh
  qualification. Gaps over ten seconds,
  clock/model reset, current/voltage failure, changed CV or interrupted control
  reset qualification. Controlled Full requires qualified EOC and real DONE;
  stale DONE and rounded SOC cannot imply Full. Firmware tuning, BATFET, OTG,
  IRQ and adapter-protocol settings are preserved.
  [Both Huawei taper layers and installed setting](../reports/huawei-charge-termination-reference.json),
  [timing/current boundary cases](../reports/ack-charge-termination-host.json).
- The battery NTC inhibits at/below 0 C and at/above 45 C; recovery requires
  at least 2 C and at most 43 C. Voltage inhibition is 50 mV above the selected ceiling and releases
  50 mV below it; a warmer/cooler derating lowers the ceiling immediately.
  Invalid measurements inhibit immediately. Cool (<10 C) or warm (>=40 C)
  measurements derate to 100 mA; recovery requires 12..38 C. A 500 mA USB
  allowance permits 400 mA charging in that normal range.
- Five-second fresh telemetry and checked configuration precede watchdog reset;
  the hardware watchdog is set to 20 seconds. Charger-control errors inhibit and
  latch a fault until reboot; telemetry errors inhibit until a fresh valid sample.
  Failed inhibition invokes
  kernel protection with a five-second emergency fallback.
- `charge_behaviour` supports Auto/Inhibit charge. Inhibit acts immediately;
  Auto schedules a fresh sample and cannot bypass limits or a latched fault.
- USB `input_current_limit` accepts DWC3's reset/configuration/disconnect/suspend
  requests. Decreases immediately stop charging and constrain input; increases
  still require fresh telemetry. USB `current_max` publishes the bounded input
  limit to Android Health. USB callbacks cannot start polling before registration
  completes, after shutdown, or while I2C is suspended.
- Ordinary/data-source suspend, shutdown and cleanup inhibit charging. The opt-in
  live owner implements bounded DCP sleep supervision below; physical charging
  during sleep remains unverified.

The actual control core passes 168 transaction/fault cases and 23,318 policy cases
under ASan/UBSan. Both default and opt-in DT variants pass the power-supply suite
and complete ARM64 compilation. The opt-in report is
[charging power host checks](../reports/ack-charging-power-host.json).
Calibration and NV data are never written.

## First unified control boot

Image SHA256 `0500b024319604dfa464c18a32dcbe406266abc9b4d721fb14a9d5905f9213d4`,
build ID `f16d9f1befceecc12a826aa4841b0887630f248d`, boot
`ecc273af-9f07-4b2b-8ae6-663b06dec027` booted Android 17 through the normal
launcher with fresh matching calibration, full image/readback checks and the
return watchdog. Root, boot completion and taint 0 are verified.

Control is enabled with no latched fault. Initial observations show 33.9 C,
4.155 V, USB online, charge phase 1 and target 100 mA. Standard Inhibit immediately
reports Not charging and hardware phase 0; Auto recovers target 100 mA and an
active phase without a control fault. Android BatteryService reports USB power,
real capacity/temperature and the corresponding charging/inhibit states.

**Net charging is not established.** The 100 mA source cap cannot cover active
Android load: the first live Coul sample is 613,994 uA **out** of the battery,
despite the hardware charge phase. Subsequent samples also discharge. The
candidate status followed hardware phase. Source now reports Not charging for
net discharge of at least 20 mA, including when the hardware phase says done.
Do not count an active phase as successful charging.
That initial boot did not establish source attach/detach or thermal-limit acceptance;
subsequent thermal evidence is recorded below. [Device evidence](../reports/ack-charging-control-v1-device.json).

The wired ACK USB allowance route uses composite reset requests of
100 mA, configuration requests up to 500 mA at this USB speed, disconnect requests
0 and USB suspend requests 2 mA. DWC3's `usb-psy-name` path forwards those requests
to `POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT` from workqueue context. Host tests
verify this wiring, masked HIZ control and allowance transitions. The currently
installed diagnostic system advertises only 100 mA, confirmed through its actual
USB descriptor; maintained Android USB init now requests 500 mA. The second unified boot verifies the DWC3 allowance callback with a runtime
500 mA configfs descriptor and host re-enumeration. Input is bounded at 470 mA,
charge at 400 mA, and Android Health reports 470,000 uA. Withdrawing allowance to
2 mA selects HIZ: buck and charge phase turn off while independent VBUS remains
online. Taint stays 0 and no control fault occurs. Near the 4.20 V target, signed
current settles around zero; two bounded input-isolation observations do not
establish sustained bulk charging. The temporary awake setting is restored.
The matched 500 mA system/handoff pair preserves file mode/SELinux label,
passes ext4 checks and changes only the USB RC hash in frozen runtime sources.
Only PID1 changes in the CPIO; GPU gate, watchdog and persistent-data checks
remain. The fresh inode passes ENODATA and full hash checks, with the complete
prior system retained for rollback. Ordinary launcher startup now verifies the
500 mA descriptor and 470 mA input in Android Health without runtime configfs
changes, taint 0. Thermal emulation is absent. A bounded backlight-off measurement
with a temporary wake lock still settles around zero current near the 4.20 V
ceiling, rather than establishing sustained bulk charging.
[Default device evidence](../reports/ack-charging-default-v1-device.json). [Matched update](../reports/ack-charging-system-host.json). [Second device evidence](../reports/ack-charging-control-v2-device.json).

## Linux thermal integration

Optional `LYA_THERMAL_CONTROL=1` stages four Linux thermal zones through the
existing secure CPU/GPU sensor owner and battery power supply. No duplicate
hardware access is introduced. Both CPU zones start upstream step-wise cooling
at 70 C with 5 C hysteresis; battery heat at 42 C/2 C also caps all three CPU
policies. CPU critical trips remain 105 C and GPU 85 C. Existing hardware guards
remain independent; CPU emergency shutdown now has a 5-second kernel fallback.
These are conservative bring-up limits, not a calibrated Huawei thermal model.

The sensor unit/error cases, all CPU cooling maps, unchanged unrelated DT
resources and ARM64 APIs pass [host checks](../reports/ack-thermal-control-host.json).
The first full enabled kernel linked and booted native diagnostic ADB, but the
launcher rejected taint 512 before Android handoff. A managed link to the
power-supply class child caused `device_links_driver_bound` to warn. The driver
now links to the owning platform device instead. Full reference kernel/ramdisk
readback passed before return. The corrected unified Android boot has taint 0 and verifies all three CPU
policies under bounded load: maximum OPPs 1805/1920/2600 MHz fall to
1613–1709/1671–1805/2420–2496 MHz for emulated CPU 72 C or battery 43 C. Caps remain within
the hysteresis bands and all policies recover below release. Firmware vote
readbacks stay under the limits. Real sensor guards remain active; this is
policy emulation, not a real overheating test. Test settings and emulation are
restored. [CPU cooling evidence](../reports/ack-cpu-thermal-v1-device.json),
[rejected boot evidence](../reports/ack-thermal-first-native-device.json).
`LYA_THERMAL_DIAGNOSTIC=1` separately enables thermal emulation for bounded
policy tests; default builds omit it. Optional `LYA_GPU_THERMAL_CONTROL=1` now stages a two-state GPU cooling device:
208 MHz normally, 139 MHz on GPU/CPU/battery cooling requests. A separate real
GPU sensor limit selects 139 MHz at 70 C and releases at 65 C, even if thermal
framework policy is absent. The captured EMUI9 OPP table assigns both low OPPs
550 mV; no new voltage controls are introduced. The existing exclusive PMCTRL
owner applies masked votes and checks the aggregate result against the cap.
An ineffective active cap or sensor/control error latches a fault and arms the
5-second shutdown fallback. The GPU diagnostic probe gate remains mandatory.

The actual callbacks and hysteresis, 3,302 policy cases, owner/consumer ARM64
APIs and all GPU cooling maps pass [GPU host checks](../reports/ack-gpu-thermal-host.json).
The optional GPU path now passes the full unified link and clean Android boot.
GPU, both CPU zones and battery emulated heat each select 139 MHz with a
128 MHz firmware result, hold through hysteresis and recover to 208 MHz. All
36 GLES shared-DMABUF render/readback probes pass across the normal, capped
and recovered states, taint 0. Settings and emulation are restored. This
validates policy enforcement and rendering at both votes, not real overheating.
[GPU device evidence](../reports/ack-gpu-thermal-v1-device.json). CCF reports the selected OPP; the diagnostic state exposes the
last quantized firmware result, which is not a physical clock measurement.
The ordinary launcher now enables GPU cooling with the matched USB system.
Standalone kernel builds keep explicit selection. The normal Android launcher
also selects the matched thermal HAL described below.

## Android thermal HAL

The `android.hardware.thermal-service.lya` AIDL v3 service reads the four unified
zones and all three CPU policies plus GPU cooling states, with stable names independent of sysfs numbering. It does not write
thermal policy or hardware controls. Severity follows existing kernel trips and
hysteresis; errors publish NaN without clearing an existing warning. Cooling
read failures return an error instead of a fabricated zero. No skin sensor or
forecast is invented. The monitor sends filtered severity/cooling changes outside
its registration lock and removes dead Binder clients.

The frozen local AIDL v3 implementation builds for ARM64. Sixty-two sanitizer
cases cover units, exact hysteresis boundaries, invalid/missing samples, stable
inventory and cooling errors. The on-phone local API probe reads real sensors
and cooling states, but does not establish service registration.
[Host cases](../reports/ack-thermal-hal-host.json),
[local API device probe](../reports/ack-thermal-hal-local-api-v1-device.json).

The separate matched vendor/handoff set adds the HAL binary, init service and
VINTF v3 declaration. New inodes pass ENODATA and full hashes; frozen runtime,
GPU gate, recovery readback, return watchdog and mount restrictions remain.
Standalone generated AIDL must compile with `BINDER_STABILITY_SUPPORT` and
`__ANDROID_VENDOR__`: the first image reports framework Ready but rejects a real
vendor client's version transaction without those flags. The corrected ELF
imports `AIBinder_markVintfStability`; proper vendor transactions then pass.
[Rejected first integration](../reports/ack-thermal-hal-first-device.json),
[corrected image checks](../reports/ack-thermal-hal-images-check-v2.json).

Build `9d51f4d8107e49fc4d4f766101cdb576c7bb80b6`, image
`43274e3e3cf67679aee1b3066a79216664c9f3cf6fdf36483828b60ffa7a02bc`,
boots the corrected profile with Android `HAL Ready: true`. Initial real AIDL
readings agree with the kernel. One bounded emulated cluster0 heat cycle
72/68/64 C delivers filtered CPU severity and GPU cooling callbacks across real
Binder, appears in Android's cache, caps all three CPU policies/GPU, holds
hysteresis and recovers. Emulation is cleared, normal charging/monitoring and
full recovery hashes pass, taint 0. This is policy emulation with independent
real guards, not physical heating or a skin-temperature model.
[Framework/callback device evidence](../reports/ack-thermal-hal-framework-v2-device.json).

The default launcher now selects matched thermal profile v4, also selected by
the maintained Mali product. Policy labels `/sys/class/thermal` and
`/sys/devices/virtual/thermal` as `sysfs_thermal`, with only directory/file read
permissions for `hal_thermal_default`. The installed baseline recompiles byte
identically before extension; all 6,116 neverallow checks pass. Labeling only the
virtual subtree initially missed class-directory discovery; that normal-build
trial is rejected rather than accepted from successful permissive reads.
[Policy compile](../reports/ack-thermal-hal-policy-host-v2.json),
[class-directory finding](../reports/ack-thermal-hal-policy-first-device.json),
[product selection](../reports/ack-thermal-hal-product-host.json).

Normal build `eb5a5f24b7e05986c3462ef6aba72f38521a2821`, boot
`ecb28af8-e33b-4ede-8c9d-bb1d63f77d6c`, image
`571ad43479ff344e3cf5711d6de8e3732cfbe6808bdcf091ac76368f1dfdfc9d`,
verifies framework Ready, real vendor transactions, all four live temperatures,
correct labels and no thermal HAL access denials. Thermal emulation is absent;
full recovery hashes and taint 0 pass. A bounded 45-second screen-off check
without a shell wakelock averages 88.2 mA into the battery over its final 30
samples, gains raw Coul counts and verifies Inhibit/Auto monitor and charging
recovery. This establishes normal-build integration, not whole-system enforcing
or charging during actual sleep.
[Normal-build acceptance](../reports/ack-thermal-hal-normal-v4-device.json),
[screen-off acceptance](../reports/ack-thermal-hal-screen-off-v4-device.json).

`scripts/start_android17.py` requires the staged, hash-matched v4 set by default;
`--no-thermal-hal` retains the previous vendor/handoff. Source-management mode
remains opt-in. The diagnostic profile stays permissive/ART-skip with its
return watchdog. Physical source tests remain independent acceptance work.

## Combined suspend safety

The GPU-cooling unified build passes one controlled s2idle cycle of 7.097 s
while Android runs. This probe writes `freeze` directly; it does not establish
Android SystemSuspend entry on the charging candidate. I2C trace shows Hi6523
charge enable cleared (`0x90=0x15`), watchdog off (`0xe9=0`) and HIZ selected
(`0xa3=0x05`) before I2C late suspend. There are no charger I2C transactions
until early resume completes. Charging and watchdog enable resume only after
the controller wakes. GPU vote returns 208 MHz with no fault, Wi-Fi traffic
and UFS CRC `15d59234` pass, USB reattaches without host recovery, taint 0.
PM/test settings are restored. Charging remains inhibited during sleep.
[Combined safety evidence](../reports/ack-charging-thermal-s2idle-v1-device.json).

The alarmtimer wake prerequisite is verified on unified build
`9d09840ea227e70f20126e6cfc4a1d10ed816948`: a bounded native
`CLOCK_BOOTTIME_ALARM` probe selects the RTC-backed eight-second deadline,
crosses 3.220843 seconds of Android-managed s2idle and returns after
8.000058 seconds, before the 30-second RTC fallback. Preparation consumes part
of the interval; both MONOTONIC and BOOTTIME advance during this s2idle path,
so only the kernel suspend trace establishes sleep. USB, Auto charging, real
thermal Binder queries, Wi-Fi/UFS and recovery hashes pass, taint 0. Charging is
explicitly inhibited throughout this probe. It verifies the wake mechanism,
not DCP charging.
[Alarmtimer wake evidence](../reports/ack-charge-alarm-wake-v1-device.json).

## Required implementation and validation

The fixed ACK owner readback verifies installed revision `0x0200`, 4.20 V,
400 mA charge and 470 mA input on boot `bc5db7c6-0365-4b0d-a6a5-f2eebd7c2fa7`,
build `986728019f23f8e82fdb2e9c7cca0e33e25bc45c`, taint 0.
[Revision evidence](../reports/ack-charger-revision-v1-device.json).
Huawei forms the revision from `0x04 << 8 | 0x05`; both source releases limit
V300/V310 to 4.25 V for the LX erratum. The installed DT's four 4100-mAh battery
profiles specify 4.40 V, pinned in the control host report. The reference debug
sysfs reader returns zeros even for the known chip ID and is not register evidence.
The revision-qualified normal/derated ceilings and near-CV EOC qualification
pass host fault/policy tests and ARM64 compilation. The unified image
`ea638b8b3d96aab086401193afd85183106e356580092efbe88453c17abe2d0e`, build
`8f6a4b62ea807ee3d6e42e69b53034c5996104e0`, boot
`b2c43bd0-17e8-433f-a074-2a9eb1045628`, verifies actual 4.40 V/400 mA/470 mA
configuration, watchdog service and Auto/Inhibit hardware disable/recovery, taint 0.
A 45-second backlight-off measurement with a temporary partial wakelock shows
positive current throughout the final 30 samples: mean 75.3 mA into the battery,
with a net Coul-counter gain of 603 uAh over the full interval. Android Health
reports Charging and agrees on real capacity/temperature/current allowance.
A wake key event was sent after capture; the partial wakelock release omitted its
type and failed. The subsequent verified reference reboot cleared the lock.
This establishes bounded net charging at 90%/34.9 C,
not full-charge termination or charging during sleep. A host-controller reset
interrupted the initial handoff preflight; its mounts were cleaned and the matched
checks resumed on the same verified native boot with the original watchdog.
[Charging evidence](../reports/ack-charging-voltage-v1-device.json).

The current normal unified build `a910b1ccec5c30cc4c468561b936c9fec40644ab`,
boot `a20bbae2-7f8e-423b-bc93-3231046ef6be`, image
`52008ee19f1dad653436993100d4afa4d31ffd2a907a990165f82aea8df6d296`,
adds the software taper gate omitted by voltage-only EOC. Its 45-second
screen-off check averages 86.1 mA into the battery, keeps EOC disabled below
near-CV and passes Inhibit/Auto recovery, real thermal Binder queries, full
recovery hashes and taint 0. The real refresh path passes 276 host cases,
including timed taper, DONE retention, stale DONE rejection, mode/model resets
and invalid counters; three ARM64 owners compile. Physical taper termination
and recharge at 4.40 V remain unverified.
[EOC-build device evidence](../reports/ack-charge-termination-normal-v1-device.json),
[screen-off charging](../reports/ack-charge-termination-screen-off-v1-device.json).

A root-only `diagnostic_charge_temperature` attribute exists only with
`CONFIG_THERMAL_EMULATION`. It composes a separate hysteresis policy with the
real policy using the lower current/voltage limits, immediately inhibits before
a setting change and requests fresh telemetry. It cannot raise USB allowance,
override real NTC/voltage/control faults or change published temperature. Host
checks cover every diagnostic temperature against real current/voltage limits,
real hot/warm precedence, suspend, shutdown and control errors. The ordinary
ARM64 object omits the attribute. Diagnostic build
`a02d3f11277ebd07047d8e60172f9d64dd7d126f`, boot
`5929f1d1-070c-47fb-9f3f-bd5b7773ed60`, verifies all 12 warm/cold restriction
transitions through actual current/CV/enable/watchdog readback: warm 40 C limits
100 mA/4.20 V, 45 C inhibits and 44 C holds,43 C releases derated, 39 C holds
and 38 C recovers 400 mA/4.40 V. Cold 0 C inhibits, 1 C holds, 2 C releases derated,
11 C holds and 12 C recovers. Real NTC telemetry stays 35.0..35.1 C. No physical
heating/cooling is claimed. The hook is disabled and the temporary wakelock is
explicitly verified released; normal 400 mA/4.40 V control recovers, taint 0.
[NTC-policy hardware evidence](../reports/ack-charger-ntc-v1-device.json).

Both Huawei USB paths (`sleep_allowed()` in the older `dwc3-hisi.c` and
newer `hisi_usb_bc12.c`) keep SDP/CDP data sources awake; dedicated chargers can
sleep. The ordinary launcher's usable allowance comes only from the USB gadget. The
battery consumer now owns a managed `lya-usb-charge-monitor` wakeup source while
that allowance is at least 100 mA and valid Auto telemetry is online. Monitoring
continues through thermal inhibition so cooling can recover without a screen
wake. Withdrawn allowance, explicit Inhibit, invalid telemetry, faults, suspend
and cleanup release it. This preserves data-port allowance and fresh NTC/watchdog
supervision with the screen off; it does not implement dedicated-charger sleep
charging. The optional PM callback still inhibits and isolates before I2C sleep.
Host checks cover acquisition/idempotence, recovery, all release conditions and
actual poll/source/mode callbacks; ARM64 compilation passes. Normal unified build
`b82ae3a4751415ff3c4ee551a292395e4f0b9aa0`, boot
`2440009b-79f4-40be-8841-cdf56f4dec16`, verifies 45 seconds of screen-off
charging without a shell wakelock: final 30 samples average 139.2 mA into the
battery, with positive raw Coul-counter gain. Android is Dozing, autosuspend is
enabled, both framework suspend blockers are released and SystemSuspend reports
`lya-usb-charge-monitor` Active. Backlight is 0, actual charger settings remain
400 mA/4.40 V, watchdog is serviced, suspend count stays 0 and taint is 0.
Inhibit releases the kernel monitor and disables charging; Auto restores both.
The normal object/build omits thermal emulation.
[Screen-off charging evidence](../reports/ack-charging-screen-off-v1-device.json). The compared Huawei source hashes are pinned in the power host report.

Automatic suspend with explicit Inhibit correctly releases the monitor, but the
candidate aborts with NETLINK pending. A targeted wake-activation stack identifies
`power_supply_changed_work` → `kobject_uevent` → netlink broadcast → epoll wake,
after `freeze_processes` and during `dpm_suspend`; this is a charging-notification
integration bug rather than evidence of a Wi-Fi failure. The candidate restores
Auto and leaves no fault/taint or held shell wakelock.
[Abort/producer evidence](../reports/ack-charge-monitor-netlink-abort-v1-device.json).
The consumer now quiesces polling and defers source/mode notifications in PM
`prepare`, still tightens input/charging immediately when allowance changes,
and restarts fresh polling in `complete` after supplier resume or an aborted
suspend. Fixed normal build `fa4e808997f3b9231d12a68546bbb16cf2855394`, boot
`8feb2be9-09f9-4d1e-9b92-e5f4c7330541`, passes Android-managed s2idle for
10.567344 seconds with explicit Inhibit and Wi-Fi kept enabled. There is no
NETLINK activation from userspace freeze through device resume. Natural USB
configuration returns 1.754 seconds after machine wake; Wi-Fi traffic, direct
UFS CRC 15d59234, restored 400 mA/4.40 V control/monitor and GPU 208 MHz policy
readback pass, taint 0. Shell wakelock, RTC/trace settings and timeout are restored.
An initial bounded observation correctly waited on real Wi-Fi traffic and made
no suspend attempt; the same guarded test passed after that wake lock cleared.
This proves inhibition/recovery across actual sleep, not charging during sleep.
[PM integration evidence](../reports/ack-charging-pm-notify-v1-device.json).
A further 45-second screen-off check on this exact fixed image verifies 84.0 mA
mean into the battery without a shell wakelock, positive raw Coul-counter gain
and Inhibit/Auto monitor release/recovery. Thermal emulation is absent.
[Fixed-build screen-off evidence](../reports/ack-charging-screen-off-v2-device.json).


CPU/GPU policy cap, hysteresis and recovery evidence is recorded above; retain
the independent real-temperature emergency guards. Coordinate charging watchdog
and temperature monitoring with real automatic suspend.

Use a fresh reference battery capture for the unified build, compare calibration
again before flashing, and use the matched persistent handoff and return
watchdog. Device acceptance must include source attach/detach, actual signed
charge current, enable/inhibit, limit readback, Android Health agreement and
temperature-policy recovery. Host fault/boundary tests complement those
observations; they do not establish hardware charging or thermal success.

## Cold BC1.2 diagnostic

Both Huawei Kirin980 `dwc3-mar.c` implementations route BC_CTRL2 to
SCTRL `0xfff0a000 + 0x610`; the generic OTG `+0x38` address is inapplicable.
[Source comparison](../reports/huawei-bc12-reference.json). The first device
trial finds BC_STS0 SESSION low before BC mode despite independent PMIC VBUS
online and normal USB enumeration. That bit cannot gate entry into detection.
[Observed discrepancy](../reports/ack-usb-bc12-session-v1-device.json).

`LYA_USB_BC12_DIAGNOSTIC=1` selects a boot-only detector inside the existing
PHY owner, before DWC3 population with sole PHY references. Presence is checked
through the existing Coul/PMIC provider before every comparator sample and before
publishing a result. DCD requires ten consecutive low samples, followed by
40 ms primary/secondary settling. Masked writes/readbacks preserve unrelated
fields and ACA; cleanup removes all bias and restores the original owned fields.
Any cleanup failure latches a PHY fault and prevents DWC3 startup. No resume or
runtime trigger exists. The ordinary launcher leaves this diagnostic off.

The diagnostic grants no charging current and deliberately retains no DCP/CDP
VDP_SRC. Runtime source ownership must stop the controller before driving D+/D−,
handle physical cable epochs, retain/release Huawei's required VDP_SRC bias and
withdraw allowance on detach/fault before it can control dedicated charging.
Host models pass 509 source/detach/timeout/I/O/refcount and DCP bias cases,
including SESSION low with PMIC VBUS high; PHY transaction/MMIO/clock and USB PM regressions pass.
[Detector host evidence](../reports/ack-usb-bc12-host.json),
[PHY regressions](../reports/ack-usb-bc12-phy-regression-host.json).

Unified build `39e157e456636b0cb14ec86c3cf65d90fcc6f9a3`, boot
`0c79ad36-69ca-4225-9ce7-353f895bf5fd`, reports SDP/result 0 before DWC3
population and reaches Android with normal USB ADB. Hardware readback remains
470 mA input, 400 mA charging, 4.40 V and 20-second watchdog, monitor active,
real NTC 35.0 C, no control fault and taint 0. All eight CPUs and GPU policy are
available; full reference kernel/ramdisk hashes are verified. This validates
cold data-source detection and cleanup, not DCP or physical detach acceptance.
[Cold diagnostic device evidence](../reports/ack-usb-bc12-cold-v1-device.json).

## Live source ownership

`LYA_USB_SOURCE_MANAGED=1` selects the fixed-sink source owner and requires
conservative charge control. It polls independent PMIC presence while awake,
withdraws the kernel-only USB_TYPE contract before removing DWC3, and checks
RUN_STOP clear / DEVCTRLHLT set before reclassification. Exclusive PHY references
also gate comparator access. Data sources recreate DWC3; the registered configfs
FunctionFS gadget may bind to its replacement UDC. DCP keeps DWC3 absent and
retains checked VDP_SRC through the same PHY owner while awake. Active source
transitions withdraw charging permission before bias release, data restart or
resource shutdown. The bounded sleep grant uses the separate reference suspend
sequence below.

Both release-signed user kernels select source management and conservative
charge control, including builds without the experimental system suspend
profile. Packaging checks the linked drivers and embedded DT for the shared
PMIC VBUS event provider and DWC3 power supply. The installed setup-fix
kernel `50d84aa5` already contains this path. Its missing Android USB payload
keeps PC USB enumeration and data-port current qualification unverified.

On an enforcing user build with authorized ADB, run
`scripts/verify_ack_signed_charging.py` with the matching kernel image and
manifest. It uses two read-only BatteryService samples 45 seconds apart while
the screen stays asleep. It matches the running kernel banner to the image and
records the boot UUID, temperature, input limit, signed battery current in µA
and charge-counter change in µAh. It rejects frozen BatteryService readings
and needs no test app or device wakelock. Use `wall` over Wi-Fi ADB and
`pc-usb` through the data port. Android reports both sources through `lya-usb`.
The report includes its SDP, CDP or DCP classification when readable.

DCP starts at a 500 mA source allowance (470 mA input / at most 400 mA charging).
SDP/CDP still require the gadget's reset/configuration allowance; the classifier
cannot grant them extra current. Source transitions inhibit first, require fresh
PMIC presence, and let the ordinary fresh NTC/control poll enable charging.
Sampled detach revokes the old contract. PM prepare quiesces the freezable source
worker. Ordinary/data-source sleep withdraws permission; complete reclassifies
after supplier recovery. Attach wake still requires physical acceptance.

The root-only `lya_battery_power.dcp_input_headroom` parameter enables a
guarded 900 mA input trial. A verified, epoch-qualified DCP must first show
Hi6523 input-current limiting at 470 mA with the buck active and no voltage
limiting. The input step leaves the battery current and voltage ceilings
at 400 mA and 4.40 V. Sampled voltage limiting at 900 mA restores 470 mA
for the rest of that cable epoch, including across sleep reclassification.
Suspend and thermal derating also select the conservative input. Transitions
restart taper qualification. Both Huawei `hi6523_set_input_current` variants
map 900 mA to input code 3, with full sources pinned in the host report.
The installed LYA DT `/charging_core` advertises 2,000 mA for AC input.
The trial defaults off. The handset has verified promotion and the
suspend downgrade. The voltage-droop fallback remains host-tested.
[Hi6523 transactions and source references](../reports/ack-charging-control-host.json).

The earlier full-storage Google Apps alpha (`0c3956e9f29f51dfb7511d76526bc5e02178c6e0`)
uses ordinary USB gadget current allowance. On the wall adapter, live VBUS
presence was true, USB type was Unknown, the input limit was zero, and
Hi6523 had charging disabled with HIZ set. The phone registered a net
486 mA battery discharge at 8% and 31.8 °C. The prior 900 mA DCP trial
requires the source-managed build and a separate headroom enable. See
[Huawei fast charging](#huawei-fast-charging) for the later ACK FCP trials.

Rebuild the installed standalone archive with
`prepare_ack_standalone_handoff.py --charger-supervisor` and build the unified
kernel with `LYA_USB_SOURCE_MANAGED=1`. The supervisor can hand off when a
charger or unplugged boot has no UDC. The named Kirin configfs gadget can
wait for the data controller to appear. Native recovery advertises the same
500 mA USB configuration as Android and uses the allowance accepted by the host.
The system and vendor images stay paired with the original archive.

Native recovery's original 100 mA configuration left the battery discharging.
Re-enumerating with the standard 500 mA descriptor brought net PC charge back
before the kernel write. On installed build
`24f14e2bdc43092615b9a6d70e8a7d2b7f286e10`, Android booted with taint zero,
classified the PC port as SDP with USB ADB, and measured a 4,728 µAh charge
gain over 127.83 seconds at the 470 mA input limit. Kernel and recovery ramdisk
readback matched. Evidence lives in `work/ack-standalone-charging/`.
On the same boot, the physical wall-adapter swap classified DCP and charged
at 470 mA input, with about 204 mA into the battery. Enabling guarded headroom
for that boot selected 900 mA input in all six samples. Net gain was
3,036 µAh over 31.98 seconds. The last three samples showed about 410 mA
into the battery with the programmed 400 mA/4.40 V settings and no sampled
input-voltage limiting. Cold boot on the adapter remains to be verified.

The opt-in DCP path now retains only a bounded charging grant during system
sleep. A fresh bias/epoch check and existing live RTC deadline qualify prepare;
battery suspend takes fresh NTC/current/voltage and applies checked control before
arming an eight-second BOOTTIME deadline anchored before acquisition. The alarm
only holds a wake source and requests fresh work; it never accesses sleeping I2C
or feeds WDT from cached telemetry. Slow acquisition, invalid telemetry, epochs,
control errors and hibernation inhibit. The 20-second hardware WDT stays enabled
when charging. Wake reads its status before inhibition can erase a missed-deadline
fault, revokes the grant and requires reclassification. Source recovery holds a
wake source until classification hands off to fresh battery-control work. A
supplier still completing PM returns retryable EAGAIN with permission withdrawn;
that retry retains wake ownership. Delivered cable IRQs use the same wake/queue
handoff. Prepare also invalidates cached bias validity until fresh readback.
Near CV and throughout software taper/DONE qualification DCP stays awake for uninterrupted five-second
samples. `charging_sleep_state` exposes cached callback/deadline counters without
hardware writes; retained callbacks alone do not establish actual sleep.

Both newer `dwc3_prepare` and EMUI9 `hisi_dwc3_prepare` disable VDP_SRC for real
chargers, then their suspend paths shut down the PHY. ACK follows that sequence;
retained DCP bias/PHY resources are not a prerequisite for the bounded sleep
grant. The existing cold shutdown checks remain. The signed builds still need
physical DCP current, watchdog, NTC and sleep qualification.
[Source comparison and battery fault models](../reports/ack-charging-power-host.json).

Recoverable detector timeouts and indeterminate cable epochs now arm RTC-backed
retries with no charging grant. A freezable delayed worker alone could sleep
indefinitely before its next attempt. Timeout retry is five seconds; epoch retry
is one second. Without a usable RTC the worker retains wake ownership instead.
Delivered edges override a pending deadline; fatal faults and teardown cancel it.

The root-only `source_rescan` control revokes the lease and repeats detection of
the actual source. Its `deferred` command withdraws the grant and data child,
then arms an eight-second retry through the same kernel path. The
`renegotiate` command accepts a classified wall source on the current
attachment, withdraws its grant, and re-arms the adapter handshake after
successful rollback. Use it to test FCP and SCP on one wall attachment.
Candidate `c0925c8151a8637be6c4291e35091608fa7a4635` contains the
control. The 120 source-model cases cover the same-attachment switch,
USB data-port refusal, cable epoch change and failed rollback.
On the installed `3be0c77730faac1b6fb35e981834e521c62da92b` build,
`renegotiate` returned `EAGAIN` on PC USB. The USB data child and source
epoch stayed active, Hi6523 measured 4.786 V, and Android's battery
service reported USB power with 5 V and a 470 mA limit.
`source_state` also exposes cached retry
pending/wake/deadline fields; callback counts alone do not prove sleep.
`source_state` exposes generation, classified kind, data-controller ownership,
fault/PM state and the last stopped-controller registers. DCP also records a
sequence and fixed BC control/status snapshot: its MODE, suspend/pull and VDP_SRC
fields are read back before a grant and on each one-second source poll, with
physical VBUS/epoch rechecked. Bad bias/readback revokes permission before cleanup;
sole PHY references and clock/reset checks gate access. Both explicit bias release
and generic PHY exit check resource ownership and clock/reset health before
cleanup MMIO. Failed access or cleanup latches the PHY fault and retains the
held-resource marker after charging permission has been withdrawn. This follows
the clock/reset access guards in both pinned `dwc3-mar.c` references
(`usb3_clk_is_open` and the MISC reset checks), adapted to the ACK resource owner.
Snapshot validity is suppressed during PM, stop and faults; saved raw values are historical when
invalid. Reading `source_state` never writes hardware. The ordinary launcher
leaves source management off pending dedicated-charger and physical cable tests.

Host checks cover 96 lifecycle/ordering/PM/fault cases, 509 comparator/DCP bias/
cleanup/refcount cases and 313 battery refresh/control/PM cases. A live SDP rescan
on build `35b93d09e4f439d624f71fa95eaf64fd9d4b4183` verifies controller stop
(DCTL `0x0cf00a00`, DSTS `0x00d29079`), real reclassification, automatic ADB
reattachment and restored 400 mA/4.40 V control, taint 0. Replacement UDCs now
inherit the explicit suspend/rebind policy from their controller firmware node;
a per-instance sysfs opt-in alone was lost on replacement.
[Observed regression](../reports/ack-usb-source-rescan-v1-device.json).

Fixed build `0c05b50e0166a6cc44e8daeb5f02f92343df3998`, boot
`f40d11ec-07b6-414d-980d-dc9f5affaca5`, verifies reclassification, automatic ADB
reattachment, preserved rebind policy and charging recovery, taint 0. A subsequent
Android-managed s2idle cycle lasts 14.764302 seconds with explicit Inhibit and
connected Wi-Fi. No NETLINK activation occurs from userspace freeze through
device resume. The source generation advances after wake, USB configures 1.835
seconds after machine wake, Wi-Fi ping is 2/2 with unchanged IPv4, direct UFS CRC
stays 15d59234 and Auto restores 400 mA/4.40 V, watchdog and monitoring. Kernel/
ramdisk hashes and temporary wakelock release are verified. The same image then
passes a 45-second screen-off check without a shell wakelock: final 30 mean
176.1 mA into the battery and positive raw Coul-counter gain. No physical cable
change, DCP source or charging during real sleep is claimed.
[Fixed live rescan](../reports/ack-usb-source-rescan-v2-device.json),
[PM acceptance](../reports/ack-usb-source-pm-v1-device.json),
[screen-off charging](../reports/ack-usb-source-screen-off-v1-device.json).

The opt-in owner now subscribes to VBUS rise/fall in the existing PMIC IRQ
owner. Newer HarmonyOS 4, EMUI9 and installed DT agree on IRQ0 bits 1/2;
internal indices 3/4 preserve power-key indices 0/1. Probe checks mask `0x39`
with all other banks masked. Parent wake handling remains shared with the key.
Every delivered edge advances an atomic epoch before queue-only notification;
both edges of a latched pulse invalidate the old lease. Presence sampling,
BC1.2 and battery grants must match that epoch. Generic USB_TYPE writes cannot
grant permission, and an edge during a charger transaction triggers inhibition.
Teardown synchronizes notifier removal before canceling work.
[Reference comparison](../reports/huawei-vbus-irq-reference.json),
[IRQ dispatch models](../reports/ack-pmic-vbus-host.json).

Combined build `2392a7128f8b1608b6c71a94a2f33ae7fa70aa15`, boot
`0b51ae18-1d3c-4836-a1e0-f8a584355f9b`, image
`ab00dbd0e3ed27956f02033487acf6037338cc3823f8bfcf8ce19af506c810fd`,
includes the bias guard, current-qualified EOC and default AIDL thermal HAL.
Real SDP rescan verifies stopped-controller readback, automatic reattachment and
400 mA charge recovery. With explicit Inhibit and WLAN temporarily closed,
Android-managed sleep lasts 14.801 seconds. Fresh source classification, Auto
charging, real thermal Binder queries, Wi-Fi traffic, direct UFS CRC 15d59234,
reference partition hashes and taint 0 pass. Trace shows no NETLINK activation
from freeze through device resume. Settings/wakelock/RTC/tracing are restored;
the optional wake-IRQ read no longer aborts the observer on ENODATA. This verifies
inhibition/recovery, not charging during sleep, physical edges or DCP bias.
[Combined rescan](../reports/ack-usb-source-combined-v1-device.json),
[combined sleep/recovery](../reports/ack-usb-source-combined-pm-v1-device.json).

The cleanup-guard build `9d09840ea227e70f20126e6cfc4a1d10ed816948`, boot
`2a41237c-4c5e-4447-ba28-3ad159c1797d`, image
`d92b47416fb482fb002ef6a3bff1364a7f435177997852ae0411a550b297aff0`,
passes SDP rescan, checked controller halt, automatic USB reattachment and
400 mA/4.40 V recovery with healthy GPU policy, reference hashes and taint 0.
The 509 host cases include both exit paths with absent clocks, asserted reset,
lost resources and cleanup I/O faults. Clock faults were not injected on the
phone; DCP hardware cleanup and physical cable delivery remain unverified.
[Cleanup-guard device evidence](../reports/ack-usb-dcp-cleanup-v1-device.json).

Current unified build `87cbcaf428ff21cbe55960bf1b74f478619c95fe`, boot
`8dcf1a4a-d925-4f59-8b5d-3107e2e9370b`, image
`64a6db6da8902fbc5643b12ec2657d5a52a3dccb67ba1391a0ab0cacbea2b37f`,
passes ordinary SDP rescan and a deferred retry across 7.137453 seconds of
Android-managed s2idle. Trace selects the source's eight-second BOOTTIME alarm,
its callback fires once before the 30-second fallback, and real SDP classification
restores USB and 400 mA/4.40 V charging. Charge/WDT are inhibited during this
sleep; DCP alarm/retention counters remain zero. Recovery wake activations/releases
are 2/2 with both driver sources inactive. Real thermal Binder queries, Wi-Fi/UFS,
reference hashes and taint 0 pass. The deferred command tests the actual retry
mechanism; no analog timeout or physical cable edge was injected. The DCP sleep
branch retains host coverage and still needs dedicated-charger acceptance.
[SDP rescan](../reports/ack-source-retry-sdp-v1-device.json),
[retry wake and recovery](../reports/ack-source-retry-pm-v1-device.json).

On rooted EMUI 9 the supplied Quick Charge adapter measured 9,017 mV at VBUS
with FCP active and the battery reporting Full at 26 °C. The guarded ACK
source-managed trial used build `891f15adafd42b57cdabb5215f5e93cd2c6ebcee`
on boot `11d15103-efda-4eb6-8285-a6ec0e2eb60d`. Fresh calibration matched
before flash. Both reference partitions passed readback before persistent
handoff. Android booted with the normal dual-SIM and audio image set.

A physical host USB to wall charger swap advanced the PMIC rise and fall
counters once each. The source changed from SDP with a data controller to
DCP with checked VDP_SRC and no data controller. Hi6523 read back 470 mA
input, 400 mA charge, 4.40 V and the 20-second watchdog. A 30-second
screen-off DCP sample gained 910 µAh from the Coul counter. That capture
recorded zero new suspend entries. During an earlier Android-managed
suspend on the same adapter, the retained-grant count increased once,
the SoC RTC woke the phone, and DCP classification and charging recovered
without a latched fault. The ACK trial did not measure VBUS voltage or
negotiate FCP. With Wi-Fi deliberately closed, a second sample gained
1,830 µAh across four Android-managed s2idle intervals totaling 24.129 s.
Hi6523 watchdog resets preceded sleep, with no charger writes while in
machine suspend. The driver revoked the grant on wake and reclassified
before restoring charge. The subsequent physical detach and host attach
advanced both PMIC edge counters again. The host cable woke an unplugged
suspend through the PMIC and enumerated as SDP. The same boot passed the
UFS direct-read CRC and verified both reference hashes before returning.

A later guarded boot (`5cc5ac83a89805924152c487d84b9a6dd130e745`) recorded
two further VBUS wakes from unplugged s2idle after 21.096 and 9.879 seconds.
Both resumed on PMIC IRQ25, then classified and enumerated as host USB. The
second wake kept the same kernel boot and Gatekeeper process. Its battery
sample reached 4.341 V, below the 4.380 V taper threshold. Evidence is under
`work/ack-power-qualification/connected-eoc/`.

Guarded build `878ba2d99ac587cdd7a5483c62ba890b76d011aa`, boot
`c39c6e00-1d43-4d2a-969c-f1f62081f399`, classified a separate wall adapter
as DCP and retained Wi-Fi ADB during the swap. Across 37 charger samples
spanning 190 seconds, the battery estimate gained
4,860 µAh. Hi6523 was input-current limited in 34 samples at the configured
470 mA input ceiling. Peak calibrated battery voltage was 4.357 V, below
the 4.380 V taper threshold. EOC did not arm and hardware DONE stayed clear.
The capture is in `work/ack-power-qualification/wall-adapter-only/`.

Guarded build `b05c39d606640afab9d9434a48688db6c3e3bf58`, boot
`7bea6894-6dd0-45da-aff0-1973112cb93e`, verified attach wake with the separate
wall adapter. The phone suspended unplugged, resumed on the PMIC parent IRQ
with a VBUS-connect edge, and classified the new source as DCP with data
disabled. The display resume callback succeeded, the owner saw the screen
wake, and Wi-Fi ADB returned on the same boot with taint zero. The kernel
sequence is in `work/ack-power-qualification/ordered-wlan-resume/`.

On the same boot the opt-in input step held code 3 (900 mA) in 34 of 37
samples, with no sampled input-current or input-voltage limiting at code 3.
The battery estimate gained 6,511 µAh over 188.58 s at 29.6–30.0 °C.
The programmed battery limits held at 400 mA and 4.40 V. The
calibrated battery voltage peaked at 4.374 V, below the 4.380 V taper gate.
Neither software EOC nor Hi6523 DONE asserted. The following standby trace
showed the conservative input write before s2idle, no charger writes during
7.202 s of machine suspend, and return to the higher input on reclassification.

The retained-WLAN build `0dd1910e1443dd8245ebfd3abd1c90b6405d5ab8` completed
11 wall-powered machine-suspend intervals in a 30-second trace with Auto
charging. Wi-Fi ADB traffic produced repeated GPIO wakes, each followed by
conservative DCP reclassification despite an unchanged physical cable epoch.
Short intervals of 55–571 ms repeatedly interrupted buck startup. Early
samples rarely reached 900 mA input and showed little net charge gain.
The debug-active window gained 1,924 µAh over 290.78 s (23.8 mA average)
with 113 reclassifications. After closing the host ADB transport, the next
125.06 s gained 3,343 µAh (96.2 mA average) with 15 reclassifications.
Four RTC charge-monitor wakes occurred during that quieter interval. This
isolates a charging penalty under frequent packet wakes. The calibrated
voltage stayed below the taper threshold throughout the capture.
On that same boot, a separate 153.85-second screen-off capture kept the
SoC awake with a temporary partial wakelock. It held 900 mA input after
promotion and gained 4,459 µAh. The signed instantaneous and average
currents stayed in the installed 160 mA taper range. Calibrated voltage
peaked at 4.374 V, below ACK's 4.380 V qualification gate, and EOC and DONE
stayed clear. The lock and test current setting were released. This
isolates the near-CV gate from the wake/reclassification penalty.
The revised gate uses the Huawei voltage window and requires active buck
charging to begin taper qualification. Host replay at 4.374 V arms EOC after
30 seconds, rejects precharge and stale DONE, and starts a new taper period
on recharge. The last 20 mV remain a separate standby hold near CV.

The charge controller holds the existing monitoring wake source
through one five-second control interval after a managed DCP charge restart
or a successful 900 mA step. The charger can settle before another suspend
withdraws its grant. Fresh classification, cable checks, NTC, the 20-second
hardware watchdog and the 470 mA suspend limit remain in effect. Host checks
exercise restart, input promotion and RTC eligibility. Guarded boot
`6233f322-5d03-4be2-90b8-58dd062743ca` held awake for both settling intervals
and completed four wall-powered s2idle cycles, including three RTC wakes.
An ordinary unplugged interval then reached 7.78 seconds of machine suspend.
USB attachment woke it through the PMIC. The station retained its association
and address and Wi-Fi ADB resumed on the same boot. The suspend counters were
32 successes and zero failures at the end of the capture.

The same boot reached 4.373 V with stable 900 mA input and no input limiting
after a bounded pause of a dual-SIM retry loop. The 30-second taper gate
armed EOC. Hi6523 asserted hardware DONE, and five consecutive samples over
20.6 s reported Android Full as the voltage relaxed to 4.332 V. The phone
process resumed and the input setting returned to its default. The next
guarded boot with the radio retry fix reached hardware DONE and Android
Full at the default 470 mA setting on the USB data port, with the Android
phone process running normally. The wall adapter on that boot also reached
DONE and Full at 470 mA. During a five-second screen wake the Hi6523 still
reported DONE with input-current limiting. The next poll cleared EOC and
re-enabled charging at the same cable epoch. An RTC wake followed 7.98 s
of machine suspend, then the handset qualified fresh taper and returned to
hardware DONE and Android Full at 29.4 °C. The trace verifies driver-led
recovery from a load transient. Autonomous recharge at the silicon threshold
remains unverified.

The full-charge standby path admits a qualified Hi6523 DONE at the 470 mA
DCP setting. The battery owner still takes fresh samples around the same
eight-second RTC deadline. It can hold the completed charger configuration
through a fresh BC1.2 classification, until ten seconds from the pre-sleep
sample. A cable edge, a non-DCP result, invalid charger state or an expired
deadline withdraws that setting. The USB PHY still drops detection bias and
cold-starts on resume. Host cases verify the same-epoch handoff, timeout,
watchdog fault, detach during readback and rerun of the actual comparator
path. The paired Huawei drivers gate EOC on input/thermal state and voltage.
The hold is limited to the previously supervised 470 mA configuration.
[Pinned Huawei sources](../reports/huawei-charge-termination-reference.json).

Guarded boot `56bd27ba-a255-42ef-811e-e8ef4844419d` retained DONE through
7.39 s of RTC-woken machine suspend and fresh BC1.2 classification. The
trace shows watchdog service with no charge-enable or EOC register write
across that interval. A later quiet 7.58 s interval also kept DONE.
During another cycle Android logged a plug-in wake while the PMIC cable
epoch stayed fixed. The display load then crossed the charger input-current
limit and cleared DONE. During resume the USB ONLINE property now uses the
last verified VBUS state through the battery-sample gap, with the actual
cable epoch taking precedence. The fix passes host PM and cable-edge cases.

Guarded boot `be1ba98c-627a-4182-9f12-9fd6c1078a28` accepted the owner's
existing pattern with the matched Gatekeeper service. In the wall-suspend
window Android recorded the physical Power wakes and no false plug-in wake.
The Hi6523 still read DONE after a 7.50 s machine-suspend interval, but a
41 mA battery draw during the fresh post-resume poll cleared EOC under the
entry current rule. The revised driver retains an already-qualified
hardware DONE during system load and input-current limiting. A new taper
still requires fresh signed current, voltage and input-limit checks. A
drop below the voltage window, input-voltage limiting, an invalid charger
state or a changed input setting withdraws DONE. With net battery drain,
Android can report Not Charging while the hardware remains DONE. Host
checks replay the measured load, a return to Full and a hardware transition
to new taper. On guarded build `634adc12d132c54f65ab60a2cd83b3bbfe065c2b`,
the wall adapter delivered net charge at the ordinary 470 mA input limit.
The first screen-off window ended before taper completed. A short
screen-off awake check confirmed hardware DONE, including a sample with
43 mA flowing out of the battery. After releasing the test wake lock,
four consecutive same-epoch rechecks retained hardware DONE and
termination through standby, including an observed input-current limit.
The I²C trace records watchdog feeds and no charger reconfiguration in
that window. The final wall-powered readback showed 70 full-charge
rechecks, hardware DONE and the ordinary Auto charge setting. Evidence is under
`work/ack-power-qualification/retained-wlan/`.

The closed-Wi-Fi trial exposed a PCIe reopen regression. Once the generic
PCI resume path sampled the intentionally gated port as D3cold, later
resumes marked the WLAN endpoint unavailable. Wi-Fi recovery then failed
despite a trained link and valid root-bus readback. The user could reach
the lock screen but could not unlock in the ordinary diagnostic profile.
`gatekeeperd` reported a missing HAL. Trials that exercise the existing
credential use the matched fingerprint and Gatekeeper bundle.
Raw observations are in `work/ack-power-qualification/`.

The detached [power observer](../scripts/ack_power_qualification.sh) captures
Coul counts, source and watchdog state, Android-managed sleep and Hi6523
configuration writes in one bounded window. It uses a private trace instance
and the existing BOOTTIME alarm helper, so the host can disconnect during
sleep. It flushes the pre-sleep snapshot and completed capture to persistent
data and logs boot-tagged boundaries to the kernel console.

If ADB is lost and the return watchdog has already brought back rooted EMUI,
recover the saved DCP/WLAN trial over the normal USB data cable:

```sh
python3 scripts/recover_ack_power_evidence.py <guarded-trial-report> work/<new-evidence-dir>
```

Recovery uses the reference Magisk BusyBox, verifies the reference partitions
and staged filesystem UUID, and mounts only the Android data image read-only
without journal replay in a private mount namespace. The worker log selects
which standby files to export. On the wall-adapter trial, this recovered
all standby files byte for byte after the original watchdog returned to
EMUI. Use `--watchdog` to recover a saved standby return observer log. The
RTC-backed return test on Android boot `be1ba98c-627a-4182-9f12-9fd6c1078a28`
left the USB data cable connected and temporarily inhibited charging for its
final 46 seconds. Reference pstore records two s2idle intervals of about 20
and 24 seconds. The second ended on the SoC RTC just before the watchdog
requested recovery. Rooted EMUI booted with both stock partition hashes
verified, and the standby log was recovered from the data image. The earlier
WLAN warning remained in this trial's taint state.

Multi-hour idle, voltage-droop fallback and autonomous recharge
remain acceptance work before enabling the source manager by default.

## Huawei fast charging

The existing Android 17 commits provide BC1.2 classification, an epoch-bound
charge grant, and guarded 900 mA DCP input (`64ceadf`, `b005669`, `41b6181`).
The live EMUI 9 DT enables FCP and SCP on Hi6523 at I²C6 address `0x6b`.
Its FCP policy specifies 1,600 mA input and a 3,000 mA charge ceiling. SCP
uses the BQ25970 switch-capacitor path and RT9748 load-switch path. The stock
switch-capacitor policy requires adapter authentication, cable and resistance
checks, and wired path isolation. The archived stock boot identified both
direct-charge chips and the RT1711H Type-C controller. The reference DT is
`work/touch-battery-reference/live.dtb` (SHA-256
`c955011da0490d7db54d6840820c9d34ae76ee8a0259582fc336d096183d4088`).

On ACK, the Hi6523 V200 provider can now measure VBUS with its 12-bit ADC
and signed factory gain trim. Both Huawei references use the same conversion
and trim. See HarmonyOS 4 `schargerV300/hisi_scharger_v300_common.c`
(`b67129f4887c159fed84ac5220943b5a844babf2ee65094ac85e5b7eeb977deb`)
and EMUI 9 `schargerV300/hisi_scharger_v300.c`
(`4f2508ac8e6eda884586719a96ff2e11f00dda01c5c9822f36494d7dcaa88de0`).
The root-only `vbus_voltage_mv` attribute uses the existing charger lock
and restores the ADC channel and enable bits after conversion.

On installed kernel `c990923bbc5d47d2051d04b53c51cc27bc52a5a6` (boot
`88d8288e-8ff7-47b1-8172-02625edab79d`), PC USB measured 4.776–4.790 V at
the 470 mA SDP input limit. The Huawei wall adapter measured 4.903 V at
470 mA. The 900 mA guard held 4.845–4.869 V and delivered roughly 351 mA
net to the battery after settling. Android still showed Adaptive Brightness
enabled. Evidence is in `work/ack-quick-charge/`. Port FCP negotiation,
verified voltage fallback and stock-matched current control, then qualify
SCP negotiation and hardware-protected direct charging.

The opt-in `lya_usb2_glue.fcp_probe` candidate reads the adapter's voltage
table and SCP capability bits once per DCP attachment. The data controller
and charging grant stay inactive while the charger owns the D+/D−
comparators. The probe restores the comparator state before BC1.2 grants
charging again. It issues adapter register reads alone. Host tests cover
the source handoff, timeout, detach and cleanup fault. Installed build
`c57d45efb4cd28ce608230e73d4bc03bd54b003f` (boot
`bd65d265-5f14-439c-8886-8e5e1e492877`) passed boot, USB ADB, SDP charging
at 470 mA and Wi-Fi ADB with the probe armed. The wall adapter answered with
ID 184, 5/9/12 V FCP profiles and a 24 W advertised maximum. The initial
SCP decode needs a repeat with the active-low capability bit and direct
adapter type check. After comparator release, BC1.2 restored DCP charging
and VBUS measured 4.938 V. The probe was disarmed and the guarded DCP input
was restored for this boot.

The opt-in `lya_usb2_glue.fcp_voltage_trial` uses the V200 dual-phase
register profile from both Huawei references. It checks that charging is
disabled and input is isolated, requests the adapter's advertised 9 V,
and verifies the change with the Hi6523 ADC. The trial requests and
verifies 5 V before restoring the original profile and DCP grant.
The host model covers adapter reset fallback, detach, and a stuck
high-voltage output that keeps charging inhibited. Validate the transition
on the connected adapter before retaining a fast-charge contract.

The sustained FCP candidate adds an opt-in `lya_usb2_glue.fcp_charge`
contract. It retains the 9 V profile only after ADC confirmation and
raises the Hi6523 limits from 470 mA input and 400 mA charge through
successive 5-second samples to the stock FCP ceilings of 1,600 and
3,000 mA. The adapter's advertised power bounds the input limit.
Every increase requires valid VBUS and NTC. An out-of-range reading,
input droop, a cable edge, or a battery close to taper withdraws the
grant. The charger isolates its input before restoring 5 V and returning
the pins to BC1.2. The existing monitor keeps the system awake during
the FCP contract. Host tests cover ramping, over-temperature fallback,
withdrawal on suspend, and isolation after register failures.
Unified candidate `5f988dd20004a7b0d27c8ab23563b09f6841ed3f` built with
the installed system/vendor handoff and matched calibration. Installed
build `82f4a6a1c15047bbb266b2d0e476afc06a002515` (boot
`61070c15-a2cb-457b-aee2-6a27a6018463`) negotiated 9.054 V on the
Huawei wall adapter. Across the four input limit steps of 470, 900,
1,200 and 1,600 mA, Hi6523 measured 9.061, 8.846, 8.732 and 8.619 V,
respectively. Net battery current reached 1.732 A at 32.1 °C. Disabling
the contract restored a measured 5.044 V and ordinary DCP on the same
attachment with no source fault. Both direct-charge stages read disabled.
The adapter advertised FCP at 5, 9 and 12 V and legacy low-voltage SCP
(`0x7e/0x80/0x81=00/90/10`). RT1711H saw a stable sink with no
double-56 kΩ signal on that attachment.

On the same installed kernel, Android restarted with only the Huawei
wall charger attached and Wi-Fi ADB returned on boot
`85427c59-24ea-45c0-bcef-a7abc114a73b`. The adapter-capability scan
reported an LVC range of 3.4–5.5 V and a 0.5–5 A current range without
derating. At no load the adapter reported 5.060 V and 0 mA. The charger
returned to the 470 mA DCP grant with Hi6523 measuring 4.914 V and both
direct stages inhibited. These are advertised limits and 5 V
observations. The LVC setpoint and loaded current still need a live trial.

The live EMUI 9 low-voltage SCP profile selects RT9748 with a 2 mΩ
sense resistor. The DT value is 20 in tenths of a milliohm, compared
with the stock driver's 5 mΩ reference value of 50. It sets an adapter
ceiling of 5.5 V and a battery
window of 3.55–4.35 V, with a 3 A ceiling for a nonstandard cable and
a 160 mΩ path resistance limit for that cable. The stock LVC profile
requests normal-path isolation. The separate switch-capacitor profile
enables adapter authentication.

Candidate `04ad200405ba33a41498f908fe278464263881bf` extends the
5 V isolation trial to power RT9748 for identification and
protection readback with Hi6523 input isolated and the charge pump off.
It checks the RT9748 charge-enable bit before and after programming,
applies the stock voltage limits and trial current cutoffs, then
verifies that the chip-enable GPIO returned low. Both Huawei references
use a 50 ms delay before the first I²C read. The EMUI 9 RT9748 source
SHA-256 is `2e9fd62f94296b27312dd3ef5f3b76dc258f3bcd9be780be1d0933167e71f5ba`.
Eleven host cases cover the identity, inhibit, limit readback and
power-off failure. Confirm those readbacks on the handset before
enabling the RT9748 charge path.

Candidate `3be0c77730faac1b6fb35e981834e521c62da92b` samples RT9748
VBUS, IBUS, VBAT and IBAT while the charge switch is inhibited. It uses
the stock ADC enable and channel settings
and rechecks each high byte around the low-byte read. The ADC reports
signed magnitude. IBAT uses the factory 50/20 scale. The IBAT cutoff
code is reduced to 800 mA on the 5 mΩ scale for a 2 A target on this
board, and the independent IBUS cutoff is set to 2 A. Thirteen host
cases cover the scale, coherent sampling, inhibit and power-off. Compare
the readings with Hi6523 and the battery gauge on the handset before
using them to qualify path resistance under load.

Candidate `c48f151fb01edcd3511cacae64afe63bad01539e` adds the
`scp_lvc_probe` one-shot trial. With the Hi6523 input isolated and both
direct-charge stages inhibited, it reads the adapter limits, sets
5 V and 1 A boundaries, and requests 4.7 V using the legacy short
registers from the EMUI 9 and HarmonyOS 4 SCP drivers. Hi6523 must
measure the drop and the adapter must report the new output voltage.
The trial exits SCP mode, resets the adapter, and measures 5 V before
restoring ordinary charging. Seventeen host cases cover command and
readback errors, rollback, detach, and the shared FCP reset path.
Verify the voltage transition and rollback on the wall charger.

Candidate `2bcf804fdd1ceb9f0fedf398fa763a3671a254fd` enables FCP by
default on the managed USB source, with the same ADC, battery and thermal
qualification and rollback. The 113 source-model
cases include automatic FCP, SDP exclusion, 5 V fallback for unsupported
DCP and withdrawal. Verify automatic entry on a fresh attachment and
on starting Android with the wall adapter attached.

Both stock `fcp_charge_check()` implementations run from `charge_monitor_work()`.
HarmonyOS 4 limits repeated adapter failures in `huawei_charger.c`
(`f858da9ff33226e27341e02820853914d868c2154126b94602671bf0f8dd93e1`).
EMUI 9 also limits adapter reset retries in `hisi_charger.c`
(`dc24f3f5ed82ff97bfd8143f4deef607cc7956cfc0b3ecc97665827d54c5385e`).
ACK keeps the 5 V DCP grant while a fresh battery sample is outside the FCP
window or taper is active. When a sample qualifies, the same attachment can
enter FCP through the existing fresh-sample and voltage checks. One actual
attempt per attachment still bounds adapter failures and fallback. The USB
source suite passes 126 cases, including delayed entry and 5 V fallback.
The USB glue and battery consumer compile to ARM64. Verify the transition
on the Huawei adapter after the battery re-enters the FCP window.

The opt-in `LYA_SCP_HARDWARE=1` unified build stages the stock I²C3
route at `0xfdf0c000` using the existing clock and reset owner. It adds
the BQ25970 at `0x65` and the RT9748 at `0x67` from the live EMUI 9 DT.
The stock boot read BQ25970 part register `0x13` as `0x10`, identified
the RT9748 and used GPIO249 as its enable. The ACK driver verifies the
BQ25970 identity, clears and checks its charge-enable bit, and drives the
RT9748 enable low. It exposes the resulting states for on-device checks.
I²C3 uses 100 kHz in this candidate. See the HarmonyOS 4 reference drivers
`switch_capacitor/bq25970/bq25970.c`
(`902ea07a49c5707e5f6214659f198ca670d823997f95f547428a51b2c615f15c`)
and `load_switch/rt9748/rt9748.c`
(`db4bcf30fcf4237adaa4012f8a99c8d56c549d66e37ea629c68c54931b53467d`).
Unified candidate `d358a034fc149be8a0aa9be9d95165f4e4f712ff` contains
the verified DTB and sustained FCP path. Confirm I²C3 and both inhibit
states on the handset before testing SCP power delivery.

The live EMUI 9 switch-capacitor profile enables adapter authentication
and CC cable detection and requires wired path isolation. In HarmonyOS 4,
`dc_check_adapter_antifake()` passes the SCP challenge response to
`dc_auth_wait_completion()` in `direct_charge_auth.c`
(`bc76738b866e9eb0958ac588d720d14498148c569c210cfd29e54a7f4f458448`).
It uses the Huawei power Generic Netlink service and expects a verdict
within one second. The archived EMUI 12 vendor supplies `/vendor/bin/bms_auth`
(`baca7535f5d7f950b9c0dc30fafe306416c42f506032d3ba6cde0359e771995f`)
and its init service. On Android 17 boot
`bd65d265-5f14-439c-8886-8e5e1e492877`, `linker64 --list` resolved the
archived verifier with five matching Huawei libraries supplied temporarily.
On boot `ff0ee701-68cf-44cf-8cf1-43e0d82ea477`, the same verifier
registered a live netlink port as UID 1000 with privilege escalation
disabled. Stopping it released the port, and the trial restored sysfs
ownership and removed the temporary files. Actual adapter challenge
and response still need a wall attachment.

Candidate `1f72b755b8114df0ccfe2e028a89121bd8118236` adds the opt-in
`lya_usb2_glue.scp_auth_probe` trial. It uses the stock switch-capacitor
key slot and the Hi6523 comparator lease with charge disabled and the
input isolated, then releases the adapter's authentication register bank
before asking the verifier for its verdict. The kernel accepts a verdict
only from the registered system-UID process and Netlink socket. A socket
that times out must close before a new challenge. Failed cleanup keeps
ordinary charging inhibited. Host cases cover the FCP regression,
SCP challenge order, rejection, detach and unexpected high VBUS. The trial
does not grant SCP charging power. Verify the service exchange on a real
SCP attachment, then qualify cable and path resistance and add direct
charge control, feedback and fault handling.

The live EMUI 9 DT places RT1711H at `0x4e` on I²C3. Both EMUI 9 and
HarmonyOS 4 use `is_cable_for_direct_charge()` in `tcpc_rt1711h.c` to
recognize the Huawei double-56 kΩ signal from the low nibble of `CC_STATUS`
(`0x05`). The source hashes are
`eb73f82c1a2c2a2b586c718e82c7695248268277850c2dd7a076f85ac6fde3a1`
and `0b291d574437eed09b16fe58766299c8ba470c4a5b47bd627fe08e983064bd84`,
respectively. Unified candidate `b675d808f48ad41ab3ef678105a2b970a626b790`
adds read-only `cable_state`. It checks the chip identity, takes two
samples, and reports the signature only with matching samples, VBUS
present and a settled sink role. Thirteen host cases cover the signature
and invalid attachment states. Observe it on the Huawei cable and PC cable
before using it alongside adapter authentication and path resistance.

Candidate `bd9bf97fc20a1dcd641ed6a57233c463b91914f2` adds the BQ25970
`direct_charge_adc` observation. It takes one fresh conversion for IBUS,
VBUS, VAC, VOUT and VBAT with the charge pump disabled. It restores and
verifies both ADC registers and blocks further samples after a restore
failure. EMUI 9 and HarmonyOS 4 read the same signed, MSB-first ADC words
in mA or mV. EMUI 9 `bq25970.c` has SHA-256
`73e079ef8d638e99cbb978e9cbfaeeddc2d23e1b174c4a0d5608a4fc8feed311`.
Nine host cases cover fresh conversion, inhibited power, stale and timed
out conversions, and failed readback or restoration. Compare BQ25970 VBUS
and VAC with Hi6523 VBUS on the handset before using the readings for
SCP path-resistance qualification. [TI BQ25970 datasheet](https://www.ti.com/lit/ds/symlink/bq25970.pdf)

For wired path isolation, the stock DT selects the NCP3902. The stock
normal-charge snapshot reports GPIO170 (`CHGSW_EN`) and GPIO264
(`CHGSW_FLAG_N`) both low. EMUI 9 and HarmonyOS 4
`ncp3902_chsw_set_wired_channel()` drive GPIO170 high to cut the normal
path and low to restore it. The source hashes are
`06beca609fa51c3df8b8c4e1ed3f2fe3283819b873a9184210ce7d75772605a4`
and `74577527a0c421aa6f83d0177f799046b5db80f21d7406029d5064a8db76f208`.
GPIO170 is PL061 bank 21 line 2 at `0xe8a20000`, with the live DT gate at
`0xfff35000 + 0x10`, bit 21, and GPIO mux at `0xff37e028`. GPIO264 uses
the separate reverse-channel operation.

Candidate `1ec86e9b205c8eeebf65715037a84228838fe98f` adds the one-shot
`lya_usb2_glue.scp_isolation_probe` for a verified 5 V DCP attachment.
It checks Hi6523 input isolation, BQ25970 and RT9748 inhibit, and a low
reverse-path signal before pulsing the NCP3902 cutoff. It reads Hi6523
VBUS before, during and after the pulse, and restores GPIO170 even when
the cable detaches. Failed restore latches the source fault. Twelve host
cases cover the pulse, inhibit checks, detach and failed rollback.
Unified candidate `01ae6474b0decad63c7e6bc38e5cf18f3af449af` measures
BQ25970 VAC before, during and after the same cutoff and logs its errors
separately from Hi6523. Nineteen host cases cover the paired readings,
inhibit, ADC failures, detach and failed rollback.
The installed handset boot `ff0ee701-68cf-44cf-8cf1-43e0d82ea477`
completed Android startup with PC USB at 4.783 V and a 470 mA SDP input
limit. Both direct-charge stages read disabled. RT1711H reported a stable
sink with no double-56 kΩ signature on the PC cable, and the BQ25970 ADC
timed out with the pump inhibited. Candidate
`82f4a6a1c15047bbb266b2d0e476afc06a002515` selects 13-bit mode for
the five one-shot channels and restores the previous ADC configuration.
The stock BQ25970 header confirms the rate field. The related BQ25968
lists 24 ms per conversion at the default rate and 6 ms in 13-bit mode,
which explains how five default conversions can exceed the 100 ms
timeout. Seven host cases passed including rate selection, timeout and
restoration. On its handset boot, the first PC USB conversion gave
BQ25970 VBUS 4.796 V, VAC 4.706 V and VBAT 3.745 V with the pump off.
Later requests timed out. The one-shot start clears the previous
completion, so the repeat-read fix checks for that clear after starting
a new conversion. Eight host calls covered the sticky completion,
fresh data, timeout and restoration. Verify repeats on the handset.
[TI BQ25968 timing and ADC status](https://www.ti.com/lit/ds/symlink/bq25968.pdf)

On boot `c925f060-7452-43db-ae01-6ec772207841` with kernel
`3be0c77730faac1b6fb35e981834e521c62da92b`, three successive BQ25970
PC USB conversions reported 4.804–4.807 V at VBUS, 4.715–4.717 V
at VAC and 0 mA IBUS with both direct stages inhibited. Hi6523
measured 4.766 V. The BQ25970 protection profile also matched readback.

Confirm on the handset that Hi6523 VBUS drops while BQ25970 VAC still
tracks the adapter. A sustained SCP trial needs a live measurement of
5 V with the normal path still isolated before it restores GPIO170.

Candidate `84605809014c9dfb02a20e57447b87b4c9abf90b` adds read-only SCP
adapter limits and output telemetry. The opt-in capability probe decodes
the voltage and current range at `0x92`–`0x95`, applies the adapter's
current derating from `0xa5`, and samples reported output voltage and
current. The SCP authentication trial uses SCP identification directly
and samples after releasing the authentication register bank. EMUI 9
`charger_protocol_scp.c`
(`cfddba72d09742f04bd959370c02b2dca57b77dc14a6ab9082a95cb4c462be72`)
and HarmonyOS 4 `adapter_protocol_scp.c`
(`b96113a36337c6912902dbe315efd5ea24da53ce0d1a9de193641ebddc15400f`)
agree on the base formats. The newer reference adds the optional current
extension at `0x9c` for limits at or above 6 A. Eighteen host cases cover
limit decoding, derating, incomplete telemetry and changing voltage
bytes. Compare the adapter output with the handset ADC before using it
to qualify path resistance under load.

Candidate `290d427241ea9f0573f93b5322182ea3a6d423c5` adds the BQ25970
`direct_charge_protection` control. An explicit `prepare` request programs
and verifies the first-trial profile with the charge pump disabled. Both
Huawei references provide the threshold encodings. The trial sets AC,
bus and battery OVP to 11 V, 10.5 V and 4.5 V, and bus and battery OCP to
2 A and 4 A. It enables the hardware trip fields and die protection,
uses the stock 675 kHz setting and the Huawei reference's 2 mΩ sense
configuration, and reports live fault status and watchdog configuration.
A failed or partial write needs a fresh matching register readback. Nine
host cases cover an active-pump refusal, preservation of adjacent fields,
write and readback failure, and retry. The stock EMUI 9 driver suppresses
the die ADC reading. Use the existing battery temperature guard and treat
the BQ25970 die hardware shutdown as independent protection. On the
paired-ADC build, `prepare` produced a matching hardware readback with
the pump disabled and fault status `0x00`. Pump enable and protection
under load still need qualification.
