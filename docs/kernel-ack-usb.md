# ACK USB2 / ADB: Supply and common hardware

As of 10. November: The separate observation build `lya_usb` has successfully launched
on the phone on ACK 6.18.32. Secure SPMI access and PMIC and clock state queries
work; the diagnostic initramfs delivers more heartbeats over 90 seconds. After that,
the reference kernel was restored and Android including partition hashes were tested.

The new target `lya_usb2` combines voltage control with real bus /Ref- clocks, a
limited Kirin980 - USB2 - PHY path and the generic DWC3 in peripheral
/High-Speed-Modus. A separate RAM runtime provides ConfigFS, FunctionFS and an
unchanged recovery ADB daemon. The full authentication /Shell-Pfad already exists with
real FunctionFS on QEMU's dummy USB. The first active device test now confirms the
clock /PHY-Initialisierung and successful DWC3 binding. An additional static launch
stage now runs demonstrably as PID1 on the phone. The profile `lya_usb2_no_lse` now
reaches the Bionic Supervisor and an authenticated USB root shell with 480 Mbit/s
connection. Kernel configuration and ELF notes are checked on the running device;
Process and 8 MiB transfer checks. The reconnection after ADB -Reconnect is still
defective. The reference kernel is replayed to loading; Android launch, both partition
hashes and SELinux `Enforcing` are tested.

## Current status: kernel and bulk USB running, reconnection missing

In the CnP-free trial `4ea784d7fa1f…`, for the first time, dynamic PID1, adbd,
FunctionFS and actual USB authentication work. A first root shell provides the boot ID
`8de08703-a3d1-4164-8421-e35e623180f6`. However, this is followed by a kernel panic in
`__vunmap_range_noflush+0x144/0x26c` at kernel time 316,891720 seconds, while
`delayed_vfree_work` deletes a kernel page table entry. The exact ELF contains there a
LSE alternative `SWP x12,x11,[x9]`; the functioning 4.9 kernel uses LL/SC. The
executed alternative and crude ESR / FAR were not directly captured. The initially
incorrectly read symbol position is corrected in the report; `el1_abort+0x0` alone
proves no data abortion because of a symbol limit. [First root shell and later
panic](../reports/kernel-ack-usb2-no-cnp-runtime.json).

The following candidate `16fe0cae8d0f…`, Profile `lya_usb2_no_lse`, disables the
public switch `CONFIG_ARM64_USE_LSE_ATOMICS`; the derived `CONFIG_ARM64_LSE_ATOMICS`
is omitted in the generated configuration. CnP is missing, the three ISBs and all 73
kernel sources are retained. The compiled PTE erasure path consists of LL/SC; all LSE
alternatives in ELF are omitted. Both partitions were fully read back before launch.
All 22 boat cases, the new 26 exams-system test and 53 package exams pass.

On the phone are now additionally occupied:

- actual root access via `$LYA_NATIVE_SERIAL`;
- byte equivalent `/proc/config.gz` and `/sys/kernel/notes` to the tested build;
- 12 separate successful `id` calls and a successfully completed shell run with 16
  parallel short processes;
- two full kernel logs without the previous panic;
- two 8 -MiB file runs with identical SHA-256, including a virtually
  non-compressible file and expressly deactivated ADB -Compression () `-Z`);
- unchanged boot ID during successful calls and transfers.

A missing `mkdir` short path in the small RAM system stopped the first test run. The
direct call to the existing toybox resolves this tool problem; the original failed
process remains secured.

`adb reconnect` then shuts down the gadget connection. Even physical
unplugging/plugging does not restore them. The camera shows a continuing kernel and
adbd with repeated `FUNCTIONFS_BIND` timeouts. The supervisor binds UDC only once at
the start. The FunctionFS closing path, on the other hand, removes the gadget
registration and empties the ConfigFS UDC allocation. The targeted userspace
correction is now integrated into the supervisor: after losing the UDC assignment, it
waits for new FunctionFS descriptors and binds the expected controller again. The
repetitions are limited; a still existing binding is not changed solely because of a
pulled-off cable. 32 Host cases with 8.138 ASan /UBSan-Assertions and a true dummy HCD
test with six RSA authenticated root sessions, five USB resets and the same adbd
process pass. The 60 second watchdog also ends correctly. These emulator proofs do not
yet confirm a reconnection on the phone.

