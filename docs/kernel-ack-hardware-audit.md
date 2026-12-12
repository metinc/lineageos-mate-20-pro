# ACK 6.18: first boot and hardware matching

As of 9. November 2026, ACK `ecdaacc9a0ee87eaf9544e1836d86bd9d590312e`. The Huawei
reference is the previous local 4.9 tree under `work/kernel-screen-log/kernel/source`.
New sources remain separate.

**Supplement of 10. November:** ACK now reaches authenticated USB ADB; the following
early boat matching remains historical. For the next UFS step, the Huawei SoC path
actually selected is locally vetted: `CONFIG_SCSI_UFS_CANCER=y` chooses, according to
Makefile `ufs-cancer.o`. This is based on the secured reference buildconfig, not yet a
new runtime query. The stored live DT resolves `clk_ufsio_ref`, LDO15 and GICv3 as
dependencies. The Cancer sequence contains additional PHY - SRAM - and power gating
steps, as well as PMIC clock accesses; ACKs Hi3660 - /Hi3670-Treiber is therefore not
an unchanged Kirin980 implementation. The Cancer Regulator Initializer is empty; the
actual VCC care must be tracked further in the associated UFS core. Contradictory
comments on the reference clock frequency are not accepted as a register contract.

```sh
python3 scripts/inspect_ack_ufs_contract.py
```

The now launched reference also confirms `CONFIG_SCSI_UFS_CANCER=y` in the running
kernel. The apparatus reports the UFS - LUN `sdd` with 4096 byte logic block size; the
clock summary names 38,4 MHz for `clk_ufsio_ref` and 207,5 MHz for the subsystem
clock, the regulator overview 2950 mV for LDO15. These software values are not a pin
measurement; the summaries show zero active software consumers. The Huawei code does
not initialize the regulator in this variant via `ufs_kirin_regulator_init`, but in
the case of certain errors, /reset cases   LDO15 Directly over PMIC Registry `0x24`.
The UFS clock release is `0x43` according to the Kirin980 header. The specific secure
firmware access and the switching sequence must be taken into account in the port.
[Fresh reference measurement](../reports/kernel-ack-ufs-reference-runtime.json).

The [UFS source alignment](../reports/kernel-ack-ufs-source-contract.json) pins the
examined files and documents the still missing steps. It does not perform phone
accesses, builds or kernel changes and does not occupy a UFS link or memory access
under ACK. The first later block access is to read-check known partition hashes before
Android mounts file systems.

## UFS - Labour status 11. November

The internal MPHY initialization sequence of the Huawei path is implemented as
[separate building block](../device/huawei/lya/ack/ufs/README.md). The module is
compiled with the pinned clang for ARM64; the host check injects an error at each
callback and controls the termination as well as the PMIC order. The SoC sequence does
not yet have a connection to real registers and no UFS device test. The full build
follows below. In particular, there is a lack of troubleshooting after partial
initialization, the conditional VCC rule, M- PHY configuration and the ACK- HCE -
/Link-Callbacks. isolated M- PHY firmware loader and the verified extraction of the
6.144 words have now been completed; the five DME steps per firmware word pass a host
test with the original data. A ACK transport adapter now uses the core’s normal UIC
commands because a private bollard would compete with its IRQ receipt. He and the two
helpers are compiled against real generated ACK headers as ARM64 objects. Device
lifecycle, resource ownership, reset and error path and full kernel integration are still
missing. A kernel link or hardware test is not taken. [Object compilation
document](../reports/kernel-ack-ufs-adapter-compile.json). A non-integrated ACK patch
design passes on errors in the pre-link callback for explicitly optimized drivers; it
is only tested for applicability.

## Full UFS build from 11. November

The separate Kleaf target `lya_ufs_compile` now builds and links a full kernel with
UFS core, platform support, SCSI disk and the nine new helper objects. The embedded
configuration matches the buildconfig; the device tree is byte-like to the tested USB
profile and still does not contain a UFS node. No flash package was created. The two
section warnings from `lya_ack_pre_begin` are captured in the build report and already
present in older USB buildlogs. [Complete proof of
build](../reports/kernel-ack-ufs-kernel-build.json)

The optimized pre-link error path is also built in the complete kernel. The original
and patched ACK functional bodies additionally exist 15 host cases with hardware
stubs. This does not replace a device test.
[Pre-Link-Tests](../reports/kernel-ack-ufs-pre-link-tests.json) The common resource
/Reset- and error handling as well as the actual Kirin980 - UFS variant remain to be
implemented before the first hardware attempt.

## Measured Boat Contract

The phone runs at this capture with `4.9.148-lya-diag-20261108+`, Boot ID
`53f6bd29-96e6-4fb1-a827-b4733d4d62bd`, Android boot termination `1`. The current FDT
was read binary safely over Base64 and checked with libfdt. Raw data are below
`work/kernel-ack-6.18/device-reference/`; Serial number, KASLR seed and the full boot
command line are not checked in.

