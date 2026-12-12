# Kirin 980 GPU and display reference audit

This is a source audit, not an implemented GPU or scanout driver. The selected
HarmonyOS 4 files and their individual SHA-256 hashes are recorded in
`work/reference/huawei-lya-harmony4/gpu-display-selected/manifest.json`.
The original archive remains unchanged.

The captured EMUI 9 device tree identifies the GPU register window as
`0xe82c0000/0x4000`, with GIC SPI specifiers 258, 259 and 260 for JOB, MMU
and GPU respectively. These are device-tree interrupt specifiers, not Linux
IRQ numbers. The reference uses `clk_g3d` and the `g3d` LPM regulator. The
reference and the HarmonyOS 4 merge config both select `MALI_NORR` and
`HISI_FB_V501`; HarmonyOS also enables `HW_VOTE_GPU_FREQ`.

The `g3d` device-tree regulator sends two-word enable `0x00030004, 0` and
disable `0x00030104, 0` messages. The older working kernel's
`drivers/regulator/hisi_ip_regulator.c` sends those synchronously on LPM3
mailbox 14 and accepts the response only when word 0 echoes the request and
the top byte of word 1 is zero. The current ACK USB voltage owner claims the
IPC block for mailbox 13; implementing mailbox 14 as an independent mapping
would conflict with that owner. A serialized extension of the existing owner
is needed, with mailbox 14's synchronous acknowledgement and timeout handled
separately from the existing mailbox 13 protocol.

The Kirin980 IPC definition specifies **source bit 1** (GIC_2) for mailbox 14,
unlike source bit 0 for mailbox 13; destination bit 3 is LPM3. The prepared
`lya-gpu-power-core.h` uses manual acknowledgement, validates both reply
words, and refuses another transaction after an unresolved timeout. Its mock
test covers enable, disable, malformed response and a timed-out request. The
`ack_gpu_power.py` overlay adds a fixed-purpose, mutex-serialized API to the
existing IPC owner, gated by a device-tree property. It is not yet included in
a kernel build, has no consumer or board opt-in, and has not been run on the
phone. These tests do not establish that the GPU power domain is operational.

The newer Huawei Bifrost platform code applies NORR-specific power-control
workarounds as well as enabling the GPU regulator. The active chip revision
and actual feature mask must be established before deciding which workaround
is applicable. The reference clock is firmware controlled; a fixed-clock device
tree entry alone does not establish that the GPU clock is running or safely
configured. GPU thermal protection and safe frequencies are still unproven.

The V501 reference RDMA code programs `DMA_DATA_ADDR0` and `DMA_STRIDE0` and
validates address and stride alignment. The reference's RDMA control bit 8
selects whether the source address is an IOVA or a physical address, while
the SMMU stream's own bypass bit must be configured consistently. A DMA-BUF's
arbitrary physical pages cannot be substituted directly.
The present `lya-boot-display` uses a shadow copy and provides no proof that
its retained display IOMMU mappings can address new allocations. Porting the
mapping and frame-completion paths is necessary for direct scanout.

The retained ACK boot-display guard checks RDMA control `0x28`; in the Huawei
reference layout its MMU-enable bit 8 is clear. Its register window is the
physical D2 RDMA. Correction: the V501 reference places physical D2 in module
table slot 6, whose stream-table entry is 21, while the logical enum named D2
is index 0, whose stream-table entries are 0–3. Both the older and newer Huawei
sources contain this naming mismatch. It is not yet established which indices
the bootloader configured for this retained pipeline. Huawei sets the relevant
SMMU stream's bypass bit when `img->mmu_enable == 0`. The retained boot stream
registers have not been read, however, so the control bit alone does not prove
that they are in bypass. With verified bypass, a 32-bit-addressable physically
contiguous DMA-BUF allocated by the display and imported by Panfrost might
avoid changing the inherited translation tables for the first milestone.

The ACK has `CONFIG_CMA` disabled. Its standard `drm_gem_dma` helpers can
allocate/export contiguous objects with CMA and import contiguous DMA-BUFs,
but a 128 MiB CMA reservation, 32-bit DMA mask, cache ownership, enough buffers
under Android workloads, and correct bypass/commit behavior are not verified.
This is an alternate candidate for the same direct-scanout goal, not an existing
implementation or a reason to reuse an unverified firmware mapping.

The retained `0x28` RDMA control also encodes reference pixel format 5,
`ARGB_8888`, and the inherited stride value 360 corresponds to 5760 bytes at
16-byte units. Directly scanning an XRGB buffer through that retained format
could interpret an undefined alpha byte; an atomic plane must reconcile its
advertised format and the hardware alpha handling instead of relying on the
current CPU copy, which explicitly writes opaque ARGB pixels.