The separate profile `lya_usb2_rebind` takes over the working No-CnP /No-LSE-Kernel
and replaces only the dynamic supervisor in the 57 entries initramf. Static start
level, public ADB keys, recovery libraries and metadata are preserved; only the
necessary size of the exchanged entry changes. During preparation, the phone remained
in the tested reference android and charged. [Repeatable USB
tests](../device/huawei/lya/ack/runtime/rebind-tests/README.md), [New USB system
test](../reports/kernel-ack-usb-rebind-repro-system-tests.json), [Comparison of the
concrete image](../reports/kernel-ack-usb2-rebind-compiled-tests.json).

The new image build takes local 85,6 seconds. Its own complete 22 cases boot matrix
consists of 112 register recordings; the associated page table and code position
checks also pass. These tests test the new image, while older fork /MM-Belege retain
their original kernel and runtime identities. [Testimage and frozen
input](../reports/kernel-ack-usb2-rebind-test-preparation.json), [combined test
bench](../reports/kernel-ack-usb2-rebind-contract-review.json).

The Huawei core elimination has SHA-256
`756988ac66fb9f42b1e28243f08865fd9a62315fc275730d421778fb2a0f85a5`. It is below
`artifacts/kernel-ack-usb-rebind-test-756988ac66fb-7f5d9e5dee76/`. The final packaging
can be repeated with the tested entries:

```sh
python3 scripts/prepare_ack_usb_startup_test.py --target lya_usb2_rebind \
  --inputs work/kernel-ack-6.18/usb2-rebind-boot/verification-inputs-reviewed.json
```

The hardware test of this image is now done: battery before writing 47 percent at 33
°C; full kernel partition read back, recovery ramdisk unchanged. Ongoing config and
ELF notes correspond exactly to the candidate. Three random, uncompressed 8 MiB files
consist of upload, device hash and download hash: baseline, physical reconnection and
reopening through a fresh host server. Boot ID, adbd PID 32 and its start time 342
remain the same. [Equipment level](../reports/kernel-ack-usb2-rebind-device.json),
[Hardware maturity proof](../reports/kernel-ack-usb2-rebind-runtime.json).

**Remaining host error:** `adb reconnect` on the already running native server does
not re-open the connection within 45 seconds; 46 Unsuccessful status queries have been
received. The supervisor restores his device binding anyway. A fresh server with the
same native backend will then open it without cable change, phone restart or adbd
restart. Server 5037 and the other connected network connection remain untouched. The
successful control attempt starts like this:

```sh
ADB_LIBUSB=0 ADB_MDNS=0 ADB_MDNS_AUTO_CONNECT=0 ADB_EMU=0 \
  adb -P 5038 --one-device $LYA_NATIVE_SERIAL start-server
adb -P 5038 -s $LYA_NATIVE_SERIAL shell
```

Port 5038 was free before the attempt; an existing server is not reconfigured by
`start-server`. The isolated server must therefore be managed specifically for future
tests. Repeated `adb devices` does not force a new USB scan on the native backend
under investigation. The local AOSP source scans at server startup and at USB add
events; the recorded software reset did not generate such reconnection. This explains
the finding plausibly, but is not evidence of byte identity between local AOSP and
installed host ADB.

495 complete logger samples and the later dmesg recording are secured. Three DWC3
messages "request... was not queued to ep0out" remain in the report; the successful
rounds do not mean complete freedom from error. The short empty UDC state is not
directly resolved by the sample logger. On later resumption, the camera shows
eRecovery, and no telephone transport is visible. The cause and time of the transition
are not certain; lasting stability and reference return are therefore not yet
conclusively confirmed for this experiment. The subsequent fast-boot backflash of the
tested reference kernel is successful; Android has started, both partition hashes are
confirmed and the device is loading.

This is Diagnostic Userspace in RAM, not yet a LineageOS framework launch. UFS,
Android display chain and full power management remain open. [Hardware maturity
proof](../reports/kernel-ack-usb2-no-lse-runtime.json), [Equipment and
return](../reports/kernel-ack-usb2-no-lse-device.json), [Concrete
image](../reports/kernel-ack-usb2-no-lse-test-preparation.json).

## First fork: private stack pages, deviating ASID readback

