# Kirin980 TrustedCore unter ACK

This is the started porting of the existing Huawei TEE interface. The CFC trace
component is now built and linked in a separate ACK compile profile. A separate board
profile now connects the CPU0 resources and clock supply; the first ACK device boat
confirms the preparation. Trace start and firmware registration are still not
implemented. The current Android 17 device boot reaches regular authenticated USB -
ADB but waits for Keymaster3 in Keystore2 and for `android.security.maintenance` in
Vold.

## Completed building blocks

`lya-trustedcore-abi.h` describes the native ARM64 command ring with the options used
in the reference system `TEE_SMP`, `SECURITY_AUTH_ENHANCE` and `TEE_CFC_ABI`. A packed
command is 105 byte in size, the ring with 19 entry and exit places 4.026 byte. The
CFC field `real_pid` and the authentication fields are part of the firmware format.
The checksum value is intentionally unaligned at Offset101, the output ring at
Offset2031. The driver must create the ring in a side-flush 4 KiB allocation; the type
size alone does not guarantee this allocation.

`lya-trustedcore-auth.h` exclusively takes over the wire primitive for Invoke
commands: IEEE - CRC32 with Seed0 without initial /Endinversion, XOR with the session
scrambler and then scrambling of the operation address/PIDs. The reception test is
equivalent to Huawei's `verify_cmdbuff`. Such verification does not replace session
authorization, token /timestamp check or cryptographic initialization. Global
commands and agents have their own original paths. The session link described below
complements these primitives; missing sessions are not replaced by a dummy key.

## Testing

From the project directory, after the existing ACK Android kernel build:

```sh
python3 scripts/verify_ack_trustedcore_abi.py
python3 scripts/verify_ack_trustedcore_auth.py
```

The first tester requires the read-backed reference configuration under
`work/kernel-ack-6.18/tee-port/`. It compiles the original Huawei structural
definitions and the new header with ACKs ARM64 compilers and configuration headers.
All field positions and ring positions must match for the active profile. The seven
other option combinations must be different. The source comes from
`work/kernel/source-restored`, with fixed hashes of the Huawei files used.

The second tester compares the new functions with the wire functions extracted from
the original source and independently with synthetic Python zlib fixtures. 256
Commands cover empty, half and full operation addresses as well as scrambling to zero.
6.720 individual bit errors and 256 incorrect check keys are detected. The host run
uses ASan/UBSan. Additionally, the real header compiles with ACKs ARM64 headers; the
object references `crc32_le`. No TEE call is executed and no session material is read
from the phone. The reports are below
`reports/kernel-ack-trustedcore-{abi,auth}-tests.json`.

## CFC trace component in ACK

`lya-trustedcore-cfc-core.h` implements the registry sequences for the four
Linux-managed components of the CPU0 chain. On successful paths, all read, write and
barrier steps match the features extracted from the unchanged Huawei code. The code
receives the existing funnel ports and correctly passes the ETM address range,
including the exclusive endpoint, to the hardware.

Timeouts are now passed on and block the further use of the affected state until
restart. After an unconfirmed ETM stop, no downstream FIFO flush is started; after a
failed FIFO flush, its capture is not switched off. The caller must then hold the
clock references and cancel the TEE path. There is no IO handle for the TEE used end
buffer.

`lya-trustedcore-cfc.c` binds these sequences to real ACK- MMIO accesses, prepared
CCF -clocks, CPU0 -pinning and a IRQ - /Preemption-Guard. The Guard may only enclose
the short market successes; Session cryptography, userspace copies or TEE calls belong
outside. Firmware seqlock and repetition when it is changed are still to be
implemented from the later transport. The current profile keeps clocks over the boot
time and does not implement runtime PM, hot removal or multicore operation.

Separate build, without changing the previous display /UFS-Kernelbaums:

```sh
python3 scripts/prepare_ack_tee_kernel.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya/tee:lya_tc_cfc_compile > tee-port/cfc-kernel-build.log 2>&1
cd ../..
python3 scripts/verify_ack_trustedcore_cfc.py
python3 scripts/verify_ack_trustedcore_kernel.py
```

The complete kernelbuild is in place. CFI Callback checks and shadow call stack
prologue/epilog are detected in the linked code. The compiler can outsource the Start
Assist; the CFI check therefore includes the entire protected `.cfc.text` section. The
device tree of this compile profile remains the same as the previous Android candidate
and does not yet contain an activating CFC node. No flash image is generated. The
separate board profile and its device findings are at the bottom. Real trace timeouts
and firmware exchange are still not tested for hardware.

The ASan /UBSan check includes 24 complete comparisons with the original Huawei
registry sequences, five timeout cases and ten invalid calls. In particular, blocked
further accesses and re-locked CoreSight registers are checked for error paths. The
reports are under `reports/kernel-ack-trustedcore-cfc-tests.json` and
`reports/kernel-ack-trustedcore-cfc-kernel-build.json`.

### Code range, markers and rules

The ACK linker script now reserves a 512 KiB-oriented 512 KiB code range. Markers are
in front of the CFC functions, according to the original Huawei layout. All runtime
functions of the new trace component are in the executable, non-writable ELF -section
`.cfc.text` ahead `_etext` and the later released init memory. The usual initcall
wrapper remains in the init text. Linker assertions prevent the intended code window
from being exceeded unnoticed. This occupies the built layout; a physical firmware
registration and DMSS protection configuration are not yet executed.

The real marker and rule range of the current compile kernel is still empty.
`lya_tc_cfc_begin` rejects empty audit areas and audit areas deviating from the
provided linker window with `-ENODATA`. There are no replacement markers for the still
missing TEE client functions.

`lya-trustedcore-cfc-markers.h` contains the ARM64 jumps to the separate marker area
and back, as well as the original data transfer via `CONTEXTIDR_EL1` with subsequent
restoration. Marker functions are not inlined so that their global symbols remain
unique. The raw macros require an already held trace guard and do not replace the
still missing firmware Seqlock and retry path.

