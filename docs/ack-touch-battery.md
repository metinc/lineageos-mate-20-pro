# Touchscreen and battery bring-up

The next milestone is physical finger input under LineageOS and correct live
battery status. The verified Android 17 setup UI/USB baseline is V32. Neither
touch input nor real battery reporting is implemented in that baseline.

## Hardware evidence

[Reference inventory](../reports/lya-touch-battery-reference.json) records hashes
of the captured running Android 9 device tree/config, input capabilities,
chip-info output and battery calibration. Reproduce it with
`python3 scripts/inspect_lya_touch_battery.py`.

The actual touch project is `synaptics-LAYA171300-BOE-02 18 00 81`, on I2C7
address `0x70`. Both the controller and project DT select `ic_type=6`.
The newer Huawei source enum maps this to **S3706**, but V33's actual F01
identity query reports **S3718AR**, firmware ID **2889601**. The source enum
must therefore not be treated as the controller's authoritative product name.
The protocol selector
is 2. Supply requirements are LDO17 at 3.3 V and LDO29 at 1.85 V. Reset is GPIO15,
IRQ is GPIO212. The bus is DesignWare at `0xfdf0b000`, GIC SPI314.

Huawei TSKit protects transfers against remote processors with PCTRL hardware
lock **28**. Our existing `lya-usb-voltage-hwspin.c` provider already registers
all 64 LYA locks, so a second provider must not be introduced. HarmonyOS 4's
`vendor_hwspinlock.c` confirms the same master command 3, four-bit fields,
separate lock/unlock/status registers and 50 ns retry delay for these banks.

## Prepared transport adaptation

`scripts/ack_rmi_hwlock.py` adds an optional DT `hwlocks` reference to the pinned
upstream RMI4 I2C transport. It keeps `page_mutex` for local serialization and
uses the public raw hwspinlock API across page selection and transfers. IRQs
remain enabled while I2C sleeps. Lock wait is bounded to one second, instead of
Huawei's 100-second busy loop; failure propagates without touching the bus.
Hardware ownership is released on successful and failed transfers. Probe also
protects its initial page-select transaction. No property preserves the existing
unlocked behavior for other devices.

- `python3 scripts/test_ack_rmi_hwlock.py`: 48 ASan/UBSan cases exercise the
  actual patched transfer functions, including allocation failure, lock timeout,
  page-select failure, transfer failure and short reads. The test models I2C and
  lock operations; it does not model the panel firmware or prove event decoding.
- `python3 scripts/compile_ack_rmi_hwlock.py`: builds the complete patched ARM64
  translation unit against the retained ACK generated headers, with the pinned
  Clang/hardening flags. RMI declarations are enabled only for this isolated
  compile. No frozen V32 source/config/image is changed.

[Host tests](../reports/kernel-ack-rmi-hwlock-host.json) and
[ARM64 compile](../reports/kernel-ack-rmi-hwlock-compile.json) pass. Full kernel
integration, I2C clock/reset/pin setup, regulator/GPIO sequencing, controller
query, protocol-2 event compatibility and real finger testing remain pending.
This describes the initial transport-only checks; V33 integrates the resources
and reset sequence below and has now booted on the phone.

## V33 touch-enabled kernel

The opt-in `--touchscreen` preparation adds upstream DesignWare I2C, PL061 GPIO,
pinctrl-single, RMI4/F12 and evdev. `lya-touch-resources.c` supplies the measured
I2C7/GPIO1/GPIO26 gate bits and I2C7 reset bit, preserving unrelated registers.
Its I2C rate follows the existing PPLL0 CCF provider and inherited divider;
unsupported mux selection fails rather than reprogramming a shared parent.
The 320 MHz branch uses the measured hiword-mask gate. Clock leaves stay on
during this bring-up; runtime power gating is not implemented.

`lya-touch-power.c` shares the existing secure SPMI PMIC at SID9 without binding
a second SPMI device. Its regmap permits only LDO17/LDO29 control and voltage
registers. Both voltage tables match the actual firmware DT. The explicit touch
power property and fixed voltage constraints enable 3.3 V and 1.85 V supplies;
they stay on during this trial. At native boot, the provider reported raising
the inherited values from 2.5 V and 1.8 V respectively.

`ack_rmi_touch.py` additionally acquires the optional active-low reset GPIO.
Probe and resume protect the Huawei high/low/high reset pulse with the same
hardware lock, wait for startup, and invalidate the cached register page.
`test_ack_touch_hardware.py` tests 34 actual resource-function cases and 12
actual reset-function cases under ASan/UBSan, compares the full voltage tables,
builds a reference DT and compiles all three complete ARM64 translation units.
The packager checks the linked DT against that reference and still checks the
unchanged USB/UFS baseline independently.

The complete kernel built, passed all 22 established MMU/startup emulations and
booted with native root USB ADB, matching build ID and live DT, and taint zero.
F01 and F12 probes succeeded. `Synaptics S3718AR` is registered with direct-input
properties, multitouch capabilities and `event0` (13:64); this alone does not
prove finger reports. The native minimal `/dev` has no input node populated;
Android ueventd/input permissions must be checked in PID1's mount namespace.

[V33 device evidence](../reports/kernel-ack-keymint-test-v33-device.json) records
the active trial and actual native logs. Before Android handoff, the original
kernel and required ramdisk were fully read back with their expected hashes;
all non-target UFS partitions were kept read-only. Android handoff is requested
with the maintained bring-up profile and 2400-second return watchdog.

The user performed real swipes during boot animation and later tried the UI.
The recording contains complete down/move/up sequences with positions inside
the reported bounds. Android InputReader entered DIRECT mode on the active
1440x3120 viewport, with dispatch enabled. Android completed boot and a viewed
screenshot showed Google Welcome. The user subsequently reported a visible
TalkBack shortcut/settings menu and ignored or extremely delayed touches.
Accessibility's dump shows no enabled/bound services and no touch exploration:
TalkBack was not active. A controlled successful language-button action is
therefore **not** established. Reliable UI interaction remains an open requirement.