- Board: `LAYA_LX9_VF`; two identical RAM nodes each describe `[0, 0xc0000000)` and
  `[0x100000000, 0x1c0000000)`, in total 6 GiB. The diagnostic DT takes over these
  areas once.
- 34 Active reserved areas remain, including dynamic reservations. In the draft
  diagnosis, they are not offered as reusable DMA pools. The settlement after DTB
  compilation checks the adopted `reg`, `size`, `alignment` and `alloc-ranges` against
  the source.
- PSCI: ** `method = "hvc"` in running FDT **, although the Huawei source file sets
  `kirin980_chip_cs_config.dts` `smc`. The measured indication is relevant. This
  applies to PSCI, not to all firmware services.
- ACK `drivers/firmware/psci/psci.c:psci_0_1_init()` reads CPU function numbers but
  does not register reset /Poweroff-Handler from the Huawei DT properties
  `system_reset` and `system_off`. Support for a newer PSCI version may only be
  accepted after an actual firmware query.
- GICv3: Distributor `0xea000000`, Redistributor `0xea040000`, Stride `0x20000`. ARM
  -Timer: 1,92 MHz, PPIs 13/14/11/10. Standard drivers are present; this is not yet a
  hardware test with ACK.
- The old CPU nodes contain cortex A53 designations. The draft therefore uses the
  generic ARMv8 Compatible and adopts MPIDRs, not old OPP - /Idle-/Energietabellen.
  `maxcpus=1` limits the first diagnostic boot.

The [Generated diagnostic DT](../device/huawei/lya/ack/kirin980-lya-diag.dts) is a
host-side tested design. It does not yet contain any USB, UFS or display drivers. It
is not designated as a bootable flash image. Evidence: [DT
test](../reports/kernel-ack-diag-dt.json).

## Huawei Packaging and GKI Reference

The tested original image `464ec877…61576bd6` is 25.165.824 bytes in size. It has
Android bootheader version 1, 2.048 byte pages, kernel address `0x80000` and AVB
metadata as of `0xf27000`. The old ARM64 imageheader also calls `text_offset =
0x80000`.

Google's `Image.gz` release build `16831611` is 17.687.658 bytes in size, unpacked
43.530.752 bytes; the ARM64 header calls `image_size = 44.236.800` and `text_offset =
0`. It exceeds the previously received payload window of 15.886.336 bytes. This is a
limit of the **previous packaging**, no proof that the entire kernel partition is too
small.

The new kernel must not be written with the old packer over the AVB metadata. For the
diagnostic boat, a smaller configuration is first built. Charge address, imageheader,
actually free RAM and DT /initramfs handoff must be checked together; a mere exchange
of the gzip content is not sufficient as proof. Although ACKs
`arch/arm64/kernel/pi/map_kernel.c` takes into account a physical offset in
`kaslr_offset`, the specific Huawei charging path has not yet been tested with ACK.

[Reference image test](../reports/kernel-ack-release-image-reference.json): official
prebuilt, expressly not a result of our local build.

## Driver dependencies

| Range | Usable ACK basis | Concrete porting work |
| --- | --- | --- |
| USB Core | `drivers/usb/dwc3`, `snps,dwc3` | Kirin980 -Glue/ PHY and gadget connection; first USB2 device mode. |
| USB-PHY | Hi3660 - /Hi3670-Treiber as a comparison | No mere renaming: e.g. B. `SCTRL_SCDEEPSLEEPED` is at Hi3670 on `0x0`, in `dwc3-mar.c` on `0x08`; PHY - /Clock-/Reset-Sequenzen are different. The already measured VREGBYPASS fix remains reference. |
| USB - Supply | Regulator-Framework | Huawei-DT calls for LDO23 and five named clocks. The Hi6421v600 driver is missing LDO23; Hi6421v700 table and PMIC access required. |
| UFS | `drivers/ufs/host/ufs-hisi.c` for Hi3660 / Hi3670 | Kirin980 -variant with HCI `0xff3c0000`, Control Panel `0xff3e0000`, Reference clock, LDO15, resets and matching PHY quirks. |
| PMIC-Bus | `drivers/spmi/hisi-spmi-controller.c` | Register layout is similar to Huawei, but the device sets `spmi-always-sec`: Huawei uses a firmware service for this, not the normal MMIO path. |
| PMIC -Regulators | Hi6421 -Regulator infrastructure | V700 Tab tables required: LDO15 uses according to Huawei `enable=0x24`, `vset=0x67`; ACKs V600 used `0x21` / `0x5c`. Non-interchangeable. |
| Clocks/Resets | HiSilicon-Clock-Framework | Needed Kirin980 subtree to port from parents, gates, muxes and dividers; not to take over a complete old clock /DVFS-Infrastruktur. |
| Display diagnosis | Existing local text console as a reference | Adaptation to the new early mapping and console initialization; the measured command mode update needs more than one `simple-framebuffer` node. |
| Android-Display | DRM / KMS and Android Composer as target | A visible diagnostic framebuffer does not occupy a buffer allocation or a working Android interface. |