The emulator test performs these actual ARM64 instructions on cortex A55 and cortex
A76 at EL1. Each of three value pairs checks the return, the function result, the
restored context ID and the received shadow stack pointer. A hardware breakpoint in
the emulator additionally stops before the recovery command; there, the actually
transmitted 32 bit context data is read and checked. Their synthetic marker names are
linked exclusively to an emulator ELF, never to the telephone kernel.

The rule generator now works without Python2. The Python 3 adjustment generated from
the hash-pinned Huawei files replaces `has_key`, materializes the indexed `filter` and
uses a deterministic state and event order. The complete automaton is verified against
the actual tables of the compiled reference kernel: 13 Events, 11 states and all 143
transitions match, including the event and state flags except the index numbers. The
relative relocations of the reference ELF are evaluated. Three Python hash seeds
produce the same C output.

The created ARM64 rule object contains 784 bytes and thirteen unresolved references to
the real client markers. Linking to the telephone kernel is effected only after
porting it. Neither the generator test nor the emulator prove a trace recording or
acceptance by TrustedCore.

Additional tests from the existing work tree with the compiled reference kernel at
`work/kernel-reference-capture/out/vmlinux`:

```sh
python3 scripts/verify_ack_trustedcore_markers.py
python3 scripts/prepare_ack_trustedcore_rules.py
```

[marker check](../../../../../reports/kernel-ack-trustedcore-marker-tests.json),
[Control Generator and Complete Automatic Matching](../../../../../reports/kernel-ack-trustedcore-rules.json).

## Next integration

### Measured CFC Treaty

A short diagnosis with one's own trusted module key read in the running reference boot
`e321366f-b013-420b-9c13-1560bc97eb14`: `cfc_is_enabled=1`, 524.288 byte of protected
code, 784 byte rules and no rest at the 512 KiB alignment of the code start. This
measurement confirms the active CFC guard in the reference kernel. The original
firmware response word was not subsequently read from a possibly reused command ring.
From a mere `false` one could therefore not derive a confirmed CFC deactivation
response.

The module only reads this status byte and sizes from fixed kernel symbols. It does
not accept addresses and does not read session data. Module import CRCs, compiler
plugins, signature and the certificate already present in the kernel were checked
before loading. The module is removed again; Boot completion, enforcing, both boot
partition hashes and ongoing teecd/keymaster services are confirmed. The kernel taint
changed von512 auf4608: the additional Bit4096 marks the external module and remains
set until the next boat. There was no further flash or restart.

For CPU0, the reference device tree read out live contains the following chain:

| Component | MMIO basis | Reference Directive |
| --- | --- | --- |
| CPU0 ETM | `0xed840000` | Linux programs trace source and address range |
| Cluster-Funnel | `0xed001000` | Linux activates the used input port |
| Cluster ETF | `0xed002000` | Linux prepares FIFO and empties it at completion |
| Top-Funnel | `0xec031000` | Linux activates the used input port |
| Top-ETF | `0xec036000` | `cfc-used-in-tee`; Original driver used `ops=NULL` |

The original driver first prepares the downstream components and lastly the source; at
termination, it first empties the source and then the downstream components. The sink
marked as TEE -used does not receive Linux Prepare- and flush calls. The ACK port must
receive this separation.

The clock dependencies lead via `clk_at`, `clk_atdvfs` and `clk_cssys_div` to the
common system bus. The reference clock overview reports for `clk_at` 118.571.428Hz and
`apb_pclk` 20MHz; these are software values, not pin measurements. The Inspector does
not accept a specific active entrance for several Mux parents. CPU0 is the first
target for the existing `maxcpus=1`; the eight CPU trace sources and their energy
management are thus not already ported to ACK.

Reproducible evaluation of the stored data:

```sh
python3 scripts/inspect_ack_trustedcore_topology.py
```

The measurement and its limits stand in
`reports/kernel-ack-trustedcore-reference-state.json`; the topology and its source
and file hashes in `reports/kernel-ack-trustedcore-topology.json`.

### Prepared CFC Voltage and Clock

The common USB - /UFS-Provider now contains a separately released CFC clock output. It
takes over the measured CSSYS divider `/2` without changing its register. USB retains
its current voltage range; CFC uses ID19, Bits22:23 in PMCTRL354. Both requirements
run under the same Mutex and Hardwarelock19 over the existing Mailbox13. Each consumer
only restores his own previous field when sharing.

The host check includes 64 combinations of both initial values and request/release
sequences, eight error cases and six clock scenarios. The existing 32 USB tension
cases and 653 clock /UFS cases also exist with ASan/UBSan. An insecure clock
/voltage transition holds additional parent references and is stored for the boot as an
error. The CFC clock itself does not write a divider; its existing parent chain can
continue to execute joint autodivider and USB voltage transactions.

The additional temperature status test is a conservative bring-up limit; the
corresponding optional Huawei test was switched off in the reference config. Full
temperature, charging and energy management remains open. The previous compile profile
still contains neither `hisilicon,enable-cfc-clock` nor a CFC node. The separate board
profile `lya_tc_cfc_board` adds exactly these two elements. Both complete ACK builds
exist. The board profile has been confirmed on hardware ID19 - Spannungsstufe3 and
successfully prepared clocks; a trace recording or firmware exchange is thus still not
proven.

```sh
python3 scripts/verify_ack_cfc_power.py
python3 scripts/verify_ack_trustedcore_kernel.py
```

[Voltage/clock test](../../../../../reports/kernel-ack-trustedcore-power-tests.json)
The provider now checks the exact AT /APB-Handles of the common clock provider,
maintained references, divider and voltage state before its publication and before a
later trace start. The new board selection is explicitly separated via Kconfig; USB,
UFS and display must remain unchanged in the canonically compared device tree. The
full 22 cases MMU run and all previous platform /display checks apply to the new
image.

```sh
python3 scripts/verify_ack_trustedcore_kernel.py --board
python3 scripts/verify_ack_idmap.py --target lya_tc_cfc_board
python3 scripts/verify_ack_boot_map.py --target lya_tc_cfc_board
python3 scripts/verify_ack_checkpoint_placement.py --target lya_tc_cfc_board
python3 scripts/verify_ack_mmu.py --target lya_tc_cfc_board
python3 scripts/prepare_ack_cfc_board_test.py
```