[Motion audit](../reports/kernel-ack-touch-motion-v33.json) checks the real event
file; its kernel contact count is not a count of intentional human gestures.
It also exposes packed-width values above the declared axis maximum. The
prepared opt-in F12 width correction has
[131,080 sanitized decoder cases](../reports/kernel-ack-rmi-f12-widths-host.json)
and an ARM64 compile; it preserves standard-format decoding and XY/pressure.
It is not part of the tested V33 image yet.

The next candidate explicitly enables `--touchscreen-packed-widths` alongside
`--touchscreen`. The preparer changes only the F12 decoder and its function-node
opt-in property. The packager checks the decoder against the pinned upstream
source plus the maintained patch. The hardware host check now compiles both DT
variants, rejects a mismatched variant, and verifies that their only tree
difference is this property. All four complete ARM64 objects compile with the
retained build selected by configuration hash, rather than a recycled Bazel
sandbox number. These are host checks, not a successful hardware UI test.

For the next UI trial, `apply_ack_android_bringup_profile.py` offers the explicit
`--touch-ui-test-profile` option. After boot/build identity checks, each action
also requires `/data` to be the RAM-backed ext4 device. It requests a 30-minute
screen timeout and stay-awake while powered, disables the unported Bluetooth
package, stops the Play Store, and sends a wake key. Google Play services remain
available for the setup wizard. Each remote action has a 45-second timeout;
partial results are recorded and cannot be reported as a completed profile.
These changes apply to the volatile diagnostic userdata only. In V34 the first
attempt preceded SettingsProvider publication. A separate UI-only retry then
set the screen timeout, but `svc power stayon` aborted because early adbd's
environment lacks BOOTCLASSPATH. The maintained profile now waits for a real
provider read and uses native `settings`/`cmd` clients. Retry02 verified every
action, including disabled Bluetooth, stopped Play Store and a wake key.
`--touch-ui-test-profile-only` rechecks root/boot/SDK/build ID without repeating
ART setup or AF_KEY. Original failures and revised controls remain recorded.
SetupWizard later overwrote the timeout with121000ms; the PowerManager dump
still confirms Awake and `mStayOn=true`, with global stay-on setting7.

V34 is now built and packaged as
`artifacts/kernel-ack-keymint-test-6804afcf75d2/kernel.img`, SHA256
`6804afcf75d2e1778c62911abe609fe4f8fad40651d242dc3d444b42fef283fd`,
build ID `116078333dfdebe0947c4c8e2d40fe8f98bb06c5`. All 22 established MMU
emulations and the linked checkpoint, boot-map and identity-map checks passed.
The decoder, variant-specific DT and sanitized width test are also required by
the packager. Build inputs and host controls are frozen under
`work/kernel-ack-6.18/keymint-test-v34-device/`. V34 has now been flashed and
its live root USB, build ID and entire DT verified. The controller again reports
S3718AR / firmware 2889601. The reference kernel and ramdisk were fully read
back before Android handoff at uptime398; the 2400-second watchdog armed at
uptime527. Android root USB/build ID and event0 capabilities are verified. The
lighter observer retains one log stream, a real getevent stream and small
30-second state samples. Its initial observer-only taint-path typo was corrected
with the old control snapshot and the revision retained separately. The UI
profile applied early ART/DRM/Perfetto changes and passed AF_KEY; at the early
capture it was waiting for ActivityManager before the optional UI-test actions.
The user performed two slow swipes while the display was black. The immutable
event snapshot contains544 SYN frames and three kernel contact sequences, with
complete releases and in-range coordinates. Maximum width is now4 versus the
declared15; the previous out-of-range packed-width issue is absent in these
samples. SurfaceFlinger took over before the bootanimation surface was created;
no successful visible UI action is established by these early gestures.
The subsequent physical camera image shows the Lineage bootanimation, confirming
the reported black phase did not persist through this part of the boot.
Reliable setup UI interaction remains pending:
[active V34 trial](../reports/kernel-ack-keymint-test-v34-device.json).

The user subsequently tapped **Vision settings** with a real finger. The
matching input contact and SetupWizard-to-Settings intent are recorded; the user
reported about5s before the transition, followed by a black app surface with the
battery icon. Settings PID6409 then hit the75s bind-application startup deadline.
ANR snapshots show class initialization and framework/app loading, rather than
a demonstrated stuck touchscreen IRQ. This establishes a real UI action but
does not establish acceptable responsiveness.

At uptime1811, the verified source-supported DeviceConfig flag
`activity_manager/enable_wait_for_finish_attach_application=false` switched new
app attachments to the existing older AOSP ordering. Current bound processes
still retained their earlier timers. The new `--legacy-app-attach` profile
option makes this explicit and opt-in for subsequent trials. It changes startup
ordering only inside RAM userdata; it does not prove performance is fixed.
Settings was reopened through a native activity command, then displayed after
92s; physical camera and the user's observation agree.

The user then physically opened **Display size & text** and reported about10s
with a black intermediate surface. The camera confirms the resulting page.
[Captured frame timings](../reports/kernel-ack-settings-frame-latency-v34.json)
show106/109 janky frames, median1150ms and90th percentile2700ms. The reported
high-input-latency counter is zero, but frame input IDs are absent; this is not
an end-to-end dispatch latency measurement. Both main-thread/frame scheduling
and render/buffer completion waits are visible. A bounded screencap attempt
timed out; the camera supplies the actual visual evidence. Animations were
disabled in RAM userdata at uptime2737 for a further warm back-navigation test.
The user then physically tapped Back and reported about3s to return to
Accessibility, with no black intermediate image. This is another verified real
UI action and a useful improvement, but it compares a different navigation and
does not prove a controlled speedup or acceptable performance. The maintained
explicit UI-test profile now disables these animations too. The final immutable
event recording contains11 kernel contact sequences /824 SYN frames; these are
not a count of requested or intentional gestures.