The secure SPMI path is occupied in Huawei's `drivers/spmi_hisi/hisi-spmi-core.c` and
`include/linux/hisi-spmi.h`: SMC `0xc500eee0` reads a byte, `0xc500eee1` writes one,
with SID, address and, if applicable. Data bytes as arguments. A ACK adjustment
belongs in its own controller and firmware driver; the generic SPMI core is to remain
unchanged. The actual firmware returns and error cases must be checked before hardware
is used. The different PSCI and SPMI call paths must not be mixed.

## Next implementation

1. **Completed:** Building unchanged ACK with release tools and reviewing expenses.
2. **Diagnostic Target Built and Tried:** Text output, reset driver, embedded DT and
   initramfs are integrated and host-checked. The first device test remained without
   visible ACK output on the unlocking indication. With supplemented assembly text
   diagnosis, ten checkpoints are visible until after TTBR1 writing. The new early
   exception output now shows an alignment fault at `dc zva` in memory initialization;
   the secured SCTLR still turned off M/C. The assumption of a standstill directly at
   the MMU letter is thus corrected. The registry settings and their effective effect
   remain to be clarified. The terminal register sample now shows that TCR without
   TBI1 / TBID1 is also taken over with 48 bit. The normal start attempt with an old
   SCTLR switch-on value reaches the new MMU read-back check on the device: TCR fits,
   M/C is left out. The supplemented firmware display works, but reports a valid empty
   monitor buffer. Even a separately pre-filled TTBR1 core formation does not solve
   the error on the device; the selected root is correct, SCTLR remains unchanged. The
   automatic update of the access marks in the 4.9 build has now also been turned off
   and read back on the device; the MMU remains unavailable. Also, consistent 39 -
   /39-Bit- tables exist host /emulation checks and deliver on the phone the
   expected TCR, but do not fix the MMU rejection. Storage attribute indices and
   virtual kernel base continue to differ. A C console is missing. See [Boat
   diagnosis](kernel-ack-screen.md).
3. Build SPMI firmware access, V700 regulators, and the required clock and reset subtree
   as separate device drivers; activate on it USB2 gadget/ ADB.
4. UFS and Critical Power /temperature monitoring supplement, then Android Init and the
   Display /Composer-Kette.

Camera, modem/ IMS and other optional devices remain outside this first target.
Historical 4.9 hardware tests prove no function of these new drivers.


## Supplemented SoC and reset path

The ACK-Regmap- /MMIO-Adapter as well as the conditional LDO15 -treatment and the
internal MPHY -device reset are supplemented and co-built in the fully isolated
kernel. Host tests check register limits, error states and the lock of further
initialization after a partial SoC error. A device reset deliberately does not delete
this old error state. The real resource, clock /Regulator- and PMIC - SID assignment
remains necessary before the device test.

In the Huawei source path, two reversed arguments were found at `hisi_pmic_reg_write`:
VCC calls use value/address, while declaration and implementation expect
address/value. The new implementation explicitly addresses LDO15 and tries to restore
after errors. This is a justified deviation from the source code, not proof of an
error in the delivered Huawei binary. Earlier descriptions of the VCC toggle denote
the discernible intention; the effect of these two source calls is thus not confirmed.
[Reset/adapter tests and source
documents](../reports/kernel-ack-ufs-reset-tests.json).


## Clarified PMIC and clock assignment

The stored PMIC node `pmic@0` contains `slave_id = 9`; this value is used by the
Huawei driver. UFS thus shares the physical SID9 - PMIC with USB. The new separate
regmap access covers the UFS registers up to `0x2e3`, limits write accesses to three
registers and leaves LDO15 s voltage selection `0x67` read-only. It does not yet bind a
device driver and does not activate a SPMI write share. Eight clock nodes are resolved
as a dependency graph from the reference FDT. [Resource
document](../reports/kernel-ack-ufs-resource-graph.json).

LDO15 requires there at least 20 ms Off- and power-on interval. The old UFS path waits 16
ms; the new path holds 20 ms even after a failed off access. If the waiting function
fails, there will be no premature restart; the caller must handle the unclear rail
condition. Pass host tests and the full kernel build with nine helper objects. The
complete device, clock and M- PHY and link-connection remains open.

The temporary root outage is fixed: The normal Android launch did not include Magisk.
A `adb reboot recovery` over the existing patched recovery ramdisk restores Magisk 27
and UID 0. Nothing was flashed. Android starts completely, SELinux remains
`Enforcing`, kernel and Ramdisk partition hashes correspond to the verified reference.
A factory reset is neither confirmed nor necessary as a cause. [Root
detection](../reports/kernel-ack-root-restored.json)

The fresh privileged UFS capture ensures FDT, config, and clock and regulator
overviews. All eleven compared UFS - /PMIC-/Clock-Knoten match the stored reference.
No raw PMIC - /MMIO- registers were read and no device configuration was changed.
[Fresh reference](../reports/kernel-ack-ufs-reference-refresh.json), [Current
equipment status](../reports/kernel-ack-ufs-current-device.json).


## Internal M- PHY sequence and ACK binding

