# ACK 6.18: text diagnosis and first device boot

**Current status, 10. November:** ACK 6.18.32 reaches active MMU, C initialization and
the AArch64 diagnostic program `/init` on the phone. Seven Heartbeats occupy more than
70 seconds after its start message. The new comparison matches the early processor
state to the measured 4.9 reference; which single change is crucial remains open. The
reference kernel is then restored and fully tested: Android starts, WLAN - ADB works
and both partition checksums are correct. [Equipment
report](../reports/kernel-ack-legacy-cpu-device.json), [Proof of
time](../reports/kernel-ack-legacy-cpu-runtime.json), [Next USB
step](../reports/kernel-ack-usb-next-step.json). Android /LineageOS UI, USB
and UFS do not yet work in this ACK. The details so far follow chronologically.

The new stand adds an early text console to the pinned ACK 6.18.32, an embedded
minimal device tree, a diagnostic initramf and the Kirin980 restart path. The first
device status is separate from the successful host build in
[kernel-ack-screen-device.json](../reports/kernel-ack-screen-device.json). A
successful compilation is not proof of an device boot.

First hardware attempt on 9. November: Image `b93a88da38da…` written and the whole
partition read back by SHA-256; Recovery ramdisk unchanged. The 55 second camera
recording shows the reboot, the Huawei logo and then the unlocked message. No ACK text
output and no diagnostic init detected. The standstill is not yet localized: a problem
in front of the console and a denied display initialization are not yet separated.

The restore is complete: Fastboot confirmed the flashback, Android reports
`sys.boot_completed=1` and WLAN - ADB works. Boot ID:
`de009a9e-e4d7-4d63-8f3e-52f6d0112ad9`. The complete hashes of the kernel partition
and unchanged recovery ramdisk match the relapse pair. Logs are below
`work/kernel-ack-6.18/rollback-logs` and are referenced with checksums in the device
report.

The secured 4.084 byte pstore file **does not contain any ACK proof**: all 47 complete
lines match the dmesg of the current Huawei 4.9 launch after adjusting the timestamp
format. The bootloader logs show the fallback image with payload size `0x00e7feff`,
not an identified ACK loading process. The fault location remains open. Next
diagnostic step is a verified text output at the Kerneleinstieg and in the early MMU
path before `setup_arch`; the same unchanged ACK candidate is not flashed again.

## Reproduced

The prerequisite is [Tested ACK base build](kernel-ack-build.md). All commands start
in the repository. The unchanged checkout `common` is retained; `lya-kernel` is a
separate checkout of the same commit.

```bash
python3 scripts/prepare_ack_device.py
python3 scripts/prepare_ack_initramfs.py
python3 patches/kernel/tests/verify_lya_screen_console.py --ack --revision hold
python3 scripts/verify_ack_restart.py
python3 scripts/verify_ack_entry.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya:lya_screen --jobs=12 --make_jobs=12 \
  --local_resources=memory=32768 > screen-build.log 2>&1
```

The [Patch series](../patches/kernel-ack/series.json) pins basecommit, patches,
modified source files and the generated CPIO per SHA-256. The current 16 patches
have also been fully replayed on freshly extracted base files; all 54 result files are
consistent with the manifest. Patch 15 complements the disconnected [USB observation
build](kernel-ack-usb.md) whose new drivers remain disabled in target `lya_screen`.
Patch 16 complements the separate Power target. The initramfs is a separate,
deterministically generated buildinput. It contains a static AArch64 program without
libc and without write accesses to device partitions.

The init test uses **the same CPIO content**, but the unchanged `lya_early` image on
QEMU's `virt` machine. He does not review Huawei MMIO nor the adjusted LYA kernel:

```bash
# Run in work/kernel-ack-6.18. Exit status 124 marks the expected timeout.
timeout 28 qemu-system-aarch64 -machine virt -cpu cortex-a76 -m 512 -smp 1 \
  -nographic -no-reboot -kernel bazel-bin/devices/huawei/lya/lya_early/Image \
  -initrd diag-init/lya-initramfs.cpio \
  -append 'console=ttyAMA0 rdinit=/init panic=-1' > diag-init/qemu-boot.log 2>&1
cd ../..
python3 scripts/verify_ack_idmap.py
python3 scripts/verify_ack_checkpoint_placement.py
python3 scripts/verify_ack_mmu.py
python3 scripts/verify_ack_screen.py
```

The final step checks the actual built image: embedded configuration, kernel header,
console and reset symbols, the device tree localized over `__dtb_start` with 34 memory
reservations, and the embedded initramfs. It compares the host test reports against
the sources used and generates a Huawei image locally in the existing Android v1
container. No named build /verification script flashes the phone.

## Boat Contract and Boat Limits

- The LYA diagnostic configuration sets the ARM64 header offset to `0x80000`,
  according to the existing Huawei container. The generic ACK remains unchanged. The
  physical offset is taken into account by the existing ARM64 PI mapping; the actual
  firmware transfer must confirm the device.
- The very early PI phase continues to see firmware FDT. In `setup_arch`, the built-in
  diagnostic DT is then used. RAM and all 34 active firmware reservations are
  retained; Peripheral nodes are limited.
- `CONFIG_CMDLINE_FORCE` and `CONFIG_INITRAMFS_FORCE` prevent the adoption of Android
  launch parameters and external Ramdisk in this diagnostic target. The Android
  Recovery Ramdisk on the device is not rewritten.
- The console uses the existing BOE image buffer, checks mode/address/limits and
  records text via fixmaps. It is not DRM and Android display drivers. If the display
  state is invalid, the output is omitted.
- The restart driver is registered for `huawei,lya` only. He reads and writes PMIC SID
  9, register `0x303`, about SMC `0xc500eee0/1`. Only after successful reading back
  does it set and delete bit 2 to `0xfff0a510` ( LPM3 - NMI). PSCI remains
  independently on the actually measured HVC path. Registration alone does not trigger
  SMC or reset. The diagnostic init does not call a restart; a return by driver is not
  yet hardware-tested.
- OEM metadata in the container remain byte-like; their signature is not newly
  generated. The image is exclusively for the already unlocked test device.

Host credentials: Text console with ASan/UBSan (three valid buffers, 23 rejections,
pixel limits and life cycle), reset with ASan/UBSan (21 cases, including SMC errors
and incorrect readback values), init in QEMU up to two signs of life. USB, UFS, full
power and temperature management and Android are still missing. This stand is intended for
a short observed boat test.

