**Current milestone of 13. November, V41:** Physical touch events and a visible side
change are documented. True Huawei battery values reach Android Health and
BatteryService; the green full icon matches the measured 100 %. The surface remains
very slow. Additional cables and unloading tests were omitted on user request; the step is
completed as a prototype milestone. Details: [Touch and
battery](ack-touch-battery.md).

**Milestone of 13. November, V32:** LineageOS 24 / Android 17 starts on ACK 6.18 with
visible Google setup interface on the real display and tested USB ADB (4 MiB per
direction, hash comparison). Screenshot, camera and live build ID are checked. It
remains a diagnostic setup with volatile data and automatic return; Details: [Graphic
integration](ack-graphics-integration.md), [Equipment
verification](../reports/kernel-ack-keymint-test-v32-device.json).

# Experimental kernel with newly built modules

**New user decision from 9. November:** The active port now uses ACK `android17-6.18`.
This report remains the historic Huawei 4.9 diagnostic basis. The [New bring-up
plan](kernel-ack-bringup.md) is decisive; the 4.14 revaluation described below is
therefore obsolete.

**Current audited ACK status as of 13. November:** Android 17 / SDK 37 runs with
authenticated root USB ADB on ACK 6.18 and SELinux Enforcing. UFS, DRM and the
physical lineage boot animation are occupied. In the V26 trial, BatteryService and
HintManager start with AOSP reference HALs; Window, activity and package services are
registered. The software KeyMint path enables this bring-up without a finished Huawei
TEE port. V28 shortens the ART initial run to 1.7 s with a temporary `skip` mode. V29
launches AudioService with the AOSP reference audio APEX. V30 confirms the regular
AOSP - 4 -GiB-Dalvik-Heap values. Its FontManager is waiting for file pages on
FreeType; the ANR and kernel stacks are backed up. V31 Confirmed with standard timeout
multiplier 5 a successful FontManager initialization in 103 s and boot phase 600. After
that, NetworkStats fails due to a lack of AF_KEY ( `CONFIG_NET_KEY`); V32 complements
this standard GKI option. The official HarmonyOS 4 sources and the EMUI 12.0.0.142
binary are now additional Huawei driver references. **Android interface and boot
completion have not yet been proven.** Real Huawei batteries and power management and
other hardware remain open. [Current Graphics/Framework
Integration](ack-graphics-integration.md), [V29 Equipment
detection](../reports/kernel-ack-keymint-test-v29-device.json), [Labour
rules](../AGENTS.md).

As of 2026-11-09. A common new build of Kernel, `balong_modem`, `sw` and
`hisi_dummy_ko` is a technically based way of investigating: the selected Linux module
sources are present, and new modules could use the same compiler, header and layout
decisions as their new kernel. This eliminates the requirement to reproduce exactly
the unknown stock module ABI. Compatibility with the unchanged vendor userspace, modem
firmware and TrustZone remains an open question.

The **first separate experimental candidate passed the full `Image.gz modules`
build**. The build with MADV and first BPF backports also exists; all three modules
are jointly built, signed and tested. His first hardware boot test on 8. November
remained permanently at the unlocking indication. The further text diagnosis has now
found and fixed an error at the C- and assembly interface of the memory driver.

**Last fully tested result (newer intermediate status below):** The own kernel now
additionally checks the natural memory orientation of legacy XADD32/64. Insist on the
device 621 pure admission examinations in interpreter-, JIT - and hydrogenated JIT
-mode: 234 allowed and 387 rejected programmes; none of these approval programmes are
carried out. Execution tests to date continue: 99.114 BPF calls, 342 CLAT packet
cases, 82 helper cases and 15 regression runs. EMUI starts completely, SELinux remains
`Enforcing`. Modules and Ramdisk are unchanged; only the core elimination has been
changed. **LineageOS itself and Google login have not yet been tested**; the full
Android 17 - BPF and loader path remains open.

The baselines `work/kernel/source` and `work/kernel/source-restored` remain unchanged.
The unchanged results of the first experimental candidate are below
`work/kernel-experimental/baseline-before-madv/`. The previous [Baseline build
finding](kernel-build.md) continues to apply.

## New interim status and re-evaluation of the route

On demand for overall progress, the prioritization is reviewed: The functioning Huawei
4.9 kernel remains fallback base, but further individual BPF return portations are not
automatically continued as the most economical way. The next comparison is to evaluate
the concretely missing EMUI - 9 vendor interfaces of the existing Kirin980-4.14 tree
against the remaining 4.9 network dependencies. A current ACK would also require a
much more extensive hardware porting; their lower overall effort is also not
documented. The earlier base decision documented below is thus again open.

The most recent `BPF_PROG_QUERY` candidate is built, tested together with its modules
and launches EMUI. Its complete device matrix is **failed**: The test groups already
inherit EMUI's non-rewriteable programs (IDs 1/2). The test initially adopted empty
effective attachments. The root attachments were not changed; all own groups were
removed and JIT settings reset. A previously incorrect ARM64 directory flag in the
fixture has been corrected. The host verification of the actual query functions passes
with 384 combinations, user copy and authorization errors and five detected error
mutations.

After this BPF query attempt, Kernel `bada79b0…` and Ramdisk `47f221ca…` were from
`artifacts/kernel-bpf-query-20261109/`. The fully verified previous sentence
`4792739f…` / `8ebb7b94…` remains. The later state query has a different boot ID than
the first test; the cause of this interim restart has not been investigated. Both
observations are documented separately. XADD - /CLAT-/Alignment-device regressions
have not yet been repeated on the Query candidate. This is an intermediate stage of
development, not a new release.
[Checkpoint](../reports/kernel-bpf-query-checkpoint.json), [Query
contract](../reports/kernel-bpf-query-contract.json), [Host
testing](../reports/kernel-bpf-query-host-tests.json).

## Hardware tests on 8. /9. November

### Current kernel: Alignment test for nuclear access

[Patch
0016](../patches/kernel-features/0016-bpf-enforce-legacy-atomic-alignment.patch)
checks the orientation of `BPF_XADD` before the previous memory checks. For shifted
map pointers, the old verifier must prove a single known offset; Base shift and signed
instruction offset are checked together. Atomic accesses to packet data and packet end
are rejected. The existing tests for unchanged map pointers, stacks, bounds and
ordinary loads/stores remain byte-like.

This is deliberately conservative: even masked **variable** mapoffsets are rejected if
the old interval model does not provide a single value. Modern Tnum tracking, Fetch
/Bitwise-/Exchange-Atomics and a general security rating of the old verifier are not
covered. JIT emitter, HHEE path, configuration, module ABI and system images are
preserved.

Host verification uses the actual verification functions with controlled readability
and memory callbacks. It consists of 399.072 assertions for both configurations of
common unaligned accesses; four error mutations are detected. The previous helper,
change head and TEST_RUN host exams also pass. Complete Verifier approval is
additionally checked on the device, as the host callbacks are not a replacement for
this.

Per interpreter, normal and hardened JIT, there are 207 admission cases: 78 allowed
programs and 129 programs to be rejected. The test loads its own programs, reads their
metadata including the actual JIT mode and closes all descriptors. **It does not
execute any of the programs.** Among other things, it checks displaced map pointers
with cancelling offsets, variable ranges, stack and packet pointers, bounds,
uninitialized stack and reserved fields. Ordinary unaligned loads remain allowed.
Rejected programs must also provide the respective expected verifier diagnosis.

The first test run passed 206 cases and stopped at the last one because of an
incorrectly expected diagnostic text: `imm=1` is already rejected by the outer
`BPF_STX` guard. The test was expected there `BPF_XADD`. Only this expectation has
been corrected; Kernel and test matrix remained the same. The original run and fixture
are preserved in `work/kernel-bpf-atomic-align/admission-first-diagnostic/`; the
[Result of correction](../reports/kernel-bpf-atomic-align-fixture-correction.json)
captures the unchanged kernel and original fixture hashes.

On the same boat, the XADD execution tests pass again: per mode 270 serial cases and
32.768 parallel calls to four CPUs, in total 99.114 calls with exact counters,
protection bytes and program metadata. The four unchanged CLAT ingress sections
consist of 342 packet cases across all three modes and 82 direct helper cases. All 15
further regression runs persist. Test module, children and own FDs are released; the
four JIT systems are reset to their initial values.

Boot ID `3509375f-4b8b-4972-98bd-10c392051fe9` remains until 318,60 seconds. The
secured early and late protocols confirm DSP - /Modem- signature checks; the tested
fatal markers are missing. SELinux remains `Enforcing`, Modulhashes and partition set
agree. The already known HHEE diagnoses in the test module remain separate. Taint
stays at 512 before the module and rises to 4608 through the external test module. The
final screenshot shows the normal EMUI lock screen; Battery 31 percent, at the charge.

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `4792739fa8929806fc61f776bc85f1c9f05d7c07f12242958881d6d2d0859764` |
| unchanged `recovery_ramdisk.img` | `8ebb7b94c47344460619f3b9167540f277f1f3b16aa9e0f8a6f859973d55a7d6` |

Artifacts: `artifacts/kernel-bpf-atomic-align-20261109/`. The previously tested XADD
kernel `8c0eb8de…` is still available as a fallback image. The next porting step again
affects the specific Android 17 socket /Cgroup-/Map-Vertrag; the platform version
check is not cancelled.

[Gesamtbericht](../reports/kernel-bpf-atomic-align.json),
[host check](../reports/kernel-bpf-atomic-align-host-tests.json),
[acceptance checks](../reports/kernel-bpf-atomic-align-admission-runtime.json),
[XADD-Regression](../reports/kernel-bpf-atomic-align-runtime.json),
[CLAT-Regression](../reports/kernel-bpf-atomic-align-clat-runtime.json),
[weitere Regressionen](../reports/kernel-bpf-atomic-align-baseline-regression.json),
[Start and late protocols](../reports/kernel-bpf-atomic-align-device-test.json).

### Kernel: Legacy XADD and Real CLAT - JIT execution

[Patch 0015](../patches/kernel-features/0015-bpf-arm64-add-legacy-xadd.patch) Complete
only non-returnable `BPF_STX|BPF_XADD` with `imm=0`,  32 - /64-Bit-Addition and
naturally aligned memory. The ARM64 sequence `LDXR/ADD/STXR/CBNZ` does not require an
optional LSE; a separate W12 status register protects source and address when
repeating. Signed offsets and overflow modulo 32/64 bits are considered. HHEE /Token,
blinding, tailcalls, budgets and kernel configuration are retained. The old Verifier
does not fully enforce natural alignment on certain types of pointers; in the patch at
that time 0015 this limit was not yet fixed. The separate Verifier change described
above complements this verification.

The real emitter /encoder check consists of 429.741 assertions, 135.168 encoder
vectors and 1.944 QEMU executions, of which 972 forced repetitions after `CLREX`. Four
error mutations are detected. All BPF register pairs including aliasing, signed offset
limits, protection bytes and x26 tailcall state are checked. The existing JIT, HHEE
and 17 tailcall tests pass again.

On the device, there are serial cases for both widths, five offsets, nine source
registers and three value pairs per interpreter, normal and hardened JIT 270. Four
CPU-bound processes additionally perform 32.768 BPF calls with both atomic latitudes
per mode. The final counters are exact 32.768 or 98.304; no updates are lost in this
load test. All 64 KiB map protection bytes, nine scalar registers and the stack key
vote. These are ** 99.114 BPF calls** over three modes. Each 271 program metadata set
occupies the desired mode; the program tags remain the same across all modes. Children
are completely collected and all their own descriptors are closed.

The first device fixture was rejected by the old Verifier before execution: the
resubtraction of a map address lost its bounds. Only the test was switched to a typed
stack spill/reload; Kernel and Verifier were preserved. Direct maintenance of the
basic register is separately documented by QEMU. The first finding remains in
`work/kernel-bpf-xadd/fixture-v1-verifier-rejection/`.

The four original compiled CLAT ingress sections for RAWIP /Ethernet and 4.9/4.14
together 114 real packet cases per mode, total 342. Normal JIT reports 1.920 – 2.688
byte, hardened JIT 3.160 – 4.192 byte; the native module simultaneously confirms
`prog->jited=1`. In the interpreter remains `jit_len=0`. Packet bytes, checksum states
and real map packet /byte counter are correct. In addition, 82 direct helper cases
including six detected error mutations. All seven CLAT runs end with discharged test
module.

Boot ID `4694a13a-1de1-41e4-b3d7-5799d46b2877` remains until 404,77 seconds; 15
existing parcel /object, helper and JIT regressions exist. SELinux is `Enforcing`;
DSP - and modem signature tests pass, tested fatal markers are missing. The module
HHEE diagnostic messages previously observed remain separate from this. Taint only
increases from 512 to 4608 on the test module and remains unchanged afterwards. JIT,
hardening and Kallsyms are again 0, the limit is 33.554.432 bytes; the partition set
remains the same after the test.

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `8c0eb8de177cb40c96dd61d3de5de8086f5c98f925e770b5d1c1b1fb3506834d` |
| `recovery_ramdisk.img` | `8ebb7b94c47344460619f3b9167540f277f1f3b16aa9e0f8a6f859973d55a7d6` |