The profile `lya_usb2_mm_trace` with Patch19 records limited the first PID1 fork.
Hardware DT, kernel options and the authenticated 57 records initramf remain the same
from the previous error profile. 24 Fixed places capture fork, context change and COW;
only the terminal error outputs the data. All MM and page locks and short side pins
are released before output. The observation changes the timing, but no existing MMU,
PTE or signal operation.

The device test `edb354aba21b…` contains image `f89d3863659a…`. Both partitions are
fully read back before launch. The 120,033 second recording yields ** 13 complete
records, sequences 1 – 13, drop= 0 **:

- The fork sets the write protection of the common stack side. After that, the child
  goes through the full COW path including erasing and installing the new PTE. A
  parent WP event is not recorded.
- The physical stack sides differ: parents `0x1016ae000`, child `0x1016b0000`. The
  physically read parent words still contain FP `0x7fcccf1e80` and the correct return
  address `0x201788`; the child page contains `0` and `0x204000`.
- The terminal CPU state still shows PC/LR/ FAR `0x204000` and ESR `0x8200000f`. Thus,
  simple overwriting of the physical parent side as an explanation of this run is
  refuted.
- The readbacks after the existing TTBR write accesses, the final ISB and the existing
  workaround show the following deviation:

| Target process | Software context | Requested TTBR1 | Read TTBR1 |
| --- | --- | --- | --- |
| Parents | `0x10002` | `0x000200000068c001` | `0x000000000068c001` |
| Child | `0x10004` | `0x000400000068c001` | `0x000000000068c001` |

The requested ASIDs 2/4 are therefore missing from both feedbacks. TTBR0 contains the
correct different table base, but not the set CnP bit. Together with the intact
physical parent values, this directs the investigation to the effective MMU context.
Actual TLB content or the physical address of a EL0 load are thus not yet directly
measured. Firmware/ HHEE, CnP or a specific barrier are **not a proven cause**. The
subsequent comparison in the running reference system succeeds without a restart: four
new reader processes on CPU0/1 deliver ASIDs `04f2/04f5/04f8/04fb`, each identical to
the TTBR1 feedback. This also directly observes ASIDs above 255. TCR, SCTLR and
Cortex- A55 - MIDR agree with ACK. The hardware therefore does not in principle hide
ASID bits from EL1. The checked reading module is removed again; Android, Boot-ID,
partitions and SELinux are retained. [Reference
measurement](../reports/kernel-ack-reference-mm-runtime.json), [Module
test](../reports/kernel-ack-reference-mm-review.json).

The follow-up profile `lya_usb2_mm_order` only checks the two additional ISBs of the
functioning MM change. CnP, DT, configuration and userspace remain the same. The
actual function consists of twelve host cases with 446 sanitizer assertions; the
concrete ELF confirms the order TTBR0 – ISB – TTBR1 – ISB – TTBR0 – ISB. On the phone,
the ASID readbacks and error remain unchanged. The two additional barriers alone do
not solve the problem in this setup. [Barrier device
comparison](../reports/kernel-ack-usb2-mm-order-runtime.json).

The following candidate `lya_usb2_no_cnp` is disabled exclusively `CONFIG_ARM64_CNP`.
It retains the 20 patches, all 73 sources, three ISBs, DT and CPIO. A new isolated ELF
passes the fork system test with 26 zero checks and CnP bits read back; the complete
22 case test of the concrete telephone image and 40 packaging checks also pass. The
device test is carried out directly from Fastboot; a reference intermediate start is
not required for the error logs which are now completely recorded by camera. Fastboot
confirms the kernel write access, but does not provide a new full partition hash here.
This proof is not equated with a ADB - read back. [CnP
candidate](../reports/kernel-ack-usb2-no-cnp-test-preparation.json).

The observer passes 89 ASan- /UBSan-Assertions. A true isolated cortex- A55 system
test with 6 GiB RAM confirmed by 26 tests of the entire fork-
/Kind-COW-/Eltern-Reuse-/Fehlerausgabepfad including separate stack values and correct
ASID readbacks. The previous one-time evaluation failed solely due to a space
comparison of the PC line; the original and the re-evaluation of the same recording
are preserved. 51 Pass positive/negative packaging tests and all 22 boat tests of the
specific telephone image. The separate QEMU kernel does not model Kirin firmware nor
the cause of the phone error.

