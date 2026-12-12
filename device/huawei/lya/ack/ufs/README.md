# Kirin980 UFS initialisation draft

## Direct read diagnostic

Build `lya-ufs-direct-read-test.c` with
`scripts/build_ack_ufs_direct_read_test.py`. It reads a fixed 64-KiB sample
from read-only `sdd40` using `O_DIRECT` and a 4096-byte-aligned buffer, then
prints its CRC32. Check that checksum against the preserved reference image.
Toybox `dd iflag=direct` uses an ordinary `malloc` buffer and can fail with
`EINVAL` depending on allocation alignment; that alone is not a UFS failure.
[Device evidence](../../../../../reports/ack-ufs-direct-read-test-device.json)
verifies matching samples before and after an aborted PM attempt, without
claiming successful suspend or persistent-data integrity from that sample.

## HCE and power-notification errors (integrated in the prepared UFS checkout)

ACK's `ufshcd_hba_execute_hce()`, the broken-HCE branch of
`ufshcd_hba_enable()` and `ufshcd_change_power_mode()` discard variant
notification errors. A failed Kirin SoC reset or reference-clock operation
therefore cannot reliably stop these core sequences just by returning an error.

`0003-hce-power-error-opt-in.patch`, applied after the pre-link draft, adds
`UFSHCD_QUIRK_VOPS_ERRORS_FATAL` at bit 30. An opted-in host returns a failed
PRE notification before starting HCE, issuing DME reset/enable, or changing
power mode. It also returns failed POST notifications. Other hosts retain
their previous behavior. A POST error can leave the controller enabled or a
power transition already completed; the owning variant must recover that
state. The patch does not claim atomic hardware rollback or replace the
existing pre-link opt-in at bit 29.

`python3 scripts/test_ack_ufs_vops_errors.py` applies both patches to temporary
copies and compiles the actual original/patched core function bodies against
host stubs. Its 1,207 cases check both HCE paths, retries, PRE/POST failures,
DME failures, legacy call traces, and a failure on the second HCE attempt.
`python3 scripts/compile_ack_ufs_vops_errors.py` separately compiles the full
original/patched `ufshcd.c` translation units for ARM64 with real generated GKI
headers. These are object builds, not a full kernel link or hardware tests.

The historical `63ba4fdc1777…` device-tree-lifetime image is unchanged.
The UFS preparation script now deterministically applies both core patches to
pristine pinned files in an external temporary directory, then installs the
results in `ufs-kernel`. The full resource kernel links with that correction.
The pristine common source and the last device-tested DRM image stay intact.
No platform variant invokes the new code yet; this is not a phone test.

`lya-ufs-host-ack.[ch]` adds the cold-boot lifecycle for the normal HCE
startup used by Huawei (the quirk mapping was corrected after the first trial). The future variant must exclusively own and power its
mappings, supply and lifecycle lock before calling it. Init refuses an active
inherited HCI, running transfer/task lists, nonempty doorbells or software
requests before invoking the SoC reset/clock sequence. It requires the fatal-pre-link and fatal-vops quirks, rejects ACK broken-HCE,
and rejects the quirk that silently bypasses real UIC commands.

After SoC init, the core's PRE notification advances the state without
repeating SoC reset: the captured Huawei `ufs_kirin_pre_hce_notify()` performs
no register writes. POST requires matching PRE, idle lists and UIC readiness
after the normal HCE enable sequence. An invalid transition or partial failure latches
the host/SoC fault; it cannot recover by replaying the init sequence. EH,
suspend/resume and failed-core-command cleanup still need variant integration.
Stage-specific errors and successful SoC/HCE boundaries are logged.

`python3 scripts/test_ack_ufs_host.py` runs the actual helper against HCI/API
stubs (100 cases). `python3 scripts/verify_ack_ufs_host.py` verifies its linked
symbols, source manifest, the exact tested core-patch bytes and build output.
The prepared kernel has no UFS controller node and no SCSI storage access.
Next prerequisites are binding the shared PMIC/supply lifecycle described
below, controller resource acquisition, IRQ/DMA and variant callbacks. In particular, the
read-only resource PMIC driver must not simply be bypassed with independent
uncoordinated register writes.

## Shared supply resource stage (November 11)

`lya_ufs_resources` is a separate diagnostic image built from the isolated
`ufs-kernel` checkout. Its new SID9 SPMI driver, `lya-ufs-pmic-adopt.c`, adopts
the boot-enabled LDO15 (2.95 V) and LDO23 (3.2 V) together. Both DT constraints
and both live enable/voltage selectors must match before either regulator is
registered. Its uncached regmap allows reads only at 0x24, 0x67, 0x2a and 0x6d;
it provides no PMIC write operations. LDO23 retains the existing USB consumer.
This profile contains no UFS controller node and performs no storage I/O.