[Boardbuild](../../../../../reports/kernel-ack-trustedcore-cfc-board-build.json),
[Tested flash
image](../../../../../reports/kernel-ack-trustedcore-cfc-board-preparation.json),
[Separate instrument
findings](../../../../../reports/kernel-ack-trustedcore-cfc-board-device.json). Next
TEE step is the actual client functions, their markers, rules and the physical
firmware contract; clock preparation does not replace them.

### Bootstrap and sequence protocol

`lya-trustedcore-bootstrap.c` takes over the actual 40 byte CFC registration data used
by the original in the packed queue output. The input describes physical addresses for
the 512 KiB code range and the 784 byte rules. It must later come from the real left
sections. Empty rules, incorrect alignment, overlap, overflow and an already used
queue are rejected. The helper himself does not establish cache coherence nor DMSS
protection and does not perform any SMC; these tasks remain in the later transport.

An explicit phase separates preparation, irrevocable publication and response
consumption. Once the page has been published, it is also referred to as firmware-side
in the event of errors. A timeout must therefore never lead to the release or reuse of
the page. The actual page allocation and a firmware shutdown protocol are not yet
connected.

The answer contains a CRC32 value as well as the 48 byte root format of AES key and
IV. The helper checks this original wire checksum and requests the explicit CFC
activation response of the measured device. Deactivation and unknown responses are not
considered as permission to skip the markers. Both queue arrays are deleted after
response consumption; private root material is preserved only in the successful kernel
state and is never output. CRC does not replace the trusted firmware call or later
session authentication. The tests to date use only synthetic key material.

`lya-trustedcore-cfc-sequence.c` adopts the order of the active Huawei wrapper:
watching straight meters, CPU - /IRQ-Guard holding, re-reading, starting trace,
sending markers, stopping trace, unlocking guard and comparing counters. If modified,
only the short marker block shall be repeated; Session effects belong outside. The
retry budget now also limits permanently changing meters. Errors and an exhausted
budget lock the sequence state instead of reporting an unconfirmed marker as
successful. The caller must serialize the entire run and later tie in the real
registered firmware seqlock page as well as the actual client markers. The callback
tests do not replace this physical connection.

64 Synthetic key responses are compared with the original functions and independent
Python zlib values. 26.624 Individual bit errors, 192 deactivation /unbekannte
responses and 20 invalid metadata /phase cases are detected. 48 active sequences
correspond completely to the original callback order; seven error cases and four
invalid cases exist. ASan, UBSan and LeakSanitizer remain active. Only the unaligned
`u32` read access of the original status parser to queue offset 2031 is replaced by an
equivalent `memcpy` for host comparison; the port uses this defined access from the
start.

The separate profile `lya_tc_bootstrap_compile` links these real functions to CFI and
Shadow Call Stack. It does not install an initcall and does not activate a new CFC
device tree node. Rules and real client markers remain unlinked in the kernel. This is
not yet a working TEE driver and no reason for a new phone start.

```sh
python3 scripts/verify_ack_trustedcore_bootstrap.py
python3 scripts/prepare_ack_tee_kernel.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya/tee:lya_tc_bootstrap_compile > tee-port/bootstrap-kernel-build.log 2>&1
cd ../..
python3 scripts/verify_ack_trustedcore_kernel.py --bootstrap
```

[Original comparison and error cases](../../../../../reports/kernel-ack-trustedcore-bootstrap-tests.json),
[complete Kernelbuild](../../../../../reports/kernel-ack-trustedcore-bootstrap-build.json).

### Common command ring

`lya-trustedcore-ring.c` binds the packed queue to ACK's atomic acquisition/release
operations and the original ISB/WMB barriers. Binding requires a successful bootstrap
with active CFC response, as well as real timestamp and checksum callbacks. The ring
code itself does not replace session authentication. The common lockword is located on
the queue offset 24 on the side flush allocation; the port does not accept a possibly
unaligned address of any packed member.

New commands are reserved with `in_bitmap` and `doing_bitmap`. Both authentication
steps then run outside of the common lock and the Preemption Guard. Only after their
success is `doing_bitmap` deleted under the lock and the command released for
processing. After an error, only a demonstrably unpublished reservation will be
cleaned up. An existing repeat reservation is retained in the event of authentication
errors, as in the original.

The response treatment receives the priority of SS /MT-Agentennachrichten before the
two pending results. Normal results release the input bits; Pending and agent paths
keeps their slot and baseline data for reuse. A separate Shadow Agent Path is
responsible for selecting and deleting the three bitmapbits from Huawei’s original. An
unsolicited shadow response is skipped when searching for a new slot and is retained
for the dispatcher. This is a conscious addition to the original search, which alone
`in_bitmap` examines.

The common lock has a finite poll budget. Timeout, an incorrect share word or a
reservation unexpectedly changed during authentication block further ring accesses.
Local Preemption is also released again on error paths. The already published page
remains referenced on the firmware side; the port does not provide an unsecured
cancel/free path for potentially active commands.

The host check compares for all 19 slots normal responses, both pending values and
agent priorities with the extracted original functions. Total page content, usage
result, authentication calls and barriers match on valid original paths. In total, 204
serial cases and 1.024 round trips exist with eight parallel callers and an explicit
synthetic peer. The test runs the productive lock adapter; the hostshims model CPU0
prevention and atomic wire operations. They do not demonstrate real Secure-World
parallelism, nor cache coherence, nor true session authentication.

The complete ARM64 compile kernel contains the ring functions in the intended CFC code
range. There is still no initcall, SMC -dispatcher, IRQ and agents- service or user
access that enables these functions. A copied response is raw wire information and
must still pass through the original session /response checks before agent calls or
userspace copies.

```sh
python3 scripts/verify_ack_trustedcore_ring.py
python3 scripts/prepare_ack_tee_kernel.py
# Build the full lya_tc_bootstrap_compile target as shown above.
python3 scripts/verify_ack_trustedcore_kernel.py --bootstrap
```

[Ring original comparison and parallel model](../../../../../reports/kernel-ack-trustedcore-ring-tests.json),
[Build and origin](../../../../../reports/kernel-ack-trustedcore-bootstrap-build.json).