## Diagnosis before MMU

Patch 4 adds five lines of text before `__enable_mmu`: `KERNEL ENTRY`, `MMU STATE
READ`, `IDMAP TABLE READY`, `EXCEPTION LEVEL READY` and `CPU READY - ENABLE MMU NEXT`.
The lines are separate from each other; the later C console may overwrite them. Your
assembler doesn’t need stacks, function calls, Linux console system, or initialized
global data. The function is in `.init.text` so that it does not enlarge the 4 KiB
ARM64 identity code section. It may only be called before the MMU activation.

Entry checks CurrentEL and SCTLR and denies physical display access when MMU or
D-Cache is active. The known display /address checks remains. Bootarguments x0.. x3,
x19.. x30, Stackpointer and NZCV are preserved; x4. x18 are temporary registers in the
five selected locations. These limits are part of the call agreement, not a general
AArch64 -C functional interface.

`verify_ack_entry.py` executes the actual renderer in `qemu-aarch64`. 27 Cases check
all pixels of logo memory, three buffer positions, all five lines of text, truncation
of long text, invalid characters, 18 invalid display states, two invalid lines and
register maintenance. CurrentEL/ SCTLR and real hardware are expressly not emulated in
this user mode test.

For hardware calibration, `prepare_ack_entry_control.py` generates a control image
from the demonstrably functioning 4.9 query kernel. The same assembler and the same
call macro definition are in its unused first header page; after a labeled control
line, the code jumps to the original core entry. Apart from the first jump and this
previously empty area, the raw kernel remains byte-like. The container is only
adjusted for payload size and boot ID. The result stands in
`reports/kernel-ack-entry-control.json`, the current device trial separately in
`reports/kernel-ack-entry-device.json`. A control boat does not yet prove a ACK
launch.

Hardware calibration is successful: with one-second hold time (CNTPCT_EL0 /
CNTFRQ_EL0, exclusively in the control room) `ACK ENTRY CONTROL - RESUME HUAWEI 4.9`
is clearly visible in the video. After that, Android starts completely, WLAN - ADB is
reachable; Boot ID `65d8370f-fecf-4b79-b22e-3030459e2d1e`. The first control boat
without stopping time was also successful, but the short-lived line in the recording
was not clearly proven. In ACK itself, there is no additional holding time.

** ACK-Device result:** The image `e2c539005b72…` shows all five early lines of text
permanently, most recently `ACK 05: CPU READY - ENABLE MMU NEXT`. Thus, Kerneeinstieg,
Return from `record_mmu_state`, the first page table structure, `init_kernel_el` and
`__cpu_setup` are occupied on the device. The later C console and the diagnostic init
do not appear. The last visible point is immediately before `__primary_switch`; this
is not yet proof of an error *in* `__enable_mmu`. The subsequent PI mapping, the
change to the virtual kernel address and C code before the console also remain
possible error locations. Video and photo are referenced in the device report.
Restoration has been completed. Fastboot confirmed the backflash; Android and WLAN -
ADB run again under boot ID `b2c3a901-5a54-4b3d-b8b9-32cbac0f2897`. The complete SHA -
256 values of kernel partition and unchanged recovery ramdisk are consistent with the
known relapse pair. The early logs of this restart are under
`work/kernel-ack-6.18/entry-rollback-logs`; Checksums and device status are in [Entry
diagnostic report](../reports/kernel-ack-entry-device.json).

For the next confinement, diagnostic accesses must be explicitly mapped after MMU
activation. Calling the physical renderer there unchanged would not be a valid test;
its protection test and mapping limits must not simply be bypassed.

## Diagnosis after MMU activation

Patch 5 adds a separate entry `lya_entry_text_mapped` and the lines `ACK 06: MMU
ENABLED` as well as `ACK 07: PI MAP DONE - VIRTUAL ENTRY NEXT` after
`__pi_early_map_kernel`. **Correction:** The old line 6 was erroneously placed in
`secondary_startup` after it was called `__enable_mmu`, not in the main starting path.
Therefore, their absence during forced on-CPU start does not indicate an error when
MMU is switched on. Patch 6 corrects this and checks the finished call points. These
calls still run under the identity image. They are not a general console call from the
later virtual kernel.

For this purpose, the PI-Builder sets exactly three additional areas as non-executable
device memory (in German). `nGnRnE`) to: logo- RAM   `0x36500000..0x3a400000`,  RDMA
-side `0xe8650000..0xe8651000` and refresh page `0xe867d000..0xe867e000`. Reservations
in the device tree are retained. Eight additional pages are reserved in the initial
page table area; the helper checks in advance whether at least these eight pages are
free. From an empty four-level tree, the fixed areas need a maximum of five sides,
with existing disjunctive kernel assignments fewer. The assignments are limited to the
measured 4 -KiB- /48-Bit- configuration; LPA2 is excluded for this diagnostic target.

An enable value is set only after all three assignments have been created. The new
assembly entry checks EL1, enabled MMU and this value before running the still
existing display /buffer checks. The value is in `.init.data` and therefore survives
the later deletion of BSS in the PI path. The original entry with switched off MMU
retains its protection test.

`verify_ack_idmap.py` checks the actual `map_range` -/ `create_init_idmap`
implementation and the device helper with ASan/UBSan in a 4 -KiB- /48-Bit- descriptor
model. All 16.130 diagnostic pages, the adjoining unmapped pages, device
/NX-Attribute, the five-page boundary, rejection of too small a budget and obtaining
the kernel assignments are covered. This is not MMU or firmware emulation. The
renderer now exists 29 cases, including the two new lines of text. Build, patch series
and data embedded in the image are re-checked. The hardware test is documented
[kernel-ack-mmu-device.json](../reports/kernel-ack-mmu-device.json).

The page table test is also repeated with the actual addresses from `System.map`: text
from `0x90000`, init data from `0x4d0000`, kernel end `0x9e0000`, reserved table range
16 pages. This variant also exists; the release value is set in the model. The
imagehash binds this proof to exactly the built layout.

**Device test with `1294acdc9283…`:** The first five lines of text remain visible,
line 6 and 7 are missing. Video and photo are secured. Because of the misplacement
described above, the absence of the old line 6 is not meaningful. In addition to MMU
switching and later display access, the PI mapping also remains open. For further
separation, checkpoints are provided before the MMU activation within `__enable_mmu`
(Granule Check, TTBR0, TTBR1, SCTLR).