The dedicated resource profile passed a full Kleaf build, the actual-driver
host tests (`scripts/test_ack_ufs_supply_adoption.py`) and all 22 early MMU
emulation cases. `scripts/prepare_ack_ufs_resources.py` checks source provenance,
the exact DT delta, unchanged USB initramfs and stock image packaging.
The [preparation report](../../../../../reports/kernel-ack-ufs-resources-preparation.json)
pins the resulting image; these checks do not prove hardware operation.

The first candidate (`fe82435ddb03…`) was written and fully read back on the
authorized phone; the recovery ramdisk hash remained unchanged. It reached
the diagnostic userspace with authenticated root USB-ADB. LDO15 and LDO23
reported enabled, 2.95 V and 3.2 V respectively. Reading LDO23's sysfs `name`
caused an Oops: its inherited DT `regulator-name` value had changed from
`6c646f323300` to `cccccccccccc`, the freed-init-memory poison pattern.
`setup_arch()` selects the embedded `.dtb.init.rodata` blob, but previously
called `unflatten_device_tree()` without copying its property backing.
This is a shared DT lifetime bug, not evidence of incorrect PMIC voltage.
The
[device report](../../../../../reports/kernel-ack-ufs-resources-device.json)
records the successful supply/USB observations and the failed name read.

`0002-copy-built-in-device-tree.patch` now selects Linux's existing
`unflatten_and_copy_device_tree()` for the built-in LYA boot path. The
firmware DT and ACPI paths retain their previous behavior. The isolated
checkout preparer applies this correction without editing the previous USB
checkout or pristine ACK source. `scripts/test_ack_builtin_dt_lifetime.py`
extracts the actual setup branch and upstream copy helpers; it reproduces the
old init-poison failure and checks that copied backing survives. This remains
a host model. The corrected image `63ba4fdc1777…` has now passed the phone
retest: runtime GNU build ID `67a0667a1f3cf7aa36c136f0a49407563ffaa0ce`
matches its ELF, the full raw DT matches the embedded blob after init-memory
release, and all 230 original live OF properties remain byte-identical under
128 MiB RAM-only allocation pressure. Both regulators have the expected names,
enabled state and voltages; USB stays configured, with kernel taint zero and
no Oops. `scripts/verify_ack_ufs_resources_device.py` performs these checks and
records the [device evidence](../../../../../reports/kernel-ack-ufs-resources-dt-fix-device.json).
This fixes the reproduced lifetime bug; UFS storage and Android graphics are
still unimplemented in this profile.

The read-only collector `scripts/collect_ack_ufs_clocks.py` also captures six
known safe configuration/status registers twice in that same boot. It uses
Toybox's documented `devmem ADDR 4` read form without a DATA argument. The
stable UFS mux/divider is `0x107`: PPLL0 divided by eight, with gate bit 14
set in both latch and status. PPLL0 derives to 1,659,999,998 Hz from its actual
registers; the UFS branch derives to 207,499,999 Hz. This supports the captured
~207.5 MHz framework state, but is not an electrical measurement or a CCF
ownership implementation. The [clock evidence](../../../../../reports/kernel-ack-ufs-live-clocks.json)
keeps those limitations explicit.

The sections below describe earlier helper stages. The compile-only target
and this resource target are distinct; neither registers a UFS host variant.

`lya-ufs-sequence.c` expresses the internal-MPHY branch of the Huawei
Kirin980 `ufs-cancer.c:ufs_soc_init` sequence through injected operations.
The captured reference DT does not set `ufs-kirin-use-hisi-mphy-tc`. The
source-derived PMIC registers are 0x43 (clock enable) and 0x2e3 (frequency
selector); 0x2e3 comes from the Kirin980 `pmic_interface.h` definition.

The helpers now have separate ACK MMIO/regmap, VCC and reset adapters, but
there is still no platform driver, clock/supply resource acquisition or UFS
DT node. The adapters require resources owned and powered by a future variant.
The isolated compile target below builds them without device registration. The callback for VCC cycling must implement the
conditional Huawei manufacturer/retry/power-state logic. Callback failures
stop the sequence immediately but do **not** undo earlier operations. A real
backend must define cleanup, ownership, context and reset/error semantics
before hardware execution. The callback interface assumes that `update`
performs the specified read-modify-write and returns any applicable error.