### SMC Registry and Resumption

`lya-trustedcore-smc.c` now implements the native register call and the two different
C-executions from `smc_smp.c`. A raw registration sets `x0=TSP_REQUEST`,
`x1=page_phys`, `x2=SECURE_CONFIG` and `x3=page_phys>>32`. Normal requests, on the
other hand, use `x1=operation`, `x2=caller_id`, `x3=ta` and `x4=target` according to
the original rules. Unused input registers shall be explicitly listed on: 0 set. The
firmware status values remain 64 bits; the crash detection takes into account the
lower 32 bits like the original caller. Return value 0 of the C function means a
completed exchange, not a successful TEE command; the firmware status must be
additionally checked.

The ACK backend code uses `arm_smccc_smc`, executes ISB / WMB before and after entry,
and holds CPU0 during this time using Preemption Guard. One call on another CPU fails
before firmware entry and restores local preemption. Actual scheduling on CPU0, SECS -
/SPI- energy supply and cache /DMA-Synchronisierung remain duties of the missing
parent dispatcher; the backend initializer activates nothing.

`PREEMPTED` continues with `SCHEDTO` and the TA- and target values returned. The initial
`SMC_EXIT_MAX` sentinel used in the original for FIQ shadow calls is also taken into
account. The finite budget includes all repetitions; unknown returns, crashes, entry
errors, or end of the budget block further calls to this state. A possibly published
ring or active slots may not be released.

3.840 Request history checks all five operation classes, initial continuation states,
high caller states /TA-/Target-Werte, and multiple interruptions. Further 36 raw
registrations check physical addresses above 4 GiB, their upper portion and the
repetition rule. For host comparison, only the original inline ASM blocks are replaced
by a synthetic peer and the four fixed ARM64 register bindings are removed from the
raw function. The defined registers and continuation data are compared; the
indeterminate remaining original registers are not used as desired values. Seven
errors and ten invalid cases exist with ASan/UBSan/LeakSanitizer. This is not a
firmware emulator.

The full ARM64 build and disassembly demonstrate the actual call of the ACK- SMCCC
entry and its SMC instruction. SMC - functions are within the intended CFC range; CFI
and Shadow Call Stack remain active. There is still no initcall, user access, or
enabled transport running the new path on the phone. Real registration, marker
and rule binding, power supply and session authentication must be merged before the first
hardware exchange.

```sh
python3 scripts/verify_ack_trustedcore_smc.py
python3 scripts/prepare_ack_tee_kernel.py
# Build the full lya_tc_bootstrap_compile target as shown above.
python3 scripts/verify_ack_trustedcore_kernel.py --bootstrap
```

[Register-/Wiederaufnahmevergleich](../../../../../reports/kernel-ack-trustedcore-smc-tests.json),
[native build and SMC disassembly](../../../../../reports/kernel-ack-trustedcore-bootstrap-build.json).

### SECS Power possession of the measured device

The current reference device tree contains `/secs_power_ctrl` with
`secs-atfd-power-ctrl`, without `sec-s-regulator-enable` or `secs-clk-freq-adapt`.
`CONFIG_HISI_SECS_CTRL=y` involves the actual driver; the other-named, switched off
`CONFIG_SECS_POWER_CTRL` is not relevant. SPI0 and SPI1 are disabled in both the FDT
and the running OF tree, have no `smc-flag` and no registered SPI master. Together
with the zero initialization of the SPI flags set exclusively by the sample, it
follows that `spi_init_secos(0/1)` does not perform a clock action in the reference
path. The flag values themselves were not read from private kernelmemory.

`lya-trustedcore-secs.c` takes exactly the firmware-controlled CPU0 path. A Mutex
serializes successful references and all firmware commands. The first get sends
`POWER_UP`, then `SECCLK_EN`; further gets only increase the reference number. The
last put sends `SECCLK_DIS`, then `POWER_DOWN`. The real backend code uses the
original service `0xc500aa01` with subfunction `0x55bbccf0`, fixed length argument 0
and only the four power /Clock- commands. A firmware status is treated as a signed 32
bit value as in the original; positive error values are not returned as a successful
get/put.

The original timer is not started in the CPU0 -only profile. The port requires a
stable topology with exactly CPU0 online for each actual firmware entry and holds the
CPU hotplug readlock. It does not replace a complete SMP, suspend, temperature or
charge controller. Regular requests need this ownership before SMC; the original raw
initial registration, on the other hand, uses a separate path without this power
clamp.

Error in one of the four steps lock the owner until restart. There is no speculative
rollback and no re-get that could mask a failed turn on via an already raised counter.
The hero flags only mean confirmed steps; when locked, a false flag does not prove a
physical power-off. Underflow and overflow of the references are rejected. Mutex
accesses belong in normal process context, outside of the CFC - IRQ - /Spin-Guards.
After publication of a firmwarequeue, a power error still does not allow their
release.

32 Reference sequences with alternating get/put nestings, together with all defined
firmware arguments, correspond to the original functions. Four error prefixes,
topology rejections and 1.024 modeled parallel cycles with eight callers exist under
ASan/UBSan/LeakSanitizer. Non-selected regulators /DVFS-Zugriffe trigger an error in
the host model. Real rails, timelines and firmware responses were not tested on the
phone.

The full ACK build links the controller in the provided CFC area. There is still no
activating device tree node, initcall or call in the TEE dispatcher. The normal
reference ran unchanged during work; on the telephone only public DT /SPI-Statusdaten
were read.

```sh
python3 scripts/verify_ack_trustedcore_secs.py
python3 scripts/prepare_ack_tee_kernel.py
# Build the full lya_tc_bootstrap_compile target as shown above.
python3 scripts/verify_ack_trustedcore_kernel.py --bootstrap
```

[device profile, original comparison and parallel model](../../../../../reports/kernel-ack-trustedcore-secs-tests.json),
[Native build and power backend](../../../../../reports/kernel-ack-trustedcore-bootstrap-build.json).

### Composite start sequence and cache ownership