Artifacts: `artifacts/kernel-bpf-xadd-20261109/`. [General
report](../reports/kernel-bpf-xadd.json), [Host/QEMU
test](../reports/kernel-bpf-xadd-host-tests.json), [XADD
runs](../reports/kernel-bpf-xadd-runtime.json), [CLAT equipment
runs](../reports/kernel-bpf-xadd-clat-runtime.json), [independent XADD
review](../work/kernel-bpf-xadd/independent-runtime-review.json), [independent CLAT
review](../work/kernel-bpf-xadd/independent-clat-runtime-review.json).

The Android system images and their `clatd.o` remain unchanged. The tests do not hang
programs on interfaces and do not transfer packets. Live CLAT, Androids Loader, more
socket /cgroup contracts and comprehensive Verifier alignment rules remain open. The
following sections get the historical Helper50 and interpreter findings; Helper50 remains
a fallback point.

### Previous CLAT test bench with the Helper50 kernel

[Android patch
026](../patches/legacy/026-connectivity-fix-clat-ingress-checksum.patch) corrects only
the IPv6 -Ingress checksum delta: Helper31 has already considered the first 20
headerbytes; Helper40 therefore receives only the negative contribution of the
remaining bytes 20 – 39. An explicit 16 bit cast before the addition prevents the
one-complement carry lost by C integer promotion. Kernelhelper and Egress are
preserved.

The new signed module checks 76 corrected helper chains and six error mutations. The
original error and both incomplete corrections are detected for RAWIP and Ethernet
with `db05`, `7220` and `ee05` respectively against the independent Oracle `7b20`.

In addition, the four real ingress sections for RAWIP /Ethernet and the program
variants 4.9/4.14 are executed. Per requested mode, there are 38 or 76 cases, together
** 342 real BPF executions**. The private map counters match exactly with 38 packages/
8838 L3 bytes or 76 packages/ 17676 L3 bytes. Packet bytes, IPv4 - /TCP-/
`CHECKSUM_COMPLETE` checksums, additional checksum states, header positions, clones,
page fragments, `frag_list` and reference release are checked. This results in seven
complete runs and a total of 424 drop tests. The byte-like vanilla /GApps-Objekte are
not counted twice.

All twelve loaded CLAT programs report `jit_len=0`, even when requested normal and
hardened JIT. It is proven in the interpreter. The [Next XADD
step](../work/clat-checksum-fix/jit-next-step.json) uses the instruction positions
from the now finished image.

Boot ID `0b2e5d04-4968-4281-a7e0-04caaec2a0ac` and the Helper50 partition set
documented below remain unchanged. No restart or flash was necessary; all test modules
are discharged, Taint remains 4608, SELinux `Enforcing`. JIT, hardening and Kallsyms
stand again at 0, the limit at 33.554.432 bytes. The tests do not register an
interface and do not transmit packets; Live CLAT, fragment composition, NIC -
/GSO-Offload and Android's complete loader run remain open.