The idle-sleep vote after this sequence, M-PHY firmware/setup, HCE and link
callbacks, DMA/IOMMU, UFS core and SCSI block support are separate work. The
initial ACK image has not accessed storage. Do not infer that reading blocks
is safe solely from this isolated test.

Host test and release-toolchain cross compile, from the project root:

```sh
cc -std=c11 -Wall -Wextra -Werror -fsanitize=undefined \
  -o /tmp/lya-ufs-sequence-test \
  device/huawei/lya/ack/ufs/lya-ufs-sequence-test.c \
  device/huawei/lya/ack/ufs/lya-ufs-sequence.c
/tmp/lya-ufs-sequence-test
work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang \
  --target=aarch64-linux-gnu -ffreestanding -fno-builtin \
  -Wall -Wextra -Werror -c device/huawei/lya/ack/ufs/lya-ufs-sequence.c \
  -o work/kernel-ack-6.18/ufs-port/lya-ufs-sequence.arm64.o
```

Tests inject a failure at each callback, check that no later callback executes,
check PMIC ordering and exercise the final status-bit delay. They do not verify
individual MMIO semantics or electrical timing on the phone.

## M-PHY firmware upload building block

`lya-ufs-mphy-fw.c` manages the captured internal-PHY upload sequence via
callbacks. `wait_sram_ready` must enforce a bounded timeout. `begin_transfer`
must obtain or validate exclusive ownership, restoring any partial work
before it returns an error. Once begin succeeds, `end_transfer` must release
any transport state owned by this layer even on a partial upload. The loader always calls it and only calls `mark_loaded` after all words
and cleanup succeed. If the upload and cleanup both fail, the upload error is
returned; the backend must separately log a cleanup failure. Partial firmware
writes cannot be undone by this helper and require controller recovery.

The original 4.9 code logs a readiness timeout yet continues, and sets the
loaded bit even when the upload fails. This draft intentionally stops on
readiness failure and leaves the loaded bit unset after an error. Hardware
compatibility of that change remains untested.

`python3 scripts/extract_ack_ufs_mphy_firmware.py` extracts the 6,144 reviewed
16-bit words from the pinned local Huawei source to ignored `work/` as
little-endian bytes. A future backend must convert those bytes into aligned
native unsigned-short words and must not treat the byte stream as an arbitrary
host-endian array. The expected SHA-256 is
`b9d5dfcde013fc1a63f0cf6594bdffa3347c0cbdef0d7cb4517307baf63d9b9e`.
No firmware file or unreviewed binary is injected into an image.

```sh
cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
  -o /tmp/lya-ufs-mphy-fw-test \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-fw-test.c \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-fw.c
ASAN_OPTIONS=detect_leaks=0 /tmp/lya-ufs-mphy-fw-test
```

The host test verifies all 6,144 addresses and synthetic word values, failure
at readiness/begin/mid-upload/end/mark, interrupt-cleanup invocation, and
address overflow. The actual Huawei words are verified by extraction, not
sent to a simulated UIC controller. ACK's normal DME helpers and Huawei's
polling path have different lock/interrupt contracts; an ACK backend is still
needed and must not recursively acquire the UIC mutex.

## M-PHY CR-port DME commands and ACK link error draft

`lya-ufs-mphy-dme.c` implements Huawei's five DME SET commands per firmware
word, stopping at the first failing command. The caller must own serialization
across the entire five-command transaction. The injected `set` callback receives
an unshifted attribute and must send it with selector zero (e.g. ACK's
`UIC_ARG_MIB` encoding), a verified timeout and correct error handling. Positive
UIC result codes are normalized to `-EREMOTEIO`; negative errors are preserved.
The separate ACK adapter below now uses the normal core UIC sender. In
particular, ordinary `ufshcd_dme_set()` takes `uic_cmd_mutex` internally; it
cannot be called with the mutex already held by the upload callback.

The ACK 6.18 `ufshcd_link_startup()` ignores the return from a variant's
`PRE_CHANGE` callback, so simply returning an upload error there does not stop
DME link startup. `0001-pre-link-error-opt-in.patch` is a **draft**, not in the
kernel patch series: it adds an opt-in host quirk that propagates that error.
Existing hosts keep their old behaviour unless they explicitly opt in. The
patch passes `git apply --check` on the pinned ACK checkout; it has not been
compiled, functionally tested in the kernel, or exercised on a device. Error
recovery after a partly applied sequence and the exact integration point need
review before enabling the quirk.