The internal PHY initialization including calibration, firmware transfer, timing
values and amplitude workaround is implemented. The ACK connection uses normal DME -
GET /- SET commands and checks the Hibern8 state of both TX lanes. The new CR reading
function checks the data width and does not change its result in the event of errors.
The full isolated kernel with nine helper objects successfully builds and links; no
UFS device was launched on the phone.

The original Huawei functional bodies and the new sequence generate identical I/O
traces in 128 success cases. Further 588 error positions check for immediate
termination. The hardware and upload functions are plunged in this comparison; real
UIC, PHY and link functions are not occupied by this. [Comparison with the Huawei
functions](../reports/kernel-ack-ufs-mphy-setup-tests.json).

The external pre-/Post-Link-Pfad, the concrete clock /Regulator- possession, the RHOLD
acquisition and the fully integrated UFS device driver with
error-/Recovery-Lebenszyklus. The current error case must therefore not trigger an
automatic restart of the partially programmed PHY.


## External link path and repeated PHY preparation

The internal pre-/Post-Link-Schritte and the separate reference clock change after
device identification are implemented as ACK adapters. The new link adapter shares the
SoC error state: after a failed step, further start attempts remain blocked. 48
successful I/O traces correspond to the original Huawei functions; 18 Error positions
and protection against restart are tested with host stubs. The complete kernelbuild
with nine helper objects exists; the known two section warnings remain captured. [Link
and reload tests](../reports/kernel-ack-ufs-link-tests.json).

The firmware path now takes into account repeated successful pre-link calls: an
existing loaded bit may only be deleted after successfully reading back a deactivated
PHY before being re-uploaded. A hanging loaded bit or a non-deactivated PHY -State
breaks off. This is tested as a software process, not yet taken as hardware recovery.

It still lacks the registered Kirin980 - UFS variant, which manages resources, clock
and regulator ownership, device tree and all errors and reset levels together. The reference
clock change must come to the appropriate location in the ACK life cycle after device
identification; the post-link adapter does not call it prematurely. No UFS device
access under ACK has yet been proven.


## Joint supply on the device and device tree service life

The separate profile `lya_ufs_resources` has on 11. November with the 6.18 kernel
reached the diagnostic userspace and authenticated USB ADB. The new, exclusively
reading SID9 - PMIC driver takes over LDO15 and LDO23 together. Both regulators report
switched on and the detected setpoint voltages 2,95 V and 3,2 V, respectively. No UFS
controller has yet been registered and no memory access has taken place.

However, when reading LDO23 s names, a kernel oop occurred. Its six device tree value
bytes had become `cccccccccccc`. The launch path used the embedded device tree from
`.dtb.init.rodata` without copying it before `free_initmem()`; the unfolded tree kept
pointers on this shared memory. This explains the observed release pattern content and
potentially affects other DT properties. The driver is therefore not yet evaluated as
fully tested despite successful supply queries. [Mechanical
findings](../reports/kernel-ack-ufs-resources-device.json).

The isolated UFS checkout gets the correction `0002-copy-built-in-device-tree.patch`:
for the embedded LYA tree, it calls the existing Linux function
`unflatten_and_copy_device_tree()`. Firmware tree and ACPI path remain as before. A
host test with the extracted actual start branch and copying functions reproduces the
old error and checks the survival of the copied property after init poisoning. The
corrected kernel builds; his examination on the phone is still pending. [Host
proof](../reports/kernel-ack-built-in-dt-lifetime-tests.json)


## Device checking of the device tree correction

The corrected image `63ba4fdc1777…` starts on the phone with USB ADB. The live read
GNU build ID matches the packaged ELF. After the release of 12.032 KiB init memory,
the complete raw device tree and all 230 original properties of the unfolded OF tree
are consistent with the original. This also applies under 128 MiB exclusively in the
RAM applied storage load. Both control names, states and voltages can be read
correctly; the kernel remains without Oops and with taint value zero. [Equipment
verification](../reports/kernel-ack-ufs-resources-dt-fix-device.json).

The separate, exclusively reading clock matching in the same boot reads SCTRL `0x274`,
`0x1b8`, `0x1bc` as well as the three PPLL0 configurations and status registers. already
used by the USB clock driver. `0x274 = 0x107` chooses PPLL0 and divider eight; Gate
latch and status have bit 14 set. The actual PPLL0 values give 1.659.999.998 Hz and
thus 207.499.999 Hz for the UFS subsystem path. No registers have been written. The
values occupy configuration, no electrical frequency measurement and no CCF resource
ownership yet. [Live clock state](../reports/kernel-ack-ufs-live-clocks.json)

The next integration step remains a common, correctly referenced clock subtree with
controlled gate and divider operations before the Kirin UFS variant activates the SoC
sequence and the HCI. The successful device tree test still means neither UFS memory
access nor an Android graphics binding.


## First DRM / KMS output on the device

The separate profile `lya_display` boots on the Mate 20 Pro with Kernel 6.18.32,
authenticated USB ADB and `/dev/dri/card0`. The new driver registers a DSI port, a
primary plane and a fixed 1440×3120 mode. It uses normal shmem GEM buffer and the DRM
-sysfb copy and format helpers for the measured ARGB scanout surface. After an update, it
triggers the already proven command mode update. The text console is only transferred
to the first visible graphic image.