The trial additionally records EBUSY/EINVAL compositor commits around screen
off/on, slow app verification, and startup ANRs including Settings and Google
services. These are additional UI/graphics investigation leads, not proof of
one specific root cause. A bounded ADB wake loop was used; no synthetic touch
was injected. Background quieting was attempted after the test connection had
gone away and was not applied. The watchdog returned to rooted Android 9;
both reference partition hashes were checked again, with real battery readings.
V33 remains a successful real-controller/motion bring-up with unresolved UI
reliability, not a completed touchscreen milestone.

## Battery requirements

The reference uses Hi6421V700, as confirmed by the running config, with the
`hisi_coul_core` algorithm behind the Android-facing battery supply. Its
calibration differs from defaults and is recorded in the reference report.
At capture, Android reported 100% while internal `real_soc` was 95%; directly
substituting this internal value would change the reported capacity semantics.

Use the official HarmonyOS 4 `pmic6xxx_coul.c`, `pmic6421v700_coul.h` and
`coul_core.c` as the primary newer comparison, selecting the V700 branches.
Port live ADC/counter conversion, calibration and the charge-state/SOC logic;
do not treat saved SOC or a reference-boot percentage as live ACK telemetry.
Battery temperature must come from the battery measurement path, rather than
silently substituting PMIC die temperature. Translate vendor mAh/mV properties
to standard power_supply units. The AOSP Health HAL must then report these
values through Android, verified against the live kernel supply and displayed
UI. That implementation and device evidence are still outstanding.

The prepared read-only `lya-coul-observe.c` driver exposes diagnostic samples
without registering a power_supply or inventing a capacity. Its register
addresses are checked against the official HarmonyOS 4 Kirin980 PMIC header.
Its conversions match the actual Huawei V700 functions in 30,000 host cases;
25 read tests cover stable/torn snapshots, retries and SPMI failures. All other
three-byte register addresses are rejected. The driver was first compiled
against V33's actual ACK headers; its later V35 device test is recorded below.
The separate checks remain [host evidence](../reports/kernel-ack-coul-observer-host.json).

The fixed `lya-coul-nv-read.S` helper has now read only battery items 316
HICOUL, 317 BATCALI and 392 HWCOUL through the reference kernel's `/dev/nve0`.
Its only NV operation is NV_READ, the descriptor is opened read-only, and UID,
argument, boot and executable-hash checks were applied. No full NV partition
or unrelated item was captured. All four calibration coefficients match the
independent sysfs capture. `limit_fcc` is **3,858,962 uAh**, not that many mAh;
the learned temperature/FCC arrays contain zeros and must not be treated as
an actual learned curve. [Selected battery NV data](../reports/lya-battery-nv-reference.json)
and the offline `inspect_lya_battery_nv.py` parser preserve the units and layout.

`ack_coul_hardware.py` now prepares an opt-in `--battery-observer` kernel
extension using the actual NV/sysfs calibration and the live DT's 2mOhm sense
resistor. It independently checks the raw captured records, all four matched
coefficients and reference hashes. The host DT test compares the complete
frozen V34 base before/after the extension, rejects eight missing-property
variants, and compiles the observer against the real ACK headers. The packager
checks the actual linked node, Kconfig, probe symbol, maintained source/header
and both Coul host reports before accepting the extra DT node.

V35 has been built and passed all22 MMU emulations plus the linked startup and
mapping checks. Its image is
`artifacts/kernel-ack-keymint-test-16fb87ba6e85/kernel.img`, SHA256
`16fb87ba6e85527f109b4c228da8901882179b023aba97ddfa6a7ef3b9075c93`,
build ID `290a34deea484b21892a8589250625635699dd8d`. Its231 frozen inputs are in
`work/kernel-ack-6.18/keymint-test-v35-device/`. V35 has now been flashed and
its actual root USB, build ID and complete live DT verified. The Coul probe
deferred until its existing secure-SPMI supplier bound, then succeeded. The
reference kernel was restored and both full kernel/ramdisk readbacks passed
before any Coul sample read.

Six read-only samples succeeded, with voltage4326378..4326460uV and instantaneous
outward current22..1017uA. Both raw charge counters advanced; the kernel stayed
untainted. The reference DT explicitly places the primary PMIC on slave_id9.
Immediately before this test, reference Android reported4367584uV and185mA
through its sign-inverted FIFO-average current property. Different boot loads,
measurement timing and current averaging prevent treating these as simultaneous
precision comparisons. Saved SOC register228 is backup state and is not
published as a live capacity. See [V35 device evidence](../reports/kernel-ack-keymint-test-v35-device.json).

The fixed, argument-gated recovery reboot helper returned to rooted Android9.
Both full reference partition hashes passed again; the reference reports100%
and32C. V34 and V35 therefore have verified return paths. Neither implements a
live Android-facing capacity/status supply yet.

The [ADC reference audit](../reports/lya-battery-adc-reference.json) confirms
battery channel10, the official request/reply fields and actual reference
mailboxes16/0. The newer `HISI_ACPU_LPM3_MBX_4` send symbol is explicitly the
legacy MBX16 alias. The existing USB voltage provider owns the entire IPC block,
so battery temperature needs a shared transport/provider rather than another
raw mapping. No ADC request has been issued from ACK. The NTC table,
compensation, charging state and live SOC algorithm remain required work.

`lya-battery-ntc.h` additionally prepares the actual default battery ADC-to-
millidegree interpolation from the newer Huawei source. Its30 physical table
points match the older reference, and the actual DT has no NTC override.
[Host checks](../reports/kernel-ack-battery-ntc-host.json) exhaust all4096 ADC
codes:3655 valid values match the actual newer converter, while441 out-of-range
codes plus two invalid integer inputs return errors. A missing/disconnected
measurement is not replaced with25C. This header is not part of V35 and has no
live mailbox or current-compensation implementation yet.

## Opt-in shared battery ADC transport