The host test combines both components and the extracted Huawei word stream,
checking all 30,720 commands and injected DME errors. It does not emulate a UFS
controller:

```sh
python3 scripts/extract_ack_ufs_mphy_firmware.py
cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
  -o /tmp/lya-ufs-mphy-dme-test \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-dme-test.c \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-dme.c \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-fw.c
ASAN_OPTIONS=detect_leaks=0 /tmp/lya-ufs-mphy-dme-test \
  work/kernel-ack-6.18/ufs-port/firmware-le16.bin
```


## ACK transport adapter, not integrated into an image

`lya-ufs-mphy-ack.c` now implements the callbacks with the actual ACK types:
normal `ufshcd_send_uic_cmd`, checked MIB encoding, bounded SRAM wait, and
loaded-bit readback. It does not mask interrupts or acquire `uic_cmd_mutex`;
the ACK sender owns that state. ACK's IRQ handlers acknowledge all observed
status bits, so simply masking UIC completion would not protect a private
poller against an interrupt caused by another bit.

The owning variant must hold its lifecycle lock and exclude error recovery,
runtime suspend and all other CR-port users throughout the call. An unlocked
lifecycle mutex, active link, outstanding request, active UIC command or the
ACK skip-UIC quirk rejects upload. Those instantaneous state checks are not
a substitute for lifecycle serialization. This adapter does not create that
owner, map resources, enable the controller or register a driver. The variant
must supply powered mappings and the reviewed firmware words. The adapter
rejects a pre-existing loaded flag; SoC setup must clear it before uploading.
The 120-second upload budget is checked before each command; an in-flight
command can additionally consume ACK's own command timeout. Recovery from
partial uploads remains a caller obligation.

`python3 scripts/compile_ack_ufs_adapter.py` compiles the adapter and its two
helpers against real generated headers from the pinned GKI baseline. This is
direct ARM64 **object compilation**, not a linked Kbuild/Kleaf kernel or proof
of compatibility with the USB diagnostic configuration. Inputs, outputs and
commands are saved in `reports/kernel-ack-ufs-adapter-compile.json`. Existing
portable tests continue to exercise upload sequencing and DME error handling;
the adapter's MMIO, timing and lifecycle behaviour remain untested on hardware.

## Complete isolated Kbuild/Kleaf compile target

The separate `ufs-kernel` checkout overlays the exact reviewed USB sources and
initramfs on the pinned ACK. It then adds a compile-only Kconfig option and
links the nine UFS helper objects with UFS core/platform and SCSI disk support.
The pre-link error opt-in patch is included, but no variant selects its quirk.
The embedded DT is byte-identical to the reviewed USB profile: it has no UFS
node and no UFS device registration is provided. The new image is not packaged
for flashing. It has not run on the phone or passed the early-layout suite.
LTO may remove unused helper code; a successful full link does not mean the
helpers execute.

```sh
python3 scripts/prepare_ack_ufs_kernel.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya/ufs:lya_ufs_compile --jobs=12 --make_jobs=12 \
  > ufs-port/kernel-build.log 2>&1
cd ../..
python3 scripts/verify_ack_ufs_compile.py
python3 scripts/test_ack_ufs_pre_link.py
```

The full build passed on November 11. The two `lya_ack_pre_begin` section
mismatch warnings are retained in the build report and also occur in the
older USB build logs. The verification checks embedded vs. build configuration,
DT identity, all prepared-source hashes and parent input hashes. The actual
original/patched link-startup functions pass 15 host cases with hardware stubs:
legacy behaviour is preserved without opt-in, and opt-in failures do not issue
DME link-startup or make the host operational.

Next work remains a real UFS variant with powered resource/clock/PMIC ownership,
reset/recovery, full M-PHY pre-/post-link setup and a device-tree node. The
initial SoC sequence and firmware adapter must not be wired into normal probe
until those contracts are implemented together.


## SoC register adapter and device reset

`lya-ufs-soc-ack.c` supplies whitelisted SYSCTRL MMIO, shared-SCTRL regmap,
PMIC regmap and delay callbacks. `lya-ufs-reset.c` adds the conditional VCC
policy and internal-MPHY device-reset sequence. These are compiled into the
isolated target but remain unregistered and unexecuted on the phone.

A source mismatch was found in `ufs_kirin_vcc_power_on_off`: the two
`hisi_pmic_reg_write(value ..., reg_offset)` calls invert the declaration and
implementation's `(addr, val)` parameters. The new callback API explicitly
addresses LDO15 register 0x24 and preserves its other bits. This implements the
apparent intended operation, not byte-for-byte legacy call behaviour. It is
not evidence that the source bug is present or reached in Huawei's shipped
binary. A caller must supply the correct PMIC regmap/SID and exclusive supply
ownership; the adapter does not guess either.