The actual device test showed five DRM presentations from two buffers. Camera and
users confirmed the RGB stripes and a white rectangle at alternating positions. After
that, the same boot, USB ADB and taint value zero remain; there is no Oops in the
kernel protocol. Sharing the test buffer disables the CRTC, therefore the display
turns black after the program ends. [Equipment
verification](../reports/kernel-ack-display-device.json)

The first version of the program failed even before buffers were created on reused
GETCONNECTOR output sizes without encoder- /Property-Puffer. This was corrected in the
RAM test program and covered as a regression in the host model. The kernel remained
unchanged. The final kernel has passed the complete Kleaf link, 22 early bootfalls and
1.340 protocol /handoff cases; the corrected demo has 36 cases with simulated system
calls. The actual visible output is separately occupied by the device test.

This is the first DRM/KMS stage with firmware display state maintained. resolution,
scanout address, DSI, panel supply and clocks are not reprogrammed; GPU and
Suspend/Resume are missing. The 60 Hz mode is nominal, not a verified Vblank time
base. Android/LineageOS and Composer have not yet been launched with this kernel; UFS
and full energy management remain open.

## Joint USB - /UFS-Taktquellen and UFS subsystem branch

The existing clock provider offers three more public outputs with the additional
Compatible `hisilicon,kirin980-usb-ufs-clocks`: Index 5 refers to the existing PPLL0
node, Index 6 to `sys_ini`, Index 7 to the new UFS subsystem branch with PPLL0 /8. The
previous Compatible continues to provide exactly five USB outputs. There is no second
PLL owner; USB -Indices and USB2 -Gate Bit 18 are retained.

The first CCF prepare of the UFS output takes over the measured state `SCTRL274 &
0x13f == 0x107` and runs the Huawei order: UFS -gate bit 14, write only divider bits
5:0 masked on /8, gate. Both gate states are read back with a limited waiting time.
Other parents or dividers are rejected before the first letter. An additional CCF
parent reference is retained for each partial error, even if a restoration of the gate
state seems successful. During normal release, a gate that has been taken over by the
firmware remains on; an originally switched-off gate is switched off again.

The SoC sequence requests this clock output via a tested handle before it changes UFS
- SYSCTRL. Direct SCTRL write accesses of their adapter are now locked. A successful
device reset sequence still does not delete a previous SoC error. The caller must have
the controller exclusively and HCI, Link and DMA before initialization or Shut down
the release. This hardware lifecycle integration is still open; there is still no
registered UFS host and no memory access.

During the integration, an error of the previous preparation was detected: the new
clock files were below `drivers/clk/hisilicon`, while Kbuild continued to build the
old driver under `drivers/soc/hisilicon`. The successful link at that time therefore
did not yet prove the new clock implementation. That has been corrected. The check now
explicitly compares the active Kbuild source file and requires the new UFS handle
check in the linked icon directory. Only previously manifested, unchanged copies in
the wrong directory are removed. The old USB checkout remains unchanged. All
production assistants are recorded with their versioned origin files in the new input
manifest.

653 Clock host cases with ASan/UBSan persist, including 584 for the UFS branch with
injected write /readback errors, foreign clock states and changes during takeover. The
actual SoC and reset functions passes their tests against kernel API stubs; ten adapter
objects compile with the pinned ACK headers. The full resource kernel builds and
links. The two known section mismatch warnings of the early diagnostic code remain.
These tests emulate neither the real CCF accounting nor the hardware. The proof is
repeatable with `scripts/verify_ack_ufs_shared_clocks.py`. [Clock host
tests](../reports/kernel-ack-ufs-shared-clock-tests.json),
[SoC-/Reset-Tests](../reports/kernel-ack-ufs-reset-tests.json), [Proof of
build](../reports/kernel-ack-ufs-shared-clock-build.json).

The device tree differs from the tested resource image `63ba4fdc1777…` exclusively in
the clock provider compatible. The new kernel is not phone tested, not prepared for
flash and still without the early boot emulations of this new layout. The phone
remains in the reference android. The next step is to integrate the Kirin UFS host
with controlled HCE launch, M- PHY /Lifecycle and first reading accesses.


## Cold UFS host start and HCE error forwarding

The correction for HCE - /power callback error, which has been tested separately so
far, is now applied in the prepared UFS kernel. The Preparation script generates the
two core files reproducibly from the unchanged ACK pin and the two patches; the build
proof compares them with exactly the bytes tested in the host test. Other hosts retain
the previous semantics as long as they do not set the new quirk bit.

The new host helper shows the sequence `COLD → SOC_READY → HCE_PRE → HCE_READY`
uniquely. Before the SoC and clock intervention, an inherited HCI must already be stopped;
running lists, doorbells or software requests lead to cancellation without
initialization of the SoC. The later platform variant must take over the resources
exclusively beforehand and shut down the HCI in a controlled manner, if necessary. The
HCE - PRE step does not repeat a SoC reset. The first implementation wrongly assigned
Huawei’s “broken HCE” to the ACK – DME reset path. The device test documented below
refuted this assignment; the corrected variant uses normal HCE and then checks UIC
readiness. An error locks the state and requires restoration rather than blind
repetition. Messages indicate the respective start stage and the error code.