[device measurement](../reports/kernel-ack-usb2-mm-trace-runtime.json),
[Device and return path](../reports/kernel-ack-usb2-mm-trace-device.json),
[host checks](../reports/kernel-ack-usb2-mm-trace-host-tests.json),
[isolierter Systemtest](../reports/kernel-ack-usb2-mm-trace-system-tests.json),
[independent Quell-/Testreview](../reports/kernel-ack-usb2-mm-trace-contract-review.json),
[gepacktes Image](../reports/kernel-ack-usb2-mm-trace-test-preparation.json).

## Syscall Start Stage: PID1 runs, then EL0 instruction abortion

The separate target `lya_usb2_startup` takes over the previous hardware sources, the
DT and the kernel options. Only the Initramfs path changes. The new 57 records archive
contains a small static AArch64 file as `/init`; the previous Bionic supervisor is
byte-equal below `/sbin/lya-usb-init`. The 19 recovery files, authentication and
socket filters are preserved.

The start stage opens `/dev/kmsg`, sets up stdin/stdout/stderr, checks randomness
without taking data and generates an observer. This reads at 5/15/30/60 seconds
limited process information, if the supervisor has already mounted Procfs. He does not
mount anything himself and does not restart. Our own log descriptors prevent observers
and supervisors from sharing the same Kmsg rate limit. Individual Procfs read accesses
can wait in the kernel; the deadlines do not guarantee maximum latency of these read
accesses.

Host checks pass with 34 cases and 2.539 ASan-/UBSan-Assertions, including all eight
initial standard descriptor combinations and the constants tested against the actual
ARM64 headers. The complete QEMU system test without initial console and DT random
seed confirms the entire authentication chain as well as all four process queries and
the quitting/reaping of the observer. 49 additional negative cases test the
preparation. [Host tests](../reports/kernel-ack-usb2-startup-host-tests.json),
[System/archive tests](../reports/kernel-ack-usb2-startup-runtime-tests.json).

The flashed candidate `c2435804389e…` contains ACK image `ed4e59008664…` and Initramfs
`517b78e82b78…`. All 22 bootfalls pass; both partitions are fully checked before
restart. The hardware recording shows:

- `entered pid rc=1`, `uid rc=0`, `stdio ready rc=0`;
- the non-blocking zero-byte random interrogation provides `-11`  ( `EAGAIN`);
- `watchdog clone rc=31` at kernel time 3,684773 seconds;
- after that `Attempted to kill init! exitcode=0x0000000b` and a trace about `el0_ia`:
  SIGSEGV in the EL0 instruction abortion path.

This proves actual userspace execution. The missing Exec message limits the window,
but does not prove an exact error address alone. A failed clone, COW damage or
firmware intervention is therefore **not** proven. ESR, PC and FAR are missing in the
previous panic text. Android is subsequently restored with new boot ID, full partition
hashes and SELinux `Enforcing` checked. [Optical
detection](../reports/kernel-ack-usb2-startup-runtime.json), [Equipment and
return](../reports/kernel-ack-usb2-startup-device.json).

An additional, local-only Virt experiment takes over the legacy CPU initialization and
achieves the full authenticated root shell on Cortex A55 and Cortex A76, including
clone/exec and all observer deadlines. The error of the phone is not reproduced. Early
identity mapping and board and firmware environment continue to differ; the measured CPU
registers apply to the QEMU run. [Comparison and
Limitations](../reports/kernel-ack-usb2-legacy-runtime-tests.json).

The follow-up profile `lya_usb2_fault` complements exactly
`sysctl.debug.exception-trace=1` and Patch18 with a PID1 limited logging of terminal
user errors. This reads raw FAR / ESR, registers, VMA copies and existing page tables;
it does not change PTEs, signals or CPU settings. The build and all 22 boatfalls
exist. Two real ARM64 - QEMU error cases also confirm the complete output for an
unknown code address and an existing RW/NX page. [System test of the error
output](../reports/kernel-ack-usb2-fatal-el0-system-tests.json)

The subsequent instrument test `65473d3c7521…` now provides the concrete result: **PC
= LR = FAR = `0x204000` **, ESR `0x8200000f`, i.e. an instruction permission fault on
Ebene3. The VMA is the writable data page `[0x204000,0x205000)`, without execution
right. Their PTE `0x00c00001016aefc3` is as expected UXN and write protected after the
fork. The kernel verification of execution rights works for this goal.