At the audit, Android 17 was running with CPUs 0-7 online and only
`/dev/dri/card0`; no Mali render node or GPU execution was verified. No GPU
power or display register writes have been made as part of this audit.

## GPU frequency and temperature preparation

The captured `gpu-freq` hardware-vote channel uses PMCTRL offset `0x290`,
source-1 write-enable mask `0x00ff0000`, and result bits 16–23 at `0x2dc`.
Its ratio is 16 MHz. HarmonyOS 4's Mali platform driver registers GPU
`vote-src-1`; source-2 is separately assigned to the thermal limiter. On the
working EMUI 9 device, `/sys/class/devfreq/gpufreq/available_frequencies`
listed 139, 208, 277, 332, 415, 490, 538, 586, 644, 682 and 720 MHz; a
read-only sample reported 139 MHz and the `gpu` thermal zone reported 25 C.
The vendor reference zone reports degrees rather than millidegrees.

The experimental provider now permits only the 139 MHz reference OPP: using
Huawei's integer conversion, the raw request is 8 (128 MHz in vote units).
The hardware result is not an independently measured physical clock. The
minimum vote helper and the shared IPC owner overlay have not run on device.
No GPU is enabled by opting into the API, and no consumer is yet implemented.

The captured tree assigns the GPU sensor register number 2 and PVT type 1.
Unlike the CPU sensors, it uses raw endpoints 500 and 851 for -40 C and 125 C.
The existing temperature provider now has a separate GPU conversion and SMC
read with the same mutex as the CPU sensors. Host cases check endpoints,
intermediate conversion and rejected invalid values. The new GPU reading is
not yet validated under ACK and no GPU cooling or shutdown policy is provided.

The optional `--experimental-gpu-power-api` V49 kernel build completed. Its
`System.map` contains `lya_gpu_power_set`, `lya_gpu_vote_min`, and
`lya_gpu_temperature_read`. The source-input report is
`reports/kernel-ack-keymint-test-v49-kernel-inputs.json`; it identifies the
eight-CPU, CPU DVFS, UFS HS and GPU API inputs. No V49 image has been packaged
or flashed, and the API has no enabled DT consumer. The only build warnings
were the two previously observed primary boot diagnostic section mismatches.

## Resource provider preparation

The live reference `/sys/class/misc/mali0/device/gpuinfo` identifies the
GPU as `Mali-G76 10 cores r0p0 0x7211`. Both the older working source and
HarmonyOS platform table match its NOx r0p0 feature set to HI0015, which
clears bits 1–17 of PCTRL `PERI_CTRL93` (offset `0x234`) before power-on.
The full PCTRL window is already claimed by the existing hardware-spinlock
driver; GPU support must share that owner instead of claiming it again. An
opt-in owner extension now saves and clears those bits before the LPM power
request and restores the saved value after successful GPU power-off. The
actual function passes a mocked register test, including preservation of
unrelated bits, conflicts and failed readback; V53 compiled and linked it.
It has not run on the phone. Huawei's shutdown path sets the sleep bits before
turning off the regulator, whereas this candidate restores the saved bits after
successful power-off; that difference still needs hardware validation.

The opt-in `lya-gpu-resources.c` prepares a fixed 139 MHz CCF clock, an LPM
regulator and a temperature monitor. It refuses a start at 75 C or on sensor
error and requests shutdown at 85 C or on a subsequent sensor error. These
thresholds are conservative bring-up choices, not Huawei calibration. A
competing higher hardware vote prevents clock preparation; the current source
also checks the vote while the GPU is enabled and refuses power-on before the
clock has been prepared. The V52 build compiled these guard changes
successfully, and its input manifest matches the maintained source. The
resource provider and its clock, regulator and monitor symbols are present
in the linked `System.map`. This is build evidence, not a device test.
The provider has no enabled DT node; no GPU power command has been sent.

The optional Panfrost board description preserves the reference GPU window,
IRQ specifiers and separate clock/regulator dependencies; its GPU and resource
nodes are both disabled. The V54 build succeeded, its linked `System.map`
contains `panfrost_probe`, `panfrost_device_init`, `panfrost_gpu_init` and
`lya_gpu_pctrl_set`, and its embedded DT confirms both nodes are disabled.
This is not a probe or rendering test. The IPC owner's separate
`huawei,enable-gpu-power` property is also absent until a real trial is made.

The Huawei DSS domain uses a three-level, 32-bit-IOVA LPAE table with 4 KiB
pages, non-secure bits at table and leaf levels, and explicit cache cleaning.
The current ACK includes `io-pgtable-arm` and its ARM-NS quirk, but its memory
attribute indexes differ from Huawei's: ACK uses index 0 for non-cacheable,
EMUI 9 uses index 5, and the selected HarmonyOS source uses index 3. Cached
memory uses index 4 in both Huawei references. The DSS MAIR/register programming and
secure firmware initialization must therefore be reconciled before the ACK
table can be substituted. No DSS page tables or scanout addresses have yet been
changed.