100 Actual host helper cases exist against local HCI - /API-Stubs, 1.207 Actual
patched ACK core cases also exist. Eleven adapter objects compile with real ACK
headers. The full Kleaf link includes both new host functions; the two known early
section mismatch warnings remain. [Host
tests](../reports/kernel-ack-ufs-host-tests.json),
[Core-Tests](../reports/kernel-ack-ufs-vops-error-tests.json), [Proof of
build](../reports/kernel-ack-ufs-host-build.json).

There is still no registered Kirin980 - UFS platform driver and no memory access. The
prepared device tree does not contain a UFS host; this stand has not been tested on
the phone. The common PMIC driver is only reading so far. The next integration must
merge supply circuit, PMIC access, IRQ, DMA and callback connection. Complete
troubleshooting, EH and energy management are also still open.


## Joint PMIC regmap and exclusive UFS supply reset

The additional active PMIC mode is explicitly selectable by Compatible and DT
property. It uses the same common regmap for supply drivers and UFS. The separate UFS
regmap is no longer created; its retrieval awaits the bound SID9 supplier. The later
platform variant must ensure its service life by a previously created device link.

Only the UFS supply LDO15 receives switching operations. LDO23 for USB and the voltage
selectors remain without write operations. Before switching, LDO15 must still have the
detected 2,95 -V selector. The UFS reset uses the interface present in the pinned
kernel `regulator_hardware_enable()`: it requires exclusive control ownership and does
not change the logical enable counters during the pulse. The helper retains the
conditional Huawei reset policy, waiting for at least 20 ms before powering on and
after successful recovery 200 μs. Direct VCC accesses of the SoC adapter to PMIC0x24
are blocked. Referenztaktregister0x43 and 0x2e3 remain its separately limited writing
targets.

139 Supply cases run the actual PMIC driver, reset helper, and extracted actual kernel
control call against local stubs. They check, among other things, 128 control byte
patterns, exclusive possession, typographical errors after possible actuation, reading
errors and failed reconnection. SoC /Reset- and 100 host state cases also exist.
Twelve objects compile, and the full kernel links to the new controller helper. The
two known early section mismatch warnings remain. [Supply
tests](../reports/kernel-ack-ufs-supply-tests.json), [Proof of
build](../reports/kernel-ack-ufs-power-build.json).

The supply circuit has not yet been checked on the telephone. In the prepared resource
device tree, neither the active PMIC mode nor its opt-in nor the SPMI write-on switch
are set; furthermore, there is no UFS host node. The real integration must now merge
supplier link, exclusive controller reference, controller resources, IRQ / DMA and M-
PHY - /Linkstart. The Regmap lock protects Linux access, but does not exclude external
firmware writers. Reading memory accesses remain unproven.


## Error in the exclusive regulator reference

In the pinned controller core, a concrete error path was reproduced: a negative return
value of `_regulator_is_enabled()` on exclusive purchase was treated as a switched-off
supply. The Core returned a handle with Enable Counter0 and set the previous Provider
Use Count auf0. This is not compatible with the assumption of a demonstrably engaged
VCC - Supply and can cause an unbalanced disable in the troubleshooting.

Patch `0004-regulator-exclusive-status-error.patch` returns the original reading
error, removes the consumer just created along with references and revokes his
exclusive possession. The former provider use count is retained. Valid ones
/off states as well as normal and optional references retain their previous
semantics.

138 Cases run the full original and corrected reference function against local
framework stubs. Both complete core files compile as ARM64 Builtin objects with real
ACK headers. Also, the entire resource kernel links to exactly the checked correction;
the two known early section mismatch warnings remain. [Host
tests](../reports/kernel-ack-regulator-exclusive-tests.json), [Proof of
build](../reports/kernel-ack-regulator-exclusive-build.json).

The native platform driver is still not registered. In particular, the next
integration must merge the stopping of an inherited HCI, the life cycle of the IRQ -
/DMA-Ressourcen and the balancing of the logical enable counter adopted in the
exclusive control reference. No image was started on the phone with this change; the
reference Android boat remains.


## First native Kirin980 platform driver

The registered driver `lya-ufs-platform.c` now connects the tested building blocks to
the real UFS core. The separate target build `lya_ufs_native` simultaneously contains
USB, the confirmed DRM implementation, the active PMIC mode and the UFS controller
node. The new sample checks Register Window, SPI278, Clock Handles and the LDO15
supplier. IRQ processing and DMA assignments are handled by the core; the variant sets
a 32 bit DMA mask. The first negotiations are on PWM   G1 limited, without runtime PM
or auto- H8. HS, complete error handling and power management are still open.