Vanilla and GApps were then incrementally rebuilt. The `clatd.o` extracted from each
finished tethering APEX has the same SHA-256 as the tested object:
`9dc614201d9cc39048698752ab97ef893290ecf02ae13c804cccb16c8a52a8e3`. Image, VINTF,
joint vendor policy and the existing netd contract exist. Current image hashes are in
[Systembuild
finding](system-build.md#incremental-new-building-with-verified-clat-correction).

[Gesamtbericht](../reports/clat-checksum-fix.json),
[Laufzeitprotokolle](../reports/clat-checksum-runtime.json),
[independent Laufzeitreview](../reports/clat-checksum-runtime-review.json),
[module and signature check](../reports/clat-checksum-module.json),
[Image-/APEX-Nachweis](../reports/clat-checksum-systemimages.json).

The following Helper50 section records the intermediate status before this CLAT
correction; its kernel remains the current fallback point.

### Current fallback point: TC helper skb_adjust_room

[Patch 0014](../patches/kernel-features/0014-bpf-add-tc-skb-adjust-room.patch) adds
Helper 50 exclusively for `SCHED_CLS` / `SCHED_ACT`: mode `BPF_ADJ_ROOM_NET=0`, flags
zero and even deltas from − 4094 to + 4094. IPv4 - /IPv6-Metadaten determine the fixed
20 - /40-Byte-Basisheader; the bytes may still contain the old format after a protocol
change. Odd deltas are rejected. Zero continues to pass through the normal test
/COW-Pfad.

COW, prefix pull, header /Checksum-Offsets and TCP - GSO - MSS are adjusted; rounded
headroom growth must not overflow any 16 bit offsets or sentinel values.
`CHECKSUM_COMPLETE` and `PARTIAL` will not be deleted lump sum. All return routes
update `data_end`; old register and spill package pointers lose their validity in the verifier
even if the helper fails.

The host test passes with 14.679 assertions, 3.416 released allocations and 15
detected error mutations. Existing helper /TEST_RUN and JIT checks exist again.
Configuration, HHEE /tokens and forced module signatures are retained. Kernel and
three modules were built and tested together. The matching Ramdisk contains new
`balong_modem` / `sw` modules; all remaining CPIO content is preserved. Kernel and
Ramdisk were verified as a couple.

Boot ID `0b2e5d04-4968-4281-a7e0-04caaec2a0ac` consists of twelve device runs:
Helper50, TEST_RUN, object metadata, and Helper43 each in the interpreter, normal, and
hardened JIT. The Helper50 sample checks 132 positive cases per mode, together 396,
with complete byte /canary check, fresh packet pointers, error limits and true
register and spill-verifier rejection.

A signed module additionally consists of 71 cases on real SKBs: IPv4 / IPv6, Ethernet/
RAWIP, four checksum states, clones, side fragments, `frag_list`, TCP - GSO and error
limits. References are checked after release; the module is unloaded again. `tainted`
is expected to increase from 512 to 4608 due to the additional out-of-tree bit. No
network devices have been registered or packets transferred; Segmentation, NIC offload
and native ENOMEM injection remain open.

The separate CLAT chain from Helper31/40/50 exists only with `CHECKSUM_NONE` (two
cases). RAWIP and Ethernet with `CHECKSUM_COMPLETE` both provide `db05` instead of the
independently calculated checksum `7b20` (`EUCLEAN`, − 117). The follow-up analysis
reproduces two effects: the already distant header area and C-integer promotion in the
complement. Only both corrections result `7b20`; a production correction is not yet
built in.

The two original CLAT - ELF sections are accepted in all three requested modes: six
successful loads, unchanged instructions and Apache 2.0 license, excluding normal map
FD relocation. At JIT and hardened JIT, `jit_len=0` remains: the ARM64 emitter does
not yet support their atomic XADD64 instructions `0xdb`. Dmesg confirms the relapse to
the interpreter. This is not a JIT execution or Android loader proof.

The observation lasts until 320,78 seconds without restart, at SELinux `Enforcing`,
matching partitions and module hashes and successful DSP - /Modem- signature checks. No
tested fatal markers were found. JIT, hardening and Kallsyms stand again on 0, the
memory limit on 33.554.432 bytes. The previous Helper43 pair set and the original
fastboat kernel remain.

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `519e7913fdf73183836f15f0cd0ae2e38f7b9d2c97b1d6576c434c98ef1ed32b` |
| `recovery_ramdisk.img` | `bf9c0079b07f4f565123481bca516bf5357d3c80eade4fbb95848504cb6fcbfa` |

Artifacts: `artifacts/kernel-bpf-adjust-room-20261108/` ( 8. November UTC,
9. November local time. [General report](../reports/kernel-bpf-adjust-room.json),
   [Host tests](../reports/kernel-bpf-adjust-room-host-tests.json), [Equipment
   runs](../reports/kernel-bpf-adjust-room-runtime.json), [Real
   SKBs](../reports/kernel-bpf-adjust-room-module-runtime.json), [CLAT
   checksums](../reports/kernel-bpf-adjust-room-clat-chain-runtime.json), [ELF
   approval](../work/kernel-bpf-adjust-room/clat-elf-candidate.json), [XADD
   finding](../work/kernel-bpf-adjust-room/clat-jit-next-step.json).

### Previous Fallback point: TC-Helper skb_change_head

[Patch 0013](../patches/kernel-features/0013-bpf-add-tc-skb-change-head.patch)
complements the canonical helper 43 for `SCHED_CLS` / `SCHED_ACT`. It creates
writable, zeroed-out space in front of packet data, updates MAC metadata and
`data_end`, and disables old direct packet pointers in the verifier. SOCKET_FILTER,
XDP and CGROUP_SKB do not receive the helper.

The limitation is deliberately documented: non- GSO -Packages may be allowed after the
extension at most `SKB_MAX_ALLOC` be large; newly requested headroom is also at GSO
limited to this size. On this build, that's 16.064 bytes. Already larger GSO user data
remains allowed. There is no limit to `dev->mtu`; RAWIP with 1500 byte can therefore
get a 14-byte Ethernet header. Flags unequal to zero, overflow and too large
requirements provide `EINVAL`. A failed allocation is passed on.

The host tests run the actual helper /COW-/Verifierfunktionen with controlled kernel
stubs: 59.611 assertions, 1.855 balanced allocations and eight detected error
mutations. All 64 stack-spill slots are checked. The existing TEST_RUN regression
exists again with 55.251 assertions. Kernelbuild, three module signatures and 389
import CRCs exist. Configuration and all previous HHEE and boot fixes remain. The
Ramdisk is byteidentical to the previous candidate and was not rewritten during the
test.

Boot ID `6dbe5e4b-81bb-497b-a4f8-54833d70bd69` consists of nine device runs: Helper43,
TEST_RUN and object metadata, each in the interpreter, normal and hardened JIT. The
helper sample performs combinations of five packet sizes and five header sizes per
mode 50. It checks zero prefix, unchanged payload, reloading `data` / `data_end`,
cumulative growth, limited output and error cases. Old register and stored packet
pointers are rejected in the real Verifier with `EACCES`, even if helper flags are
invalid. Incorrect program types are rejected.

Additionally, a one-time signed module executed ten cases on real kernel SKBs: RAWIP
1500 + 14, COW clones, fragmented and simultaneously cloned data, a 20.520 -byte GSO
packet with five side fragments, zero growth and four error limits. User data, header
/Checksum-Offsets and GSO metadata are preserved as expected. After the approval of
both SKBs, it is checked that only the explicit audit reference of each fragment page
still exists; after this, it is also released. The module uses already exported BPF FD
functions, does not add a production kernel interface and is discharged again. Network
devices are neither registered nor supplied with packets. The expected out-of-tree
diagnostic bit remains set after discharge (`tainted`: 512 → 4608, exclusively
additional bit 12).

These cases do not test GSO segmentation, NIC offloads or transmission. Forced
allocation errors are only checked in the host model; the native overflow case also
hits the headroom boundary. The full Android 17 network path is still open.

The observation lasts until 309 seconds without restart. SELinux is `Enforcing`; DSP -
/modem signature checks. JIT, hardening and Kallsyms stand again at 0; the JIT memory
limit remains 33.554.432 byte. The tested kernel remains installed, the previous
TEST_RUN and original images remain for the return route.

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `4ad25e60fa3ed4c06f4cdf825868b02be52c643a9db36b26f9d7eedc51a30e26` |
| `recovery_ramdisk.img` | `b64d3a7d40da0bd9b3eecf14a9556a314321dc2bae363f5332f6ef39cdf2e007` |

Artifacts: `artifacts/kernel-bpf-change-head-20261108/`. [General
report](../reports/kernel-bpf-change-head.json), [Host
tests](../reports/kernel-bpf-change-head-host-tests.json), [BPF instrument
tests](../reports/kernel-bpf-change-head-runtime.json), [Real SKB
cases](../reports/kernel-bpf-change-head-module-runtime.json), [Module build and
Signatur](../reports/kernel-bpf-skb-head-module.json).

The next step under investigation is Helper 50 `skb_adjust_room`, which the built CLAT
programs actually need. It is not yet implemented in this candidate; see
[Source/object audit](../work/kernel-bpf-change-head/next-step-audit.json).

### Previous Fallback Point: Packet Execution Over BPF_PROG_TEST_RUN

[Patch 0012](../patches/kernel-features/0012-bpf-add-bounded-skb-test-run.patch) adds
Command 10 for `SOCKET_FILTER`, `SCHED_CLS` and `SCHED_ACT`. This allows the following
network helpers to be tested on real kernel packet buffers. Common kernel and module build,
389 import CRCs, three module signatures and the hardware test pass. The previous HHEE
and original images remain as verified return routes.

The scope is expressly limited: canonical 40-byte attribute prefix, Ethernet inputs
from 14 to 4096 bytes and maximum 1024 repetitions. `repeat=0` Explains once. Unknown
non-zero extensions are rejected. An output buffer that is too small only receives the
actually appropriate byte number, the necessary total size and `ENOSPC`; even capacity
zero does not allow an unlimited copy. `NULL` with zero capacity queries only the
metadata. This capacitance rule is more stringent than in the historical upstream
code.

The [Instrument sample](../tests/kernel/bpf_test_run_probe.c) checks return values,
packet data, real changes made by `skb_store_bytes`, relative MAC - /NET-Reads with
Helper 68, repetitions with map counters, and error and rights paths. It does not
attach programs to interfaces or cgroups and does not use redirect helpers. The
privileged kernel interface itself retains the normal side effects of approved
helpers; it is not a network sandbox. Nonlinear/GSO packets and the full Android 17
network path are not covered.

The host test performs the actual syscall and package-/Freigabecode with controlled kernel
stubs: 55.251 assertions under ASan/UBSan and four detected error mutations. The JIT
regression persists with 302.496 assertions; the 17 ARM64 tailcall cases persist again
in the emulator. These tests do not replace testing of genuine incidentality or all
verifiers and driver paths.

Boot ID `fcce1b03-e71b-4c3c-9442-08fa5d794dd9` consists of nine device runs: package
sample, object and metadata sample and previous JIT execution sample in three modes each.
Ethernet inputs with 14, 64, 1514 and 4096 bytes, real packet changes, helper 68 and
repetitions up to 1024 are executed. output buffers remain within their capacity;
Error codes, unknown extensions and the loss of rights of a child process are checked.
The old object samples were only cleaned up by the now-outdated statement “Command 10
not implemented” and parameterized to the actual JIT mode; Original files and old
results are preserved.

Stable observation lasts up to 327 seconds; SELinux is `Enforcing`, DSP -
/modem signature check exists, the modempartition is unchanged. JIT, hardening and
Kallsyms stand again at 0, the memory limit at 33.554.432 bytes. The tested kernel
remains installed.

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `5bf994a2364d28b43a328fdf040da36f3fae26c9a9a08486b6467d6987317b10` |
| `recovery_ramdisk.img` | `b64d3a7d40da0bd9b3eecf14a9556a314321dc2bae363f5332f6ef39cdf2e007` |

Artifacts: `artifacts/kernel-bpf-test-run-20261108/`. [General
report](../reports/kernel-bpf-test-run.json), [Host
testing](../reports/kernel-bpf-test-run-host-tests.json), [Equipment
runs](../reports/kernel-bpf-test-run-runtime.json), [Boat/Module
finding](../reports/kernel-bpf-test-run-device-test.json).

This historic TEST_RUN candidate does not yet include Helper 43. The following port is
now checked in the above documented successor.

### Fallback Point: JIT with Huawei HHEE release

The [local source comparison](../work/kernel-bpf-jit/hardware-failure-audit.json)
finds a concrete integration gap: Huawei's 4.14 - JIT logs the finished read-only code
to the hypervisor via `hhee_lkm_text_update`. Our 4.9 - JIT has only listed cache and
local page table operations so far. The native module loader and OASES already use the
same HHEE interface with a token obtained from the hypervisor.

[Patch
0011](../patches/kernel-features/0011-bpf-authorize-jit-text-with-huawei-hhee.patch)
complements this interface for JIT code. HHEE, token verification and existing module
paths are preserved. If the RO or HHEE release failed, no JIT entry is published; the
memory is released and the interpreter is used. 40 actual compiler driver
/helper cases and three intentional error variants exist under ASan/UBSan. Emulator
regression remains successful with 17/17 cases.

This is a reasonable correction, **no proven reason for the first restart**: The
persisted kernel text ends at 78,84 seconds; the later error did not leave either PC
or ESR. The successful follow-up sample logs loading, attachments and package
execution on an ongoing basis into local files, including partial outputs when time is
exceeded. [Current follow-up report](../reports/kernel-bpf-jit-hhee.json)

Kernel and Ramdisk are listed under `artifacts/kernel-bpf-jit-hhee-20261108/`:

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `0447ca3f6ca4ab0c6fb883865a6af6811bcfef88d028dd9a1a910d6ed3083ad0` |
| `recovery_ramdisk.img` | `7801356c70567889e1bf71c40a6e141e1c31f77e6207ac2e053af9f47203cca6` |

The boot ID `738e0462-918d-4f26-9bf5-1e44f7ca139e` is observed at least 345 seconds
without restart. All three jointly built modules pass signature verification and 389
import CRCs; the modempartition is unchanged.

There are twelve barrels on the device: each new sample, object and metadata sample, LRU
and LPM /helper under interpreter, JIT and hardened JIT. 16 Normalized program tags
match all three modes. Calculation operations, packet loads, helpers, tailcall limits
including 64 → 32 bit shortening and the existing depth 34 are actually executed. The
big test goes through 32 charging /execution and release cycles per mode.

A first 1200 - ADD vector existed normally, exceeded hardened with 29.008 translated
byte but the measured socket limit `optmem_max=20480`. `sk_filter_charge()` correctly
rejects this when appended with `ENOMEM`. The final 600 - ADD vector remains below
this limit and continues to generate more than 4096 JIT bytes. Kernel and limits have
not been changed for this. The [First
attempt](../reports/kernel-bpf-jit-hhee-runtime-attempt1.json) and [Size
analysis](../reports/kernel-bpf-jit-hhee-optmem-analysis.json) remain.

The icon sample sees the tag name during a living JIT program, hides it when Kallsyms
are disabled or hardened, and sees its removal after closing. `/proc/kallsyms` still
masks the address as zero; the test claims no shared kernel addresses.
`bpf_jit_enable`, `bpf_jit_harden` and `bpf_jit_kallsyms` are subsequently back to 0;
the JIT memory limit remains 32 MiB. Unchanged SELinux and HHEE configuration are not
a substitute for the still missing Huawei CFI toolchain and the already documented
original config deviations.

[Build](../reports/kernel-bpf-jit-hhee-build.json),
[packet check](../reports/kernel-bpf-jit-hhee-preparation.json),
[device run](../reports/kernel-bpf-jit-hhee-runtime.json),
[Symbole](../reports/kernel-bpf-jit-hhee-kallsyms-runtime.json),
[Start and protocols](../reports/kernel-bpf-jit-hhee-device-test.json).

### JIT Candidate: Android Launch Passed, Runtime Test Failed

[Patch
0010](../patches/kernel-features/0010-bpf-account-jit-memory-and-publish-symbols.patch)
complements the actual JIT memory billing, a global memory limit, privileged JIT
symbols with RCU lifetime and limited sysctls. The ARM64 tailcall check shortens
indices to 32 bit and compares without sign. `CONFIG_BPF_JIT=y` is the only effective
configuration change; JIT remains turned off on startup over `bpf_jit_enable=0`,
`BPF_JIT_ALWAYS_ON=n`.

Host tests under ASan/UBSan pass for growth, error paths, both clone return paths,
memory budget, icon management and Sysctl and iterator functions. Three intentionally
changed error paths are detected. The real corrected ARM64 emitter exists in addition
17 execution cases under QEMU. The tests partially use stubs and do not check Huawei
hypervisor release. All three modules are jointly built and signed; 389 Import CRCs
fit.

The candidate lies in `artifacts/kernel-bpf-jit-20261108/`:

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `00a9425bccbc6f7d8d8bca23722fb53f2c5b7eb86fc8938223925b60fd15c2b0` |
| `recovery_ramdisk.img` | `11992bc1a7183e915ec6e3086e450b52f1a0e8f8c3a42e1f3a1926d499bf0ba4` |

Boot ID `41e73984-d832-4ac6-9f19-a079726de369` reaches Android and WLAN - ADB.
Interpreter samples for the new computing and package-/Tailcall-Vektoren, previous object
management, LRU and LPM /helpers exist. Invalid Sysctl values do not change the
settings; the initial JIT memory limit is 32 MiB. On the first JIT mode call (
`enable=1`, `harden=0`, `kallsyms=1`) ADB was lost. The exact position between
activation, loading and execution is not recorded; a first version of the runner did
not save timeout partial outputs. That has now been corrected. The camera shows
eRecovery. Hardened JIT and real symbolic observation were not achieved.

The original kernel is written back via Fastboot. Restore and secured error logs are
tracked in [Equipment report](../reports/kernel-bpf-jit-device-test.json). This JIT
candidate is **not released**; the modempartition remains unchanged.
[Build](../reports/kernel-bpf-jit-build.json), [Host
tests](../reports/kernel-bpf-jit-host-tests.json), [ARM64
version](../reports/kernel-bpf-jit-tailcall-tests.json), [Instrument
samples](../reports/kernel-bpf-jit-runtime.json).

### Fallback Point: Kernel with BPF Object Management

[Patch 0009](../patches/kernel-features/0009-bpf-add-object-ids-and-metadata.patch)
complements object IDs, reopening and the first 24 bytes of map /Programm- metadata.
The [BPF
documentation](android17-bpf-contract.md#object-ids-and-metadata-before-other-map-types)
describes reference management, rights, tags and the deliberately limited ABI.
Configuration and existing helper and map types remain unchanged. All three modules are
jointly built and signed; all 389 import CRCs fit. The matching Ramdisk retains the
stock module path and the WLAN - ADB start.

Kernel and Ramdisk were fully read back before the restart. Among
`artifacts/kernel-bpf-object-20261108/` are:

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `508d16b609e47157a1b27d894a079e996327c4cb74c7372d57e11fdc36bb2c89` |
| `recovery_ramdisk.img` | `425f0c7874c90910657438bbd14bce13142b6395fadb8281b28df0a95400d807` |

Boot ID `ec763b9c-b772-4f34-be0d-2afd906c86b4` remains reachable at least 327 seconds
without restart. Secured early protocols confirm successful DSP and modem signature
tests; the previous fatal modem markers and a kernel panic are missing from the
studied kernel protocols. Non-fatal Huawei warnings remain.

The device sample consists of ARRAY, LRU and LPM maps, ID enumeration and reopening,
readonly/writeonly accesses, short and extended INFO buffers, program tags and
program-maintained maps. Two CPU-bound scribes generate and close 2.400 maps during
5.000 bullet attempts. A separate process discards root and all capabilities: global
ID queries remain locked, metadata of FDs already held remain readable according to
the active access setting, program lengths are hidden. The parental process retains
its rights. The child process remains in the SELinux context of the parenting process;
the rules of an Android app domain are not checked. Previous LRU -
/LPM-/Helper-Regressionen also exist.

The JIT length is correct zero at `CONFIG_BPF_JIT=n`. Android 17 requires JIT support
and additional Sysctls; these remain their own open bootblocker. The test does not
demonstrate Android 17 network compatibility. Previous LRU candidate and original
image remain; the modempartition remains unchanged.

[Build](../reports/kernel-bpf-object-build.json),
[Module](../reports/kernel-bpf-object-modules.json),
[packet check](../reports/kernel-bpf-object-preparation.json),
[device trials](../reports/kernel-bpf-object-runtime.json),
[Start and protocols](../reports/kernel-bpf-object-device-test.json).

### Fallback Point: Kernel with LRU Cache Support

The next jointly built kernel complements `BPF_MAP_TYPE_LRU_HASH` with [Patch
0008](../patches/kernel-features/0008-bpf-add-isolated-lru-hash.patch). [BPF
documentation](android17-bpf-contract.md#lru--caches-separate-port-of-the-required-map-type)
describes origin, memory accounting, displacement semantics and boundaries. The
configuration remains the same; all three modules are signed and all 389 import CRCs
are checked. The Ramdisk modifies only these three candidate modules and receives its
remaining 1.704 entries including Stock Module Path and WLAN - ADB start.

The installation on 8. November at 20:09 UTC has read back both partitions completely.
Among `artifacts/kernel-bpf-lru-20261108/` are:

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `af9d6c070de3da1d7f59c4b8db961d6133c8126f97f10a3c1012dd1aa572295a` |
| `recovery_ramdisk.img` | `7112c33d02c7eb8954ae50ea8eb5ddebb98712b767d587962173e6f999dab4db` |

Boot ID `4575e546-121d-47a4-8027-7f678b375411` starts EMUI and remains reachable at
least 346 seconds without restart. The secured early protocols included successful DSP
and modem signature checks. The previous fatal modem markers and a kernel panic are
missing in the secured kernel protocols. Non-fatal Huawei warnings remain; Mobile
communications with SIM and long-term stability are still not tested.

On the device, there is displacement based on real BPF package usage, each 3.000
replacements in the two actual Android cache formats and 20.000 write
/deletion operations by four separate CPU-bound processes. The LPM and Helper 68/125
regressions insist on the same start. This is not a test of the full Android 17
network path.

The previous BPF timer candidate and the original image are preserved. The
modempartition remains unchanged.

[Build](../reports/kernel-bpf-lru-build.json),
[Module](../reports/kernel-bpf-lru-modules.json),
[packet check](../reports/kernel-bpf-lru-preparation.json),
[device trials](../reports/kernel-bpf-lru-runtime.json),
[Start, stability observation and protocols](../reports/kernel-bpf-lru-device-test.json).

### Fallback Point: Kernel with BPF Timer

The following complete new building complements Helper 125, `ktime_get_boot_ns`, with
unchanged kernel configuration. [Patch
0007](../patches/kernel-features/0007-bpf-add-ktime-get-boot-ns.patch) and [BPF test
description](android17-bpf-contract.md#bpf--timer-with-real-package-execution)
describe the demarcated port. All three jointly built modules are signed; all 389
import CRCs and the embedded certificate fit. The Ramdisk contains the corresponding
module set and still the stock path.

The installation on 8. November at 19:00 UTC has read back both partitions completely.
Among `artifacts/kernel-bpf-boottime-20261108/` are:

| Image | SHA-256 |
| --- | --- |
| `kernel.img` | `638d2f284c927bdd7c2c66b8a2bfb0a285448cf1c097bbb83a149f7c0d9e7aaf` |
| `recovery_ramdisk.img` | `a9fe5547aa601a7af26463b09f65f9ada0ac23de45842e70267814913237bd81` |

Boot ID `2449f655-c3e1-42a6-b852-3fdee13642c5` reaches Android and remains the same
boot until at least 846 seconds. The secured messages confirm DSP verification at
35,384 and modem verification at 35,921 seconds. The original fatal modem markers and
a kernel panic are missing from the secured current kernel protocols. Non-fatal Huawei
warnings, such as double Sysfs attributes, are still in place. This is not proof of
complete hardware compatibility.

The previous, also successfully launched PHY candidate under
`artifacts/kernel-modem-phy-20261108/` and the tested original image are preserved. A
return route to the previous own kernel uses its matching Ramdisk; the Stock module
path remains available for the original image. The Modempartition was not changed.

[Build](../reports/kernel-bpf-boottime-build.json),
[Module](../reports/kernel-bpf-boottime-modules.json),
[packet check](../reports/kernel-bpf-boottime-preparation.json),
[device check and secure protocols](../reports/kernel-bpf-boottime-device-test.json).

### Early text console instead of individual color markings

At the user's request, further investigation replaces the individual color markings
with a real `printk` console. It starts in `setup_arch` before the FDT evaluation,
shows kernel messages including initcall launch and return, and additional named boot
phases. 52 Lines are overwritten cyclically; a consecutive number and yellow font mark
the most recent line. The number counts screen lines including breaks, not individual
kernel events.

The output uses the bootloader frame buffer already tested on the device. Dedicated
fixmap slots survive the end of temporary early mappings. Register, format, address
and area checks limit the write accesses. Before registering the Huawei display driver
and before releasing the logo RAM, the console is switched off so that it does not
continue to write to externally used image memory. Exactly this shutdown is the last
visible message of the first hardware sample; it does not prove a trailer in the
display driver.

The separate build in `work/kernel-screen-log/` exists with unchanged kernel
configuration and unchanged release. All 389 import CRCs of the three already signed
modules as well as certificate and signatures fit the new kernel; the existing Ramdisk
remains compatible. Host tests with the actual console code check pixel limits, 23
rejected display states, three valid frame buffer layers, line breaks, ring rotation,
mapping degradation and shutdown under ASan/UBSan. These tests do not replace testing
on the phone.

The Hardware Probe of 8. November at 17:22 UTC confirms the readable text edition. A
90-second shot and a photo after the ADB waiting window are secured. The kernel
achieves driver initializations significantly after the previously only proven early C
initialization. Android/ ADB is not yet returning. The next diagnostic step is
therefore logging over the transfer to the native display driver; the previous end of
the screen output is a limit of our diagnostic code.

- [Patch](../patches/kernel/0021-lya-early-screen-console.patch),
  [Konsolencode](../patches/kernel/screen-console/lya_screen_console.c)
- [Build](../reports/kernel-screen-console-build.json),
  [Hosttests](../reports/kernel-screen-console-host-tests.json),
  [module check](../reports/kernel-screen-console-modules.json)
- [Package and hashes](../reports/kernel-screen-console-preparation.json),
  [device report](../reports/kernel-screen-console-device-test.json),
  [actual Displayfoto](../work/kernel-visual-diag/camera/screen-console-boot-test1-after-poll.jpg)

The 24 -MiB testimony is below `artifacts/kernel-screen-console-20261108/kernel.img`,
SHA-256 `43a5db829f7703534781f59f3fd9c51cf45dc21c1f4468bcb621591c02fcd84d`. Only the
kernel partition was written and completely read back. Ramdisk and Modempartition were
not changed.

### Text output until the panic and correction of the UFS call

The second console sample shifts the shutdown until immediately before the native
display activation. It shows 5.648 lines up to the LCD kit initialization, but
continues to show no actual crash. Patch 0023 therefore records the tested bootloader
frame buffer for a separate diagnostic attempt: Native framebuffer /LCD-Aktivierung
and the late switching off of unused clocks and controllers are omitted. The
pre-storage checks remain active. **This variant is for diagnosis only; a normal
Android interface is not expected with this intentionally restrained display driver.**

This keeps the console readable until the real panic. The camera recording shows
access to address `0xa4` at 26,545 second kernel time:

- PC: `scsi_softirq_done+0x1c/0x168`
- LR: `ufs_mq_queue_rq+0xa0/0x1a0`
- Process: `kworker/u16:1`, PID, 104, CPU 6
- Last advertisement: line 7.519, `Kernel panic - not syncing: Fatal exception`

Huawei's `ufs_mq_queue_rq` is available as a finished assembler and loads the callback
from the first entry in `q->mq_ops`. However, the relocations of the actually linked
`scsi_mq_ops` prove `complete` to offset 0 and `queue_rq` to offset 32. As a result,
the called Completion function misinterprets its arguments and dereferences an invalid
request. ** DWARF here reports the sequence before the compiler transformation and is
not sufficient for testing randomized structures.**

[Patch 0024](../patches/kernel/0024-hisi-block-fixed-callback-abi.patch) marked
`blk_mq_ops` and `bkops_ops` as `__no_randomize_layout`; both are fixed interfaces to
delivered assemblers. The regression test uses the actual assembler commands, the
kernel compiler flags and Huawei plugins. Under QEMU, the unpatched variant
reproducibly calls the wrong callback; with the patch, the function and arguments are
correct. The new ELF relocations confirm `queue_rq` at 0, `timeout` at 8 and
`complete` at 24.

The full `Image.gz modules` build is successful. All 389 imports, signatures and the
embedded certificate have been verified. The new test package contains the newly built
modules; in the Ramdisk, they only replace the three candidate modules. All other
entries, in particular Magisk, Init rules and the Stock module path, are unchanged.
Kernel and Ramdisk are completely hashed before and after writing. The modempartition
remains unchanged.

- [handoff device report](../reports/kernel-screen-handoff-device-test.json),
  [Panic and recovery](../reports/kernel-screen-hold-device-test.json)
- [Panic-Foto](../work/kernel-visual-diag/camera/screen-hold-boot-test1-t44.5.jpg),
  [Register/PC/LR](../work/kernel-visual-diag/camera/screen-hold-boot-test1-t44.6.jpg)
- [Test vor Korrektur](../reports/kernel-ufs-abi-before-tests.json),
  [Test nach Korrektur](../reports/kernel-ufs-abi-after-tests.json),
  [Testskript](../scripts/tests/verify_ufs_asm_callback_abi.py)
- [Build](../reports/kernel-ufs-abi-build.json),
  [Module](../reports/kernel-ufs-abi-fresh-modules.json),
  [Testpaket](../reports/kernel-ufs-abi-preparation.json),
  [laufender device report](../reports/kernel-ufs-abi-device-test.json)

The hardware sample with patch 0024 by 18:06 UTC overcomes the previous UFS crash: the
memory is detected, the capacity is read, and the partition table of `sdd` is output
with its partitions. Subsequently, Android's Init and file system tools run; the mount
of `/data` reports return value 0. The camera backs up kernel time over 28.000 screen
lines up to about 72,745 seconds. An intermediate stacktrace comes from
`sysfs_warn_dup` And it's a non-fatal warning; the launch continues after that. The
first evaluation of this single image as a new crash was wrong.

After the init and property notifications, the phone starts again. Neither
`sys.boot_completed=1` nor ADB accessibility is confirmed. The cause of the restart
remains open; in particular, the intentionally suppressed native display activation is
not a usable continuous boot configuration. The next candidate only removes patch
0023, retains the proven UFS correction, and releases display and late power
management.

After restoration, a separate candidate log directory remains on `/data` (boot ID
`5329caac-7240-4b78-8beb-60b74440ead7`). It occupies the successful `early-fs` module
overlay as well as charged `balong_modem` and `hisi_dummy_ko` modules from the joint
new building. `sw` is available with correct hash, but was not loaded at the time of
this snapshot. At 74,282 seconds `vendor.hwcomposer-2-2` ends with status 1; Init then
stops SurfaceFlinger and Zygote. This fits the display diagnosis, but does not prove
the final reset cause alone. The last log entry of the snapshot is 75,070 seconds.
Boot logging therefore secures experimental kernels for a maximum of 180 seconds
running kernel and rotating Android logs.

The next candidate is under `artifacts/kernel-ufs-native-20261108/`. It contains
patches 0021, 0022 and 0024, but not the display hold function.
0023. Native display activation and late disconnection of unused clocks/controllers
      are restored. All three re-installed and signed modules are byteidentical to the
      UFS diagnostic package; its Ramdisk, now controlled with the original kernel,
      remains installed. [Build](../reports/kernel-ufs-native-build.json),
      [Package](../reports/kernel-ufs-native-preparation.json), [Equipment
      report](../reports/kernel-ufs-native-device-test.json).

### First full Android launch with its own kernel

The candidate with native display activation starts on 8. November around 18:16 UTC
completely in EMUI. WLAN - ADB confirmed kernelrelease `4.9.148-lya-diag-20261108+`,
Boot-ID `a361e7d4-f2c1-4afd-83cb-7cee8c01a209`, `sys.boot_completed=1` and SELinux
`Enforcing`. The camera shows the normal lock screen. The fully read partitions
correspond to the prepared kernel and the paired Ramdisk; the modempartition remains
original. The two modules `balong_modem` and `hisi_dummy_ko` are loaded. All three
provided module files have the expected hashes; a load of `sw` is not occupied in the
snapshot.

This is a boat proof, **not yet a stable operating proof**: shortly afterwards ADB
loses the connection; the camera photo shows eRecovery. After the verified restoration
of the original kernel, the consecutive logs were backed up to `/data`. Already at
37,018 seconds, the modem firmware check in TrustZone fails with `0xffffff15`. At
97,865 seconds, the modem service requests a modem restart. The recharge attempts also
fail; Huawei's error handling `0x82000006` ("modem self-reset fail") resets the main
processor at about 101,752 seconds. The loaded Linux module alone does not occupy a
working modem.

The comparison with the original driver shows a concrete omission in the public source
package: the DSP firmware `sec_phy.bin` is missing both in the image tables and in the
loading sequence. The original driver loads and checks them successfully before the
modem image. Patch 0025 complements this step with the existing signature verification
and error handling. The compiled image tables match the original module by image ID,
address, and size; seven host cases check the actual C load sequence, including error
abort. Whether this fixes the device error, the hardware sample must show.
[Diagnose](../reports/kernel-modem-load-diagnosis.json),
[Patch](../patches/kernel/0025-modem-restore-phy-firmware-load.patch), [Host
tests](../reports/kernel-modem-phy-host-tests.json), [Equipment
report](../reports/kernel-modem-phy-device-test.json). The prepared BPF test was not
executed on this previous attempt, because already the provisioning by ADB failed due
to the lost connection.

### Successful DSP and modem startup and first BPF device test

Patch 0025 is on 8. November at 18:32 UTC tested on the device. Boot ID
`5fc6c618-fb71-4ddc-bf05-d278f30b5bb6`: `sec_phy.bin` passes its test at 36,791
seconds, `sec_balong_modem.bin` at 37,316 seconds. Android starts completely; eleven
continuous observations confirm the same boot ID, boot termination and kernel release
up to 310,03 seconds. The earlier reset at about 102 seconds does not occur. The
kernel messages saved up to 218,598 seconds contain neither the modemreset error nor
Panic/Oops/ BUG; an already known, non-fatal `sysfs_warn_dup` warning remains.

Kernelimage SHA-256:
`322f0a482cb8c36b3eb60c4c05dbd014afce5e6509b2734ec05705cff087ff48`. Ramdisk SHA-256:
`4ebf6bcd4d272547df0e013aae6f3d5ed8fca70df5fe46b4f0bf48528dbda09a`. Only the candidate
modem module is changed within the Ramdisk; the proven stock module path is retained.
All 389 import CRCs and signatures fit; the unchanged original modempartition is
confirmed by hash.

The prepared BPF sample subsequently runs with return value 0. It confirms the LPM map
calls including capacity, prefix search and iteration, as well as the real verifier
for four types of programs. It does not attach programs to network traffic; Packet
processing and incidentality are not tested.

[Boat and module verification](../reports/kernel-modem-phy-device-test.json), [Android
screenshot](../work/kernel-modem-load/android-after-bpf.png), [BPF
result](../reports/kernel-bpf-runtime-device-test.json). The kernel remains on the
device. The next integration step concerns the missing Android 17 - BPF interfaces and
the vendor /SELinux checks of the already built vanilla system image. The Google
Apps build is pending.

### Previous Modular and Kernel Samples

The user has expressly approved Flashing and resetting of this test device. The
experiments continue to use EMUI 9.1.0.358. The new LineageOS system build is not yet
installed on the phone; the separate kernel sample is intended to limit causes of
errors.

The first fastboot control test with an extended Magisk 27 Ramdisk succeeded. Android
starts with Kernel `4.9.148`; both small modules are integrated before their loading
via `early-fs`. The full partition hash of the Ramdisk is
`75671f516f30534bb3d331ae1eba7bbd220dddccf2a4de6c9d1b7d720eb7af59`. Kernel and
Modempartition continued to correspond to the existing archive.

### Fastboot finding and modified modem path

Fastboot works with the existing Harmony cable (`18d1:d00d`, serial number
`$LYA_REFERENCE_SERIAL`, 12 Mbit/s). After user observation, the key entry must be
done with **normal USB cable and Leiser + Power**; only after that is the switch to
Harmony. `adb reboot bootloader` returned to Android several times. A visible fastboot
screen alone does not prove USB accessibility.

Despite confirmed `unlocked`, the bootloader refuses the write command for
`modem_driver` with ** `FAILED (remote: 'Command not allowed')`**. The test sequence
therefore broke off before the flash of the new kernel. The rewriting of the previous
kernel succeeded; the original modemimage was also rejected. The subsequent Android
launch and complete block device hashes confirmed the previous kernel and the
unchanged original modem partition. The interim script message
`manual_recovery_required` is clarified by this readback. [Device test
report](../reports/kernel-device-test.json).

The automatically secured boot protocol provides the decisive addition to the init
rules: Huawei's first init stage mounts `modem_driver` already at 20,455 seconds. Our
`early-fs` script only starts at 22,012 seconds. The later `mount_all` calls
explicitly report that this path is already mounted, and skip it. Thus
`balong_modem.ko` can also be integrated early from Magisk's Tmpfs; a modempartition
flash is unnecessary for this. This order comes from the measured device boot, not
only from the interpretation of the vendor RC file.

### Ramdisk with all three module overlays

The updated [Local packers](../scripts/prepare_kernel_boot_test.py) generated under
`artifacts/kernel-boot-test-overlay-20261108/`:

- `kernel.img`: the jointly built BPF candidate in the existing 24 MiB Huawei
  container, SHA-256
  `93d7fd0f1a0460f0b8c922b39ab60694613054c715fa42e106938b64403f2442`.
- `recovery_ramdisk.img`: Magisk 27 with seven additional CPIO files, SHA-256
  `ccae7a4408045258686f6ae8f9eb54c1df70e0880a328f5397797466c6bee38e`. All 1.699
  existing entries, including content, mode and owners, are preserved. The full image
  fits into the 32 MiB partition.

For the control start, the early script copies the original modem driver checked on
the basis of its hash from the already mounted partition to Tmpfs and integrates this
copy. Two complete modem modules in the CPIO file would exceed the partition limit.
The candidate brings his own signed modem module. The exact kernel release selects the
respective set; before integration, none of the three modules must be loaded. The
unchanged Huawei launch services take over the charging of the modules.

The new Ramdisk has been developed through root- ADB Only in the tested, unmounted
block unit `recovery_ramdisk` Written and fully read back. Serial number, unlocked
bootloader, partition size, old and new image hashes, as well as an already tested
fallback image were checked beforehand. The control start with the previous kernel is:
three bind-mounts in the init namespace, correct module hashes, successful modem
charging service, Android `sys.boot_completed=1` and SELinux `Enforcing`. The own
kernel was then also written about his unmounted block device and completely read
back. After about three minutes, neither WLAN - ADB nor USB returned. The user
confirms a permanent unlocking message: "Your device has been unlocked and can't be
trusted". Your device is booting now... Whether the kernel was started and where the
start hangs, is not yet occupied. The ARM64 - BPF sample was therefore not carried
out.

### Recovering and detecting error logs

After re-plugging the Harmony cable on the computer, Fastboot was again accessible
under the known serial number. The write-back of the previous `kernel.img` existed
with `OKAY` for transmission and writing. A subsequent reboot brought Android and WLAN
- ADB back. Boot ID: `a7209cbb-9cd7-41b8-9010-b8bde56a5eb4`. The complete kernelhash
is again `464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6`; Ramdisk,
Modempartition and all three integrated stock modules match their tested values.

The diagnosis was backed up only by reading before another restart: Pstore under
`/sys/fs/pstore` and `/proc/balong/pstore` is empty. All six existing bootlogger
entries belong to the previous kernel; an entry of the candidate is missing. The read
Huawei fastboat logs contain the payload data size of the working original kernel, not
that of the candidate. The AVB warnings there also occur during the successful stock
launch and therefore do not prove the cause of the test error.

In addition, the diagnostic partitions `dfx` (16 MiB) and `bootfail_info` (2 MiB) were
read and examined using the local Huawei structural definitions. The most recent DFX
dataset is from 8. November, 09:58:09 UTC, the most recent bootfail entry of 7.
November, 13:08:39 UTC. Both are about 10:20 UTC before the test. There is no proven
crash text of this candidate. Missing records do not prove that no kernel panic
occurred or that the kernel was jumped at all.

Header checksum, full Gzip data stream, ARM64 identifier and candidate text offset are
inconspicuous. Its declared memory size is smaller than the working original. The next
attempt requires an earlier available, lasting start diagnosis and a review of the
Huawei kernel transfer; a specific code fix cannot be justified from the previous
logs. [Evaluation report](../reports/kernel-first-boot-diagnosis.json).

The OEM - AVB signatures of the modified images are not valid. The bootloader must
remain unlocked, as with the previous USB-corrected kernel. The archive remains
unchanged. The previously tagged files in `/data/local/tmp/lya-kernel-test` are not
automatically the current revision; the explicitly checked hashes apply to each write
operation.

### Early backup of the previous kernel protocol

Another stock control start on 8. November now confirms that the Ramoops console
content survives a software reboot above `adb reboot recovery`. The marker
`LYA_PSTORE_RETAIN_20261108T111638Z` was written before the restart after `/dev/kmsg`
and was actually found in `sys-pstore-console-ramoops-0` in the next boat (483.996
bytes). Control launch boot ID: `9a4c6268-0f55-4db6-a3af-42d9af6cca3b`. Android
reports `sys.boot_completed=1`, Kernel `4.9.148`, SELinux `Enforcing`; Kernel and
Modempartition continue to fully match the archive. [Inspection
report](../reports/kernel-early-diagnostics.json).

The Ramdisk with SHA-256
`653b87897e77d70b97f6a0c4be0825ef452e2d7475d585372d450e69d0b47b17` already runs
[`lya-early-capture.sh`](../scripts/device/lya-early-capture.sh) at `early-fs`. The
later Magisk logger copies this snapshot after
`/data/adb/lya-boot-logs/<Boot-ID>/early/`. The first version checked
`ro.product.device` too early and ended with code 1; the second version checked uses
the already existing bootloader serial number from `/proc/cmdline`. The finding
explains why a Pstore query made only after the finished Android launch can miss the
received data. So far, it does not prove memory retention via manual fast boot
boarding or a cold start.

The separate diagnostic build under `work/kernel-early-diag/` adds [Patch
0020](../patches/kernel/0020-lya-early-ram-console.patch): An additional console
writes to the first 4 KiB of the existing Ramoops console range at `0x2f860000` after
the early device tree setup. The address follows from the read-out device tree: Base
`0x2f800000`, Total Size 1 MiB, three 128 KiB dump ranges, 512 KiB console and 128 KiB
Pmsg. Before the first write, device identifier, memory allocation, sizes and
deactivated ECC are checked. The device identifier comes from
`CONFIG_HUAWEI_LYA_EARLY_RAM_SERIAL` in the local kernel configuration. An own fixed
map prevents reuse by temporary mappings. Before the normal Ramoops driver takes over
the same memory, the diagnostic console is logged off synchronously. The build forces
additional initcall outputs; the normal protection options remain unchanged.

The [Host checks](../reports/kernel-early-console-host-tests.json) compile the actual
guard and ring pen against stubs and libfdt: 16 device tree /identity cases and 2.000
write operations including overflow and native Ramoops read order persist with address
/UB-Sanitizer. ARM memory order, fixmap lifetime and device boat are thus not
verified. This console also detects no errors before `setup_machine_fdt`, especially
no trailer when ARM64 jumps in or when MMU turns on.

The complete diagnostic build `4.9.148-lya-diag-20261108+` and the subsequent signing
of all three modules are successful. Again, all 389 import CRCs and three signatures
exist; new section mismatch warnings are missing. Compared to the previous BPF
candidate, the normalized Config changes exactly two values: the visible version
suffix and the additional diagnostic option. [Build
report](../reports/kernel-diag-build.json), [Module
test](../reports/kernel-diag-modules.json).

The separate flash containers are located in
`artifacts/kernel-diag-boot-test-20261108/`. Kernel SHA-256:
`41e4cb3412e18f62dedce5851a84ad00cbc41b842380c0c3e605bc0721f78bf3`; Ramdisk- SHA -
256: `b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183`. All 1.699
original CPIO entries remain. The actual control and candidate start is updated in the
separate [Equipment report](../reports/kernel-diag-device-test.json).

The control start with this Ramdisk existed under Boot-ID
`272a561e-1ca4-4cfc-9a5d-514ca7ab9866`. At the subsequent diagnosis kernel start ADB
did not return. After manual fast boot entry, only the proven kernel was written back;
the restart under Boot-ID `3ec0681b-5a05-457a-8d27-233e153aa422` is fully checked. The
new early backup includes fastboot logs and stock dmesg, but this time no ramoops file
and no message from the diagnostic kernel. This restricts the error location **not**
to "before the nuclear jump": The memory retention via the manual return route was not
proven.

The fastboot logs read out show that the normal command `reboot` sets the restart
reason to `COLDBOOT` ( `0x10`). The decrypted stock firmware already present in the
unchanged archive additionally contains a recovery branch of the same trader. Offline
evaluation tracks the command prefix until the suffix is handed over: for this
bootloader, the raw USB command `rebootrecovery`, without a hyphen or colon. The
branch sets the restart reason to `2`; the control test described below confirms this
branch but does not preserve the previous Ramoops content. The normal Android fastboot
client, on the other hand, generates `reboot recovery` `reboot-recovery`, which does
not make this comparison. [Addresses, firmware hash and check
scope](../reports/fastboot-recovery-path.json).

[`lya_fastboot_recovery.c`](../scripts/lya_fastboot_recovery.c) limits the control
attempt to the known USB identifier, serial number, exactly a fastboot interface and
the confirmed unlocked device status message. The newly built utility reads the serial
number from the environment variable `LYA_REFERENCE_SERIAL`. It can only read the
state (`--check`) and send the fixed recovery restart (`--recovery`). It does not
contain any flash, erasure, download or USB reset function. The control test used the
already functioning kernel and a previously set `/dev/kmsg` mark; its result is in the
said report.

**Result of this control test:** The USB protocol confirmed first `INFO unlocked` and
then `OKAY` on `rebootrecovery`. Android returned under Boot ID
`4dae9b62-d739-47cc-b353-57717109ee55`, with `sys.boot_completed=1`, Kernel `4.9.148`,
and SELinux `Enforcing`. The complete hashes of Kernel, Ramdisk and Modempartition
remained unchanged. In the secured bootloader log are the command actually received,
`reboot recovery` and `set_reboot_type is 0x00000002`; also `/proc/cmdline` confirmed
`reboot_reason=recovery`.

Despite this, not a single previous Ramoops file already exists in the `early-fs`
moment recording. The previously confirmed mark
`LYA_FASTBOOT_RECOVERY_RETAIN_20261108T114511Z` has not been found. A mere change from
the standard fast boot restart to the recovery branch thus does not solve the
diagnostic problem. In which step of the manual fastboot path memory is deleted or
invalidated, is still open. A renewed attempt of the same diagnostic kernel would thus
not yet have a proven read-out path.

The [Testing of a visible start
diagnosis](../reports/kernel-visual-diagnostics-feasibility.json) finds the reserved
logo memory at `0x36500000` with size `0x3f00000` both in the device tree and in the
bootloader protocol. The active BOE panel has 1440 × 3120 pixels and works in command
mode. The existing V501 driver explicitly initiates image updates for this purpose;
mere writing into the image memory is not yet a tested diagnostic path.

### Visible entrance marking control test

Analysis of the archived bootloader `9.1.0.358` confirms the normal representation
path: `hisi_pan_display` Calling on `0x3a44621c` the uncompressed, not safe channel 6
on. Its module table assigns the RDMA block `0xe8650000` to this channel. The path
sets for four-byte pixel DMA format 5 (ARGB8888), the buffer address at register
offset `0x60`, and the line spacing in 16 byte units at `0x64`. The difference
recorded between `lcd_dispbuf=0x36500000` and `canvas_buf=0x37623800` is exactly 1440
× 3120 × 4 bytes. `single_frame_update` puts bit 0 first in `0xe867d048`, then in
`0xe867d024`, each receiving the other bits. These processes are consistent with the
published V501 driver.

[`prepare_visual_kernel_control.py`](../scripts/prepare_visual_kernel_control.py)
exclusively generates a separate local control image of the proven USB corrected stock
kernel. It replaces its first jump and uses 980 previously demonstrably empty bytes
after the ARM64 header. The remaining uncompressed kernel remains byte-like, including
original entry at `0x1ea0000`. This corresponds to the header and register convention of
the [ARM64 boot documentation](https://docs.kernel.org/arch/arm64/booting.html). Image
size, OEM metadata and headers are retained except for payload size and Android boot
ID. A new valid OEM signature is not generated.

The [Assembler supplement](../scripts/device/lya-visual-entry.S) does not use a stack
or calls. He receives `x0` – `x8`, `x19` – `x30`, SP and NZCV. Before pixel accesses,
it accurately checks the expected linear, physical ARGB format, line spacing, image
boundaries, channel state, and complete buffer limits within the logo reservation. In
case of deviations, it continues to the original start. If successful, he writes a
green bar at `(160,256)` with 1120 × 128 pixels and initiates the confirmed image
update. No display modes, clock or safety registers are reconfigured.

In addition, this control test replaces the previous Ramoops console with a small
`LYA_VISUAL_V2` dataset and read display values. Status `S` indicates a cancelled
guard check, `D` written pixels and `U` completed update accesses. **Even `U` alone
does not prove a visible bar.** The fixed Ramoops address is only intended for the
previously tested device tree of this test device; a general runtime parser is
missing. The addition must not be executed from running Android against the logo
memory, because the display driver releases this memory later.

All ** 29 QEMU tests** of the actual built-in assembly object pass: three valid
buffers including upper memory limit, 23 invalid register /buffer cases and three
invalid FDT entries. Checks are made for register maintenance, pixel limits, missing
pixel /MMIO-Schreibzugriffe at termination, Ramoops limits and the receipt of all
other MMIO bits. The emulation does not check physical register accesses or the panel.

The first control launch returned with Android and Boot ID
`582f39a4-902c-4f32-bc3b-0bed5e2589fd`. The user did not see a bar. The early Ramoops
dataset explains this: status `S`, all image values as expected, but
`CH_CTL=0x0000f001` instead of the initially overly strictly expected `0x00000001`.
There were thus no pixel or display register write accesses. The assembly addition was
demonstrably executed and its dataset survived until `early-fs`. [First control
test](../reports/kernel-visual-stock-control-v1-device-test.json)

Huawei's `hisi_fb_video_idle.c:645` used for linear RDMA explicitly `(0xF << 12) |
0x1`. Revision 2 therefore accurately checks the measured value `0xf001`; additional
bits, in particular the AFBC mode, remain rejected. Three new negative cases cover
this correction. The first image remains separately under
`artifacts/kernel-visual-stock-control-20261108/`.

The current 24 -MiB image is below
`artifacts/kernel-visual-stock-control-20261108-v2/kernel.img`, SHA-256
`0a2828632cff2f580ea54bf7373840a192e78e187a113c642709dbfd0290503a`. This launch also
succeeds: Boot-ID `02f93fed-57fe-4a42-8f6e-727edfaef2bf`, `sys.boot_completed=1`,
Kernel `4.9.148`, SELinux `Enforcing`. The hashes of Kernel, Ramdisk, Modempartition
and three stock modules were tested. The early record reports ** `LYA_VISUAL_V2
status=U`*: The buffer `0x37623800` has been described and both update accesses have
been completed. The user confirms: **“Green bar seen, Android starts.”** Thus, the
visible entry marking on this device is practically proven. [Build and
Testmanifest](../reports/kernel-visual-stock-control.json), [Second control
test](../reports/kernel-visual-stock-control-v2-device-test.json).

### Visible entry also confirmed with your own kernel

[`prepare_visual_kernel_candidate.py`](../scripts/prepare_visual_kernel_candidate.py)
transfers the same tested assembly object into the already built diagnostic image. The
only difference in the marker code is the return to the original entry of your own
kernel at `0x1e10000`. All remaining uncompressed bytes, kernelrelease
`4.9.148-lya-diag-20261108+`, module set and existing Ramdisk remain unchanged. This
is a diagnosis change, not a fixation of the trailer.

The separate image `artifacts/kernel-visual-candidate-20261108/kernel.img` has SHA -
256 `60507ff6a120de273f5ba35130d28585d46d860d8e2b9500ca9821c673e79a74`. It was written
in full on the phone and read back. After `adb reboot recovery`, the user confirms
**“Green bar visible, after which it hangs.”** WLAN - ADB did not return in the
observed 45 second window. The bootloader thus demonstrably executes code from its own
image. The bar proves neither a successful MMU institution nor later nuclear
linearization; the concrete point of failure remains open.

The restoration of the proven stock kernel via Fastboot succeeded. Android returned
under Boot ID `513a0903-d067-4e00-9f43-96ef78ddd5ca`. kernel, ramdisk, modem and stock
module hashes; SELinux is `Enforcing`. Again, the early snapshot does not contain any
old Ramoops files. [Preparation](../reports/kernel-visual-candidate-preparation.json),
[Device test and recovery
status](../reports/kernel-visual-candidate-device-test.json).

As a next delimitation serves a second, separate marker identified before
`__primary_switch`: own kernel at imageoffset `0x1e1001c` with jump target
`0x138f2c0`, stock kernel at `0x1ea001c` with target `0x146f2c4`. There
`preserve_boot_args`, `el2_setup`, `set_cpu_boot_mode_flag`, `__create_page_tables`
and `__cpu_setup` have returned; the MMU is still out. The FDT pointer is then in
`x21` while `x0` carries the future SCTLR value. An addition used there must receive
these registers and first be checked on the stock kernel.

[`prepare_visual_pre_mmu_control.py`](../scripts/prepare_visual_pre_mmu_control.py)
derives this addition from the unchanged archived, practically tested entry marking.
The first green bar remains byte-like. A second white bar is located at `(160,512)`
with 1120 × 128 pixels. Its code uses the blank `Image+0x800`; only the described jump
before `__primary_switch` is additionally redirected. Neither page tables nor CPU -
/MMU- tax registers are changed. All ** 29 new QEMU cases** exist, in particular the
receipt of the independently set SCTLR test value in `x0` and FDT pointer in `x21`,
the remaining boot registers and the pixel /MMIO-Grenzen.

The stock control image `artifacts/kernel-visual-pre-mmu-stock-20261108/kernel.img`
has SHA-256 `17b8bb566ea8e157824f2f4c45d9f9e8e539c7e14634196bf7b02360103c9806`. The
control start succeeds with Boot-ID `c76e51c0-d308-4f4a-9208-6c7fcfa3131c`; Android is
fully launched, SELinux `Enforcing`, all partition and module hashes are tested. The
early console contains ** `LYA_VISUAL_S2 status=U`** with the expected display values.
The user confirms **“Green and white bar, Android starts.”** This means that this
second visible marking on the device is also controlled. [Preparation and
Emulation](../reports/kernel-visual-pre-mmu-control.json), [Stock device
test](../reports/kernel-visual-pre-mmu-stock-device-test.json).

The [Packer for your own kernel](../scripts/prepare_visual_pre_mmu_candidate.py) takes
over the same tested second assembly object. Only its rebound is rebounded to
`0x138f2c0`; the new hook is at `0x1e1001c`. The existing green entry token and all
other kernelbytes remain unchanged. The image
`artifacts/kernel-visual-pre-mmu-candidate-20261108/kernel.img` has SHA-256
`a88c7105c879f3ef68e5588d9a96a261170b67ad24fbfc04147cf057dcfe5985`. Write and complete
read back, then the recovery restart was triggered. WLAN - ADB did not return in two
45-second windows. The user confirms **“Green and white visible, after which it
remains hanging.”** The [Camera
photo](../work/kernel-visual-diag/camera/pre-mmu-candidate-stalled.jpg) shows both
bars and the remaining unlock message. Thus `__cpu_setup` and the first page table
structure are run through. Successful MMU activation or later nuclear linearization
have not yet been proven.
[Preparation](../reports/kernel-visual-pre-mmu-candidate-preparation.json), [Ongoing
instrument test](../reports/kernel-visual-pre-mmu-candidate-device-test.json).

### Pause due to empty battery and resumption

After this attempt, the backflash of the proven kernel
`464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6` succeeded with
confirmed transmission and writing. The tested fastboat command `rebootrecovery` was
also acknowledged with `OKAY`. WLAN - ADB did not return in two test intervals; the
camera image shows a dark screen. The user then reports an empty battery and expressly
asks for continuation later. After the recovery requested by the user, these checks
are completed: Boot ID `73a9e359-e622-4bda-82f0-9cf684e5d6fe`, Kernel `4.9.148`,
Android fully launched, SELinux `Enforcing`. The complete hashes of Kernel, Ramdisk,
Modempartition and all three stock modules are right. The battery reports 79 percent
and power charge. The [previous instrument
report](../reports/kernel-visual-pre-mmu-candidate-device-test.json) contains the
secured boot logs and readback results.

The camera method provided by the user is captured in
[`capture_phone_display.sh`](../scripts/capture_phone_display.sh): six seconds of
MJPEG recording at `/dev/video0`, focus on 81 after streaming begins and then 80,
extract last image and rotate clockwise. Two recordings were successfully viewed. The
temporary video is deleted; existing photos are not overwritten. In this way, the
screen control can be carried out in future attempts without a further query.

### Third checkpoint in the existing KASLR return route

The third measurement point uses the existing KASLR reassignment in
`__primary_switch`. After initial MMU activation, relocation and `kaslr_early_init`,
the original code briefly turns off the MMU and recreates the tables. The following
`dsb nsh` instruction is in the stock image at `0x146f2f0`, in the own image at
`0x138f2ec`. The addition executes this original barrier as the first instruction and
returns to the next original command. There are no additional MMU switches or changes
to the page table structure. A positive signal confirms the first active MMU phase and
the KASLR return path; a missing signal would not be proof of a MMU error because of
the conditional KASLR path alone.

The yellow bar is at `(160,768)` with 1120 × 128 pixels. The 984-byte addition
previously occupies empty bytes at `Image+0xc00`; Green and white remain unchanged.
All 29 emulation cases exist with the same assembly object as in the image. The [Stock
control start](../reports/kernel-visual-kaslr-stock-device-test.json) with Imagehash
`b842e06ab5ba72f4374b0aa40093826c23ffeb57762c327a0137794bee65d9f0` succeeds
completely: Boot ID `8d603e6f-e6cc-47f8-a0ab-163eeeeeaa5b`, Android launched, SELinux
`Enforcing`, partition and module hashes tested. The early protocol contains
`LYA_VISUAL_S3 status=U`; the [Camera
recording](../work/kernel-visual-diag/camera/kaslr-stock-frames/frame-33.jpg) shows
all three bars. [`record_phone_boot.sh`](../scripts/record_phone_boot.sh) records 45
seconds with the user's focus and exposure sequence.

The [Candidate packers](../scripts/prepare_visual_kaslr_candidate.py) takes over this
tested object and only changes its return. Imagehash:
`18298aa919424b6ffbdb4e023f0f1fe117d43a521522c143f8a20b92308b45b4`. Write and complete
readback. The [Camera recording of the
candidate](../work/kernel-visual-diag/camera/kaslr-candidate-boot-last.jpg) also shows
green, white and yellow with the unlock indication. The kernel thus reaches the KASLR
return route after the first call of `__primary_switched`. A successful transition to
`start_kernel` has not yet been proven.

Even after about two minutes, WLAN - ADB remains offline; a second recording confirms
the same screen. After the manual fast boot entry, the restoration succeeds with the
tested original kernel. Boot ID: `72419e90-73b8-426a-beb3-0b31635dcd6c`. Android is
fully launched; all partition and stock module hashes are correct, SELinux is
`Enforcing`. The early fuse again does not contain any diagnostic messages of the
hanging kernel. The manual return route still does not receive these RAM protocols.

The [Offline follow-up test](../reports/kernel-visual-post-kaslr-followup.json) limits
the path still open: second MMU activation, second relocation, `__primary_switched` at
the random address and finally `start_kernel`. For the next visible checkpoint,
regular temporary mappings were selected after `early_ioremap_init` in `setup_arch`.
The MMU -off additions are not allowed to access physical display addresses directly
there. The subsequent implementation and its control test check the additional access
at active MMU.

### Fourth checkpoint at active MMU in `setup_arch`

This follow-up test has now been implemented. The offline decoding of the stock icon
table provides 167.583 symbols; all 167.581 names visible above `/proc/kallsyms`
match, including order and type. The two names hidden by Huawei are excluded from the
comparison. The [Decoders](../scripts/analyze_stock_boot_symbols.py) and its
[Report](../reports/kernel-stock-boot-symbols.json) deliver image offsets without
changing device settings or the ongoing address masking.

[`lya-visual-mapped.c`](../scripts/device/lya-visual-mapped.c) precisely replaces the
call of `early_ioremap_init` in `setup_arch` and executes it first. After that, he
uses the existing functions `early_ioremap` / `early_iounmap`. The display tests
correspond to the previous markers. Four buffer sections with 32 rows each fit into
the 256 KiB slots, including page alignment; all seven required mappings are created
before the first pixel writing and released before returning. Even a failure in any
assignment does not write pixels. The cyan bar is at `(160,1024)`. `LYA_VISUAL_S4`
logs success (`U`), rejected display values (`S`), or failed assignments (`F`). The
code must only run at this early checkpoint before the logo memory is released.

All ** 33 QEMU cases** of the actual built-in C object exist: three valid buffers, 23
invalid display /address cases and each of the seven possible assignment errors. The
tests use virtual aliases; physical addresses are not mapped. They check register
maintenance according to C call convention, pixel limits, register bits, RAM protocol
and full release. The addition occupies 728 free bytes at `Image+0x440`; the three
previous markers remain byte-like. [Control
packers](../scripts/prepare_visual_mapped_control.py), [Build
report](../reports/kernel-visual-mapped-control.json).

The [Stock control start](../reports/kernel-visual-mapped-stock-device-test.json) with
Kernelhash `5151ab68b845870d17d40a18c9fa58524825a3ffd6fd0110ca4f377e98c61eef` succeeds
completely under Boot-ID `df1b60b1-9702-4345-90c2-fe3b61e5d42d`. The camera shows all
four bars, the early protocol `LYA_VISUAL_S4 status=U`. Android, SELinux and all
partitions and module hashes are tested.

The [Candidate packers](../scripts/prepare_visual_mapped_candidate.py) takes over the
same object; only nine external call and jump instructions are matched to the function
addresses occupied by the pinned `vmlinux`. The hook is at `Image+0x1e13f90`, the
additional entry at `Image+0x4a4`. Kernelhash:
`85365f2429ab83d3ecdceb6515309d704429aa7360e9205b4a292dea28f23681` The [Equipment
report](../reports/kernel-visual-mapped-candidate-device-test.json) records the
candidate attempt and its restoration. Write and complete readback. The
[Take-off](../work/kernel-visual-diag/camera/mapped-candidate-boot-last.jpg) and one
[Later photo](../work/kernel-visual-diag/camera/mapped-candidate-stalled.jpg) show all
four bars with a standing unlock indication; WLAN - ADB does not return even after
more than two minutes. Cyan proves the start of `setup_arch` including temporary
device mappings, but not yet their subsequent release or successful FDT run. The exact
later error remains open. **Restore Completed:** After manual fastboot entry, the
original kernel `464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6` was
written back and the recovery restart confirmed. Android starts under Boot ID
`50dedd6e-6b69-4bab-ab11-5d2aef76ca3f`. The full readback of Kernel, Ramdisk and
Modempartition as well as all three Stock Modulhashes are right; SELinux is
`Enforcing`. Also this time, the early backup after the manual return does not contain
any diagnostic messages of the hanging kernel.

The nearest measurement point, previously only planned offline, is after FDT
evaluation and `parse_early_param`, before the release of asynchronous abortions. The
existing call must be preserved exactly once; a re-initialization of the early mapping
administration would be unnecessary. Details and limits are in the [Follow-up
test](../reports/kernel-visual-post-kaslr-followup.json). In particular, the current
finding does not yet prove any error in the device tree.



### WLAN - ADB and running boot logs

With the previous kernel, WLAN - ADB returns automatically via port `5555` after
restarts. This has not yet been proven for the candidate.
[`90-lya-wifi-adb.sh`](../scripts/device/90-lya-wifi-adb.sh) sets the TCP port; the
existing ADB key authentication `ro.adb.secure=1` remains. The address gives that
WLAN. USB ADB was not available in the meantime. Only the specific Magisk rule for
Shell/ UID 2000 was activated; a global automatic root grant was not established.
[Proof of auto-start](../reports/wifi-adb-autostart.json)

Also the automatic execution of
[`91-lya-kernel-boot-log.sh`](../scripts/device/91-lya-kernel-boot-log.sh) has now
been proven by a new boot ID. It keeps early kernel messages and module states below
`/data/adb/lya-boot-logs/`. As a result, the early `LYA_BOOT_TEST` messages are now
also available, which had already disappeared from the small kernel ring buffer in
previous queries.

## Decision on the kernel base

After the source comparison and an exclusively reading examination of the libraries on
the telephone, **Huawei 4.9 remains the integration basis with the existing EMUI - 9
vendor**. The newer Kirin980 source serves as a reference for targeted BPF
backportings. This is a prioritization based on concrete interfaces, not a statement
that the remaining BPF port would be small.

The decision applies to the next integration steps. If the dependency check requires a
far-reaching exchange of network and memory management for BPF, the effort is compared
again with a targeted restoration of the EMUI - 9 interfaces in 4.14. An overall lower
effort of the 4.9 route is not proven by the previous comparison.

It was studied [Huawei-Dev `android@16`, Commit
48bda3e4](https://github.com/Huawei-Dev/android_kernel_huawei_kirin980/tree/48bda3e412ba343d546382a5f8dc02a00cbaef99),
Kernel 4.14.357 -openela. The tree contains all three program types missing in the
previous `netd.o` comparison, twelve attach types, four map types and ten helper
names. Implementations for ring buffer and socket storage are also available. The
identity of this GitHub project as the official Huawei publisher is not confirmed; a
working Android 17 loading contract is not verified.

Against an immediate change of base speaks a concrete interface gap:

- The `gralloc.kirin980.so` copied from the phone depends on `libion.so` and
  `libhiion.so` and imports Huawei's IOMMU and cache functions.
- The actual ARM64 implementation of `libhiion.so` used `0xc0504908` for
  `ion_map_iommu`, `0xc0504909` for `ion_unmap_iommu` and `0xc0104906` for cache
  operations over `ION_IOC_CUSTOM`.
- The 4.14 - ION dispatcher only accepts the new allocation and heap query. Its
  Argument Union is 24 bytes in size; the 80-byte IOMMU calls would already fail due
  to size verification. For the 16 byte-custom call, the trader is missing. A ARM64
  header compile confirms the new IOCTL values and quantities.

This is a static interface finding, not an error triggered on the phone. `libion`
itself has a switch between old and new allocation; the changed allocation structure
alone would therefore not be sufficient evidence. The additional Huawei commands are
the crucial difference here.

The Mali change from API 11.13 to 11.16 is not in itself evidence of incompatibility,
as the minor version is negotiated. The investigated `tc_ns_client.h` is even
byte-like; this does not yet lead to complete TrustZone or modem compatibility.

The newer tree also modifies `uname` for certain root running BPF and network processes
to `5.10.239` and disables module signatures and compiler protection options in its
included configuration. These changes are not accepted. A dedicated loader
compatibility path must be based on proven capabilities.

[Comparison with source pins, library hashes and ARM64
findings](../reports/kernel-base-comparison.json) The libraries and disassembly remain
exclusively local under `work/kernel-4.14-review/`; there was no write operation on
the phone.

The first two BPF building blocks are implemented: `skb_load_bytes_relative` and the
prefix map `LPM_TRIE` for Android’s local network rules. The new candidate
`4.9.148-lya-bpf-20261107+` passes the full kernel and module build. All three jointly
built modules are locally signed; the signatures and 389 import CRCs pass the test
against this very kernel. The artifacts are below `artifacts/kernel-bpf-20261107/`;
the previous signed sentence remains unchanged. [Build and test
proof](../reports/kernel-bpf-lpm.json), [Module
test](../reports/kernel-bpf-modules.json).

The stand-alone ARM64 test program for the real BPF syscalls and the verifier has been
released on 8. Insisted on the later diagnostic kernel with UFS and DSP correction:
Map operations including full map and prefix search, as well as helper permissibility
for four program types are confirmed on the device. Packet processing and
incidentality are thus not tested. Other BPF features and the Android 17 loading path
are missing. Details are given in [Detection of BPF](android17-bpf-contract.md) and
[Equipment result](../reports/kernel-bpf-runtime-device-test.json). The first vanilla
system image is built; its vendor /policy checks remains incomplete, and the Google
Apps build has not yet been launched.

## Actual module path

The basis is [Coconutat
e8787d9a77f81aa0a4a65e7b6ff18b12322b553d](https://github.com/Coconutat/android_kernel_huawei_kirin980/tree/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d)
with the tested USB patch and the separately documented recovery of published ELE
files. The source release dates from March 2019; an exact assignment to LYA - L29
9.1.0.358 from November 2019 has not been proven.

The captured runtime configuration has exactly three values `=m`:

| Option | Results | Public source |
|---|---|---|
| `CONFIG_HISI_BALONG_MODEM=m` | `drivers/hisi/modem/balong_modem.ko` | Composite Linux modem module, see below |
| `CONFIG_HW_SW_DEVICES=m` | `drivers/huawei_platform/usb/sw/sw.ko` | Eleven listed C files including two keyboard drivers; all available |
| `CONFIG_HISI_DUMMY_KO=m` | `drivers/hisi/hisi_dummy_ko/hisi_dummy_ko.ko` | A C file with a successful empty init function and empty exit function |

`Makefile:476–479` establishes `OBB_PRODUCT_NAME=kirin980`, `CFG_PLATFORM=kirin980`
and ARM64. The SoC header path also requires `TARGET_BOARD_PLATFORM=kirin980` (
`Makefile:422–430`). The usual top-level call sets `TARGET_BUILD_VARIANT := user`;
`choose_variant_modem=user` expressly states this selection. An explicit override can
otherwise select additional `_eng.mk` product definitions.

`drivers/hisi/Makefile:44–48` leads to `modem/`, unless `link_kernel` is `false`.
`drivers/hisi/modem/Makefile:5,34–38` reads product configuration and the SoC makefile
path. `makefile_soc_modem.mk:91–139` builds at `m` a composite `balong_modem.o` of
drivers, OAM, PS, `tafnew` and IMS. ** `modem_symbol.o` and `drv/buildin/buildin.o`
remain built-in in the kernel.** An isolated module build against any existing kernel
does not represent this overall path.

The exclusively reading GNU make evaluation with captured configuration and Kirin980
/user selection finds ** 346 uniquely selected modem objects; all 346 associated
source files are present**. She reads 21 modem makefiles. Among `drivers/hisi/modem`
no `.o` / `.a` templates were found. The proof contains the individual source paths
and hashes:
[modem-source-audit.json](../work/kernel-module-review/modem-source-audit.json). The
performed, unprescribed evaluation is retained in
`work/kernel-module-review/modem-audit.mk`. This is an input check, not a successful
compiler or linker run.

In the case of the conspicuous header paths investigated, there was no specific
missing proprietary input of the active Linux module path: The cases included
comments, inactive kernel version branches, regularly generated headers or the SoC
include path. Missing CCore /DSP-Verzeichnisse and additional CHR generator scripts
alone do not prove an error of this AP module path. The transitive compiler
/link check remains relevant.

## What `sw.ko` and the dummy module do

`drivers/huawei_platform/usb/sw/Kconfig` describes a keyboard connection via a single
line/ UART. `sw_core.c:982–1046` binds to `huawei,sw_kb` and contains the module
description corresponding to the stock ELF. The eleven source files implement
detection, HID, keyboard variants and communication to the input hub. The kernel
imports `kernel_send_kb_cmd`, `kernel_send_kb_report_event`, `kbdev_proxy_register`
and `kbhb_get_hall_value` have public export outlets in `inputhub/*/kbhub_channel.c`;
`hisi_adc_get_value` is in `drivers/hisi/adc/hisi_adc.c`.

The stock ELF has 84 import CRCs and an export, `sw_release_device`. In the recorded
maturity finding it was not loaded. From this follows no general statement about all
accessory states, but also no indication that it would be the WLAN driver. [ELF and
maturity inventory](kernel-source-provenance.md).

The public dummy file explicitly states its purpose: An older VTS test of
`/proc/modules` expects at least one entry. The stock ELF only imports
`module_layout`. The driver does not contain any actual hardware implementation. For a
consistent common set of modules, it can still be rebuilt.

## Firmware and initialization remain limits

The only read-only copied init rules of the telephone specify the necessary provision
of the jointly built modules. In `/vendor/etc/init/init.balong_modem.rc` already **
`on fs`** starts the service `modem_driver` which runs `/vendor/bin/insmod
/vendor/modem/modem_driver/balong_modem.ko`. His statements `disabled` and `class
late_start` do not postpone this explicit start. `post-fs` then waits for the modem
Sysfs entry; `post-fs-data` writes the starting value there. The dummy module is
loaded from `/vendor/lib/modules/` via `init.ko.rc` at `post-fs`.

Thus, a replacement of the modules is only too late for this starting path at
`post-fs-data`. A later hardware package must provide the consistent module set before
modem start. The Ramdisk path described above already integrates all three files at
`early-fs`; the early modem mount order is detected in the device boot. For `sw.ko` no
starting path was found in the investigated init rules; Accessory activation remains
to be checked separately. [Tracked paths, triggers and
hashes](../reports/kernel-module-boot-contract.json).

The AP driver does not rebuild the actual baseband firmware.
`drivers/hisi/modem/drv/loadm/load_image.c:80–138` uses `/vendor/modem/modem_fw/`,
inter alia `balong_modem.bin`, `modem_dt.img` and NV- /MBN-Daten; `:219–242` tries the
`sec_` files first. The active product configuration sets secure images, secure NV
processing and cold patches. The TEEK and secure boot calls at `:308–345`, `:470–499`
and `:691–765` remain part of the driver. The existing Huawei firmware and TrustZone
contracts must work; their success is not proven by existing C files.

Even a successful later module loading process would not be sufficient:
`drv/sysboot/sysboot_balong.c:65–102` logs errors of individual initialization
functions, but does not reliably pass them on in the normal thread path as errors of
`module_init`. For a function statement, therefore, modeminimalization logs and actual
radio and data function are required. In this work, no device test takes place.

## Consciously small configuration change

The published `Mate20_kirin980_mod_defconfig` differs in 60 explicit values from the
normal published Mate20 config and in 62 from the recorded runtime config. The last
number includes 32 deviating common values and 30 missing entries; missing here does
not automatically mean `n`. [Text
comparison](../work/kernel-module-review/mod-defconfig-comparison.json)

Among other things, it modifies the following protection areas:

| Range | Changes in the published `_mod_defconfig` over maturity |
|---|---|
| Compiler curing | Huawei CFI, RANDSTRUCT including operations /Performance-Option and STRUCTLEAK switched off |
| Module trust | `MODULE_SIG`, `MODULE_SIG_FORCE`, `MODULE_SIG_ALL`, SHA - 512 switched off; Trust /key values no longer applicable |
| Verified file systems | `DM_VERITY` and `DM_VERITY_AVB` decommissioned |
| Huawei curing | HHEE /Token, PMALLOC, Read-only LSM hooks, SELinux DB-/Bitmap-Schutz switched off |
| Other integrity functions | Integrity/audit and TEE antiroot switched off; other Huawei icons missing |
| SELinux | `SECURITY_SELINUX_DEVELOP` is activated |
| Hardware | Among others, sub-PMU, DIEID, battery identification and SOC control changed |

This configuration is not adopted. Your own attempt starts with the recorded runtime
config and explicitly only sets:

1. `CONFIG_HUAWEI_CFI=n` because neither `cfi.so` nor `drivers/cfi/cfi_report.c` have
   been published. This removes a real protective function and is not issued as an
   equivalent replacement.
2. `CONFIG_MODULE_SIG_KEY` on an exclusively locally stored private signing key with
   certificate.
3. `CONFIG_SYSTEM_TRUSTED_KEYS` on the proven public Huawei module certificate.
4. `CONFIG_LOCALVERSION="-lya-experimental-20261107"` for the visible identification
   of the candidate.

`olddefconfig` was successfully executed in separate OUT. The source base also removes
the same ** 47 explicit options, including 17 previously active** that were already
detected during the official Restore baseline trial. With the four explicit experiment
changes, ** 51 differences to runtime config** result. These already existing source
gaps must not be presented as merely a CFI change. [Normalization
delta](../work/kernel-experimental/normalization-config-delta.json), [Total
delta](../work/kernel-experimental/total_runtime-config-delta.json).

After normalization, signature verification/-force/-automatic, SHA - 512, MODVERSIONS,
RANDSTRUCT including operations- /Performance-Modus, STRUCTLEAK, HHEE /tokens,
dm-verity/ AVB, SELinux and the available SELinux- /LSM-/PMALLOC-Schutz continue to be
`y`. Force load and force unload remain `n`; SELinux development mode remains `n`.

For RANDSTRUCT and STRUCTLEAK, the actual Huawei plugin sources are available.
`scripts/gcc-plugins/Makefile` requires matching GCC plugin headers; the existing
official Android GCC - 4.9 binary distribution does not include them. The separate
investigation has now built both unchanged plugins with the matching plugin headers
from Debian GCC 6.3.0-18cross1. Compilers and Binutils 2.28-5 were unpacked
exclusively locally from the official Debian Stretch archive; their package bytes were
verified against the SHA-256 fields of the local `Packages.xz`. No host packages
were installed. The original GCC - 4.9 toolchain remains unchanged.

An actual ARM64 cross-compile with loaded plugins detects changed structure field
positions in normal RANDSTRUCT and in operation mode. The STRUCTLEAK sample program is
before the transfer of the structure `stp xzr, xzr`. These object tests prove concrete
compiler transformations, not a runtime test of the hardware. Compiler files, plugin
sources, binaries, trial calls and hashes are recorded in
[toolchain-provenance.json](../work/kernel-experimental/toolchain-review/toolchain-provenance.json)
and the reports referenced there.

The experimental kernel is explicitly built with ** GCC 6.3 instead of Huawei's GCC
4.9 **. Its code generation and structure ABI are not proven to be stock-compatible.
Kernel and all three modules must therefore be rebuilt together. In addition, the
plugins are located in the separate experiment tree on the path specified by Huawei's
Makefile with the name `aarch64-linux-android-4.9`; this historical path name does not
denote the actually executed compiler.

The also existing Clang CFI code under `kernel/cfi.c` uses other interfaces and type
checks. It is not an implemented replacement for Huawei’s GCC plugin and its
`__cfi_report` import. A full CFI port would be an independent development work.

## Own and Huawei module signatures

The source path supports the planned confidence building without switching off the
signature requirement:

- `certs/Makefile:16–28,114–125` and `scripts/Makefile:20–29` use the provided tools
  `scripts/extract-cert` and `scripts/sign-file` for a normal own `MODULE_SIG_KEY`.
  The special path with unpublished Huawei `build/tools/signkernel` tools is chosen
  only for the special key file name `huawei_signing_key.pem`.
- `certs/system_certificates.S:12–16` includes both its own signing certificate and
  the additional certificates from `SYSTEM_TRUSTED_KEYS`. The Huawei public key may be
  additionally present there; a Huawei private key is not required.
- `kernel/module_signing.c:83` calls PKCS # 7 verification with the built-in keyring.
  The verified branch in `certs/system_keyring.c:205–219` actually uses
  `.builtin_trusted_keys` at `NULL`; merely placing any of its own keys later on in a
  userspace keyring would not be the same confidence building.
- `CONFIG_MODULE_SIG_FORCE=y` remains active. With automatic signing, the signing step
  according to `scripts/Makefile.modinst:19–26` occurs during `modules_install`, after
  the optional stripping. `make modules` alone is not yet proof of signed artifacts. A
  future staging is carried out exclusively under the experimental directory; after
  signing, the modulus bytes must not be changed further.

The own RSA - 4096 key was generated under `work/kernel-experimental/keys/`; the
directory has mode 0700, private files 0600. No private key bytes were transferred to
reports or versioned files. The public own certificate has DER - SHA-256
`c96f3e832e024480ecfead3b900b4dfe4bf677e00ab18cf679ecd57abee1e2e8`. The regained
Huawei trust anchor has
`b1d52b69a8ef294813fe361121d26754755954c78bcfb3924df7916a6d3a90df`; the three
unchanged stock modules have already been cryptographically tested.

An additional familiar signature does not make old modules ABI compatible. The test
provides for a jointly newly built module set. `kernel/module.c:1347` even ignores the
release portion of `vermagic` in existing module CRCs; the visible experimental suffix
alone therefore does not prevent accidental mixing. There is no additional RANDSTRUCT
identifier in `include/linux/vermagic.h` here. Controlled module set, full icon
verification and common compiler /Layoutparameter remain required. The general
signature mechanisms are consistent with the [Primary Linux
documentation](https://www.kernel.org/doc/html/v4.19/admin-guide/module-signing.html);
crucial are the concrete 4.9 sources examined above.

## Separate workspace and next detection

`work/kernel-experimental/kernel/source` is its own git checkout.
`work/kernel-experimental/out` contains configuration and build products; Logs,
private keys and the local toolchain investigation are in separate subdirectories.
[candidate.json](../work/kernel-experimental/candidate.json) records source pin, patch
hashes, explicit config changes, public certificate hashes and protection values. The
existing baseline scripts have not been changed.

The real complete `Image.gz modules` attempt with Kirin980/user variables ended in
`11-build-battery-unwind.log` with return value zero. So far, the following specific
source and tool errors have been eliminated:

- [0003-dtc-remove-duplicate-yylloc.patch](../patches/kernel/0003-dtc-remove-duplicate-yylloc.patch)
  removes the double Lexer definition of `yylloc`, which prevents the DTC link with
  current host compilers. The basis is [Linux
  e33a814e](https://github.com/torvalds/linux/commit/e33a814e772cdc36436c8c188d8c42d019fda639);
  the same removal is also done in Huawei's supplied generated Lexer-C file.
- [0004-ext4-match-huawei-fscrypt-context-callback.patch](../patches/kernel/0004-ext4-match-huawei-fscrypt-context-callback.patch)
  adapts the EXT4 callback to Huawei’s existing four-argument
  `fscrypt_operations.get_context` interface. EXT4 reports zero over the optional
  `has_crc` argument, as it does not store the F2FS-specific CRC. The previous Xattr
  query is retained. This fixes the type error; Encryption and error paths are thus
  not yet tested at runtime.

- [0005-dm-verity-use-bio-error-callback.patch](../patches/kernel/0005-dm-verity-use-bio-error-callback.patch)
  corrects the obsolete two-parameter dm-verity end I/O callback. He now reads the
  error `bio->bi_error`, matching the tree's actual one-parameter interface and [Linux
  4.9](https://github.com/torvalds/linux/blob/v4.9/drivers/md/dm-verity-target.c).
  Huawei hash testing and FEC will remain.
- [0006-tzdriver-use-selected-host-tools.patch](../patches/kernel/0006-tzdriver-use-selected-host-tools.patch)
  uses the selected cross-preprocessor and an explicit `PYTHON2` variable. Two Debian
  Python 2.7 minimal packages tested against the official package index are locally
  unpacked; one wrapper `PYTHONHOME` is limited to this interpreter. Huawei's
  unchanged CFC generators thus successfully generate `cfc_data.c`, and `cfc_data.o`
  was compiled. [Tool
  verification](../work/kernel-experimental/toolchain-review/python2-provenance.json)
- [0007-camera-pmic-correct-shutdown-callback-types.patch](../patches/kernel/0007-camera-pmic-correct-shutdown-callback-types.patch)
  adapts the two camera power supply shutdown callbacks to `i2c_driver.shutdown` with
  return type `void`. A copied `rt5112` cast in the `fan53880` callback is corrected
  for its actual private type. Existing termination conditions and register accesses
  remain.

- [0008-battery-correct-power-supply-error-unwind.patch](../patches/kernel/0008-battery-correct-power-supply-error-unwind.patch)
  fixes the incorrect `struct power_supply **` parameter in the registration error
  path. The complete modern cleanup path only releases successfully registered
  supplies in reverse order, takes over `PTR_ERR`, avoids cancelling work that has not
  yet been initialized and erases the otherwise hanging global device pointer. The
  [Host test](../patches/kernel/tests/verify_battery_unwind.py) compiles the actually
  extracted source sections against controlled stubs: eleven intentionally failing
  registrations and two success cases exist. This is not a test of the charge
  controller on the device.

- [0009-correct-init-lifetimes-and-huawei-text-sections.patch](../patches/kernel/0009-correct-init-lifetimes-and-huawei-text-sections.patch)
  holds eight registered platform probes and the modem `sysctrl_init` callback in the
  permanent text. Four early memory callbacks used exclusively over
  `RESERVEDMEM_OF_DECLARE` receive the missing `__init` mark. `pmalloc_list` is marked
  as `__refdata`: `pmalloc_late_init` sets the pointer to `pmalloc_final_list` before
  releasing init memory under the existing mutex. Huawei’s executable `.cfc.text`
  section is prior to `_etext` according to the ARM64 linker script and is explicitly
  recognized as text in Modpost. The double `sd_sim_detect_run` export in the modem
  collection room is eliminated; the export at its implementation is retained. The
  Modpost checks remain on.

Huawei’s modem makefiles produce exceptionally long include command lines. The long
absolute project path crossed the individual argument boundary of the shell. The build
therefore uses the short absolute source alias `/tmp/lyak`, whose target was checked
before launch. A relative alias previously failed due to double prefixes in old Kbuild
Include rules. The successful Dry Run with absolute alias remained below the 128 KiB
limit with maximum 112.943 bytes per line. Full calls, logs and return values of all
attempts are in `candidate.json`. The uncompressed kernelbytes are 40.984.584 bytes,
`Image.gz` 15.181.918 bytes large. [Proof of build with artifact
hashes](../work/kernel-experimental/baseline-before-madv/build-result.json) The
[Module testers](../scripts/check_kernel_modules.py) finds for all 389 import CRCs of
the jointly built modules matching exports in the common `Module.symvers`: Dummy 1,
Modem 305, `sw` 83. All global undefined ELF symbols are versioned; the common
`vermagic` carries the experimental suffix. The intermediate modules are still
unsigned. [Test
result](../work/kernel-experimental/baseline-before-madv/module-check.json)

The first detailed Modpost review covered 15 kernel and six modem section mismatch
warnings, as well as double export `sd_sim_detect_run`; [Kernel
finding](../work/kernel-experimental/section-review/modpost.log),
[Modembefund](../work/kernel-experimental/module-section-review/modpost.log). After
patch 0009, the full build goes through without these warnings. Modeminimalization is
already waiting for the completion of its worker thread; this finding has been taken
into account in the lifetime test. Conservative conservation of the `sysctrl_init`
text does not replace testing of all asynchronous modem sequences.

## Checked current artifact set

The current rate is below `artifacts/kernel-experimental-20261107/`. It contains
`Image.gz` (15.181.964 bytes), the normalized config, `Module.symvers`, the public own
certificate and the three signed modules. It does not contain a private key.
`Image.gz` is a raw compressed ARM64 core selimage, **not a finished Huawei
flashimage**. [Manifesto with complete hashes and open
requirements](../reports/kernel-experimental-build.json).

`make modules_install INSTALL_MOD_PATH=<lokales Staging> INSTALL_MOD_STRIP=1` created
the modules exclusively in the project directory. Today's host `depmod` warns about
the `modules.builtin.modinfo` not generated on this old Kbuild version; the staging
call ends successfully anyway. Independent verification does not require this file.

[All 389 import CRCs and the three signatures
exist](../reports/kernel-experimental-modules.json) The proof of signing only uses the
expected external certificate (`openssl cms -nointern`); its DER bytes are also
included in the built kernel. Signaturzwang and MODVERSIONS are still on. [Negative
tests](../reports/kernel-module-check-negative-tests.json) show: a modified
`module_layout` - CRC fails for all modules; the Huawei certificate, also included in
the kernel, cannot confirm the new signatures; a single modified content byte in the
dummy module fails to sign, while the two control modules continue to exist.

The MADV backport is compiled in this artifact set. His semantics were still not
executed on this kernel. HHEE - /TrustZone and firmware compatibility, vendor hardware
and the additional Android 17 contracts remain independent open evidence. A later
loading or boat result is currently not available. `stock_security_equivalent`,
`stock_module_abi_validated` and `flash_ready` remain expressly `false`.