`lya-dss-lpae.h` now builds unpublished 4 KiB, three-level page tables using
the running EMUI 9 driver's `prot=0` descriptor format (attribute index 0),
with non-secure table and leaf bits. It checks the captured 32-bit IOVA and
40-bit physical limits, rejects overlap and treats partially built mappings as
unpublishable. The companion `lya-dss-lpae-map.c` constructs a private table
from page-backed, page-aligned scatterlist entries and cleans each table update
to the point of coherency. Its caller must retain the DMA-BUF attachment and
mapping for the lifetime of the table. The adapter can construct one private
address space from several independently retained scatterlists at distinct
IOVAs; a failed or partial mapping poisons the candidate instead of allowing
its use. This makes multiple scanout buffers representable together but does
not publish the table or manage buffer fences.

`scripts/test_ack_dss_lpae.py` exercises the actual builder across 2 MiB and
1 GiB table boundaries, invalid physical/IOVA ranges, overlap and allocation
failure cleanup. These host tests establish only the software encoding and
ownership logic. Neither memory attributes in the active DSS nor PTE cache
visibility, secure firmware setup, TLB invalidation, DMA-BUF fence ordering,
frame completion, or live table replacement has been validated. There is no
API here to publish the table or free a published table. V55 compiled and
linked the exact recorded source behind `--experimental-dss-lpae`, alongside
Panfrost. No consumer or device-tree node activates it; the image has not been
flashed or tested on the device.

`scripts/test_ack_dss_sg.py` exercises the actual kernel adapter with mocked
pages and scatterlists: separate IOVAs, physically discontiguous input,
overlaps, too-short inputs, invalid offsets and error cleanup. It does not
emulate the DSS, DMA-BUF attachment lifetime or cache coherency. V57 built
successfully with `lya_dss_table_create`, `lya_dss_table_map_sg` and
`lya_dss_table_from_sg` present in its linked symbol map. It has not been
flashed; the experimental GPU and interrupt nodes remain disabled.

## PDP display interrupt source

The reference FDT's first framebuffer interrupt is GIC SPI 245; the running
Huawei kernel exposes it as `irq_pdp`, GIC hardware IRQ 277. Its command-mode
ISR uses LCD TE bit 12, VACTIVE0 start bit 7, VACTIVE0 end bit 8 and frame-end
bit 1 in the LDI status register. Huawei signals its buffer timeline on TE and
keeps layer-buffer references across later timeline steps; the existence of an
individual interrupt does not establish that an old DMA-BUF is safe to release.
In the EMUI 9 reference, `hisifb_layerbuf_flush()` adds the current frame's
buffers to a retained list; the interrupt-side synchronization advances their
per-buffer counters only after a flush, and the worker releases entries at
counter 2. This is evidence for the reference driver's ownership sequence,
not a guarantee that two arbitrary TE interrupts suffice for a new DRM path.

`lya-dss-irq.c` provides an opt-in hard-IRQ notifier for those four events.
It saves the inherited PDP/LDI interrupt masks, masks unrelated sources while
active, and acknowledges only the selected W1C bits. The LDI window is shared
with the existing boot-display driver; this code accesses its IRQ registers,
not the refresh or RDMA registers. The host test executes the real handler
with mocked W1C registers, checking unrelated IRQs, stale parent latches and
preservation of unrelated status bits. Its V56 DT node remains disabled, and no
hardware IRQ, DRM vblank, fence or buffer release behavior is claimed yet.
V56 built successfully with the Android kernel toolchain; its linked symbol map
contains the handler, probe and registration functions, and the embedded DT
retains `status = "disabled"` and SPI 245. The two existing boot-diagnostic
section-mismatch warnings remain. This image has not been flashed.

The EMUI 9 SMMU initialization also calls the secure service
`configure_dss_service_security(DSS_SMMU_INIT, ...)` after setting TTBR0 and
before configuring its upper address bits. A four-write page-table-walk-cache
invalidation sequence (`3, 2, 5, 4`) appears in the secure-channel transition
path, but the source does not establish that this sequence alone safely
replaces a live scanout translation table. These operations remain deliberately
unimplemented pending an established quiesce and firmware contract.
The reference service encodes this particular operation directly in an SMC:
`x0=0xc500aa01`, `x1=0xabcde0`, `x2=2` (DSS master), and
`x3=0x55bbcce7`. This identifies the firmware interface but does not establish
that it is safe to call while the bootloader display is active, or whether the
newer firmware retains identical behavior; no SMC has been issued by ACK.
The selected HarmonyOS 4 `hisi_dss_smmu_base.c` preserves the same ordering
(TTBR0, `dpufb_atf_config_security(DSS_SMMU_INIT, 0, 0)`, then FAMA high
address bits), and the same non-secure command-list reload values. The
implementation of its ATF wrapper and live replacement semantics still need
separate confirmation.