The parenting process should have returned to `0x201788`. Its stored FP- /LR words is
at `0x7fc4600430/438`. The child process stores at the same virtual addresses `x22=0`
and `x21=0x204000` – exactly the values observed subsequently in the parent process.
This strongly speaks for a faulty memory separation according to Clone. The physical
cause remains open: the PTEs of both stack pages, COW landing pages and actual ASIDs
have not yet been captured on the phone. The previous PTE deduction concerns the data
page, not the stack. Android was subsequently restored with both correct full
partition hashes and SELinux `Enforcing`. [Registers, images and stack
arithmetic](../reports/kernel-ack-usb2-fault-runtime.json), [Equipment and
return](../reports/kernel-ack-usb2-fault-device.json).

SCTLR `0x3475591d` and TCR `0x32b5593519` correspond to the QEMU runtime values.
Another successful cortex A55 test with 6 GiB RAM actually checks side tables and
stack PNs above 4 GiB as well as physical separation of parent and child. There, too,
clone/exec, authentication and the 60-second observation work. The board
and firmware environment remains unmodeled. [High physical
addresses](../reports/kernel-ack-usb2-high-pa-runtime-tests.json)

The source comparisons do not find an omitted basic fork TLB flush or Huawei-specific
cache copying step. Both kernels use TTBR1 for the ASID; a ASID field of zero in TTBR0
is normal here. Concrete differences such as the additional ISBs of the Huawei MM
switch and modern nuclear PTE write accesses have been studied but not yet a proven
cause. The follow-up profile documented above therefore captures the first fork with
Stack PTEs, PFNs, COW decisions and expected/read back TTBR0 - /TTBR1-Werten. [MM
context](../reports/kernel-ack-usb2-mm-context-review.json),
[COW/TLB](../reports/kernel-ack-usb2-cow-source-review.json), [Copy/cache
path](../reports/kernel-ack-usb2-copy-cache-review.json).

The TTBR0 read live in EL1 can already denote PAN's replacement table; it is not
automatically the active EL0 table. [Examination of the diagnostic
contract](../reports/kernel-ack-usb2-fault-contract-review.json), [Successor
candidate](../reports/kernel-ack-usb2-fault-test-preparation.json).

## First active instrument test

Candidate `a0c9ef40a7eb…` contains the host-checked ACK image `b44948ab0e85…`. Before
launch, the full kernel partition and the unchanged recovery ramdisk were read back.
The normal data cable previously provided in the reference system a configured
high-speed connection in the sinking /Device-Modus. The 120 second recording of the
ACK attempt confirmed:

- LDO23 is entered with `ctrl=0x3`, `vsel=0x6` taken over; SPMI remains exclusively
  reading.
- The inherited PPLL0 values `00902b05 / 063aaaaa / 00000007` result in arithmetic
  1.659.999.998 Hz and pass the clock test. The selector is `0x2101`.
- The bus Spannungslevel3 is confirmed; all three USB2 - PHY stages are reached while
  the combo PHY remains in the reset.
- The controller provides the identifier `33313130`. The generic sample of
  `ff100000.dwc3` ends at kernel time ** 3,524317 s** with return value 0; the parent
  glue sample also follows successfully.
- Subsequently, the kernel reports `Run /init as init process`. In the images at 45,
  75 and 110 video seconds, the same last console line remains visible. A message of
  the new PID1 or a ADB connection is missing.

Thus, the active initialization is much further than in the observation image. The
probes alone do not yet occupy any USB transfers, cable enumeration, IRQ -
/DMA stability or long-term function. The specific implementation of PID1 is also not
supported by the Kernel Notice alone. [Optical values and image
checksums](../reports/kernel-ack-usb2-runtime.json), [Exact host testing and
packaging](../reports/kernel-ack-usb2-test-preparation.json), [Equipment and tested
recovery](../reports/kernel-ack-usb2-device.json).

The reference kernel and the unchanged raddisk are restored; Android reports full
launch with new boot ID, both full partition hashes match and SELinux is `Enforcing`.
The secured return logs belong to this 4.9 launch.

The next focus is the very first diagnostic userspace launch. Currently PID1 opens its
Kmsg log only after the base mounts; in the event of an earlier error and missing
initial console, the loop would be invisible. An additional QEMU attempt without DT
random seed also reaches PID1 before CRNG readiness and thereafter passes the complete
USB - /RSA-/Shell-Test. missing boot random data alone thus does not reproduce the
telephone finding. Next, a small Syscall launch stage and valid log descriptors should
already be in front of the unchanged Bionic PID1; `/proc` is to be mounted only by
PID1, so that Bionics first-stage recognition is preserved. [Control experiments and
next diagnostic design](../reports/kernel-ack-usb2-startup-review.json).