`lya-trustedcore-startup{,-native}.c` connects the bootstrap codec to the native SMC
backend. A synchronous CPU0 worker first checks the real code and rule regions and the
CFC supply. After that, he creates a zeroed 4 KiB ring page and the registration
metadata, cleans code, rules, and ring up to the coherence point, and publishes the
physical page. After the firmware call, it invalidates the ring, checks the root CRC
and CFC flag, cleans the deleted common response data, and only then binds the CFC
provider to the long-lasting bootstrap state. Kernel image symbols are translated with
`__pa_symbol`, the separately allocated page with `virt_to_phys`. Key material is not
logged.

Before publication, failed pages are deleted and released. After that, they remain
permanently reserved even in the event of errors: a failed call does not prove that
the firmware is no longer using the page. The controller locks further attempts; a
global lock also prevents a second registration by another controller object. The
objects must therefore remain the entire boat life.

The current real build still does not contain any client markers and rules. The native
start would therefore already cancel before allocation and firmware call with
`-ENODATA`. There is no activating initcall. The host test combines the actual
production modules with explicitly synthetic firmware responses: success sequence, 18
error cases and four invalid calls exist under ASan/UBSan/LeakSanitizer. This does not
yet prove registration on the phone. The SECS controller remains separate and must be
connected to the later full transport.

```sh
python3 scripts/verify_ack_trustedcore_startup.py
```

[Zusammengesetzte Hosttests](../../../../../reports/kernel-ack-trustedcore-startup-tests.json).

### Session cryptography

`lya-trustedcore-crypto{,-native}.c` ports the AES - 256 - CBC data format from
`tc_client_driver.c`: An expressly handed over IV remains unchanged; without this, the
16 -Byte-IV is at the end of the cipher. The replenishment corresponds to Huawei’s CMS
helpers: already targeted payload data does not receive an additional block, otherwise
up to 15 equal padding bytes will be added. The API does not remove padding when
decrypting and does not check header or session.

The native backend waits for the kernel random generator and uses
`crypto_alloc_sync_skcipher`. It performs the operation in a private, physically
connected kmalloc buffer, copies the result back only after success and deletes
buffer, request and temporary IV. The calls are allowed to sleep and belong outside of
ring /Trace-Spinlocks in process context. An identical one and output buffer is allowed,
partial overlap is rejected. The maximum buffer size is 4 MiB; an unavailable
contiguous allocation returns an error.

2.048 Cases compare the real Huawei framing features to the ported codec, including
encryption, decryption, end-IV and in-place operation. 8.512 Cases compare the
replenishment. Two public AES - 256 - CBC vector cases additionally examine the
result. The host uses OpenSSL as a AES primitive, not keys or sessions from the phone.
RNG and cipher errors and invalid lengths are also tested.

```sh
python3 scripts/verify_ack_trustedcore_crypto.py
```

[Cryptography
comparison](../../../../../reports/kernel-ack-trustedcore-crypto-tests.json) This is
not session authentication yet: The real session headers, challenges, tokens,
timestamps, client markers and firmware responses must still be integrated and tested.
There is no automatic call.

### Session parameters and challenge

`lya-trustedcore-session.c` depicts the original exchange of session parameters.
`get_request` Creates a non-zero 32 -bit challenge word in 112 -byte request buffer
for `GET_SESSION_SECURE_PARAMS`; this request is unencrypted in the original. After
the actual firmware exchange, `get_response` is to decrypt the 112 byte response using
the bootstrap root key. The bootstrap must be `READY` and CFC active. The 84 byte
dataset contains a 24 byte header and 60 byte scrambler /key material; the
encrypted plain text is aligned with 96 byte, followed by 16 byte IV.

Magic including NUL, payload length and Huawei CRC are checked before the keys are
taken over. The answer does not contain a challenge echo. The two unused Magicbytes
and the replenishment are not checked as in the original. The challenge is only
returned in the later encrypted OpenSession parameters with session key. Per session
there is a separate, serializing state by the caller instead of the old global
`g_cur_session_secure_info`. After a failed response, it is deleted and blocked;
OpenSession output data is copied only after successful encryption. `clear` deletes
the full private state.

64 Full OpenSession parameters match byte-accurately with the original generator
function. All 672 individual bit changes of the 84 byte record result in the same
acceptance/rejection as the original header check. The host tests use synthetic key
material and also check the deletion and locking for errors. No command is sent and no
TA opens. `KEYS_READY` means only the successful format check; Firmware trust, command
assignment, identity, CFC, tokens and session lifetime remain the task of the
transport still to be connected.

```sh
python3 scripts/verify_ack_trustedcore_session.py
```

[Original comparison of session parameters](../../../../../reports/kernel-ack-trustedcore-session-tests.json).

### Mailbox Storage and Registration

`lya-trustedcore-mailbox{,-native}.c` provides the original contiguous 4 MiB pool and
a separate 4 KiB registration page. The native controller uses an order 10 allocation;
if there is no contiguous memory, there is no scatter-gather substitute. The registry
page contains global UUID, the full 120-byte ARM64 operation and command `0x17`.
Private pointer fields remain as in the original zero. The pool, descriptor and
bootstrap ring must not overlap physically or virtually.

Prior to publication, `native_discard` can delete and share both areas. After
publication, they remain reserved until restart, even if registration has failed. Only
`finish(0)` after an actually verified registration response allowed suballocations.
The controller itself does not execute cache access and firmware call. The later
transport connection must synchronize before `publish` and must not call `finish(0)`
as a substitute for a real completed command.

The Allocator reserves aligned powers of two of 4 KiB pages and deletes the entire
reserved area at allocation and release. Selection is made via limited first-fit
instead of Huawei’s list order; Size, alignment and physical dependence are
maintained. Pool-bound handles with monotonous identifiers prevent foreign and
outdated releases. Published buffers can only be released after an exactly assigned,
tested terminal firmware result. Pending /Agent- answers are not enough for this. An
unknown state of transport locks the entire pool. All operations are to be serialized
by the caller; the native owner is to hold `owner.lock`.

16 Registrations with addresses above and below 4 GiB match byte-accurately with the
original registration function. The host test checks full occupancy with 1.024 pages,
4.096 mixed operations, non-overlap, deletion, old/foreign handles and six native
lifetime cases. The actual native owner runs against a simulated allocation and
physical mapping. There was no registration on the phone and yet no hardware proof of
a 4 MiB allocation under ACK.