## Retained D2 bypass observation

`lya-dss-observe.inc` adds a read-only, opt-in observation after the existing
retained-pipeline guard. It reads the retained RDMA control, DSS SMMU control
and both candidate stream sets, 0–3 and 21. V58 and V60 were compiled before
this correction and include only 0–3; neither image was flashed. The optional `--experimental-dss-observe` kernel
preparation compiles the observer but does not add the required
`huawei,diagnostic-d2-smmu-read` property. It therefore performs no MMIO when
that property is absent. Host tests execute the actual function and verify the
property guard, fixed read offsets and failed-map path; they do not establish
that the SMMU register window is clocked and safe to access on the device.
V58 built successfully, and its embedded DT has no activation property. The
observer has not been enabled or run on hardware.

Reference Android on 2026-11-13 exposed neither `/dev/mem` nor toybox `devmem`;
no register measurement was obtained there. Its active Huawei pipeline would
in any case not establish what the bootloader leaves behind for an ACK boot.
Any future enabled observation must account for the unknown SMMU clock state,
record the boot identity, and retain the existing recovery procedure.

## Contiguous DMA-BUF allocator candidate

`lya-dss-dma.inc` adds an opt-in GEM DMA allocator to the retained display DRM
node. It uses standard GEM DMA allocation and PRIME import/export, requires a
32-bit DMA mask, rejects an already attached IOMMU domain, and rounds dumb
buffer pitch to 16-byte hardware alignment with overflow checks. The V59
experimental build requests 128 MiB of CMA; that reservation is a kernel-wide
boot-time change even though the allocator property remains absent. Imported
buffers must have a contiguous DMA mapping as required by the standard helper.
No physical bypass, cache coherency, Panfrost import, CMA placement or real
allocation has been tested. The retained display still copies the buffer into
its boot framebuffer; selecting this allocator alone does not achieve direct
scanout.

The same ARM64 DMA address may still differ from a physical address due to DMA
translation. Before direct programming, the driver must prove the retained D2
stream is in bypass and that the display's DMA address corresponds to the
physical bus address, then bind actual frame-completion and fence handling.
The standard PRIME helpers do not prove that an arbitrary imported buffer is
safe to scan on this device. `scripts/test_ack_dss_dma.py` exercises the
actual opt-in selector, DMA-mask/IOMMU guards, alignment and overflow checks
against host stubs; it does not exercise the Linux DMA API or hardware.
V59 built successfully with those functions linked and with CMA and the GEM DMA
helper enabled in the resolved configuration. The embedded device tree lacks
the property that selects the allocator. It has not been flashed.

## Display-to-Panfrost DMA-BUF diagnostic

`lya-dma-share-test.c` is a small freestanding ARM64 diagnostic for a later
combined bring-up boot. With explicit `--run`, it locates the primary DRM
node named `lya-boot-display` and a render node named `panfrost`, allocates a
256-by-256 dumb buffer, exports it as a DMA-BUF and imports it into Panfrost
with the standard PRIME ioctls. It then closes the imported GEM handle and
DMA-BUF and destroys the originating buffer, including on error paths. It does
not modeset, write the buffer, submit a GPU job, access persistent storage or
reboot. Exact device names and normal DRM permissions are still required.

`scripts/build_ack_dma_share_test.py` builds the static binary in
`work/kernel-ack-6.18/display-port/`; source, compiler and binary hashes are
recorded in `reports/ack-dma-share-build.json`. The host test invokes the actual
program with mocked syscalls, including nonsequential node numbering, missing
GPU, failed allocation/export/import and cleanup. The binary is not included
in the boot image, has not run on the phone and cannot prove GPU rendering,
cache coherence, real display scanout or page-flip synchronization.

For direct scanout, the Huawei V501 online commit holds the overlay MCTL mutex
while applying channel settings and releases it before the single-frame update;
for OVL0 the reference mutex register is DSS base + `0x10804`. The reference
then retains the submitted layer buffers and advances their retirement counters
on TE only after a flush. A direct implementation must determine the retained
boot pipeline's actual MCTL/channel configuration before using that sequence.
The ACK's default atomic commit tail calls fake-vblank handling and later
cleans up plane state even after its bounded vblank wait; it cannot by itself
prove that the previous buffer is no longer being read. Real completion and a
safe timeout/retirement path are still required before removing the CPU copy.

The newer HarmonyOS 4 DFC source and Kirin980 register definitions agree with
the EMUI 9 reference for the four 32-bit RGB formats and red/blue swap rules.
`lya-dss-format.h` computes candidate RDMA/DFC register fields for DRM ARGB,
XRGB, ABGR and XBGR while preserving unrelated bits. Its host test compares the
reference tables and enum values and exercises the actual mapping and error
paths. The extracted sources and hashes are recorded in
`reports/huawei-harmony4-dss-format-reference.json`. This helper has no live
consumer yet and makes no MMIO writes; retained overlay alpha/blending and
actual pixel colors still require device verification.