`--battery-temperature` now requires `--battery-observer` and adds the fixed
channel10 HKADC request under the existing USB voltage/IPC owner's mutex.
`ack_battery_adc.py` applies an explicit overlay; the maintained USB/CFC
enable/disable, health and I/O functions remain byte-for-byte unchanged. The
temperature consumer uses a device link and public API, with no second MMIO
mapping. Both provider and consumer require matching DT opt-ins. The packager
checks and removes just those flags/link before comparing the entire remaining
DT to the already verified Coul/touch/USB/UFS base.

`lya-battery-adc-core.h` operates only on mailbox16, mailbox0 and the existing
IPC unlock register. It neither changes PMCTRL/voltage votes nor exposes an
arbitrary channel/address request. Busy pre-existing channels are left alone.
Only a reply with the right LPM3/AP ownership, ADC header and channel is cleared
and acknowledged; unexpected messages retain their data and IRQ. A request
that times out after send leaves a sticky uncertain state: no new request may
consume its unsequenced late reply as a fresh measurement. Probe sends nothing.

[Host checks](../reports/kernel-ack-battery-adc-host.json) exercise45 scenarios
including foreign ownership, RX races, timeouts, manual/automatic ACK and
unlock after failure. All393216 channel/status/sample decoder combinations
are checked with ASan/UBSan. Three invalid DT variants are rejected, and both
complete patched ARM64 objects compile. Wire identifiers are independently
compared with the pinned official-source/actual-reference audit. The NTC path
returns a diagnostic raw ADC plus millidegrees, rejecting invalid samples;
current compensation, SOC and Android Health reporting remain unimplemented.

V36 built successfully and passed all22 MMU emulations plus the linked startup
and mapping checks. Its image is
`artifacts/kernel-ack-keymint-test-29561b7c7ea8/kernel.img`, SHA256
`29561b7c7ea81321783bc44d1b09a8e439cd41e208c725cbe5ac51170737c59e`,
build ID `a403d4a79943e576420d50b35219dd7e79fbd31a`. Its238 inputs are frozen in
`work/kernel-ack-6.18/keymint-test-v36-device/`. The actual root USB, build ID,
whole live DT and zero taint were verified. Both full reference partitions were
read back after restoring the fallback kernel, before the first ADC request.

All five real battery ADC requests succeeded in the same boot. The first three
returned raw1376 /27532mC; later reads before and after a1MiB USB roundtrip
returned raw1367 /27795mC. The roundtrip matched every byte and SHA256 in both
directions; Coul voltage/current/counters remained readable and taint stayed0.
The original first-read shell script ended with status1 because its final grep
found no ADC/NTC/unhandled-IRQ errors; each measurement's own return code was0.
The original command and output are preserved, without replacing that history.

These samples are real battery-channel NTC readings, not PMIC die temperature
or a fixed25C fallback. Reference Android reported26C before and29C after this
different-load boot interval; this brackets the samples but is not a simultaneous
precision calibration. Current-dependent temperature compensation, live SOC,
charger state and Android Health integration are still outstanding.
[V36 device evidence](../reports/kernel-ack-keymint-test-v36-device.json) records
the successful measurement/USB test and the verified return to rooted Android9,
with both full partition hashes, battery100% and29C.

## Charge integration anchor preparation after V36

The maintained observer now adds the read-only `charge_anchor` attribute:
saved OCV and signed deci-Celsius temperature, gauge flags/OCV level, both
40-bit charge counters and their 32-bit timers. It rechecks the saved anchor
after sampling the individually stable registers and rejects changed anchors.
The counters/timers are sequential reads, not a simultaneous hardware latch.
No gauge reset, calibration write or saved-state update is performed.

Conversions preserve the newer official V700 division order: convert each
counter separately with the measured sense resistance/current gain, integrate
the current offset using each timer, then subtract charge-in from charge-out.
The saved 16-bit OCV has a separate format from the instantaneous 24-bit ADC;
its top bit inhibits FCC learning and is masked before conversion. Invalid
voltage/calibration and arithmetic overflow return errors without a fabricated
value. These data do not yet establish a live percentage or charger status.

`test_ack_coul_charge.py` compares196608 OCV cases,30000 counter cases and
30000 net-charge cases against the actual pinned Huawei conversion code.
Another18 cases exercise the actual sysfs function, including every read-error
position and each changed anchor field. ASan/UBSan pass; the extended observer
and its ADC variant compile as complete ARM64 objects. The full baseline DT
comparison and existing ADC/USB tests pass. The packager requires the new
charge proof. V36 evidence remains evidence for the frozen V36 sources only;
the new extension is tested in V37 below.

The user's P30 schematic is a local reference. Its hash and findings are recorded in
[huawei-p30-pmic-schematic-reference.json](../reports/huawei-p30-pmic-schematic-reference.json).
PDF page14/sheet12 shows the Hi6421V700 digital pins; PDF page17/sheet15
shows a2mOhm shunt between SRP/SRN and HKADC10 for battery temperature.
These agree with independently captured LYA DT values. This is a comparison
reference from another board, not a register manual or proof of LYA wiring.

V37 image `artifacts/kernel-ack-keymint-test-a049fc0b30ec/kernel.img`, SHA256
`a049fc0b30ec7974010f050e74e8f7941a852907a8bd1c43ae3fddeced80bb9a`,
build ID `a9b107716fc024c4fd2161e0645734a3297c0a29`, passed the full build,
all22 MMU cases and linked-code/map checks. Its239 inputs are frozen under
`work/kernel-ack-6.18/keymint-test-v37-device/`. Native USB root, build ID,
whole live DT and taint0 were verified. The reference kernel was restored and
both full partition hashes read back before reading the new attribute.