The policy follows the vendor manufacturer and retry thresholds. It rejects
an already-off rail and malformed read values. Once an off write is attempted,
it waits the captured minimum off/on interval and attempts to restore the
original byte even when the write reports failure;
primary and restore errors remain separately available. A restore error leaves
the physical rail state unknown. Device reset stops before deassertion after
an earlier error. A failure during reset deassertion or the final wait also
leaves an uncertain state, rather than proving reset is still asserted.

The SoC context latches failures. Later initialization is rejected while
faulted. A successful device reset retains a pre-existing SoC fault, because
it cannot repair a partially applied shared-clock or SoC sequence. Full SoC
recovery and lifecycle/resource ownership remain future variant obligations.
The lifecycle mutex alone does not establish those obligations or exclude
other owners of the shared clock registers. MMIO accessors also do not turn
bus faults into ordinary callback error codes.

`python3 scripts/test_ack_ufs_reset.py` exercises 128 initial control bytes,
24 policy combinations, six VCC failure positions, reset failures and the
actual SoC adapter using a kernel-API/register shim. Those tests prove software
ordering, fault latching and register bounds, not electrical reset/rail timing.
The latest full kernel build includes all nine objects and retains the two
previously documented early-console section warnings.


## Shared SID9 PMIC aperture and captured timing

The saved reference node `/spmi@FFF24000/pmic@0` has `slave_id = 9`.
The Huawei driver selects that property, not the node's unit-address. UFS
therefore uses physical SID9, like USB. `inspect_ack_ufs_resources.py` resolves
that chain and eight clock nodes from the saved FDT. Alternative mux parents
are topology only, not live selector measurements.

The USB map ends at 0x6d and cannot access UFS clock selector 0x2e3.
`lya-ufs-pmic-ack.c` provides a separately named uncached regmap on an
already-owned SID9 SPMI device. It reads only 0x24/0x43/0x67/0x2e3 and writes
only 0x24/0x43/0x2e3. In particular LDO15's voltage selector 0x67 is read-only.
Map creation itself performs no register reads/writes. It does not create or
bind an SPMI child, enable the controller write gate, own the supply, or solve
cross-driver lifecycle serialization. Those remain variant integration work.

The captured LDO15 `hisilicon,hisi-off-on-delay-us` is 20,000, while the old
UFS function waits 16,000 microseconds. The new helper uses at least 20,000,
also after a reported off-write failure because that write may have reached
the device. If the delay callback itself fails, it skips restoration rather
than re-enable the rail before the minimum interval is guaranteed. The result
records `hold_error`, `restore_attempted` and `restore_error`. The caller must
handle an uncertain rail state; success is still only callback success, not
an electrical measurement. Kernel delay callbacks sleep for at least the
requested interval.

The tests now include the actual PMIC-map factory and its complete address
aperture under the kernel-API shim. The complete kernel target builds nine
helper objects. The subsequent authorized `adb reboot recovery` restored Magisk 27/root
through the existing patched recovery ramdisk without flashing. Android boot,
SELinux and both partition hashes are verified. Fresh privileged framework,
config and FDT captures match all eleven selected UFS/PMIC/clock nodes. A
normal reboot can still select Android without Magisk; this was a recovery
boot restoration, not a change to the bootloader's default boot selection.


## Internal-MPHY setup connected to ACK

`lya-ufs-mphy-setup.c` now includes the complete internal-PHY setup function
and amplitude/glitch workaround from the captured Cancer path. It handles
optional RX override, RHOLD selection, CR-port calibration changes, firmware
upload, post-upload timing, PHY re-enable, Hibern8 wait and amplitude settings.
It does not implement the outer `ufs_kirin_link_startup_pre_change` or
`post_change` functions, clock ownership or a complete UFS variant.

`lya_mphy_ack_setup()` connects that sequence to normal ACK DME GET/SET,
CR read/write, the existing firmware uploader and a two-lane Hibern8 check.
The CR reader validates each returned byte, preserves the output on failure,
and stops at the first command error. The Hibern8 poll has a one-second
loop deadline, plus the duration of any in-flight core command. The outer
command budget is 180 seconds; the nested uploader also has its own 120-second
budget. These checks occur before commands and are not a hard cancellation
mechanism for a command already executing in the ACK core.