For the future direct plane, ACK's `drm_gem_plane_helper_prepare_fb()` already
attaches the producer's DMA reservation fence (or respects an explicit fence),
and the atomic commit code waits for it before programming planes. That covers
producer-to-display ordering only. It does not create a display-completion
signal, prove a particular IRQ corresponds to the submitted buffer, or prevent
the default commit tail from eventually cleaning up after a timed-out wait.
The consumer-to-producer side therefore still needs a real completion and safe
failure path before direct scanout can be enabled.

## Proposed direct register sequence

`lya-dss-direct.h` now contains an experimental direct-present sequence rather
than a CPU copy. It validates the full-screen geometry, 16-byte stride,
32-bit range, supplied physical/DMA-address agreement, expected current RDMA
address, both possible stream-bypass sets and retained MCTL channel selection.
Only after those guards does it program the candidate buffer address, stride
and RDMA/DFC format under the OVL0 MCTL mutex, flush the physical channel and
request a panel refresh. The reference-checked register offsets and modeled
write order are exercised by `scripts/test_ack_dss_direct.py`.

The helper is not included in or called by the current DRM driver. It cannot
itself prove buffer contiguity, pinning, DMA cache ownership or a producer
fence, and it does not signal frame completion or release buffers. Those remain
mandatory responsibilities of the atomic driver and IRQ path. The calling
driver must also own the D2 and MCTL registers exclusively; its guard reads
and lock acquisition do not arbitrate with another writer. The sequence,
physical/logical stream mapping, retained alpha blend and MCTL assumptions are
not hardware verified; a successful host test does not make it safe to flash.
V62 compiles the core into the kernel and contains the exported
`lya_dss_direct_execute` symbol, but there is still no device driver calling it.
The embedded GPU and DSS IRQ nodes remain disabled. The build report is
`reports/ack-dss-direct-v62-build.json`; no device test was performed.

## Experimental display-read fence

`lya-dss-fence.c` implements a refcounted DMA fence and an adapter for the
PDP interrupt notifier. It serializes to one outstanding presentation and
only signals after a later observed `VACTIVE_START` followed by a separate
`FRAME_END`. An unsubmitted fence can be canceled; an armed fence has no
forced timeout, so a missing IRQ cannot silently release its buffer. The fence
owns its own spinlock, allowing external fence references to outlive the
tracker after the interrupt source has been detached. Host tests cover stale
and coalesced events, cancellation, serialization and reference lifetime.

This is not yet a valid pageflip or a production release fence. The IRQ
handler timestamps servicing, not the hardware's latch time, so a previously
latched event serviced after arming can look new. A future KMS integration must
quiesce and clear old IRQ state and establish that this IRQ sequence means the
specific DMA read has completed. No dma-resv attachment, DRM event, physical
IRQ behavior or display buffer reuse has been verified. The bridge is not
registered with an IRQ source and no real buffer is attached to this fence.
V63 built successfully with the fence, bridge and IRQ entry points linked;
its GPU and IRQ nodes remain disabled. See `reports/ack-dss-fence-v63-build.json`.
The candidate has not been flashed.

## Experimental gated submission

The IRQ owner now provides a process-context gate: it serializes the caller,
waits for a running IRQ handler, masks the owned interrupt sources and clears
only their latched status. The direct-submit helper claims the pending fence,
gates the IRQ, programs the candidate registers, clears latched events again,
arms the fence and finally unmasks the IRQ. An in-progress claim cannot be
canceled by another caller. Once register writes have occurred, an error must
not be interpreted as permission to reuse either buffer. Host tests exercise the
actual helpers with mocked register, IRQ and fence operations.

This ordering does **not** establish that the old scanout has stopped or that
the observed frame end releases the new buffer. The future DRM caller must
exclusively own the display registers, prove the previous display read is
complete, wait for producer fences, pin buffers, and attach the display-read
fence to the buffer reservation before submission. An event lost while masked
can leave the fence unsignaled and requires recovery. IRQ latch timing, the
bootloader's first frame, DMA-resv integration, pageflip events and the physical
register sequence remain unverified. No direct-scanout DRM consumer is present;
GPU and display IRQ nodes remain disabled until a combined hardware test is
ready.

V64 built successfully with these helpers linked; the embedded GPU and IRQ
nodes are still disabled. `reports/ack-dss-submit-v64-build.json` records the
build and `reports/ack-dss-submit-host.json` the host checks. The image has not
been flashed or tested on the phone.

## DMA-BUF reservation preparation