Five real samples kept a stable saved OCV raw21888 /4331984uV, saved OCV
temperature260deciC, flags43 and level0. Both charge counters and timers
advanced; converted net discharge advanced98 to100uAh over20.24seconds.
Each converted value was also rechecked offline from captured raw values.
This demonstrates live counter observation, not calibrated capacity accuracy
or a complete SOC model. ADC temperature advanced26277 to26364mC while
instantaneous voltage remained about4.332V and USB remained available.
No Android17 handoff was performed in this native-only test. See
[V37 device evidence](../reports/kernel-ack-keymint-test-v37-device.json).
The fixed reboot helper returned to rooted Android9, completed boot, and both
full partition hashes matched. Reference battery reporting was100%, Full,26C.

## Battery model lookup and reference selection

[Model audit](../reports/lya-battery-model-reference.json) compares all four
actual LYA DT profiles. Only YA reproduces the nominal FCC values in all three
captured reference observations:4075mAh at23C,4073mAh at25C and4073mAh at26C.
YT/CT predict4093,4091,4091mAh; CS predicts4097,4099,4099mAh. This identifies
the matching reference curve, not a successful battery-authentication IC/type
read. In particular, the DT's default index1 selects YT and must not be treated
as proof of the active model. The reference Battery_Checker driver currently
has no bound device exposing its `batt_type` attribute.

A fresh fixed-reader capture of records316/317/392 under reference boot
`f05508bb-235c-4d92-810f-0536366ce066` still gives52 hundredths of a cycle and
the same four calibration coefficients. Its learned limit FCC is now3892410uAh,
compared with3858962uAh in the initial capture. The reference gauge changes this
value; a permanent hard-coded copy of the first NV limit is inappropriate.
The learned temperature/FCC arrays remain zero and are not used as a curve.
The original captures/reports remain intact; the new384-byte capture is under
`work/touch-battery-port/model/` with a separate hash and capture record.

`import_lya_battery_lookup.py` reproducibly imports only pure lookup functions
from the pinned official HarmonyOS4 `coul_private_interface.c`. The maintained
`lya-battery-lookup.h` adds explicit validation and private names. Missing or
malformed models and invalid measurements return errors without changing the
output; they do not take the vendor's historical invalid-input100% fallback.
Current-temperature/age FCC lookup is separate from the saved-OCV-temperature
lookup. Remaining charge preserves Huawei's divide-before-multiply rounding
and subtracts calibrated net discharge, using64-bit overflow checks.

`test_ack_battery_lookup.py` passes1260728 OCV cases,5040 FCC cases,1344
remaining-charge cases and42 invalid-input/overflow cases with ASan/UBSan.
Comparisons use the actual pinned Huawei `interpolate_pc`, `calculate_fcc_uah`
and `calc_rm_chg_uah` functions, not another handwritten model. All three public
APIs also compile to ARM64 against the real retained ACK headers/config.
[Host evidence](../reports/kernel-ack-battery-lookup-host.json) is not a phone
SOC or Android battery verification: this header is not integrated into V37.

Next integration must account for unusable charge/load compensation, learned
full/termination limits and the charger state. The actual DT has
`soc_at_term=97`, `current_full_enable=0` and `low_temp_opt_enable=0`.
Its normal shutdown threshold2900mV is distinct from the newer source's default
UUC zero-capacity voltage3200mV; that model threshold falls to2800mV at-10C,
with temperature interpolation between-10C and5C. Neither voltage is a direct
conversion to displayed percentage. Power-supply/Health publication and a
real Android battery UI check remain required.

## Fixed Hi6523 charger observations

[Reference audit](../reports/lya-hi6523-reference.json) records the actual
`hi6523_charger` binding at reference I2C6/address0x6b, controller0xfdf0a000.
Five newer official `schargerV300` source files and the Kirin980 register
header were selected from the hash-verified HarmonyOS4 archive. The source
accepts chip IDs1/2/3 from register0x04, reads STATUS0/STATUS1 at0x06/0x07,
and interprets STATUS0[7] as buck-good, [5:4]==3 as charge-done and
STATUS1[1]==0 as watchdog fault.

The reference kernel has both `CONFIG_HISI_DEBUG_FS` and `CONFIG_I2C_CHARDEV`
disabled. Its `reg_value` sysfs show function therefore returns a literal zero
instead of a chip read. No reference debug-selector writes or raw I2C reads
were attempted; neither fake zeros nor adapter enumeration prove chip status.

`lya-hi6523-observe.c` only accepts pointer/read transactions for register0x04
(one byte) and0x06 (two bytes). It rejects unsupported chip IDs, short transfers,
I/O errors and status pairs that do not stabilize within three attempts.
No charger register value, interrupt, calibration or watchdog is written.
The RO `sample` attribute exposes raw bytes and decoded observations, not a
final Android charging/plug classification. All65536 status combinations match
the actual newer Huawei state functions and register unions.283 sample cases,
1024 rejected request shapes and five transfer-result cases pass ASan/UBSan;
the complete ARM64 driver compiles. See
[host evidence](../reports/kernel-ack-hi6523-host.json).

`--charger-observer` requires `--touchscreen`. The overlay extends the existing
resource provider with I2C6 clock index3/reset index1, using the same verified
PPLL0/divider, gate bit30 and reset bit19. It adds only the measured GPIO246/247
mux/pad pairs, SPI225 controller and fixed charger child. Touch I2C7 retains
gate bit31/reset bit14. There is no second CRG owner or PLL/divider retuning.
The59 resource cases rerun the34-case resource suite and add25 I2C6 cases;
the invalid reset-index check moves from1 to2 because index1 is now I2C6.
All other DT
nodes/properties match frozen V37, eight broken DT variants are rejected, and
both full resource/charger ARM64 objects compile. The package gate checks those
proofs and source hashes. See
[resource evidence](../reports/kernel-ack-charger-hardware-host.json).