```sh
python3 scripts/verify_ack_trustedcore_mailbox.py
```

[Original Mailbox Comparison and Memory Checks](../../../../../reports/kernel-ack-trustedcore-mailbox-tests.json).

### Composite command transmission

`lya-trustedcore-dispatch.c` connects the actual ring, SMC and SECS building blocks
over the entire command lifetime. After preparation of the user data, the ring
publishes the authenticated command. The SECS supply includes the SMC call, including
its limited readmissions. Upon confirmed return, the power is supplied, the response
is synchronized and the caller-specific response check is executed. A transport
conclusion with return 0 is independent of `response.ret_val`: A TA can regularly
report an error back.

`PENDING` returns `-EINPROGRESS` and receives slot and payload data; `resume` uses the
same reserved slot. At `PENDING2`, first the agent runs, then the command is
authenticated again and sent. A normal SMC exit without response awaits notification
and continues with `SCHEDTO` as needed. External loops and SMC reshoots are limited.
Terminale SS- /MT-Antworten receives its own release path, which compares the still
reserved, unchanged response; this is not a cancellation of a still active command.

The callback connection is mandatory and does not contain a production facility: user
data must be checked/bound and synchronized before publication. The response
verification must verify identity and possession before accessing any derived
addresses, and then perform the actual cache and session-/ token verifications.
Notifications and agents need their real implementations. Command owners and payloads
are to be serialized per call; the backend coordinates common cache accesses and CPU0
inputs. A global transport ban must not lock out any required notification/shadow
workers when waiting or calling an agent. Execution takes place in sleepable CPU0
context. The code does not install initcall or user interface.

Error after possible publication lock ring and dispatcher. In the case of an unclear
SMC output, the confirmed SECS reference is not speculatively given. Unlike the
original troubleshooting, a potentially active command is not released. A failed agent
is also not blindly acknowledged. Owners and user data are retained until the later
controlled treatment or restart.

The host test executes all four production modules together. Nine terminating paths
cover normal/faulty TA results, SMC prevention, notification, SCHEDTO, PENDING, agents
and SS/MT. 18 Error paths check identity, checksum, time limits, power supply and the
unchanged terminal release. Firmware, power, cache, authentication and notification
counterparts are synthetic. The existing ring-original comparison and parallel
regression exists again.

```sh
python3 scripts/verify_ack_trustedcore_ring.py
python3 scripts/verify_ack_trustedcore_dispatch.py
```

[Zusammengesetzter Dispatcher-Test](../../../../../reports/kernel-ack-trustedcore-dispatch-tests.json).

### Notification page

`lya-trustedcore-notify.c` ports the registration format (`cmd_id=8`) and the joint
notification page ownership contract. The ARM64 entries are 56 bytes in size, their
context starts at Offset8. 72 Entries and a metadata entry occupy 4.088 bytes of a 4
KiB page. Timer and RTC use the fixed places0 und1; the general search starts at
Platz2 and covers Wakeup, Shadow, FIQ-Shadow and Shadow-Exit. The highest bit of the
32 bit control word is the filed bit; the type lies in the unteren31 bits.

Upon reading, the entry is copied with the original memory barriers, the reception
statistic is updated and only then the shared filed bit is returned. A private copy
will be preserved until confirmed treatment. Changed control words and unknown types
lock the owner. In the event of a treatment error, the caller must also block it;
published pages are not released. The atomically adopted missed mask is also preserved
until processing. Wakeup broadcast and FIQ broadcast are the known masks; unknown bits
are not treated as successful. Payload integrity still depends on the firmware not
changing a filled slot.

16 Registrations and 280 entries, including their common page changes, match
byte-accurately with the original functions. Fixed timer places, missed masks and
seven possessions /error cases exist under ASan/UBSan/LeakSanitizer. The stored public
reference DT describes SPI344, level-high, under GICv3. The running reference, which
is only read-checked, confirms `tc_ns_client` to GIC - INTID376, Linux- IRQ142, in
boot `a1085949-e0e8-4d5a-abec-c37054be2a00`.

There is no IRQ handler yet and no callback for timers, shadow /FIQ-Worker or waiting
commands connected. The helper does not register any page in the firmware and does not
activate an interrupt. A global transport ban must not lock out the later notification
workers while an order awaits their progress; the Dispatcher Treaty is specified
accordingly.

```sh
python3 scripts/verify_ack_trustedcore_notify.py
```

[Original Comparison and Public IRQ Evidence](../../../../../reports/kernel-ack-trustedcore-notify-tests.json).

### Native wake-up lists

`lya-trustedcore-wait.c` uses Linux Waitqueues, Atomics and a short spinlock-protected
assignment of Caller ID to Waiting Space. Up to 19 active command owners are
registered prior to the ring release and will be retained over PENDING. Generations
prevent the use of old handles; duplicate caller IDs are rejected. An unsubscription
is only allowed after confirmed completion or demonstrably unpublished error. It is
not a cancellation of an ongoing Secure World call.

Wake-up messages are stored before sleep and taken over atomically when waiting.
Normal messages coalesce. Shadow-Exit takes precedence and leads to `-ESHUTDOWN`,
instead of being overwritten by a later normal wake-up message as in the old
`atomic_set`. A zero caller remains a no-op as in the original; an unknown caller
gives `-ENOENT`. Broadcast awakens all registered owners. The waiting time is limited
to a maximum of 60 seconds; Signals and timeout are returned as errors.

An active waiting operation prevents log-out and a second simultaneous waiter of the
same owner. In the event of transport errors, `poison` wakes all sleepers with `-EIO`
and blocks deregistration and reuse until restart. No global transport barrier must be
kept above the waiting point that blocks the required notification worker. The owner
is boot-lifetime; there is no automatic activation or release of a poisoned owner.

59 Semantic comparisons with the original wake-up functions, 512 parallel waiting
and wake-up cycles with eight threads and the awakening of eight waiting threads at Poison
exist under ASan/UBSan/LeakSanitizer. The host runs the actual production source using
pthread models of the Linux wait primitives. This does not yet occupy any Linux
scheduler or IRQ function on the phone. Notification routing and dispatcher connection
are still open.