`lya-dss-resv.c` supplies the implicit synchronization step for a single
scanout buffer. While holding the buffer reservation lock, it snapshots all
existing producer/write fences and publishes the display READ fence. This
ordering prevents a later implicit writer from passing the display read and
avoids including the display fence in its own producer wait. The caller must
wait for the returned producer fence and any separate explicit input fence,
keep the buffer pinned and cancel only when no registers were programmed.
On allocation or reservation errors the unpublished read fence is canceled.
The host test covers ordering and failure cleanup using modeled primitives.

This helper is not called by KMS yet. In particular it does not prove a DMA
address is contiguous or display-accessible, attach explicit release fences to
Android, or establish when the display read actually ends. The real hardware
completion and shutdown semantics remain prerequisites for connecting it.

### Huawei buffer lifetime comparison

The selected official HarmonyOS 4 `hisi_overlay_online.c` increments the
buffer-sync refresh counter in the online commit and flushes the locked layer
list after starting the configuration. In `hisi_fb_isr.c`, the command-mode
TE handler invokes `buf_sync_signal`; `hisi_fb_buf_sync.c` advances layer
lifetimes only when `layerbuf_flushed` was set and its deferred cleanup keeps
layer buffer references until their timeline reaches two. The same sync source
also has separate release and retire fences with timeline thresholds.

This is evidence that the one-presentation `ACTIVE_START`/`FRAME_END` fence
above is **not yet justified as a buffer-release fence**. It must not be wired
into live KMS as such. A compatible lifetime design needs multiple in-flight
frames, separately defined retire/pageflip and buffer-release events, and
hardware evidence for the retained boot-panel path. Two increments in the
Huawei layer-reference bookkeeping do not by themselves prove that two TE
interrupts are a sufficient release rule for this ACK path.

The compared extracted source hashes are `80ff33b1e8cab195531aebc02ae53302e1f45c8ca62fb463de983a39d1c11b11`
(`hisi_fb_buf_sync.c`), `7474ace0d1aef9f85a04363c2608e2be117cec6395f5427c600a8946b13cb6e9`
(`hisi_fb_isr.c`), and `9fdbd36e228105a559de6d000d5f28d93817921ba0182af10143ca19c1fb1977`
(`hisi_overlay_online.c`). They are in `work/reference/huawei-lya-harmony4/`.

V65 builds and links the reservation helper with the existing experimental
submission code. GPU and IRQ nodes remain disabled, the full handoff and
2400-second watchdog are retained, and no hardware test was performed. See
`reports/ack-dss-resv-v65-build.json`.

## GPU guard: stalled shutdown and uncertain firmware state

The experimental resource provider now invokes the kernel hardware-protection
shutdown path with a five-second emergency fallback when temperature sensing or
the minimum clock vote fails during GPU operation. The same protection is
requested if a firmware power-on or power-off transaction fails and the domain
state may be unknown. This addresses the case in which an orderly userspace
shutdown command starts but does not complete. The kernel's protection requests
are globally one-shot: a previously pending protection request takes precedence.

The host test exercises the actual callbacks with mocked temperature, clock,
firmware and shutdown interfaces. The sensor calibration, GPU power sequence,
kernel poweroff implementation and forced shutdown are not yet verified on
the phone, and this guard does not substitute for a validated thermal policy.

## Imported DMA-BUF physical identity check

The opt-in CMA DRM driver now validates imported DMA-BUF scatterlists before
passing them to the GEM DMA import helper. It checks physical segments and
DMA-mapped segments independently, requires contiguous coverage of the whole
buffer at the same base address, rejects non-page-backed entries, and enforces
the 32-bit display address range. This rejects a contiguous IOVA backed by
fragmented physical pages, which would be unsafe for the proposed bypass path.
The DMA attachment supplies the mapping and lifetime; the check does not set
up or prove the DSS SMMU bypass, handle cache ownership or prove scanout/fence
completion. The opt-in CMA backend is disabled in the
embedded DT, and this is not yet a direct-scanout implementation.

The same candidate driver now creates local CMA GEM objects without publishing
a handle first, obtains the backing scatterlist and checks that the complete
page-rounded object is physically contiguous, within 32 bits and identical to
the DMA base address. Failed checks drop the unpublished object. Imported
buffers use the separate physical and DMA segment checks described above.
This is a host-verified address precondition only; it does not establish the
live hardware's SMMU, coherency or release behavior.

The opt-in CMA backend now also runs a real DRM plane atomic check after the
existing sysfb check. For a visible plane it requires one linear RGB plane,
full-screen source and destination geometry without rotation, a supported
32-bit RGB format, aligned stride and an in-bounds 32-bit DMA range. This
bridges the checked GEM allocations/imports to the actual plane state, but it
still invokes the shadow-copy update. No direct register writes, pageflip
completion or device evidence result from the atomic check alone.