V38 image `artifacts/kernel-ack-keymint-test-18b4ab1c3336/kernel.img`, SHA256
`18b4ab1c3336c2b14a1d529e5aa40d36b8e59236939e5fb748486bbf1623bb4c`,
build ID `32821412253f13a9eb0458d313dff5783724dc0d`, passed the build, all22
MMU cases and linked-code/map checks. Its248 inputs are frozen under
`work/kernel-ack-6.18/keymint-test-v38-device/`. Native root USB, build ID,
whole live DT and taint0 were verified in boot
`26e99606-b3d3-4dc5-9edb-05b06d9a2cdd`. I2C6 probed successfully, identified
Hi6523 chip ID2 and exposed `/sys/bus/i2c/devices/1-006b/sample`.
Touch I2C7 also probed and registered Synaptics S3718AR/fw2889601; this is not
another physical finger/UI verification.

After restoring and reading back both full reference partitions, five real
charger/Coul/ADC samples succeeded. STATUS0 remained0x80 and STATUS1 remained
0x03: buck-good, phase0, no charge-done flag, no watchdog fault or OTG.
The counters/timers advanced and NTC temperature rose25722 to25839mC.
A1MiB USB roundtrip matched every byte and SHA256 in both directions; the
post-transfer charger read succeeded and NTC was25985mC, with taint still0.
These are sequential coexistence checks, not a stress test of concurrent
clock/voltage transitions or a cable-unplug test. The raw phase0 observation
does not by itself mean the battery is discharging or determine whether it is
full. SOC and external-supply policy must be combined with these observations.

The fixed reboot helper returned to rooted Android9; boot completion and both
full kernel/ramdisk hashes matched. The reference battery reported100%, Full
and26C. No Android17 handoff was performed; load compensation, the final SOC/
charging-state model and power_supply/Android Health integration remain open.
See [V38 device evidence](../reports/kernel-ack-keymint-test-v38-device.json).

The current product's `android.hardware.health-service.example` uses the normal
AOSP `Health`/`BatteryMonitor` sysfs implementation in the local Android tree.
Its name alone does not imply fixed simulated battery readings. A complete,
correctly labeled Linux `power_supply` can therefore feed the existing service;
actual discovery, units, SELinux access and BatteryService/UI values still need
verification after that driver integration.

## V39 measured power-supply integration

The opt-in `--battery-power-supply --battery-state-report PATH` now connects
the existing Coul/NTC and Hi6523 owners to Linux `lya-battery` and `lya-usb`
power supplies. It requires temperature and charger support; it does not create
another SPMI, IPC or I2C owner. A fresh, read-only reference NV capture pins
calibration, learned full charge and cycle count. The selected YA profile
provides OCV/FCC, aging and temperature/SOC-dependent resistance tables.

The load model ports the newer Huawei unusable-charge calculation, ten-sample
current history, low-temperature cutoff interpolation, termination adjustment
and actual LYA NTC current compensation. Its sanitized source-oracle tests cover
32724 resistance,1944 cutoff,720 update,14400 capacity,99360 temperature,
1372 extreme and160 invalid cases. Online impedance learning remains at the
source default ratio100/deltaRC0; learned NV state is a pinned build input,
not persistent learning performed by ACK.

The power-supply consumer refreshes every20 seconds, rejects a missing OCV
anchor, inconsistent anchor/counter resets and failed measurements, and expires
samples after60 seconds. It publishes microvolts, microamps, microamp-hours and
deci-Celsius. Current is positive into the battery for Android Health; the raw
Coul discharge sign is inverted at the property boundary. Missing measurements
return an error instead of an invented percentage. Sequence numbers distinguish
actual worker updates from repeated cached reads.

The provider tests cover30 Coul and5 charger API cases. The full three ARM64
translation units compile;25 property and138 refresh/poll cases pass, and ten
malformed consumer DT variants are rejected. The complete DT outside the new
consumer is unchanged. Package checks validate the final patched translation
units as well as the model, provider and consumer test inputs. These are host
checks; live power-supply discovery, Android Health/BatteryService/UI values,
charge/discharge transitions and physical touch regression are still pending.

The V39 native device test now verifies power-supply publication. Image
`134a54ad4ba907c7378a77fa65b0fcb3fc6db63ab5da0552b26fde83377fdbc6`,
build ID `4f5b14a5bd4112d140cd2912f2a6e44bedf336aa`, passes the full build,
22 MMU cases and linked-map checks;272 inputs are frozen in the trial directory.
Root USB, actual build ID, complete live DT and taint0 pass. The battery consumer
binds after the existing Coul and Hi6523 providers without a second hardware
owner. Three worker updates (sequences2/3/4) match every checked power-supply
property: capacity100%, voltage about4.332V, temperature24.8/24.9/25.0C,
learned full3893431uAh, USB online, Full and Good. Counters and temperatures
change across samples; this is not a fixed capacity substituted for a failed
measurement. A discharge or cable transition is still required to validate
tracking away from full charge.

The first host-side device verifier had a shifted numeric status mapping;
the kernel's actual `Full` string was correct. It was fixed against the actual
ACK header before collecting the three passing samples. Unexercised failure/
cold health constants were subsequently corrected too, and the host fixture
now checks all its status/health constants against the real ACK header.
The exact earlier verifier and evidence are preserved in the trial directory.

The reference kernel and ramdisk were fully restored/read back before returning
to Android9. Reference boot `e8acd826-ee2d-4c9b-8447-195cdb75780d` verifies boot
completion, root and both complete partition hashes; its battery reports100%,
Full and26C. V39 did not hand over to Android17 or repeat physical touch.
See [V39 device evidence](../reports/kernel-ack-keymint-test-v39-device.json).

The real class path resolves to
`/sys/devices/platform/battery-power/power_supply/lya-battery`. A vendor
`genfs_contexts` entry now labels both supply subtrees `sysfs_batteryinfo`,
using the standard Health HAL read rules without adding an allow rule.
The matching policy build passes with neverallows enabled, including an exact
check of the generated consumer genfs label. VendorV11
`4e4ac2d25de58fe6cd6655f994eaa3acdd925e89fa4cbd20665123f72225c08b`
is assembled and linked against the actual frozen systemV3 policy. Runtime
SELinux access and Android Health/BatteryService/UI evidence are not
established by V39; they require the next paired kernel/vendor trial.