The variant must supply reviewed options and read RHOLD from powered SCTRL
0x8 bit22. The saved DT selects the internal PHY and neither RX override flag;
it does not supply RHOLD. Both APIs still require exclusive lifecycle/CR-port
ownership. Errors do not roll back partial setup: the variant must latch the
failure and perform validated recovery before retry. A bad PHY-disable readback
is treated as `-EPROTO` instead of the vendor source's warning-and-continue.

`python3 scripts/test_ack_ufs_mphy_setup.py` executes the actual two Huawei
function bodies and the new sequence against recording I/O stubs. All success
traces match for 8 option combinations and 16 calibration codes (128 cases),
and 588 callback failure positions stop immediately. Firmware upload and
Hibern8 hardware are stubs in that comparison; firmware word upload has its
separate 30,720-command test. A standalone CR-read test additionally checks
byte assembly, malformed data, command errors and unchanged output on failure:

```sh
cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
  -Idevice/huawei/lya/ack/ufs -o /tmp/lya-mphy-read-test \
  device/huawei/lya/ack/ufs/tests/mphy-read-test.c \
  device/huawei/lya/ack/ufs/lya-ufs-mphy-dme.c
ASAN_OPTIONS=detect_leaks=0 /tmp/lya-mphy-read-test
```

The complete isolated kernel builds eight helper objects. The two known early
console section warnings remain recorded. No UFS device node or platform
variant has been enabled and no storage access has run under ACK.


## Pre-/post-link and device reference-clock adapter

`lya-ufs-link-ack.c` now ports the internal-PHY outer pre/post-link operations:
AHIT timer disable, LCC/timing/extension settings, supported TX equalizer
selection, post-link flow thresholds, gate-bypass removal, optional AH8 power
bits and symbol counters. It shares the SoC fault latch. Callback errors stop
the stage and forbid another pre-link attempt until full recovery. Unexpected
Mk2-extension readback is fatal instead of merely warning in the vendor code.

The separate `refclk` stage mirrors the vendor's post-identification callback:
read maximum RX gear, and for gear4-capable devices switch PMIC clock selection
through enable/selector/enable writes and a 2 ms wait. It is **not** blindly
called by the new post-link function. The future variant must place it at the
correct post-device-identification/pre-power-change phase, serialize it against
I/O and provide the correct PMIC ownership. An error midway can leave the clock
off or changed and latches a fault; this helper does not restore clock state.

ACK can repeat pre-link setup. The upload callback now reads back PHY disable
before any reload; only a confirmed disabled PHY permits clearing an already
set SRAM-loaded flag. Readback verifies the flag cleared before uploading.
This preserves SRAM-ready and unrelated bits, but is still untested on actual
hardware. The standalone upload API continues rejecting a pre-existing loaded
flag. Lifecycle exclusion and reset after any partial failure remain mandatory.

`python3 scripts/test_ack_ufs_link.py` runs the actual original and ported
pre/post/refclk function bodies with recording stubs. Forty-eight successful
traces match across equalizer, bypass, AH8 and gear combinations. Eighteen
callback failures latch the fault and prevent a later start. Additional tests
execute the actual reload callback for repeated success, non-disabled PHY,
failed DME read and an uncleared loaded flag. The test does not execute real
M-PHY or UFS commands. The kernel-API validation helper is stubbed in this
comparison; kernel object compilation verifies its actual types only.

The isolated full kernel build now includes nine helper objects. There is still
no registered Kirin980 UFS variant or UFS DT node. Clock/regulator acquisition,
probe and recovery orchestration are the next integration work.


## Exclusive UFS VCC and shared PMIC control

The joint provider now has an additional, explicitly opted-in compatible,
`hisilicon,hi6421v700-lya-usb-ufs-active`, requiring
`hisilicon,enable-ufs-power-control`. The existing adoption compatible stays
read-only. Both modes validate the same boot-enabled 2.95-V LDO15 and 3.2-V
LDO23 before registration. Probe adds no explicit PMIC writes. The active
regmap is named `lya-usb-ufs-active`, uncached, and writable only at 0x24,
0x43 and 0x2e3. LDO23 and both voltage selectors remain read-only.

Only LDO15 gains enable/disable operations: validate its captured selector14,
update control bit0 through the joint regmap, then verify readback. Other
control bits, including ECO, are preserved. Its descriptor records the source
120-us enable time and 20-ms off/on delay. No alternative voltage is selected.
The provider regmap serializes Linux RMW users; it does not claim exclusion
against firmware or another processor.