```sh
python3 scripts/verify_ack_trustedcore_wait.py
```

[Wake lists and concurrency check](../../../../../reports/kernel-ack-trustedcore-wait-tests.json).

### Native IRQ worker and notification routing

`lya-trustedcore-notify-worker.c` connects the notification page to the native wake-up
lists. Timer/ RTC are handed over to a mandatory callback, Wakeup and Shadow-Exit wake
the corresponding caller. Late messages for already completed callers are discarded as
in the original. Shadow and FIQ orders must be placed in independent work via the
callback; they must not wait for a Secure World call that requires this notification
worker himself. A missed FIQ event carries an explicit broadcast marking without a
known TCB. The callback must handle it or return an error; the router does not invent
a firmware target value and does not dereference a missing context.

Timer slots and a maximum of 128 general events are processed per run; then the missed
broadcasts follow. Further events will be dealt with in a new run. Receipts are
synchronized before longer callbacks run; the private copy is preserved until success.
Cache and callback errors, also `-EAGAIN`, are not an empty queue: they lock the owner and
awaken all waiting commands with error. Unknown missed bits remain. The fault callback
is executed once and must block the higher-level transport without waiting for the
current worker.

`lya-trustedcore-notify-irq.c` creates its own Kthread Worker bound to CPU0 before
registration. `irq_arm` subsequently requires the actually confirmed page
registration. It checks the compatible node `trusted_core`, GICv3, SPI344 / INTID376
and level-high. `IRQF_NO_AUTOEN` keeps the interrupt turned off until workers, owners
and CPU0 affinity are ready. The interrupt handler only includes work; no cache,
timer, shadow or firmware operation runs in the hard IRQ context. Error deactivates
the IRQ without recovering the page that may still be used. The profile remains CPU0
-only; another online topology is rejected.

The host runs the actual reader, waiter, router and IRQ sources with simulated kernel
/IRQ-Primitiven. Eight activation checks, all routing types, 141 events over two
limited worker runs and six error paths exist under ASan/UBSan/LeakSanitizer. The
thread test of the wake-up lists also runs. This does not yet prove actual IRQ
delivery or firmware communication under ACK.

```sh
python3 scripts/verify_ack_trustedcore_notify_worker.py
```

[IRQ owners and compound
routing](../../../../../reports/kernel-ack-trustedcore-notify-worker-tests.json) There
is no automatic sample, initcall and destructor for a published owner. The real cache,
timer /Shadow- and transport fault callbacks as well as the bootstrap call path remain
connected.

### Special raw shadow entry

`lya_tc_smc_shadow_start` represents the actual entry from Huaweis `shadow_thread_fn`:
`START_SHADOW` receives the notified target TCB already at the first SMC in register
`x4`. However, the general `smp_smc_send` does not set this register in this
operation. His previous contract is preserved; the new helper expressly marks the
special raw entry. The common limited engine continues Preemption with TA/target, gets
64 bit status values and locks the owner after crash, unknown exit, failed call or
exhausted budget.

96 Combinations of caller, destination, preemption and normal/shadow exit match the
register declarations and preemption assignments of the original raw path. The host
replaces the assembly call with synthetic responses. This is a comparison of these
source fragments, not an execution of the entire original thread function. Four error
and two invalid entry paths also exist under sanitizers. The previous 3.840 general
SMC comparisons, bootstrap and dispatcher exams pass again.

```sh
python3 scripts/verify_ack_trustedcore_smc.py
python3 scripts/verify_ack_trustedcore_shadow_start.py
```

[Raw Shadow Start
Comparison](../../../../../reports/kernel-ack-trustedcore-shadow-start-tests.json) The
helper returns on the first uninterrupted exit. Power ownership, idle and sample loops
and agents takes over the following state machine. There was no firmware call on the
phone and no activation of the IRQ - /Shadow-Workers.

### Shadow /FIQ-Lebenszyklus and independent threads

`lya-trustedcore-shadow.c` brings together actual shadow entry, limited SMC
prevention, normal idle waiting, sample and agent responses. The SECS reference
remains held via Preemption and Agent responses and is made before the idle wait.
After 101 Idle-Timeouts follows `PROBE_ALIVE`. An actual Preemption resets the Idle
counter as in the original; for this, the common SMC engine provides a private
Preemption counter. Idle- and agent resumes starts with zero TA/target; only an
actual preemption passes the returned TA- and target values again.

Shadow-Exit from the firmware or from the wake-up list terminates the owner after
submitting his power reference and logging off the waiter. FIQ -Orders use
`START_FIQSHD` and end after the confirmed SMC completion. Unclear calls, power
failures, or failed agent checks lock ring and waiting owners; confirmed power
references and possibly active memory areas remain. A job graduation does not allow
the release of registered agent buffers or the cancellation of already enrolled agent
responses.

`lya-trustedcore-shadow-native.c` provides the asynchronous queue. Each job gets its
own CPU0 thread with its actual PID and is fully initialized before the first
awakening. The notification worker is not waiting for his secure-world execution.
Successfully completed private jobs are deleted; failed jobs remain in the
boot-lifetime service list. There is no automatic activation or release of a possibly
published owner. The installed firmware receives a missed FIQ notification
`START_FIQSHD` with target zero. A shadow exit is only delivered to the appropriate
active shadow thread.

Seven life cycle paths, nine error paths, four native job sequences and six queue
and initialization errors exist under ASan/UBSan/LeakSanitizer. Firmware, agents, kernel
threads and fast timeouts are synthetic host counterparts. The existing Dispatcher,
SMC and Wake List checks are running again. This is not a hardware check of Shadow
execution or agent receipt. The actual agent, cache and fault callbacks must still be
connected to the transport.

```sh
python3 scripts/verify_ack_trustedcore_shadow.py
```

[shadow and FIQ lifecycle check](../../../../../reports/kernel-ack-trustedcore-shadow-tests.json).

### Agent Registration and Enquiry and response lifetime