V40 (`9a84f53d8bcc3cd17c5be3437cc3eb00527c0905f6399ab9a7be14ed0f135b70`,
build ID `aaf0c6ccde62178b2cc6808667cc1822f4715f67`) passes the full build,
all22 MMU cases, root USB/live DT/build ID and three native battery worker
updates. Its Android handoff was stopped before PID1 by a staging error:
moving the uploaded VendorV11 file from `/data/local/tmp` retained Huawei file
encryption. ACK could stat it but opening it for loop1 failed with fscrypt
context error-34. The image byte hash alone did not detect this.

After the verified reference return, the actual Huawei
`FS_IOC_GET_ENCRYPTION_POLICY` read returns a policy for that vendor inode,
and `ENODATA` for the existing system image. A fresh file created by `cat`
inside `/data/unencrypted/lya-ack` has the exact same VendorV11 bytes and returns
`ENODATA`. It was installed by rename within that directory and rechecked.
Legacy `GETFLAGS` and BusyBox `lsattr` did not expose this encryption state;
they are not a valid encryption gate on this reference kernel. See
[staging evidence](../reports/kernel-ack-vendor-v11-staging.json).

Huawei updated learned full charge from3893431 to4029786uAh and cycles from52
to53 hundredths after this reference return. The flash preflight now rereads
the three fixed NV records using the pinned read-only helper and rejects
changed model inputs before pushing/writing a kernel. The actual stale V40
candidate was rejected by this guard with no device report/write created.
V41 uses the newly captured values; its runtime checks follow below. V40 reference boot
`8ad661a7-9d5f-4414-91b1-a6859ec4f71b` has verified Android9 boot completion,
root and both complete reference partition hashes.

V41 image `91819abed66cf43f94ffe490f82362100b7c9ae76edac3418b39d66f6d464fc3`,
build ID `c0178db2face0b20808e77481a7c662edf7e90d7`, passes all22 MMU cases,
linked-code/map checks and the new live-NV flash gate. Its272 inputs are frozen.
Boot `fe4fb425-de7d-4d5e-b3a9-2e7945779a22` verifies native root USB, complete
live DT/build ID and three independently updated battery frames with full
charge4029786uAh. Reference kernel/ramdisk restoration and full readback pass
before Android handoff. The corrected vendor image opens as read-only loop1;
all mounted handoff control hashes pass.

Android17 USB ADB and SELinux Enforcing now run in the same verified boot.
Both supply subtrees resolve to `sysfs_batteryinfo`; `ro.boot.fake_battery` is
empty. The actual `hal_health_default` service reads the hardware successfully.
Its `getHealthInfo` values match a simultaneous kernel sample: level100%,
voltage4333mV (from4333166uV), temperature278 deciC, current-310uA,
average-180uA, full4029786uAh, design4200000uAh, USB online, present, FULL and
GOOD. The different Linux/Android enum numbers are correctly translated via
their sysfs strings. This is real Health-HAL evidence, not just service
registration. Unsupported charge-time/state/policy and battery-history fields
remain explicitly unsupported/default rather than hardware claims.

BatteryService subsequently matches the real kernel readings too: level100,
voltage4332mV, temperature292 deciC, full/charge counter4029786uAh, design4200000uAh,
USB powered, present, FULL and GOOD. Its updates are not stopped or overridden.

The user tapped `Skip` on the visible `Connect to mobile network` page. The
actual input stream records a complete physical contact at boot time2410.933
to2411.215 seconds, with valid coordinates and pressure. The following camera
capture shows `Hi there` and a green full battery icon; the user independently
confirms that icon and reports the UI remains very slow. Percentage digits were
not visually verified;100 is verified through the real kernel, Health and
BatteryService. No exact end-to-end touch latency is claimed.

### Performance diagnosis after V41

The slow system has several established bring-up restrictions. The actual
V41 image has `CONFIG_SMP=y`/eight configured CPUs but `maxcpus=1`, and its live
boot activates exactly one processor. Boot MIDR0x411fd050 identifies a small
Cortex-A55. `CONFIG_CPU_FREQ` and `CONFIG_THERMAL` are disabled, and the draft
CPU DT deliberately omits OPP/cpufreq tables. Therefore actual ACK CPU MHz and
firmware throttling remain unknown; the1.92MHz architectural timer is not a
CPU-clock measurement. The running reference Android9 has CPUs0-7 online and
three schedutil/cpufreq-dt policies, with maximum frequencies1.805/1.920/2.600GHz.

The UFS driver explicitly forces PWM Gear1 and rejects HS power modes. Two
V41 snapshots show113590272 bytes read in115.58 seconds:0.937MiB/s. Zygote and
later SystemServer wait in `folio_wait_bit_common`, directly supporting a
cold-load/boot I/O bottleneck. Available memory was about2.8GiB in that sample;
immediate RAM exhaustion is not supported by those measurements.

SurfaceFlinger actually reports ANGLE on SwiftShader/LLVM16. The Mali GPU is
not rendering the UI: CPU software rendering competes with Android on that
single A55. The older V34 Settings trace has109 frames,106 janky, median1150ms
and p902700ms; those are V34 metrics, not new V41 timings or an isolated
measurement of how much each bottleneck contributes.

Observed boot time also includes our diagnostic workflow: the native kernel
waits for explicit Android release, requested at uptime398.57 in V41. Its
additional handoff checks finish around526.63. Each trial then recreates1GiB
RAM userdata, repeating compressed-APEX extraction and initial app setup.
It does not behave like a normal persistent second boot. Guest/host elapsed
time from74 status samples has median ratio0.999934, excluding a gross constant
timer-scale error as the explanation. Audio-effect HAL restarts and background
ANRs add separate load. The display console is explicitly stopped on first
DRM presentation, so persistent console/DRM contention was not established.