The current sysfb driver also uses the default atomic commit tail. In ACK that
tail invokes `drm_atomic_helper_fake_vblank()` for CRTCs marked `no_vblank`
and cleans up plane state after its normal wait. That behavior is suitable
for the current software-copy path but cannot be treated as a hardware frame
completion or buffer release for direct scanout. The direct implementation
must provide a real interrupt-backed event and retain the old scanout object
until an independently established safe release point.

## Opt-in TE-backed DRM vblank prototype

The generated display driver can now be built with an optional IRQ-backed
vblank adapter. When a future DT explicitly enables `huawei,experimental-dss-vblank`
and supplies `huawei,dss-irq`, it subscribes to the existing PDP IRQ owner,
counts TE interrupts using the DRM vblank core, and arms active commit events
for a subsequent TE. The old build continues to use software vblank when the
property is absent. This prototype still uses the shadow-copy plane; CRTC
disable completion may be sent in software, and DRM's vblank-off path may
flush queued events. Neither TE nor those completion events are a verified
DMA-BUF release fence. The DT property and IRQ node remain disabled, and no TE
or pageflip event has been observed on hardware.

## Two-buffer diagnostic retention prototype

An opt-in DRM `prepare_fb`/`cleanup_fb` path now reserves at most two validated
GEM objects. It snapshots implicit producer fences while publishing a display
READ fence, merges any explicit input fence, and pins the GEM object before
commit. If a prepared update is abandoned before it is marked programmed, its
reservation and object reference are canceled. Once marked, the diagnostic
keeps the object and an unsignaled read fence until reboot; another use of that
object and any third object are rejected. The mark is currently placed before
the **existing shadow-copy update**, not before a direct RDMA update. This is
a bounded diagnostic staging mechanism, not the final Android buffer recycling
scheme. Clients using explicit synchronization must also honor the release
fence; an implicit reservation fence cannot force an unrelated explicit-sync
client to wait.

The DT property `huawei,experimental-dss-hold` is absent. The host mock test
covers producer-fence merging, two-slot limits, cleanup on failures and
non-release after the mark. Neither real hardware ownership nor reboot cleanup
has been tested. The IRQ-driven direct path must not signal a release based on
the current unverified frame-end condition.

## Direct KMS diagnostic candidate

An explicitly opted-in, two-buffer diagnostic update now connects the DRM
plane to the experimental RDMA register sequence. It requires the checked CMA
allocator, diagnostic retention and TE IRQ provider. The copy branch is
bypassed in this mode: the driver requests a refresh of the current retained
frame, waits for a new VACTIVE_START interrupt, gates and clears the owned IRQs,
retains the new buffer and programs RDMA through the existing guarded sequence.
The old and new objects remain pinned with unsignaled read fences. A guard or
timeout stops subsequent updates; no timeout releases a buffer. This is a
compile/host-tested candidate, not a verified synchronization algorithm.

The reference also waits for VACTIVE_START in its command-mode path, but this
does not prove that the simplified sequence is equivalent: MIPI resource
handling, physical/logical SMMU stream selection, event ordering, actual DMA
visibility and display completion still need device evidence. In particular,
TE events and disabled CRTC events must not be used to release these buffers.
The new DT property `huawei,experimental-dss-kms-direct` is absent and neither
GPU nor display IRQ is enabled in the integration build. No device register
write has been made by this candidate.

The direct diagnostic additionally reads the programmed RDMA address and stride
back after the register sequence, reports the values and active-start counter
in the kernel log, and stops further updates if the readback differs. A
matching register readback is not proof that the controller fetched or visibly
displayed the buffer. GPU job completion, IRQ timing and physical pixels must
still be observed in the same diagnostic boot.

## Deferred diagnostic probe and native return watchdog

An optional one-way probe gate now covers the Mali platform device, its
resource provider and the PDP IRQ provider when their device-tree nodes carry
`huawei,diagnostic-defer-until-armed`. A separate opt-in PID1 hook accepts a
root-owned marker, verifies the reference kernel and ramdisk hashes and their
read-only block flags, checks the diagnostic gate is initially closed, and
starts the existing readiness-handshaked return watchdog before arming the
gate and requesting the two provider probes. It blocks Android handoff once
this diagnostic is armed and requests recovery if the watchdog child dies.
The parameter is root-writable and is an operational guard, not an adversarial
security boundary.

The gate and supervisor have host-mock coverage, but their combined live probe
ordering, device names, watchdog behavior, GPU power and display interrupt
path have not been tested. The V75 integration does not enable the relevant
DT nodes or diagnostic properties; no real probe has been released.
# Joint GPU diagnostic preparation (2026-11-14)