`lya-ufs-vcc-ack.c` executes the existing conditional vendor reset policy using
an exclusively acquired regulator handle. The pinned core's
`regulator_hardware_enable()` rejects nonexclusive handles or providers
without both enable/disable callbacks. It deliberately leaves logical enable
counts unchanged during the pulse; the helper itself waits 20 ms before
re-enabling and 200 us after a successful restore. Errors may be partial;
the existing result structure records restoration attempts and failures, and
the SoC fault remains latched. A failed off write still receives the full
minimum off interval before a restore attempt. No force-disable is used.

The old independent UFS regmap is removed. `lya_ufs_pmic_map()` now waits for
a bound SID9 supplier and borrows its named active map. The future platform
variant must pin/link that supplier before lookup and for the whole lifetime.
The SoC adapter no longer permits raw reads/writes of VCC control0x24; its
VCC reset goes through the regulator helper. Its remaining PMIC writes are
the source UFS reference-clock sequence at 0x43/0x2e3.

The future variant must use `devm_regulator_get_exclusive()` for its own
VCC supply identifier. Do not also give the UFS core an ordinary `vcc-supply`
consumer of the same rail: its earlier normal acquisition would prevent the
exclusive request. LDO15 keeps its always-on logical constraint while the
exclusive hardware API performs the controlled reset. All consumers and
cold-boot HCI/link/DMA exclusion still belong in the platform variant.

The actual joint provider, VCC helper, common reset policy and exact pinned
`regulator_hardware_enable()` body pass 139 supply-cycle cases against local
regmap/registration stubs. These include all 128 enabled control-byte patterns,
failed writes after actuation, readback failure, rejected shared ownership and
restore failure. The SoC/reset and host tests also pass, twelve adapter objects
compile, and the full resource kernel links with the regulator cycle present.
`python3 scripts/verify_ack_ufs_power.py` verifies source/test provenance,
linked symbols and the unchanged read-only resource DT.

Neither the active PMIC compatible nor its opt-in property nor the SPMI
write-enable property is present in the prepared resource DT. No phone test,
voltage measurement, actual regulator-core reference counting, supplier link,
IRQ/DMA or UFS I/O is proved by these host checks. Platform/IRQ/DMA integration
and real link bring-up remain the next step.


## Exclusive acquisition error correction

While connecting the platform resources, the pinned regulator core exposed a
concrete acquisition bug: `_regulator_get_common(..., EXCLUSIVE_GET)` treats
an error from `_regulator_is_enabled()` like an off supply. It returns an
exclusive handle with enable_count0 and resets rdev->use_count to0. A caller
expecting the validated boot-enabled rail could consequently attempt an
unbalanced logical disable during adoption or error cleanup.

`0004-regulator-exclusive-status-error.patch` propagates the original negative
status and destroys the just-created consumer, debug/device links and module/
device references. It preserves the pre-existing provider use count and frees
the exclusive flag, so retry can succeed. Legitimate on/off acquisition and
normal/optional requests keep their behavior. This does not fix concurrent
firmware changes or make the platform resource lifecycle complete.

`test_ack_regulator_exclusive.py` executes the complete original and patched
acquisition functions with local framework stubs: 138 combinations cover
on/off/error status, three acquisition modes, previous use counts, parent
supply, retries and existing unrelated failure paths. The old behavior is
reproduced explicitly, including its false off state after a failed read.
`compile_ack_regulator_exclusive.py` compiles both entire core translation
units as built-in ARM64 objects using the real generated pinned GKI headers.
The device resource kernel also builds/links with the patched core; exact
source/test bytes and linked acquisition are verified by
`verify_ack_regulator_exclusive.py`. The two known early section warnings
persist. No image from this correction has been flashed.

Platform integration still needs the actual native probe/callback binding,
exact resource/IRQ/DMA validation, and controller quiescence before the clock
pulse. Cleanup must balance the logical enable count inherited by an exclusive
get of an enabled regulator before put; because LDO15 is verified always-on,
a normal `regulator_disable()` balances that logical vote without switching
off its hardware. Successful/failing SoC reset and failed DMA-stop cleanup
need separate handling. An unconfirmed HCI stop cannot be followed by freeing
DMA buffers or releasing the supporting clocks. Kernel-framework stub tests
alone do not demonstrate that ownership lifecycle on the phone.


## Native platform variant and combined image