## Active USB2 path and authenticated diagnosis

The DT `kirin980-lya-usb2.dts` contains exactly one DWC3 gadget controller with IRQ159
and an actual 19,2 MHz reference clock. Host mode, USB3 and DisplayPort remain
disabled. The four clock outputs used are HCLK, ACLK, REF and USB2REF; ABB / TCXO is
not activated for this. The voltage demand on the common bus clocks remains necessary.

The new LDO23 provider will only take over the already switched-on 3,2 -V supply. It
has no write, input /Aus- or voltage setters; Regmap and SPMI also block write
accesses. Each voltage query rechecks the control bit and selector because the
regulator core can buffer the switched-on state at `always-on`. A switched-off or
otherwise programmed controller is rejected.

Before hardware changes, the driver checks the cold transfer state: Gates, MISC resets
set, no ASP assignment and no existing VBUS driver selection. PPLL0 is read and
checked from the inherited register fields, never reprogrammed. The PHY path holds the
combo PHY in the reset, dials USB2 and sets exclusively logical VBUS inputs. This is
an explicitly limited cold-start attempt, not an implementation of Type-C
/PD-Steuerung, Host VBUS, Suspend/Resume or shared DisplayPort operation.

The diagnostic userspace waits for actually written FunctionFS descriptors and strings
before binding exclusively `ff100000.dwc3`. The temporary identifier is `18d1:4ee7`,
serial number `$LYA_NATIVE_SERIAL`. Only the embedded public computer key allows the
expressly provided root shell. There is no dialogue for the inclusion of foreign keys.
An inherited Seccomp filter only allows AF_UNIX sockets and also prevents network
transport according to Shell-Exec. A real SELinux initial context query and real
Bionic properties are present; an Android SELinux policy is not yet loaded.

The full QEMU system test uses its own disposable test key and an isolated dummy USB
controller. The unchanged daemon rejects an invalid signature and a correctly signing
unknown key; the allowed test key receives a root shell. This reads the real
properties and confirms the further effective socket filter. The physical image does
not contain a test client or private keys. The exact run time and test limits are in
the [Runtime instructions](../device/huawei/lya/ack/runtime/README.md).

Build and boot checks use `--target lya_usb2` and own reports; historical observation
images retain their respective source pins. The new USB2 output series consists of 17
patches and 65 hash-tested source files. Patch18 only complements the error diagnosis
in `fault.c`; thus it is 18 patches and 66 source files. The unchanged ACK tree
remains clean. The following back comparison documents the initial status with 17
patches. [Fresh series back-testing](../reports/kernel-ack-usb2-series.json).

## Previous Reading ACK Device Test

Candidate `7b604aa7f574…` contains the host-checked image `94f6d970aad4…`. Both full
partition checksums were checked before launch; the recovery ramdisk remained
unchanged. The hardware recording shows:

- LDO23 `ctrl=0x3`, `vsel=0x6`: on, set to ** 3,2 V**. The regulator registration is
  skipped as intended.
- Secure SPMI, PMIC and USB state sample each provide return value 0.
- ABB -Votes AP= 0 and LPM3 = 1; SIDDQ = 0, VREGBYPASS = 1, USB2 -Resetn= 0.
- USB - HCLK and ACLK / REF are set out, the MISC resets. The query therefore skips
  all USB - MISC accesses. In total, 20 register lines are optically read, no
  subsequently assumed MISC values.
- `/init` starts at kernel time 2,894450 seconds; the last heartbeat observed at
  92,952947 seconds occupies at least 90,058497 seconds of further diagnostic
  userspace execution. In the tested late images, no subsequent panic or restart is
  visible.

The voltage indication is derived from the programmed selector, not an electrical
measurement. The old alignment and initial console warnings does not prevent this start.
The unchanged init message `no storage/USB drivers` is outdated for the co-built USB
core and does not reliably describe the build. An active USB controller was
deliberately not instanced here.