V77 was subsequently tested on the physical phone. Panfrost identified the
Mali-G76 and Mesa rendered and read back two buffers; two Panfrost job IRQs
were observed. The DSS interrupt source also fired. The first direct display
update returned `-ENODEV` from the guarded path, and the following pageflip
failed. The existing messages do not distinguish a retained RDMA geometry or
address mismatch from an SMMU-stream mismatch. DRM also warned while cleaning
up the failed atomic update. Android and both reference partition hashes were
verified again after the test. See
`reports/kernel-ack-keymint-test-v77-device.json` for the precise evidence.

The next diagnostic adds register snapshots when that guard fails and drains
failed-commit bookkeeping events without claiming a hardware pageflip; held
buffers remain pinned until reboot. These changes are host-tested, but the
next diagnostic has not yet established a working direct scanout.

V78 recorded a matching retained RDMA address and geometry, with global SMMU
control `0x000f8031`, streams 0–3 `0x000000bc`, and stream 21 `0x00000001`.
The error handling completed without a kernel warning. Huawei's Kirin980 V501
table associates the measured physical D2 RDMA offset `0x50000` with channel
row 6 and stream 21; the older Huawei driver explicitly identifies bit 0 of
`SMMU_SCR` as global bypass. The next candidate requires that global bypass
and stream 21 bypass both remain set, and does not rely on firmware page
tables. These are source-backed diagnostics; display output and safe buffer
reuse still require hardware evidence.

V79 was not flashed: before writing, the live reference battery learned a new
cycle and full-capacity value, invalidating the model baked into that build.
For V80, the native GPU diagnostic omits the Android battery `power_supply`
model instead of accepting a stale model; its CPU-temperature guard, battery
temperature observation, charge observation and recovery watchdog remain.
This diagnostic configuration is not an Android product configuration.

V80 passed the SMMU guard but stopped at the MCTL guard with `-EBUSY`.
Read-only MMIO inspection during that same boot gave MCTL mutex `0`, channel
mutex `1` and overlay enable `0x102`. The OVL0 enable bit is set, while the
earlier guard had demanded exactly `0x100`. V81 also accepts the observed
`0x102`, keeps all other guard checks, and never writes that register. V80
remained untainted; all eight CPUs, the three `schedutil` policies and UFS
HS-Gear3 with two lanes remained available. Reference Android and partition
hashes were checked after the test.

V81 rendered two distinct DMA-BUFs on the Mali and displayed the first red
frame directly. Immediate readback returned the old boot address and stopped
the second flip, but a later read showed the address had changed to
`0x90a00000` and the camera captured the red frame. This supports one observed direct
frame, not a successful pageflip or safe reuse. V82 waits for a fresh
ACTIVE_START after programming before checking the new address and stride;
the buffers remain retained until reboot. The delayed-read case and timeout
are covered in the host model and still require a device test.

V82 completed both presentations. The kernel reported addresses `0x90a00000`
and `0x91c00000` and a later pageflip event; the camera showed red followed by
green. The GPU job IRQ fired twice, all eight CPUs and UFS HS-Gear3 remained
available, and the reference Android and partition hashes were verified on
return. The retained-buffer restriction still applies. In a repeat run the
dynamic kprobes recorded zero events despite a rising display IRQ count; the
cause is unknown, so that trace does not establish interrupt order. V83 adds
an explicitly opted-in, diagnostic-only trace of actual IRQ bits and the
current RDMA address; it does not release buffers or change the display path.

V83 recorded the actual interrupt sequence in tracefs. For each new buffer,
the first event with its RDMA address included ACTIVE_START; a later event
with the same address included FRAME_END and ACTIVE_END. The old buffer was
not reused in that run, so this observation alone does not prove safe DMA
retirement (`reports/ack-dss-irq-v83-order.json`). The V84 diagnostic tests a
conservative candidate: after observing the new address and ACTIVE_START, it
requires a further FRAME_END with that same address before signaling the
previous buffer's read fence. The current buffer remains held; timeout,
address mismatch and errors retain both buffers. This path is explicitly
opted in by DT and is not yet established as production-safe.

The combined V76 diagnostic kernel and its two-buffer GLES/KMS test bundle
were built, but V76 was **not flashed**. The live battery preflight rejected it:
reference Android now reports a learned full capacity of 3,866,458 µAh,
compared with the 4,013,409 µAh used by V76. A new read-only capture is in
`work/touch-battery-port/power-state-v77/capture.json`; V77 uses that value.
The reference kernel and ramdisk were unchanged when this rejection occurred.

The new Mali system and vendor images and the diagnostic archive were staged
as verified, unencrypted files on the phone. The earlier system and vendor
images are retained under names beginning `system-prior-8f57` and
`vendor-prior-4e4a`. This preparation does not prove that Panfrost, GPU power,
the display IRQ or direct scanout work on hardware. The direct path remains a
two-buffer diagnostic that retains submitted buffers until reboot; it is not
yet a production Android scanout path or a proven buffer-release protocol.