`lya-ufs-platform.c` registers `huawei,lya-kirin980-ufs` as a real UFS platform
variant. Its probe validates the HCI/SYSCTRL windows, GIC SPI278, shared CCF
parent/subsystem outputs, active SID9 provider and the exact LDO15 supply
phandle. It links/pins the supplier before borrowing the joint regmap and
acquires VCC exclusively under a distinct `lya-vcc` supply name. Standard UFS
`vcc-supply`, OPP and frequency-table properties are rejected in this initial
profile, so the core does not separately own these resources.

The variant reserves the existing parent before stopping the inherited HCI,
then invokes the checked SoC init. HCE, reset and pre/post-link callbacks call
the reviewed helpers under the shared lifecycle mutex. M-PHY words are generated
from the existing pinned firmware source into a manifest-tracked header:
6144 words, LE16 hash `b9d5dfcde013fc1a63f0cf6594bdffa3347c0cbdef0d7cb4517307baf63d9b9e`.
The image verifier checks the actual linked array against those bytes.
During initial pre-link, no UFS WLUN may exist: the pinned core's EH stops
without hardware recovery before that WLUN is created. Later recovery is
rejected and latches the SoC fault; it is not a working EH implementation.

The common UFS core owns its IRQ handler, coherent descriptor allocation and
streaming mappings; the variant requests a 32-bit DMA mask. The captured DT
does not declare DMA coherence or an IOMMU, so no such property is invented.
First link negotiation is restricted to PWM G1 with runtime PM, clock gating,
scaling and auto-Hibern8 disabled. HS G3 and complete recovery/PM still need
implementation and hardware validation.

Exit and failed-probe unwind stop HCI and synchronize its IRQ before releasing
clock references. A stuck HCE bit deliberately panics before the core can
free DMA memory; this is containment for the experimental image, not graceful
recovery. The extra CCF dependencies of a poisoned clock provider remain held.
The always-on VCC logical vote is balanced before put. If adoption status is
uncertain or its logical disable fails, the exclusive handle is retained until
reboot instead of risking an unbalanced put. This exceptional reference leak is
intentional prototype containment and must be replaced by full recovery later.

The compile-only target links/registers this driver without a matching DT node.
`lya_ufs_native` instead combines its enabled native controller and active PMIC
with the existing retained DRM/USB profile. Its only semantic DT changes from
the physically verified DRM image are the extended clock compatible, explicit
SPMI write gate, active PMIC mode/opt-in and the UFS node. Phandle renumbering
is checked by resolving references to paths. The existing authenticated RAM
initramfs is byte-identical and has no automounter; first block tests only read.

`test_ack_ufs_platform.py` executes seven actual callback bodies in 47 modeled
cases, including partial init, clock accounting, callback ordering, refusal of
EH-era PHY upload, the stuck-stop panic boundary, and VCC cleanup retention.
It does not execute the real probe or IRQ/DMA/framework bookkeeping. Full Kleaf
builds pass; the combined image passes all 22 early MMU/boot cases and is packed
by `prepare_ack_ufs_native_test.py`. Physical UFS/IRQ/DMA behavior remains
unproven until the device trial.


## First device trial: quirk semantics corrected

The first native image `24e28d2e2222…` actually booted with root USB, live
build-ID/raw-DT matches and taint0. Its SoC init and initial device-reset
callbacks returned success. The UFS probe then failed at DME_RESET with HCE
and HCS both zero, before PHY firmware transfer. It unwound to working USB;
LDO15/LDO23 still reported enabled at their expected selectors. The same boot
presented five DRM frames; camera evidence shows RGB and a moving rectangle.
No UFS block device or storage read was obtained.

The cause was a wrong quirk translation in this port. Huawei's
`UFSHCD_QUIRK_BROKEN_HCE` (vendor bit6) is consulted only in full-reset error
recovery; its normal `ufshcd_hba_enable()` always calls `ufshcd_hba_start()`.
ACK's `UFSHCI_QUIRK_BROKEN_HCE` (bit8) instead skips that start and selects a
DME reset/enable path. The native variant now selects normal ACK HCE, and the
host helper explicitly rejects the incompatible ACK quirk.

`test_ack_ufs_hce_mapping.py` runs the actual old and new functions against
modeled controller readiness. Six cases demonstrate identical normal hardware
traces despite Huawei's recovery flag, and reproduce the failed no-HCE DME
path caused by the old mapping. This is a regression check of the mapping,
not proof that the corrected image completes HCE on the phone. The original
trial's inputs and immutable image are preserved separately from the corrected
candidate. The latter repeats all 22 early boot/MMU cases before the follow-up
Fastboot trial. [First trial](../../../../../reports/kernel-ack-ufs-native-device.json).