47 Cases of actual callback functions exist against local stubs. Both complete
kernelbuilds exist; the combined image consists of the 22 early boot /MMU cases. The
packer checks the exact M- PHY content in the image, the semantic device tree
difference including resolved phandles, and the unchanged authenticated RAM userspace.
An unconfirmed HCI stop deliberately leads to panic before DMA memory or clocks are
released. [Callback tests](../reports/kernel-ack-ufs-platform-tests.json), [Test
preparation](../reports/kernel-ack-ufs-native-preparation.json).

These are host and build evidence, not yet a physical UFS check. The first device test
must separately detect USB / DRM continuity, controller start, link, LUN detection and
known reading partition hashes. An active controller reference with uncertain status
is maintained in the prototype until restart; this limited reference leak strategy
does not replace a full recovery.


## Native Device Test and Corrected HCE Assignment

Image `24e28d2e2222…` actually boots with root USB ADB, matching live build ID,
byte-equal raw DT and Taint0. SoC initialization and initial device reset returns
successfully. The utility drivers report LDO15 / LDO23 afterwards still on with the
expected selectors. UFS fails, however, before M- PHY on DME_RESET: HCE and HCS sind0,
UIC is not ready. There are no UFS block devices. The error is handled without kernel
panic. The same boat shows five successful DRM presentations; the camera occupies RGB
and the changing position of the white rectangle.

The cause is an incorrect quirk mapping of this port: Huawei's old `BROKEN_HCE` switch
enforces a complete reset in the error handling, while its normal start always turns
HCE on. ACK's switch of the same name instead selects a start without HCE with DME
reset/enable. The variant was corrected to normal HCE start. Six cases with actual
old/new functional bodies reproduce the incorrect assignment and check the maintained
normal starting path. The corrected variant can only be evaluated as HCE-capable after
its own device test. [Equipment
verification](../reports/kernel-ack-ufs-native-device.json), [Mapping
test](../reports/kernel-ack-ufs-hce-mapping-tests.json).


## UFS -read- and write evidence with USB and DRM on 11. November

The corrected variant `20480342d2e4…` starts the real controller with a normal HCE
path. Four LUNs appear, the large LUN delivers all 67 GPT partitions. The Samsung
memory initially runs with PWM Gear1, two lanes and active link. The full 24 MiB
kernel and the 32 MiB Recovery Ramdisk match their expected SHA-256 values. After
emptying the RAM side cache, the core elimination is transmitted in addition to the
host and hashed there independently. The read rate is approximately 1 MiB/s.

In the same boat `bf41bef1-a2cc-4022-9735-23869d6b14e3`, authenticated root USB ADB
and five DRM presentations work; two camera photos show RGB and the changed position
of the white rectangle. Taint bleibt0 All UFS block devices are read-only protected
before further checks.

The write test only restores the known reference kernel. For this purpose, the entire
data carrier and its kernel partition are temporarily released; all other partitions
keep their own RO flags. After writing, sync and block cache disability, the RO flags
are reset and kernel and recovery ramdisk are completely read back. Result: Kernel
`8a541816a60a…`, Ramdisk unchanged `47f221caf4ca…`. Thus, a true UFS letter
/readback test existed.

The fixed RESTART2 recovery helper then starts into the reference kernel without a
fast-boot flash or cable change. Android reports boot closure, root ADB and SELinux
enforcing; both partition hashes agree again. Battery: 88 %, 29 °C, USB charging
active. The static helper checker now supports both fixed commands; the previous
bootloader helper remains byte-like. This proof concerns the recovery return route; a
reliable direct entry into Fastboot is therefore not proven.

Still open are HS mode, full UFS error handling/PM, native display power management,
battery and thermal drivers and Android userspace. The tested diagnostic kernel is
still missing EXT4, EROFS and F2FS. The reference now collected uses EROFS for
system/vendor/ ODM, EXT4 for cache and F2FS for user data with Huawei-specific
encryption options. These mount options are not transferred to ACK unchecked.
[Equipment verification](../reports/kernel-ack-ufs-native-device.json), [Current state
of the device](../reports/kernel-ack-ufs-current-device.json).


## Preparation of reading file system tests

The native profile receives EXT4, EROFS with LZ4, F2FS and the associated ACL -
/SELinux-Xattrs. F2FS requires in this pinned ACK the `F2FS_UNFAIR_RWSEM` path also
set in the GKI -defconfig with `CGROUPS` and `BLK_CGROUP`: Without this configuration,
the Android hook refers to the non-existent field `read_waiters`. The first build
error is received under
`work/kernel-ack-6.18/ufs-port/filesystems-initial-build-failed.log`. The generic file
system code remains unchanged.

[The Prepared Device Test](../device/huawei/lya/ack/ufs/check-readonly-filesystems.sh)
first checks GPT mapping and taint, sets all UFS block devices to RO, mounts
system/vendor/ ODM with EROFS, and version with EXT4 and `noload`, and compares five
file SHA-256 values recorded in the reference boot. All the mounts have an
additional `nosuid,nodev,noexec`; they are then unmounted again. Userdata is not
mounted. F2FS Build support is not proof of Huawei-specific user data encryption. The
script check on the host alone is not yet a device mount proof.