Priority work is functional secondary-core startup and CPU-clock/DVFS support,
UFS HS mode for cold loads, and ultimately Mali rendering for sustained UI
performance. No new flashing, stress benchmark or governor change was needed
for these findings. See
[performance evidence](../reports/kernel-ack-performance-diagnosis-v41.json).

The first performance candidate V42 is prepared with `--boot-cpus 2` and
`--fast-handoff`. The latter omits the duplicated per-file graphics hash pass
from both mount preparation and the supervisor; whole system/vendor images are
still checked at flash preflight. The reference-return watchdog and the existing
read-only mount/partition handling remain in this candidate. V42's kernel build
completed successfully. Neither SMP hardware operation, the shortened handoff, CPU
frequency control nor UFS HS mode has been verified in this candidate yet.

V42 was subsequently packaged with three quick linked-image checks; the repeated
22-case MMU emulation was explicitly omitted. It booted on the phone with root
USB and the expected build ID. Linux requested CPU1 through PSCI, waited five
seconds, and reported `CPU1: failed to come online` / unknown state0; only CPU0
is online while CPUs0-7 are present. The successful request return is inferred
from reaching the timeout branch in `__cpu_up`; it does not prove that CPU1
executed its entry point. The reference kernel's secondary-start code flushes
`secondary_data` before CPU_ON, unlike ACK, but this difference is not yet
established as the cause. Early entry, HHEE/MMU and coherency require further
investigation. V42 has not been handed to Android; no SMP, DVFS or UFS-HS
performance improvement is claimed. The reference kernel and ramdisk were
restored and Android9 boot `cc073f31-4801-4f91-9a4e-c21f6ba354ea` verified.
For UFS-HS, the device's reference DT requests HS Gear3 and Rate B; Huawei's
newer `hufs_cap_complet` maps those flags to the matching FAST mode and rate.
These describe the intended reference configuration, not yet a negotiated ACK
link or a port of the necessary PHY initialization.

V43 isolates the shared ARM64 secondary entry from diagnostics intended for
the primary CPU. In particular, secondary CPUs had no established stack at
the MMU diagnostic call. With this change, the phone boots with CPUs 0 and 1
online (`smp: Brought up 1 node, 2 CPUs`); V42 brought up only CPU0. This is
a hardware observation, not yet a measurement of Android responsiveness.
Later sysfs attempts to online CPUs 2 through 7 each timed out, leaving 0-1
online. These attempts happened after boot with `maxcpus=2`, so they do not
establish whether the same CPUs can start during initial boot. CPU frequency
control and UFS HS are unchanged. The shortened Android handoff also remains
untested. The explicit three short image checks ran; the historical 22-case
MMU suite was not repeated for this trial.

V44 starts all eight cores during initial boot: the actual phone reports
`online=0-7` and `smp: Brought up 1 node, 8 CPUs`, with kernel taint 0.
This avoids the separately observed late-hotplug timeouts. The reference
kernel and ramdisk were restored and checked before requesting the Android
handoff; Android-level responsiveness and hotplug are not implied by the
native bring-up result. In fast-handoff mode the host mount preparation now
omits the duplicate partition hashes after that same-boot restore verification.
A subsequent build will omit the same duplicate hashes in the supervisor;
V44 itself still contains them.

With V44 in Android, a read of the reference-DT hardware-vote result register
`0xfff312dc` produced `0x68286490`. Huawei's newer `hw_vote.c` interprets
its byte fields with the live DT ratio 16 MHz: little 1600, middle 1664 and
big 2304 MHz. These are hardware vote results, not independently measured
CPU clocks; the ACK kernel still has no CPUfreq driver or thermal policy.

For UFS HS, the newer Huawei `merge_kirin980_defconfig` selects
`CONFIG_SCSI_UFS_CANCER=y`; `ufs-cancer.c` contains the relevant pre-power
change configuration. Other SoC variants are not interchangeable evidence.
The ACK controller is still limited to PWM G1 pending the applicable PHY and
power-transition port and a real device test.

V45 opts into the Huawei Kirin980 HS pre-power-change timings and ACK UFS
negotiation, using the reference device's broken-FASTAUTO setting: FAST,
HS Gear3, Rate B, up to two lanes. The live device exposed `HS_GEAR3`,
`FAST_MODE`, two lanes and `HS_RATE_B`. A single buffered 24 MiB sequential
read of `/dev/sdd40` took 0.093 s (toybox reported 258 MB/s), compared with
roughly 0.94 MiB/s in the earlier PWM observation. This is a short buffered
read, not a sustained performance benchmark. Android 17 booted with CPUs 0-7
and UFS HS active, reaching `sys.boot_completed=1` by uptime 261.93 s after
handoff at 183.04 s; a camera showed Vision Settings. V44 PWM had not
completed after more than 15 minutes, though the two trials did not use an
identical bring-up schedule. The reference kernel was restored before the
handoff, and the existing return watchdog remains active. UFS fault recovery,
runtime PM and CPUfreq/thermal are not established by this success. The
V45 boot's unconditional PWM startup log was misleading; source has since been
corrected to report that HS was requested, while the live sysfs values above
are the negotiated result.

The early UI profile found DeviceConfig already false while ActivityManager
still reported its default true. Its retry now recreates that property and
waits within the existing45-second bound for the actual consumer readback.
All UI-profile actions then pass, including legacy app attachment, animations
off and screen-on settings. SetupWizard later overwrote the screen timeout;
the diagnostic timeout was reapplied in RAM userdata.

The user explicitly accepted this touch/battery milestone and waived the
additional USB unplug/replug and discharge tests. Those tests were cancelled,
not marked passed; their recorder and the host test observers were stopped.
The established2400-second reference-return watchdog remains active. The
prototype remains slow and uses volatile RAM userdata. Optional wakeup-statistic
reads have SELinux denials, and the AOSP audio effect HAL/background app ANRs
remain separate limitations. See
[V41 evidence](../reports/kernel-ack-keymint-test-v41-device.json).