[Optical time proof](../reports/kernel-ack-usb-observe-runtime.json), [Host testing
and packaging](../reports/kernel-ack-usb-observe-test-preparation.json), [Device
report and verified return](../reports/kernel-ack-usb-observe-device.json). The return
logs/posters belong to the restored 4.9 launch and do not provide any additional ACK
proof.

## Proven reference

The re-read-only collection binds serial number, full kernel partition shash and boot
ID before and after queries. Android continues to run with the proven 4.9 reference
kernel. The recording confirms:

- PMIC SID9, secure SPMI access and LDO23 with the V700 register layout; the running
  framework reports ** 3,2 V**.
- Type-C controller `rt1711h` to I2C3, address `0x4e`; Data roll `device`, current
  roll `sink`, mode `ufp`.
- UDC `ff100000.dwc3` exists, but `not attached`, speed `UNKNOWN`. This does not
  occupy a USB data connection on the current cable.
- The five USB clocks are prepared and activated. Their dependency tree contains
  common bus clocks, PMIC - /AP-/LPM3-Abstimmung and voltage control.

[Collection with checksums](../reports/kernel-ack-usb-reference.json), [Clock/PHY
contract](../reports/kernel-ack-usb-dependencies.json). Raw DT and Dmesg remain below
`work/` because they contain additional device and firmware data. An optional Type-C
query initially reported as an error comes from the return code of a non-existent Glob
path; the actual role values are present. The original recording remains unchanged;
the collector now handles such optional paths correctly.

## Implemented observation pathway

The new SPMI controller uses the measured byte SMCs, checks opcode, slave address,
length and address overflow, and breaks off at the first error. The return is the
signed lower 32 bit value of `x0`, as in the Huawei wrapper. By default, all write
accesses are rejected before the firmware call. Only an explicitly set DT property
`hisilicon,allow-writes` would remove this lock; it is missing in the new DT.

The LDO23 driver reads only control register `0x2a` and voltage register `0x6d`.
`hisilicon,observe-only` ends the sample before the regulator registration. This is
necessary because the framework could already apply limit values when registering or
later switch off an unused supply. The prepared active regulator operations are not
yet tested for hardware; their synchronization with firmware must be clarified before
activation.

The state observer reads only fixed registers from exactly checked CRG, SCTRL and
PCTRL windows. For each optional USB - MISC access, it rechecks the clock
and reset conditions used in the Huawei path. It does not request clocks, regulators,
resets or PHYs. The automatic creation of a Syscon regmap is also avoided because it
can affect clocks or resets. The values are individual samples; an intermediate
firmware change cannot be excluded.

An important clarification on the first USB report: ** SIDDQ is at SCTRL `0xfff0a608`,
VREGBYPASS is at SCTRL `0xfff0a60c` **. The offsets `0x608` / `0x60c` refer here to
SCTRL, not to USB - MISC `0xff200000`. The work tree repairs VREGBYPASS after the
supply is switched on and before PHY and controller release; the new observation build
does not yet execute this writing sequence.

## Testing and reproduction

Vom Repository aus:

```bash
python3 scripts/prepare_ack_device.py
python3 device/huawei/lya/ack/usb/test-spmi-secure.py \
  --kernel work/kernel-ack-6.18/lya-kernel
python3 device/huawei/lya/ack/usb/test-usb-state-audit.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya:lya_usb --jobs=12 --make_jobs=12 \
  --local_resources=memory=32768 > usb-observe-build.log 2>&1
```

Then again from the repository:

```bash
python3 scripts/verify_ack_usb_observe.py
```

The build test binds image, ELF, embedded configuration and DT, checks the concrete
observation windows, the unchanged diagnostic initramfs and all previous DT properties
including memory reservations. It creates host artifacts without Huawei flashimage.
[Build test](../reports/kernel-ack-usb-observe-build.json), [SPMI host
tests](../reports/kernel-ack-usb-spmi-host-tests.json), [Observer host
tests](../reports/kernel-ack-usb-state-host-tests.json). The host tests simulate
firmware and registers; they do not occupy electrical states or SMC - /USB-Funktion on
the phone. The recorded runs pass 1.360 SPMI checks with address /UB-Sanitizer as well
as 8.224 guard combinations and 91 complete observer samples against simulated devices
including error and shutdown paths.

Boat tests can be performed separately with `--target lya_usb`:

```bash
python3 scripts/verify_ack_idmap.py --target lya_usb
python3 scripts/verify_ack_boot_map.py --target lya_usb
python3 scripts/verify_ack_checkpoint_placement.py --target lya_usb
python3 scripts/verify_ack_mmu.py --target lya_usb
```

All 22 cases of the actually flashed observation image exist, including 105 complete
screen side comparisons. The respective `lya_screen` reports are retained. The tested
stand uses patch series 15; its 52 source and build input is separately backed up in
the device report. The current series 16 complements the new power goal. The pinned
`prepare_ack_usb_observe_test.py` is a test tool for the specific historical candidate
and does not take over any new build stands unchecked.

## Voltage control and ABB as separate modules

The new voltage provider maps the selected Huawei path: USB vote in PMCTRL `+0x354`,
bits 15:14, under Hardwarelock19; actual common level in `+0x350`, bits 29:28. If
necessary, an exclusive owner of Mailbox13 sends the LPM3 notification and waits
limited to Level3. Error paths try to take back your own change. **This firmware level
is not a voltage in microvolts and is not LDO23 s 3,2 -V setting.**

The ABB provider manages the AP vote under Hardwarelock9 and receives the LPM3 share
use. An unknown existing AP vote is rejected. Unclear spelling errors and failed
redemptions are not issued as a successful release. The previously suspected
additional PLL0 mailbox command does not belong to the selected Huawei path and is not
sent.

The production assistants pass 32 voltage /IPC cases with 23.721 assertions and 446
ABB cases with simulated changes of ownership and errors. The entire ACK build
`lya_usb_power` is successful. Its DT leaves SPMI write accesses locked and the ABB
node deactivated; there is no voltage consumer. The new image assignment does not yet
have its own MMU - or hardware check.
[Build](../reports/kernel-ack-usb-power-build.json),
[Contract](../reports/kernel-ack-usb-power-contract.json), [Voltage
tests](../reports/kernel-ack-usb-power-host-tests.json),
[ABB-Tests](../reports/kernel-ack-usb-abb-host-tests.json).

```bash
python3 device/huawei/lya/ack/usb/lya-usb-voltage-test.py
python3 device/huawei/lya/ack/usb/lya-usb-active-test.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya:lya_usb_power --jobs=12 --make_jobs=12 \
  --local_resources=memory=32768 > usb-power-build.log 2>&1
```

Subsequently from the repository: `python3 scripts/verify_ack_usb_power.py`.

## Remaining Steps to Reliable USB ADB

1. Check the active clock /PHY-/DWC3-Kette on the phone and resolve observed
   deviations of firmware transfer with concrete register values.
2. Detect high-speed enumeration, authentication and actual root shell on the normal
   USB data cable; then reconnect and test longer transmissions. QEMU does not test
   Kirin PHY or board wiring.
3. Energy /temperature monitoring, shutdown and Type-C behavior for continuous
   operation supplement. The current fixed sink and peripheral experiment is not yet
   sufficient for this.

FunctionFS requires the descriptors of the userspace service; the gadget binding takes
place only after its readiness. This corresponds to [FunctionFS
documents](https://docs.kernel.org/usb/functionfs.html) and [ConfigFS
procedure](https://docs.kernel.org/usb/gadget_configfs.html). A configured kernel
option alone does not provide a ADB connection.


## Software return to Fastboot, 11. November

The statically tested RAM helper `restart-bootloader` was first run in the ACK
resource image on the phone. He only calls `sync()` and `reboot(..., RESTART2,
"bootloader")`. The first attempt broke off on an upstream hash check because the
minimal userspace does not have a linked `cut` applet; with the explicit toybox call,
the check passed and the helper started.

The reboot took place: the boot ID changed from `17609be9-b3c1-4ed9-8c95-08b26b657ba2`
to `964ef99f-c393-4430-a467-3273ffe55444`. The computer subsequently recognized the
authenticated ACK- USB ADB device again. Fastboot was not recognized. The camera
recording ends before the new ACK userspace; the later separately secured status data
and kernel messages prove its start. The software bootloader path does not replace the
manual key entry so far. An acceptance or rejection of the requested reason by the
boot firmware cannot be determined from these documents.

[Device finding with local occupancy paths and
hashes](../reports/kernel-ack-ufs-resource-bootloader-test.json) The tested device
tree lifetime image `63ba4fdc1777…` remains unchanged and awaits the next manual
fastboot entry.