The corrected file system build exists. The packed 24 -MiB image `a42ed81bda7e…`
(Build-ID `9280bf709fc4f32f04954e39efa06bb317017685`) passes the 22 boot
/MMU emulation cases as well as side, boot layout and checkpoint controls. The packer
confirms the unchanged RAM userspace, device tree, M- PHY content and the UFS driver
checks. It has not yet been written on the phone; there continues to run the confirmed
reference Android for loading. [File system
preparation](../reports/kernel-ack-ufs-filesystem-preparation.json).


## File systems confirmed on the device

Image `a42ed81bda7e…` runs on the Mate20Pro with matching live build ID
`9280bf709fc4f32f04954e39efa06bb317017685` and byte-like live DT. In the boot
`79f1c11e-8926-4a95-be27-75338038142d` there are all five file hash comparisons:
system, vendor and ODM over EROFS as well as two files from version over EXT4. The
Mountflags are confirmed by `/proc/mounts`: `ro,nosuid,nodev,noexec`, with EXT4
additional `norecovery` (`noload`). After that, all four mounts are unmounted again.
Userdata remains unmounted.

USB root access and five DRM presentations work in the same boat. The camera occupies
the RGB output during the demo. A photograph taken only after it has ended is black
and is not considered a graphic document; the active recording is secured separately.
Taint bleibt0.

The backflash over ACK- UFS will again be fully read and checked. Fixed recovery
restart leads directly to root android with SELinux Enforcing; Kernel and ramdisk hashes
are confirmed. Reference boat `588048d0-5213-4053-a653-0fffa2984dc9`, Akku81 %, 28 °C,
USB loading active. [Equipment
verification](../reports/kernel-ack-ufs-filesystem-device.json)

Thus, access to existing system and vendor files is occupied. F2FS -
/Huawei encryption compatibility and Android 17 -Userspace are still untested.
The following step adds binders, the process groups/namespaces required for Init and
services, and shared graphics buffers before launching Android Init with this kernel.

## Newer Huawei comparison reference (13 November)

Per the user's instruction, hardware work now compares the old working reference
with the archived EMUI 12.0.0.142 kernel. The latter is Linux 4.14.116, built
on 16 May 2022 with Clang 9.0.3; its partition image matches the backup manifest
SHA256 `cd09aca2c90340daf2b45dc0085479c6b9186fea5ff6451bcbb3b699fdaeab54`.
The embedded config still selects `CONFIG_SCSI_UFS_CANCER=y`. Kallsyms decoding
found 206463 symbols, including the newer `hufs_*` initialization names.
Offline linked addresses must be validated before interpreting instructions.
See `reports/huawei-emui12-142-kernel-reference.json`.

Additional source comparison: Huawei-Dev's `emui1013` commit
`9165488db31069ff07ddb9758a72c2cb365fa8cd`, locally pinned under
`work/reference/huawei-emui1013-9165488` with a download manifest. This is not
a proven exact source release for EMUI 12.0.0.142. Compared with our 4.9 tree,
its Cancer implementation changes reference-clock policy, adds selectable
TX equalizer tables, programs PA adaptation attributes differently, and makes
equalization depend on the requested HS gear. These are concrete review leads,
not approved register substitutions or hardware-tested fixes. ACK remains
6.18; do not switch the boot firmware or blindly transplant these sequences.

A first instruction-level cross-check corroborates one source difference:
`hufs_link_startup_pre_change.cfi` in the EMUI-12 binary prepares UIC attribute
`0x15d50000` in `w1` and value 3 in `w2` before an indirect call. The old
Cancer source and current ACK `lya-ufs-link-ack.c` use 1 for attribute `0x15d5`.
The report pins those three actual instruction words and image offsets.
This supports reviewing PA adaptation policy; it does not prove that changing
the value alone enables HS mode or that every firmware combination accepts it.

The official Huawei LYA HarmonyOS 4 source archive (catalog release May 2024)
is now also downloaded and SHA256-pinned, with only 84 selected files extracted.
It remains Linux 4.14.116 and contains the same `hufs_*` names as the EMUI-12
binary. Its Cancer code independently confirms adaptation value 3 and fixed
19.2 MHz reference clock policy. The source also preserves an existing longer
PA_HIBERN8TIME instead of unconditionally reducing it to 10. This is now the
preferred newer source reference, ahead of the third-party EMUI1013 import; an
exact whole-binary/source match remains unproven. See
`reports/huawei-harmony4-ufs-reference.json` for archive and individual file hashes.

The selected official USB/clock sources add 78 files (kept under ignored work/).
`dwc3-mar.c` confirms that clearing SCTRL+0x60c VREGBYPASS bit12 is intentional
in newer Huawei code; the existing ACK USB2 PHY already does this after checking
its enabled board supply. This compares one power-init policy, not all USB3 or
runtime power behavior. Evidence: `reports/huawei-harmony4-usb-reference.json`.
Recheck the pinned binary, embedded config, selected official source files,
actual UFS instruction words and this USB policy comparison with:

```sh
python3 scripts/check_huawei_modern_references.py
```