The recovery is complete: Android reports full launch, WLAN - ADB works, Boot ID
`454bf3db-15d8-4239-9763-4d07ac9020e1`. The whole kernel partition and the unchanged
recovery ramdisk match the relapse pair by SHA-256. The early protocols are under
`work/kernel-ack-6.18/mmu-rollback-logs`. All 47 complete Pstore lines can be assigned
to the current 4.9 restart; they do not contain any new ACK proof. After recovery, no
further ACK test was started.

## Individual registry accesses and corrected call points

Patch 6 removes the incorrectly placed call from `secondary_startup`. The main launch
path now explicitly receives two mapped checkpoints: after returning from
`__enable_mmu` and after `__pi_early_map_kernel`. Within the MMU function, additional
entry, read granule identifier, accepted 4 KiB support, written TTBR0 and written
TTBR1 are displayed. The last point lies after the ISB of `load_ttbr1`, before the
SCTLR writing. The diagnostic configuration continues to enforce `maxcpus=1`.

The twelve lines are numbered in a continuous manner. Lines 1 – 5 remain unchanged, 6
– 10 distinguish the individual steps in `__enable_mmu`, 11 confirms their return with
visible output and 12 the return from the PI mapping. The renderer exam now includes
34 cases including all twelve lines.

`verify_ack_checkpoint_placement.py` reads the disassembled **finished** kernel and
checks order and number of jumps in `__primary_switch`, `__enable_mmu` and
`secondary_startup`. The incorrect placement from patch 5 would not pass this check.
Image and ELF hash tie the report to the actual tested build. Page tables and fresh
application of the entire patch series have also been re-examined. The instrument test
is in
[kernel-ack-mmu-register-device.json](../reports/kernel-ack-mmu-register-device.json).

**Result of the corrected instrument test with `06b312514836…`:** lines 1 to 10 are
visible, last `ACK 10: TTBR1 OK - SCTLR NEXT`; Lines 11 and 12 are missing. Thus,
Granule Register Reading, 4 KiB Acceptance, TTBR0 Letters and TTBR1 Letters including
the following ISB are occupied. The SCTLR switch, its cache and synchronization sequence and
return, as well as the first mapped diagnostic access remain open. A concrete
erroneous instruction or HHEE as a cause has thus not yet been proven. Video and
photos are secured.

Recovery is complete: Android is fully launched, WLAN - ADB is reachable, Boot ID
`90f85ad3-0d9a-4ce3-bf1d-c63d28efaf5e`. The full kernel and recovery Ramdisk checksums
match the proven fallback pair. The secured start logs are below
`work/kernel-ack-6.18/mmu-register-rollback-logs`; all 47 complete Pstore lines are
from this 4.9 restart. Another ACK error report is not included. After recovery, no
further ACK test was flashed.

For the next step, the actual MMU switchover and the mapped diagnostic pathway were to
be independently tested. The previous host tests check the page table structure and
the renderer separately; they do not perform the privileged switch. A missing screen
text alone still does not distinguish any translation error from an error in
diagnostic access.

## Register values, early exceptions and privileged emulation

Patch 7 installed in the main launch path before `__enable_mmu` a temporary,
2-KiB-oriented EL1 vector table. Directly before SCTLR writing, requested and current
SCTLR, TCR, TTBR0, TTBR1, MAIR, VBAR and MMFR0 are presented as 64 bit hex values. The
values complement the existing test points. The registry logger receives the boot
registers, stackpointers and flags that are still needed; the call in `__enable_mmu`
receives its return address.

An early EL1 exception secures vector number, ESR, ELR, FAR and the relevant MMU
registers initially exclusively in registers. As long as the vector table and the
handler are still reachable under their physical identity address, the terminal
diagnostic path MMU and data cache switches off and shows the values with the physical
renderer. It uses its own small stack, does not write mass storage and does not
continue Linux. A re-entry stops instead of re-drawing. This is exclusively a boot
failure diagnosis; it does not replace a normal exception handler or orderly cache
cleaning. `__primary_switched` then reinstalls Linux' regular vectors. EL2 -
/EL3-Traps, an unreachable vector table or a locked physical display access can thus
not be diagnosed.

`verify_ack_mmu.py` runs the **unchanged built image** at `0x80000` in QEMU. The
`none` model provides RAM for kernel, logo and predefined display registers. The test
uses hardware breakpoints, not replaced kernel instructions. He shall test:

- EL1 -Start on Cortex A55 and Cortex A76 until virtual nuclear entry;
- boot registers and flags received by the registry logger;
- both mapped text outputs after MMU activation and PI mapping;
- Continue running at rejected diagnostic enable value;
- intentionally removed page table entries for a display data access and for the
  instruction immediately after SCTLR writing: both end in the error handler with
  matching ESR - /FAR-Werten;
- each pixel of the entire frame buffer including text, hex values and unchanged
  borders in all five cases.

The emulation report at the time binds sources, image and ELF per SHA-256; the
[Current report](../reports/kernel-ack-mmu-system-tests.json) now describes the
extended regression. The rendering review of this historical status includes
additional 35 cases. Fresh application of all seven patches, page table model and
linked call points have been tested. A separate EL2 start attempt in the minimal model
ran into a timeout; it is expressly not a pass test. The previous 4.9 device start
reported `All CPU(s) started at EL1`. QEMU does not reproduce Kirin display hardware
or Huawei's HHEE /Firmware; the results do not prove a start on the phone.

The instrument test with `9fa9251d279e…` is recorded in
[kernel-ack-mmu-fault-device.json](../reports/kernel-ack-mmu-fault-device.json). The
image has been fully read back and checked; the recovery ramdisk is unchanged. Video
and photo with low exposure show the ten previous checkpoints, the register block and
for the first time `ACK EARLY EXCEPTION - HALTED` with a concrete error report:

| Value | Equipment monitoring |
| --- | --- |
| Requested SCTLR | `0x0200002034f4d91d` |
| SCTLR before activation and error | `0x0000000030500800` |
| Vector number | `4`, synchronous error from current EL with SPx |
| ESR | `0x96000061`: writing data abortion in the current EL, Alignment Fault |
| ELR | physical `0x366d2c`, `__pi_memset_generic+0x16c`: `dc zva, x8` |