`lya-trustedcore-agent.c` manages registered mailbox buffers and the waiting queues
between Secure World callers and an Agent daemon. Simultaneous requests to the same
agent are serialized; the response is tied to owners and a private, ongoing order.
Cache, authorization, firmware and error callbacks are mandatory. The service does not
hold a global transport lock during an agent response.

In 32 cases, registration and log-out packages match the extracted allocation blocks
of the Huawei original. 64 sequential and 64 parallel requests from eight callers, two
returns before memory transfer and three error paths exist under
ASan/UBSan/LeakSanitizer. The test uses pthread models of the kernel queues and
synthetic counterparts. It does not execute firmware calls and does not occupy any
device function.

An error after possible memory transfer locks the service and holds the buffers.
Confirmed deregistration returns the firmware ownership; any memory that is still
displayed must therefore not be released yet. A daemon restart with re-binding is not
implemented. Actual file /credential check, ioctl/mmap, teecd and RPMB remain to
connect. There is no automatic registration or activation.

```sh
python3 scripts/verify_ack_trustedcore_agent.py
```

[agent check](../../../../../reports/kernel-ack-trustedcore-agent-tests.json).

### Token counters and session-related command checking

`lya-trustedcore-auth.c` and `lya-trustedcore-command-auth.h` complement the existing
CRC primitives with the token and command steps from `security_auth_enhance.c`. The
kernel caller must hold an authorized session locked during the entire job and the
exact associated UUID - /Token- buffers. The port checks file and session identifier, buffer
sizes and physical addresses before access; it does not convert a firmware address to
a pointer. CFC, identity verification, cache ownership and lifetime remain obligations
of the calling transport. Agent /PENDING2-Ausnahmen are protocol exceptions and do not
grant permission.

The ring callbacks increase the 64 bit counter obscured with the first scrambler word
and set `UN_SYNCED`. They calculate the CRC over the first 101 command bytes before
operation address and process IDs are obscured. The response checker uses the separate
original exceptions for global, close /Kill- and agent commands. It is only the CRC
step of successful responses and does not replace slot /identity check for errors
and pending. An unconfirmed returned counter is decremented; an already synchronized
counter remains unchanged. The flag /counter values is not logged.

1.024 Instruction cases, 3.814 counter /synchronization cases and 12.936 bit errors
exist against the complete original synthetic session-help functions and address model.
The real ported ring additionally exists 38 orders/recordings across all 19 ring
places and both pending types. Existing CRC and Dispatcher regressions remain.
Sanitizer, full ARM64 kernelbuild and native link /CFI and Shadow Call Stack check
exist. There is no device or firmware evidence of these session functions.

Two intentional deviations: Missing session data leads to an error where Huawei’s
checksum helper silently skipped the exam. `IS_SYNCED` is reported as a success; the
original returned there a generic error, which its caller ignored. Invalid flags must
be treated as errors in the port. User token copies, session registry and actual
transport callbacks are still to be connected; no session will open automatically.

```sh
python3 scripts/verify_ack_trustedcore_command_auth.py
```

[token and command check](../../../../../reports/kernel-ack-trustedcore-command-auth-tests.json).

### Session-bound token transfer

`lya-trustedcore-token.c` keeps the private 42 byte session token separate from the 24
byte client token (16 client bytes and eight counter bytes). Preparation checks the
stored counter bytes, combines the client half and generates the mailbox content. The
OPEN path starts with null bytes. Returns are only taken over externally checked slot
and cache allocation; the command and buffer allocation and, if successful answers, the CRC are
additionally checked. The owner only allows a published order to use the same token.
File, UUID, session object and context remain bound; only OPEN can take a new context
ID from an already checked response.

The original code copies two bytes from `dev_file->kernel_api`: actually `kernel_api`
and the directly following `login_setup`. The port receives these two kernel values as
explicit inputs and does not read beyond a single-byte object. The later counter
callback sets the synchronization flag according to the previously tested original
sequence.

After the return, mailboxbytes are deleted, the counter is synchronized, client bytes
are exported and the private client half is deleted. At PENDING, the session and
mailbox remain pinned. As in the original, the recovery only adds the 16 client bytes;
it does not import the returned client counter. Global OPEN re-recordings leave the
emptied mailbox token unchanged. PENDING2 belongs to the internal agent path and is
not accepted as client return.

A verifiably unpublished preparation is retractable. After publication, invalid
assignment/flags or failed client output block the owner; the mandatory error callback
runs outside his mutex. There is no speculative release of possibly active buffer.
Client copies are mandatory callbacks to the already authorized file context. Reale
ioctl /Usercopy-Wrapper and Session Registry are still missing.

288 Handovers and 96 pending resumes are consistent with the full Huawei support
functions `fill_token_info`, `save_token_info`, `append_teec_token` and
`post_process_token`. 13 Lock /rollback tests and four error notifications exist with
ASan/UBSan/LeakSanitizer. Kernel mutexes are pthread-based in the host model, user
copies, tasks, session lookup and firmware data are synthetic. That's not a piece of
equipment.

```sh
python3 scripts/verify_ack_trustedcore_token.py
```

[token handoff check](../../../../../reports/kernel-ack-trustedcore-token-tests.json).

### Transport still to be ported

The transport must get the original order: CPU0 registers the command ring with
`TSP_REQUEST`, the ring contains the CFC information beforehand; after that, the
driver checks the returned session initialization block and the CFC response. This
data belongs exclusively in the kernel and not in diagnostic outputs. The CFC code
and rule regions, its alignment and its cache synchronization must first fit the new
kernel.

After the first board and clock preparation, the actual client functions with their
markers, the link of their rules and the connection of the checked sequence to the
real firmware secondary page are still missing. The linker areas and the raw marker
coding are prepared; physical registration and protection remain to be checked. The
composite dispatcher must still be connected to the actual cache ownership, IRQs and
session authentication of the device. In addition, the registration of the prepared 4
MiB mailbox, notifications/agents, the connection of session cryptography and session
parameters, token /timestamp check, the authenticated `tc_ns_client` user access
and the necessary teecd and keymaster services. Huaweis ION - /Secure-Memory-, RPMB - and
kernel API contracts must be checked against ACK each. Today's type and function test
does not occupy any firmware exchange and no functioning TEE and keymaster drivers.