The trader reads SCTLR **before** his own shutdown of MMU. The bits M and C are
already zero in the secured observation. The kernel has thus gone beyond the intended
MMU activation call and reaches memory initialization while the MMU is still off
there. This also explains why the mapped renderer rejects his output. According to
[Arm instruction
description](https://support.arm.com/documentation/ddi0601/2024-06/AArch64-Instructions/DC-ZVA--Data-Cache-Zero-by-VA?lang=en),
`dc zva` can trigger an alignment fault in device memory; the finding fits this
mechanism. The reason why the requested register settings do not take effect on the
device has not yet been proven. HHEE is an open hypothesis, not a proven polluter.

An additional emulator attempt with intentionally switched off MMU could not reproduce
the **exact** device error: it instead reported an alignment fault when reading in
`strlen` ( `ESR=0x96000021`, `ELR=0x366ee4`). He is not part of the five cases passed;
Source snapshots, expected and observed values are backed up in [Model boundary
report](../reports/kernel-ack-mmu-off-emulation-limit.json). No kernel change was
derived from this difference.

Next step: compare requested and actually read back SCTLR - /TCR-Werte with the
working 4.9 start contract. Optional new bits and VA width must be checked separately;
an unchanged old TCR value does not automatically match ACK's four-level page tables.
The [Static comparison](../reports/kernel-ack-mmu-control-comparison.json) is tied to
the actually functioning 4.9 image: its SCTLR request is `0x34f5d91d`; ACK adds ITFSB
(bit 37) and EPAN (bit 57) and omits nTWI (bit 16). The old TCR uses 39 bit address
spaces. These are concrete differences for the next comparison, not yet a proven cause
of error.

The restore is fully verified: Android and WLAN - ADB run under Boot ID
`04434319-e5c4-4aa3-b01f-cf0a8a0601be`. Both boot partitions match the return pair by
full SHA-256. The logs are below `work/kernel-ack-6.18/mmu-fault-rollback-logs`; all
47 complete Pstore lines are from this 4.9 restart and do not provide another ACK
error notice. Thereafter, no further test kernel was flashed.

## Terminal comparison of control registers

Patch 8 additionally saves the actual requested TCR before its write access. The
terminal diagnostic build `0c761d4b0ed2…` activates `CONFIG_HUAWEI_LYA_MMU_PROBE=y`:
after the previous register lines, it executes 14 write and reading samples and then stops. He
explicitly does not attempt a full kernel launch. The normal diagnosis remains
available when the sample option is switched off.

Each test line shows `Sollwert>Istwert` with 16 hex digits. All TCR variants are
tested when MMU is turned off; each SCTLR write-down explicitly deletes M and C. Thus,
the 39 bit setting can be examined without activating the existing 48 bit page tables.

| row | Comparison |
| --- | --- |
| `TCR A16`, `TCR A10` | Identical ACK request about x16 or x10 |
| `TCR -MTE` | TBI1 and TBID1 removed from the ACK request |
| `TCR -HA` | Additionally, HA and HD removed |
| `TCR 39` | Additionally T0SZ and T1SZ set to 39 bit address spaces |
| `TCR OLD` | Old Flag Combination, IPS still fitting to CPU |
| `TCR 48O` | Old Flag Combination with 48 Bit Address Spaces |
| `SCT A10`, `SCT A00` | ACK- SCTLR without M/C over x10 or x0 |
| `SCT -EP` | Additionally EPAN removed |
| `SCT -IT` | Additionally ITFSB removed |
| `SCT OLD` | Old SCTLR flag combination without M/C |
| `TCR BACK`, `SCT BACK` | Write back baselines read before sample |

The conclusion is `CONTROL PROBE DONE - MANUAL RETURN`. The sample remains terminal
even if register values are not transferred. It does not write memory partitions and
does not contain an automatic firmware reset.

In the finished image, the 14 samples run through both the emulated cortex A55 and
cortex A76. Hardware breakpoints check each write value and the off M- /C-Bits, the
order and the return to the output registers. In addition, each pixel of the entire
frame buffer is correct. 35 Render failures, the page table test, the linked call
points and a fresh application of all eight patches pass. The emulation report in the
commit `89f0406` proves the terminal comparison; the five normal MMU -
/exception cases of the previous image are still documented in the commit `8c9783e`.

The [Equipment report](../reports/kernel-ack-control-probe-device.json) captures the
current attempt. Image `0c761d4b0ed2…` is fully read back and checked, the recovery
ramdisk remains unchanged. The recording uses exposure value 10 so that the hex digits
overshadow less.

**Device result:** The sample ends completely with its closing line. Both original ACK
– TCR – requirements (x16 and x10) leave the read value at zero. Without TBI1 / TBID1
( `TCR -MTE`) `0x000000b2b5503510` is read back exactly. The variants without HA/HD as
well as the old flag combinations with 39 and 48 bit are also adopted. The 48 bit
address width is thus not an obstacle for these switched-off MMU samples. All SCTLR
samples, on the other hand, leave the actual value at `0x30500800`; since all M/C are
left off, nothing about the old **on value** is proven.

The next normal diagnostic boot is to turn off `CONFIG_ARM64_MTE` and use the old
SCTLR on value `0x34f5d91d`. The 48 bit tables remain. An additional read-back check
must confirm before the PI mapping that the MMU is really active, or show a clear
cancellation message. The specific firmware cause of the observed write effects
remains open. Recovery after this sample is verified: Android runs with Boot ID
`0cfa3073-9f35-4e20-a26a-b02ef9566e43`, both boot partitions are fully matched with
the fallback pair. All 47 complete Pstore lines belong to this 4.9 restart; they
contain no additional ACK observations. Logs and checksums are in the device report.

## Normal start attempt with adapted control registers

Patch 9 uses the SCTLR on value of the running 4.9 kernel ( `0x34f5d91d` for the LYA
diagnosis. In the fragment MTE and the terminal sample are switched off; the 48 bit
page tables remain unchanged. This is a targeted compatibility attempt, not yet a
general firmware solution.

Immediately after the switch-on attempt, the kernel SCTLR reads back. If M is still
zero, it updates the register block, shows `ACK: MMU ENABLE WAS NOT ACCEPTED` and
stops. In this case, it no longer runs into the later memory initialization with
switched off MMU.

Image `03383dc14096…` is built and tested locally. The six QEMU cases include the
previous five normal MMU and error paths and a deliberately ineffective SCTLR writing
attempt: For this, the debugger skips only the write instruction. This last case
checks the new read-back check without simulating a particular Huawei firmware effect.
In all cases, the full framebuffer pixels are correct; in addition, the exact SCTLR
setpoint and the removed TCR bits are checked. All nine patches can be applied fresh
to the pinned ACK base. Page tables, linked call points, embedded configuration and
image packaging are checked.

The [Instrument test](../reports/kernel-ack-legacy-control-device.json) is now
executed: the full kernel partition was read back, the recovery ramdisk remained
unchanged. The register block updated after the power-on attempt shows TCR
`0x000000b2b5503510`, but SCTLR still shows `0x30500800`. The termination message is
visible. The old SCTLR switch-on value alone therefore does not solve the problem even
with accepted TCR. The recording occupies the new hold path before the PI mapping; a C
console or a diagnostic userspace is still not reached. Recovery is complete: Android/
WLAN - ADB run under Boot ID `d6db4bd4-f3f2-461e-98d5-d353bc43c285`; Kernel and
recovery ramdisk fully match the relapse pair. All 47 complete Pstore lines are from
this 4.9 restart. After that, no further image was flashed.

For further delimitation, Huawei’s source includes a reading HVC call
`HHEE_MONITORLOG_INFO` ( `0xc900000b`) and a documented event format with type, ELR,
ESR and description. The working 4.9 start reports for this buffer address
`0x114f1000`, size `0xf000`. An early, limited display of this buffer after the
rejected switch-on attempt is the next diagnostic step. It must not acknowledge any
events or change firmware settings. The [Source
comparison](../reports/kernel-ack-firmware-event-audit.json) records the interface,
input limits and open checks. Whether there is an entry for our error at all, is still
open. The archived 4 -MiB- HHEE image does not provide any readable text hits to the
control registers and so far no additional explanation. The documented Proc dump file
and debugfs entries are missing in the restored Android; `CONFIG_HKIP_ATKINFO_DEBUGFS`
is off in its configuration. The early event display is now implemented and
host-checked; the new attempt is described separately below.

## Early firmware event display

Patch 10 calls the new `lya-firmware-events.S` after the message about the rejected
MMU start. It only queries `HHEE_MONITORLOG_INFO` when the MMU and the data cache are
turned off. The delivered address must be exact `0x114f1000`, the size `0xf000`. Then
it checks Magic, header size, capacity, alignment and limits of the events; the last
buffer page is left out as a footer. It does not acknowledge events, does not reset
counters and does not change firmware settings.

The display contains buffer and header values and at most the two most recent events: type,
ELR, ESR, FAR and each 96 character of the description. Tax marks are replaced by
points; NUL ends the text. It is a limited snapshot, not a synchronized firmware log
copy. A closing message distinguishes a read, empty, invalid or unavailable buffer.
The original register display shall remain visible.

The ARM64 compiler confirms the field positions used against the original Huawei
header. The finished image consists of 20 QEMU cases: five normal MMU -
/exception cases and 15 cases with ineffective SCTLR writing and firmware test
responses. Tested are ring circulation, maximum counter, a single event, the last
valid event position, text limitation as well as rejected addresses, sizes and damaged
headers. All screen pixels are correct and the full test buffer remains unchanged.
QEMU skips the HVC by debugger and provides explicit test responses; thus, no Huawei
firmware is emulated. Page tables, call points and the fresh patch application.

Candidate `d802a770afef…` and actual device history are recorded separately in
[kernel-ack-firmware-events-device.json](../reports/kernel-ack-firmware-events-device.json).
A firmware entry must match our instruction and the current start before an error
cause is derived from it.

**Device result:** The call actually delivers `0x114f1000` / `0xf000`. Magic
`0x6851895ba852fb79`, Event Offset `0x200`, Footeroffset `0xe000` and Capacity `111`
fit the tested format. However, the event counter is zero, concluding: `FIRMWARE EVENT
BUFFER EMPTY`. The display works on the hardware, but does not provide an error entry
for this failed turn-on attempt. SCTLR remains `0x30500800`. This does not lead to a
confirmed HHEE cause or its exclusion. Video and photos are bound in the device report
by SHA-256. The recovery is fully verified: Android and WLAN - ADB run under boot ID
`28f5d55c-4633-47a6-8c93-095df2365627`, both boot partitions match the fallback pair.
The 47 complete Pstore lines come exclusively from this 4.9 restart. After that, no
further image was flashed.

The [Comparison of Early Page Tables](../reports/kernel-ack-ttbr1-contract.json) shows
another concrete difference: Huawei 4.9 fills `swapper_pg_dir` before powering on and
uses this root for TTBR1. ACK first loads the empty `reserved_pg_dir` and creates the
high core formation only afterwards in `early_map_kernel`. The empty page and the
linked loading paths are checked. Whether the old firmware requires a prepared core
formation remains a hypothesis. A next attempt must use a separate preliminary table
and leave `reserved_pg_dir` blank for its subsequent regular use; Address calculation,
permissions and cache maintenance must be checked before the flash. The following
attempt implements this starting path separately.

## Preliminary Kernel Page Table Before MMU Activation

Patch 11 adds its own table in initialized data and fills it before the CPU -
/MMU-Einrichtung. `reserved_pg_dir` remains empty. The table shows the entire loaded
core elimination under ACK's later virtual address: code is read-only and executable,
data is writable and non-executable. The charge offset `0x80000` is retained; TCR,
SCTLR and 48 bit address width do not change from the previous attempt.

The helper accepts six contiguous, page-oriented sections, a maximum of 64 MiB and
only the checked 4 KiB- /48-Bit-Konfiguration without KASLR. 16 Table pages are
reserved in advance. Addresses and storage budgets are checked before the first write
access. Zero initialization uses volatile word accesses; in the linked code there is
no call of `memset` / `memcpy` and no `dc zva`. Before use, the cache area of the
whole table is disabled. An error persists with `ACK: BOOT KERNEL MAP FAILED`.

The [Table test](../reports/kernel-ack-boot-map-host-tests.json) uses the real mapper
and helper with the layout of this image. It checks every image, permissions, memory
guards and eight rejected entries without write access. The current image requires
seven pages, the 64 -MiB boundary case ten. In all 20 QEMU cases, the actual
preliminary table is checked in the built image, including cache call and unchanged
empty reserved table. The successful MMU paths subsequently confirm the change to
`swapper_pg_dir`; the preliminary tables survive ACK's BSS deletion unchanged. This is
not yet proof that Huawei firmware accepts the changed transition.

Candidate `20a22e54cfff…`; The result of the device and its return are recorded in
[kernel-ack-boot-map-device.json](../reports/kernel-ack-boot-map-device.json).
Identity mapping, firmware display, exception output and MMU read-back check remain
active.

**Device result:** After fully verified partition readback, this image reaches again
every ten early checkpoints. TTBR1 contains `0x4e9000`, the physical address of the
new table root. SCTLR, however, remains `0x30500800`, and the diagnosis persists with
`MMU ENABLE WAS NOT ACCEPTED`. The valid firmware buffer still contains zero events.
The earlier creation of the kernel formation alone does not solve the starting error.
The table contents are checked on the host and in the emulated image; on the phone,
only the selected root has been read back. Video and photos are secured. Android/ WLAN
- ADB are restored under Boot ID `bdea8724-f27f-44d2-8c85-56c31d50b600`; Kernel and
recovery ramdisk fully match the relapse pair. All 47 complete Pstore lines belong to
this 4.9 restart.

The next delineated comparison concerns `CONFIG_ARM64_HW_AFDBM`: In the working 4.9
build it is turned off, in the previous ACK diagnostic build it is turned on. The
observed TCR value contains its HA bit. Switching off this function can be checked
with unchanged 48 bit table geometry; a change in address width would be a separate
attempt with newly tested tables. The cause of the MMU rejection remains open.

## Comparison without hardware update of access markings

Candidate `8d618bbe2cdc…` switches off in the diagnosis fragment
`CONFIG_ARM64_HW_AFDBM`. The [Source and binary
comparison](../reports/kernel-ack-afdbm-contract.json) proves that the working 4.9
build does not activate this function either. The dependent options `ARM64_HAFT` and
`ARCH_HAS_NONLEAF_PMD_YOUNG` are also eliminated. Address width, preliminary core
layout, memory attributes and SCTLR switch-on value remain unchanged from
`20a22e54cfff…`.

All 20 emulation cases exist with the new linked image. In addition, the tests shall
verify that TCR.HA and TCR.HD are zero before being switched on; Page tables, regular
table change, error paths and all framebuffer pixels are still correct. The
configuration is read from the image and compared with fragment and emulation report.
The [Equipment report](../reports/kernel-ack-afdbm-off-device.json) holds flash,
recording and return separately. On the phone TCR now actually shows
`0x00000032b5503510`, so HA/HD zero. SCTLR still remains `0x30500800`; all ten
checkpoints, the MMU cancellation message and the still empty valid firmware buffer
are recorded. This change also does not correct the start error. The recovery is fully
verified: Android/ WLAN - ADB run under boot ID
`98e4452a-b665-4de9-be81-030cdd2c3961`, both boot partitions match the fallback pair.
All 47 complete Pstore lines are from this 4.9 restart. After that, no further image
was flashed.

The [Geometry adjustment](../reports/kernel-ack-geometry-contract.json) limits the
next attempt: `ARM64_VA_BITS_39` alone only changes the high nucleation; ACK's early
identity mapping used independently `IDMAP_VA_BITS=48`. For a comparison with Huaweis
39 - /39-Bit-Startzustand, both tables must be created appropriately and the test
programs adjusted to their starting level. Such a candidate has not yet been built.
Memory attribute indices and the virtual kernel base remain further differences to be
studied separately.

## Consistent 39 bit start path

Patch 12 limits `IDMAP_VA_BITS` to 39 when both the LYA diagnosis and
`ARM64_VA_BITS_39` are selected; other configurations retain ACKs 48 bit identity
mapping. The diagnostic fragment also selects 39 bits for nuclear nuclear formation.
The preliminary table now uses the root level associated with the kernel configuration
and accepts tested 39 - /48-Bit- configurations. Memory attributes, SCTLR switch-on
value and HA/HD remain unchanged from the previous attempt.

`scripts/ack_geometry.py` compiles the geometry constants from the real kernel headers
with the generated build configuration. The embedded configuration must fit in. Both
roots start at level 1; the virtual kernel base is `0xffffffc080000000`, with charge
offset the image starts at `0xffffffc080080000`. The core formation requires six
pages, the 64 -MiB boundary case nine. 14 Identity table pages are reserved; the
additional display areas require a maximum of four new pages.

All twelve patches can be applied fresh on the pinned ACK; 26 Source checksums are
correct. Host checks with sanitizers as well as all 20 emulation cases pass. The
emulation now checks both tables with their real root levels: 18.530 identity pages,
2.416 core mapping pages, permissions, MAIR attributes and unoccupied neighboring
pages. T0SZ / T1SZ are each 25; the read back TCR is `0x32b5593519`. The successful
MMU paths continue to reach the virtual core entry and adopt the regular page tables.
Firmware error cases and screen pixels are correct.

Candidates `df6de3f555c7…`, [Build
document](../reports/kernel-ack-geometry-build.json) and [Equipment
report](../reports/kernel-ack-geometry-device.json) are tied separately. **Device
result:** The tab block actually shows TCR `0x32b5593519`, TTBR0 `0x4d0000` and the
new TTBR1 root `0x4e5000`. SCTLR remains nonetheless `0x30500800`. All ten
checkpoints, the MMU stop path and the valid empty firmware buffer are recorded. A
consistent 39 - /39-Bit-Geometrie alone does not fix the error; a ACK-C console is
still missing. Android/ WLAN - ADB are restored under Boot ID
`0b3fd0bc-97e8-4ac3-8628-a44bd1338339`; both boot partitions fully match the fallback
pair. The 47 complete Pstore lines belong to this 4.9 restart.

In a possible [Memory attribute comparison](../reports/kernel-ack-mair-contract.json),
MAIR and PTE attributes must match. ACK for normal RAM explicitly presupposes index 0,
Huawei 4.9 uses index 4. Merely rewriting MAIR would treat code/RAM as device memory
and is not a valid comparison. An early, limited sample must not continue to run with
incompatible attributes in the regular PI- /C-Pfad after successful activation. Such a
candidate has not yet been implemented.

Priority is given to [common reference
recording](../reports/kernel-ack-reference-capture-plan.json) over further individual
attempts at compatibility. User feedback: The numerous manual restarts are too
complex. The static check now confirms that both packed images contain exactly the ELF
matching MMU function bytes and use the same SCTLR typewriter's instructions
`0xd5181000`. The physical writing passages are `0x141523c` in the functioning 4.9
image and `0x47668c` in the current ACK. This occupies the files, not the instructions
loaded at runtime.

The planned recording is intended to record together input state, imminent SCTLR write
access and successful virtual entry of the reference kernel. In addition to the MMU
registers, this includes CurrentEL, DAIF, SPSel, CPU -ID, CPACR / MDSCR and the loaded
instruction words. The reference should then continue normally in Android; this return
has not yet been tested. The reference image must first be implemented and checked. An
automatic recovery is not claimed. The following section documents the reference
experiment which has been carried out in the meantime.

## Reference recording from 10. November

The separate Huawei 4.9 control build captures seven possible launch phases: entry,
completed EL initialization, first MMU write access, first virtual entry, second MMU
write access for KASLR, last virtual entry, and the rejection path intended for ACK.
The recording uses initialized, protected memory areas outside of BSS. Added to this
are loaded instruction words and limited page table strings for writing location,
virtual core entry and VBAR. Registers and flags are preserved except for the scratch
registers x9 – x11 that are unused at these locations.

The first candidate `137717b10c7b…` passed the six original emulation scenarios and
was flashed at unchanged recovery ramdisk. The camera shows successful virtual entry
points and later driver initialization; after that, the phone stood in eRecovery,
without WLAN - ADB. Therefore, a complete protocol could not be retrieved. The video
ends during driver initialization and shows no panic or restart. The [Equipment
report](../reports/kernel-reference-capture-device.json) leads the way back
separately; no successful Android control start must be derived from this.

The following reference values can already be read from enlarged video frames:

| Condition | SCTLR | TCR | MAIR |
| --- | --- | --- | --- |
| Entry / after EL initialization | `0x30d50838` | `0` | `0` |
| before first MMU-on | `0x30d50838` | `0x32b5593519` | `0xbbff440c0400` |
| First and last virtual entry | `0x34f5d91d` | `0x32b5593519` | `0xbbff440c0400` |

The requested SCTLR value is also `0x34f5d91d`; the virtual phases thus read back M=1.
CurrentEL is 4 ( EL1). The values come from optical evaluation, not from a retrieved
binary record. In particular, the small `d` in this writing looks like a `4`; the
enlarged frames and limits of evaluation are in [Video
report](../reports/kernel-reference-capture-video.json).

The check found a **introduced lifetime error in the diagnostic code**: `__enable_mmu`
is also called up at later CPU resume/hotplug. Its new measuring aid was initially in
`.init.text`, which is released and deleted before the launch of `/init`. The path for
already occupied measurement fields also had to jump into this released code first.
This is a proven code error and a possible explanation for the subsequent failure; the
concrete cause of this device test has not yet been proven.

The corrected installation places both detours together with constants in permanent
`.text`. The original 4 KiB limit of `.idmap.text` remains. The Packager now discards
the first candidate because of its lifetime; the supplemented emulation erases the
init area and executes the actual `cpu_resume` path. The four Modpost clues of the
corrected build are ADRP/ADD address calculations of `__primary_switched` for the
first measurement, not later calls or accesses to its code. The occupied measurement
block skips these calculations in the resume path.

Sources, package testing and tests are below
[`device/huawei/lya/boot-capture/`](../device/huawei/lya/boot-capture/README.md).
Build, host check and package status are bound in [Build
report](../reports/kernel-reference-capture-build.json), [Emulation
report](../reports/kernel-reference-capture-host-tests.json) and [Package
report](../reports/kernel-reference-capture-preparation.json). The extended regression
reproduces the error of the first image after deleting the init area directly on the
released measuring aid. The corrected candidate insists all eight starting
/Resume-Szenarien on A55 and A76. The cachebit variants are set by real MSR
instructions; QEMU's GDB interface had ignored direct write attempts of these system
registers. This is documented as a correction of the test setup.

**The corrected control launch is successful.** Kernel `8a541816a60a…` launches
Android with unchanged Ramdisk; WLAN - ADB, `sys.boot_completed=1`, SELinux
`Enforcing`, the normal lock screen and both full partition checksums are confirmed.
Boot ID `93a1318a-a581-4323-bf33-ec11d0ff41e4` remains at 323,21 seconds until late
check. The [Equipment
report](../reports/kernel-reference-capture-resident-device.json) holds this second
attempt separately. The first candidate remains as a negative test artifact and is not
flashed again.

The complete [Maturity recording](../reports/kernel-reference-capture-runtime.json)
contains all six phases visited. Both SCTLR write accesses are read back exactly with
`0x34f5d91d`; all five loaded instruction words of each phase match the specific ELF
/image. The recorded page tables translate the writing location and virtual entry in
both phases to the expected physical code addresses. They use normal memory with
attribute index 4 and MAIR byte `0xff`. The optical reference values are now confirmed
by the retrieved protocol. [Comparison and next measurement
questions](../reports/kernel-reference-capture-contract.json)

ACK was not flashed again in this step. Next, the same recording is recorded there
before and after the EL initialization as well as before and after the MMU write
access. Helpers **and memory** must be permanently preserved for hooks used together
with Resume/Hotplug; `.init.data` would also be wrong for that. The ACK startup error,
LineageOS/Android 17 and Google Apps remain open.

## Joint ACK recording with seven screen sides

Patch 13 adopts the recording format tested on the reference kernel in ACK. The
measurement points detect input state, state after initialization of EL, imminent MMU
write access, virtual entry and rejected write access. ACK also uses slot 5 for the
state immediately after the **first** SCTLR write access and before `ERET`; the
corresponding 4.9 meaning "second virtual entry" does not apply here. Slot 4 remains
free.

Common aids, data sets, renderers, fonts and messages are permanently outside the
released init range. The mapping mark is expressly in initialized `.data` and is
published separately in the cache-out path. The mapped renderer remains an aid of the
primary starting path; a resulting marker does not guarantee any subsequent display
images.

All 22 emulation cases exist: the previous 20 error cases /firmware cases and two CPU
resume cases after deleted init area. They reviewed 112 records, 105 complete page
images and 120 calls with received caller status. For the resume cases, identity
tables are explicitly received as a fixture; real suspension/ SMP and Huawei firmware
are not emulated. The fresh application of all 13 patches results in the expected 31
source files. [Build](../reports/kernel-ack-capture-build.json),
[Emulation](../reports/kernel-ack-capture-host-tests.json), [Patch
adjustments](../reports/kernel-ack-capture-series.json).

Candidate `8f09cf4964ad…` was fully written and read back at unchanged recovery
ramdisk. The phone shows all seven numbered diagnostic pages in a loop with a dwell
time of three seconds each. The video is secured and visually evaluated; a character
of a `capture_PC` address remains expressly unsafe. The old warnings remain partially
visible at the intervals between the lines of text; the current lines of writing have
been read. A ACK-C- and Android boot was not reached. The [Equipment
report](../reports/kernel-ack-capture-device.json) records the return route and its
test status.

The backflash is now fully tested: Reference Kernel `8a541816a60a…`, Ramdisk
`47f221caf4ca…`, Android Boot ID `b7c86b88-cecf-47c0-a1e8-a81b5208ff31`,
`sys.boot_completed=1` and SELinux `Enforcing`. WLAN - ADB can be reached again via
port `5555`. The previously observed black display and the red LED were not proof of a
start or battery failure; when tested, the battery level is 39 percent.

The [Joint maturity reconciliation](../reports/kernel-ack-capture-runtime.json) now
provides concrete differences:

| Measurement | Functioning 4.9 | ACK |
| --- | --- | --- |
| SCTLR at entry | `0x30d50838` | `0x30d50838` |
| SCTLR before MMU turning on | `0x30d50838` | `0x30500800` |
| Requested in-use value | `0x34f5d91d` | `0x34f5d91d` |
| SCTLR by write access | `0x34f5d91d` | `0x30500800` |
| DAIF before switching on | `0x1c0` | `0x3c0` |
| CPACR before switching on | `0x300000` | `0` |
| MDSCR before switching on | `0x1000` | `0x1000` |
| TCR before switching on | `0x32b5593519` | `0x32b5593519` |

ACK's **first** SCTLR write access is actually taken over: immediately after and after
`ERET`, `0x30500800` is read. A general SCTLR write-off is therefore not compatible
with the measurements. All five recorded instruction windows correspond to the
concrete image/ ELF. The three recorded table strings are valid and translate writing
location, virtual entry and VBAR to the expected code addresses. ACK uses privileged
executable 4 KiB pages with normal MAIR attribute `0xff`; the reference uses 2 MiB
blocks with other attribute indices/permissions. This checks the recorded chains, not
every table entry or firmware acceptance.

The delimited comparison planned thereafter concerns the measured early processor
state: obtained SCTLR input value, CPACR and debug masking. The already tested ACK
table geometry remains the basis for comparison. The following results document its
construction and the instrument test.

## Previous CPU state: ACK reaches diagnostic userspace

[Patch 14](../patches/kernel-ack/0014-lya-legacy-early-cpu-state.patch) supplements
`CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE`, by default, from and tied to the LYA diagnosis.
With MMU turned off and data cache turned off, the incoming SCTLR state remains; only
the endianness bits are adjusted. If M or C is set, the previous initial value takes
effect. `__cpu_setup` activates FP/ ASIMD with CPACR `0x300000`, resets MDSCR and then
releases debug exceptions. In the resume path, these are masked again before MDSCR is
restored. MAIR, TCR, page table geometry and requested SCTLR switch-on value remain
the same from the previous attempt.

The page renderer also now blacks out the distances between the lines within its
limited diagnostic range. Thus, no bootloader warnings remain between the measured
values. Format, address and area checks precede each write access; the outer edges of
the image are retained.

All ** 22 emulation cases** exist again: 112 records, 105 complete page images, 120
renderer calls and two resume paths after deleted init area. In addition, 13 invalid
renderer inputs without write access and a complete pixel comparison with pre-occupied
edges. The additional SCTLR input samples perform real MSR - /ISB-Instruktionen; they
check the measured input, endianness cleanup and cache-on relapse. A MMU input is only
covered by the static protection test. The emulation does not check Huawei firmware or
real suspend/ SMP. [Host tests](../reports/kernel-ack-legacy-cpu-host-tests.json),
[Patch adjustments](../reports/kernel-ack-legacy-cpu-series.json),
[Build](../reports/kernel-ack-legacy-cpu-build.json).

Candidate `75bf78a85959…` was fully written and read back at unchanged recovery
ramdisk. The 120 second video shows `ACK 11: MMU ENABLED`, `ACK 12: PI MAP DONE`, the
Linux banner matching the artifact `6.18.32-android17-5-maybe-dirty-lya-early` and a
successful FDT scan. At kernel time ** 2,549038 seconds**, the diagnostic program `LYA
ACK INIT: AARCH64 USERSPACE REACHED` reports. Seven more heartbeats last up to **
72,597770 seconds**, so at least ** 70,048732 seconds** after the start message. No
subsequent panic, oops or restart is visible in the analyzed recordings. Numerical
register values are overwritten too quickly by the continuous C console and are not
reliably optically read for this attempt.

The experiment proves the successful change group; it does not isolate a single cause.
The visible kernel charge alignment warning and `unable to open an initial console` do
not prevent this diagnostic start, but remain to be processed. The program runs from
the RAM initramf and even indicates a missing memory /USB-Treiber. An Android
/LineageOS-Start, UFS, USB, SMP and complete power management are thus not proven.
[Settlement agreement](../reports/kernel-ack-legacy-cpu-contract.json), [Video
evaluation with limits](../reports/kernel-ack-legacy-cpu-runtime.json).

After manual fastboot entry, reference kernel `8a541816a60a…` is restored: Boot ID
`5f15b5bc-b668-422b-8602-ae6365a8ffdc`, `sys.boot_completed=1`, SELinux `Enforcing`,
WLAN - ADB via port `5555` and both full partition hashes are confirmed. The pstore
read afterwards contains 46 complete lines and a fragment that are fully related to
the restored 4.9 start; it does not provide an additional ACK receipt. The next
porting step is USB2 -Gadget/ ADB according to the [Dependency
matching](../reports/kernel-ack-usb-next-step.json).

## Returning

The fallback kernel of the joint ACK recording is the successfully verified reference
kernel under
`artifacts/kernel-reference-capture-8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689/kernel.img`,
SHA-256 `8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689`. The
previously used image `artifacts/kernel-bpf-query-20261109/kernel.img` ( `bada79b0…`)
is retained as an older relapse base. The unchanged Recovery Ramdisk has SHA-256
`47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25`. The kernel
partition is `/dev/block/sdd40`, size 25.165.824 bytes.

Without ADB: connect normal USB cable, Leiser + Power to Fastboot, then possibly
Harmony cable and reconnect to computer. Before checking a backflash serial number and
imagehash. The current attempt and recovery status are recorded in the device report.
