# Confirmed BPF launch blocker

As of 2026-11-09. The Android 17 launch blocker is still open. The previously
supplemented BPF features including JIT have now passed real device tests under EMUI
with our kernel; this does not replace an Android 17 loader or network function test.
No version value and no start test has been changed for this finding.

## Current proof: XADD -alignment and actual CLAT - JIT

The ARM64 port for legacy XADD32/64 with `imm=0` is installed and tested on the
device. The LL/SC loop receives sources/addresses and handles both widths and signed
offsets; modern fetch /Bitwise-/Exchange-Atomics are not part of this step. The
additional patch 0016 enforces a known, naturally aligned overall offset for shifted
map pointers and rejects nuclear packet data access. Variable mapoffsets remain
conservatively rejected.  621 pass pure licensing exams across all three modes; none
of these programs are executed. The existing stack /Map-Bounds- and ordinary memory
checks are preserved. This is not a general proof of safety for the old Verifier.

For each interpreter, normal and hardened JIT, 270 serial cases and 32.768 parallel
BPF calls exist on four CPUs with exact counters. 271 Metadata sets per mode,
unchanged tags and protection bytes confirm the test scope. The four actual built CLAT
ingress sections consist of 114 packet cases per mode: `jit_len=0` in the interpreter,
1.920 – 2.688 byte in the normal JIT and 3.160 – 4.192 byte in the hardened JIT. The
native module confirms the real JIT execution in addition over `prog->jited`; Package
/checksum oracles and private map counters vote. In addition, there are 82 direct
helper cases.

All 15 previous regression runs exist; Modules, child processes and own FDs are
released, JIT settings restored. This evidence excludes the earlier measured CLAT
interpreter fallback for these programs. It does not change Android’s version check or
program selection ranges and does not occupy full loader or live network operation.
Systemimages and BPF object are unchanged, LineageOS was not started. [Kernelfind and
borders](kernel-rebuilt-modules.md#current-kernel-alignment-test-for-nuclear-access),
[Approval tests](../reports/kernel-bpf-atomic-align-admission-runtime.json), [XADD
protocols](../reports/kernel-bpf-atomic-align-runtime.json), [CLAT
protocols](../reports/kernel-bpf-atomic-align-clat-runtime.json).

## Continued Open Android 17 Loading Contract

The actual connectivity status is `7c04d866538e6f689823b769fb5c1e614ca0e295` from
`evidence/source-lock.xml`. Its
[NetBpfLoad.cpp](https://github.com/LineageOS/android_packages_modules_Connectivity/blob/7c04d866538e6f689823b769fb5c1e614ca0e295/bpf/loader/NetBpfLoad.cpp)
checks in `doLoad()` staggered kernel lower limits: Android U required 4.14, V 4.19,
25Q2 5.4 and as of 25Q4 5.10. The later 26Q4 condition requires 5.15. The selected
Android 17 / CP2A is 26Q2 / API 37.0; therefore, here 5.10 applies. The unchanged
kernel 4.9.148 already fails due to the U-condition with return value 4. The old
vendor API value 28 does not cancel out these platform conditions.

The [Platform init
rule](https://github.com/LineageOS/android_packages_modules_Connectivity/blob/7c04d866538e6f689823b769fb5c1e614ca0e295/bpf/loader/netbpfload.rc)
starts the loader synchronously and waits for `bpf.progs_loaded=1` before `netd` is
allowed to start. The 15+ intended for Android [APEX
rule](https://github.com/LineageOS/android_packages_modules_Connectivity/blob/7c04d866538e6f689823b769fb5c1e614ca0e295/bpf/loader/netbpfload.35rc)
sets an additional `reboot_on_failure reboot,bpfloader-failed`. This is a concrete
starting path, not just a warning from an optional compatibility test. The control
bytes are now also extracted from the actually built vanilla system image and
confirmed; the proof is below.

The Huawei source `e8787d9a77f81aa0a4a65e7b6ff18b12322b553d` contains in
`include/uapi/linux/bpf.h` only the older command set up to `BPF_PROG_DETACH`, map
types up to `CGROUP_ARRAY` and Cgroup-Ingress- and egress attach types. among other
things, there are missing `LPM_TRIE`, `LRU_HASH`, `SK_STORAGE`, `RINGBUF`, mmapable
maps and the newer Cgroup socket types. This describes the starting basis before the
backportings documented below. A set `CONFIG_BPF_SYSCALL=y` alone does not provide the
missing interfaces.

In the current `bpf/progs/netd.c`, on the other hand, socket storage, several ring
buffers, LPM tries and LRU maps are described. This alone proves **not** that each of
these entries is necessarily loaded for each kernel variant: `bpf_helpers.h` expressly
provides ring buffer and socket storage with a lower limit 5.10. The loader skips LPM
tries before 4.14 and has limited replacement types for old DEVMAP -
/DEVMAP_HASH-Userspace-Zugriffe. These fallbacks do not establish the missing BPF
program mantics and do not change the platform termination described above.

An additional concrete finding already lies in the program definitions of `netd.c`:
The Ingress and Egress statistics programs selected for API `26Q2` /37 start at Kernel
5.10. The 4.9 variants that still exist there are only valid for the API range `[T,
V)` and are not selected on Android 17. Removing the version check alone would thus
also remove these central traffic and firewall programs Not available. Further programs
require newer Cgroup socket, bind, connect, UDP and sockopt connections; their
respective areas are directly in `DEFINE_NETD_BPF_PROG_RANGES` and the associated
wrappers. Although the loader also removes the flag `BPF_F_MMAPABLE` for older
kernels, this map fallback does not complement any missing program paths.

An isolated real BPF compile of `netd.c` with the set Android sound and the flags read
from the generated soong graph is also successful. Its ELF metadata contains 50
program and 35 map definitions. In the case of API 3700 and the actual kernel value
4.9.148, only five older socket filters /Schedact-Programme remain in the version
range; none of the two central ingress and egress statistical programmes are included. The
parser uses the actual encoding here `(major << 24) + (minor << 16) + sub`, not Linux'
older `KERNEL_VERSION` encoding.

For comparison, the metadata for the minimally supported 5.10 path 19 programs yield.
Compared to Huawei's UAPI, this lacks three program types (`CGROUP_SOCK`,
`CGROUP_SOCK_ADDR`, `CGROUP_SOCKOPT`), twelve attach types, four map types
(`LRU_HASH`, `LPM_TRIE`, `SK_STORAGE`, `RINGBUF`) and ten helpers called directly in
these compiled programs. These include `skb_load_bytes_relative`, `sk_fullsock`,
`sk_storage_get`, `ktime_get_boot_ns`, socket lookup/release and the Ringbuffer
helpers. The comparison describes required implementation work; no kernel version
value was overwritten.

[Compile call](../work/bpf-contract/compile.json), [ELF
interpretation](../reports/bpf-netd-contract.json) and the local evaluator
`work/bpf-contract/inspect.py` record these results. This is not yet a complete
loading contract: other BPF objects, loader fallbacks for maps, helper permission per
program type, BTF, verification rules and lifetimes must be additionally checked. The
ELF evaluator is not used as a clearance check.

A resilient port needs next proof:

1. Confirm the isolated `netd.o` metadata at the finished APEX and supplement it with
   the other BPF objects as well as all userspace consumers.
2. Required kernel commands, Map /Programm-/Attachtypen, Helper, Verifier rules, BTF
   and Socket and cgroup lifetimes against this specific selection check.
3. Build dependent backports separately and prove them with suitable kernel tests.
   Loader success, attached programs and actual network and firewall functions are
   additional runtime checks.

The pixel 4.9 reference from [kernel-port.md](kernel-port.md) is a basis for
investigation. Your modification of an older 5.4 exam does not cover the later 5.10
exam present here. A mere version override would not be proof of the required core
elimination. The current system build remains a development candidate without starting
release until such a port.

## Confirmation on the built vanilla image

The [Image testers](../scripts/check_built_bpf_contract.py) reads the finished EXT4
system image exclusively via `debugfs`, extracting from it the connectivity CAPEX, its
original APEX and the embedded file system. Kernel, telephone and source image are not
changed. From the payload come seven BPF objects, the two init rules and the finished
`netbpfload`. The platform init rule is also read directly from the system image.

The contained `netd.o` has the same 50 program and 35 map definitions as the isolated
compile. All allocated ELF sections, including program code and metadata, are
byte-like. The relocations normalized by symbol name, target section, value and size
also match. The entire ELF is not byte-like because of other non-allocated contents;
the examination therefore expressly requires the equality of the evaluated sections
and symbol references.

`ro.build.version.sdk=37` and `codename=REL` are confirmed in the image. The actual
`netbpfload.35rc` contains `reboot_on_failure reboot,bpfloader-failed`; the platform
is waiting for `bpf.progs_loaded=1`. The fact that Android 17 selects the rule with
Suffix `35rc` follows from the read `FilterVersionedConfigs` in Init: It selects the
highest suffix version up to the active SDK version for each base name. This is still
a source and artifact analysis, not an observed LineageOS launch.

| Contained object | Programme definitions | Map definitions |
| --- | ---: | ---: |
| `netd.o`, `netd@funcs.o` | per 50 | per 35 |
| `dscpPolicy.o`, `dscpPolicy@funcs.o` | per 1 | per 3 |
| `clatd.o` | 5 | 2 |
| `offload.o` | 34 | 9 |
| `test.o` | 0 | 5 |

These numbers are not a number of simultaneously loaded programs. Selection ranges,
alternative object variants and further loader rules remain decisive. The remaining
objects are now inventoried; their full charging contract and userspace consumers are
still open. The referenced comparison of missing features explicitly refers to
Huawei’s original kernel base, before our five additions.

[Image/Payloadhashes, Object Inventory and ELF Comparison](../reports/bpf-built-image-vanilla.json).

## First separate BPF backport

After [Comparison with the newer Huawei
base](kernel-rebuilt-modules.md#decision-on-the-kernel-base), 4.9 remains the basis
for integration. Under `work/kernel-bpf/kernel/source` lies a separate trial with the
13 already built kernel /MADV-Patches and the new
[Helper-Patch](../patches/kernel-features/0005-bpf-add-skb-load-bytes-relative.patch).
The previous experiment tree and its signed artifacts were not changed.

`bpf_skb_load_bytes_relative` reads bytes relative to the MAC or network header from
the linear packet range. The actual compiled Android 17 Netd code calls it into the
Ingress and egress statistical programmes. The basis is [Linux
4e1ec56c](https://github.com/torvalds/linux/commit/4e1ec56cdc59746943b2acfab3c171b930187bbe)
and the implementation in the examined Kirin980-4.14 commit. The new function already
uses `memmove` according to the later [Upstream correction
b93cf2c8](https://github.com/torvalds/linux/commit/b93cf2c8a0552b544e90e25802e4bf989987d29d).
The Dynptr error path there is not present in the old Verifier; its target buffer
remains limited to the verified BPF stack.

The adjustment retains Helper ID 68. IDs 48 to 67 are not implemented. The old
Verifier prototype system uses `ARG_PTR_TO_RAW_STACK` and `ARG_CONST_STACK_SIZE`,
matching the existing `skb_load_bytes` function. The new feature is only available to
Cgroup SKB and TC programs. Huawei’s old XDP path uses the same fallback dispatcher as
socket filter; an entry in this common dispatcher would incorrectly treat a XDP
context as `sk_buff`. Therefore, the new helper remains explicitly unreachable there.

Pass the following tests:

- Real ARM64 compile of `net/core/filter.o` and `kernel/bpf/verifier.o` with GCC 6.3
  and the tested Huawei plugins. The normalized Config is byte-like with the existing
  Experimentconfig.
- 19 Host cases with the function extracted directly from the kernel source: MAC and network headers, exact packet limit, overflow over the linear end, missing MAC
  header, invalid selector and offset limit 65535/65536. Errors must deliver `-EFAULT`
  and zero the entire target area; surrounding guard bytes are preserved.
- Compiled checks of the actual four dispatchers: Cgroup/TC accept ID 68,
  socketfilter/ XDP reject them; all four reject the missing IDs 48 to 67. The old IDs
  remain unchanged.
- AddressSanitizer and UndefinedBehaviorSanitizer with no results, as well as a patch
  apply/reverse/apply run with byte-like recovery.

The [Host testers](../patches/kernel-features/verify_bpf_relative.py) used controlled
`sk_buff` stubs. It does not run Huawei’s real package path or the Verifier.
LeakSanitizer does not work under the sandbox process tracking; therefore, for this
test without dynamic memory management `ASAN_OPTIONS=detect_leaks=0` was set. Address
/undefined-behavior check remain active.

```sh
ASAN_OPTIONS=detect_leaks=0 python3 patches/kernel-features/verify_bpf_relative.py \
  --source work/kernel-bpf/kernel/source \
  --report work/kernel-bpf/helper-tests.json
```

[Manifest and supporting documents](../reports/kernel-bpf-relative.json) collect
sources, patches, object files, tests, and limits. This little building block is **not
a complete BPF port**: Maps, more helpers, new Cgroup socket types, Verifier
and lifetime adjustments and the real Android loading path are still open. For this
separate attempt, no complete core elimination has yet been built and no telephone
program has been loaded. This was the status of the first individual step; the
subsequent integration is described below. The Android launch tests remain unchanged.

## Prefix Maps for Android Local Network Rules

The next separate backport supplements `BPF_MAP_TYPE_LPM_TRIE` with the canonical type
number 11. Android's actual `netd.c` status defines `local_net_access_map` and
`local_net_uid_host_allowlist_map` as such maps: respectively 1.000 entries, 28 byte
keys and one-byte values. The key contains a 32 bit prefix counter and 24 data bytes.
These maps are part of the rules for accessing local networks.

[Patch
0006](../patches/kernel-features/0006-bpf-add-lpm-trie-with-full-map-update-fix.patch)
uses the full LPM algorithm from [Linux 5.10.274, Commit
3a323bc2](https://github.com/gregkh/linux/blob/3a323bc22b881a5bdc1646080f93f5ecb22850bf/kernel/bpf/lpm_trie.c).
This file is byte-like with the verified Huawei Dev 4.14 reference. The algorithm
already contains corrections for invalid prefix lengths, exact key searches and the
additional stack position at maximum tree depth. In addition, the missing [Upstream
correction
532d6b36](https://github.com/torvalds/linux/commit/532d6b36b2bfac5514426a97a4df8d103d700d43)
is taken over: A full map may update existing entries. Only one additional entry has
to fail at the capacity limit.

The integration was explicitly adapted to Huawei’s 4.9:

- Registration via the existing list and `late_initcall`; the previously missing LRU
  types 9 and 10 are not implemented.
- `CAP_SYS_ADMIN`, old `map.pages` memory billing and central charge/uncharge path are
  preserved. The preliminary check also takes into account the remaining intermediate
  nodes including their possibly retained value allocation and checks overflow before
  the page conversion. Deleted entries with two children remain as intermediate nodes
  and do not release their value memory. Nodes temporarily waiting for RCU release are
  not limited by this fixed billing.
- `synchronize_rcu()` before final release remains required: the old 4.9 map core does
  not provide this waiting phase centrally. Replaced and deleted nodes will continue
  to be released through `kfree_rcu()`.
- Support is provided `NO_PREALLOC` and the existing userspace read or Writing
  restrictions. New NUMA and program flags and BTF metadata are not faked. The actual
  verifier and existing map types remain unchanged.

The [Host testers](../patches/kernel-features/verify_bpf_lpm.py) compiles the actual
map code and registry with controlled allocator, lock and RCU stubs. The kernel
includes are replaced for this host test only. In both variants – generic prefix
comparison and efficient unaligned 64 bit accesses – there are:

- 18.000 deterministic operations against an independent flat model, spread over nine
  key widths from one to 256 data bytes;
- IPv4 - prefix resolution, iteration order, intermediate nodes, paste- and replacement flags,
  full tables and the actual Android keys- /value sizes;
- a tree with all 2.049 prefix lengths from 0 to 2.048 bits, including full iteration
  and release;
- intentional memory errors during creation, value and intermediate nodes and iteration,
  invalid attributes, memory limit errors and integer limits;
- Delayed node sharing, empty allocation balance after cleaning up, and
  AddressSanitizer /UndefinedBehaviorSanitizer check.
- actually occupied bytes after deleting a branched entry and refilling the map: The
  retained value memory of the intermediate node must also fit into the booked page
  number.

The tester identifies assertions per variant 28.171. Three specifically built-in
errors are detected: the original rejection of existing entries with a full map, a
remote prefix boundary check and too low a settlement of retained value allocations in
intermediate nodes. These are sequential host tests; they do not prove concurrent
kernel /RCU sequences and BPF syscall on the phone.

```sh
ASAN_OPTIONS=detect_leaks=0 python3 patches/kernel-features/verify_bpf_lpm.py \
  --source work/kernel-bpf/kernel/source \
  --report work/kernel-bpf/lpm-tests.json
```

The real ARM64 single builds of Map, Syscall Core, Verifier and Packet Filter and the
common full `Image.gz modules` build exist. The new candidate reports
`4.9.148-lya-bpf-20261107+` and contains both the LPM map and
`skb_load_bytes_relative`; both implementations are proven in the finished `vmlinux`.
The full build does not contain any section mismatch warnings. Compared to the
previous candidate, the configuration changes exclusively `CONFIG_LOCALVERSION`.

Under `artifacts/kernel-bpf-20261107/` are the compressed core elimination, the
configuration, `Module.symvers`, the public signing certificate and the three jointly
built, locally signed modules. All three signatures and a total of 389 import CRCs fit
the new kernel; the public certificate is included in the kernel. The first signed
artifacts under `artifacts/kernel-experimental-20261107/` remain unchanged. [Build and
test proof](../reports/kernel-bpf-lpm.json), [Module
test](../reports/kernel-bpf-modules.json).

The raw `Image.gz` is not yet a Huawei flash container. Neither boot capability nor
hardware function are tested. Further map /Helpertypen, Cgroup socket programs,
Verifier extensions and the Android load path remain open; this build is still not a
full Android BPF port.

## Prepared test for the real kernel

[bpf_runtime_probe.c](../tests/kernel/bpf_runtime_probe.c) is a stand-alone ARM64 test
program without Android- /libc runtime dependency. The
[Builder](../scripts/build_bpf_runtime_probe.py) compiles it with the candidate's
actual BPF-UAPI and exported Bionic-type and syscall headers. The ELF test confirms ARM64,
a static executable type, no dynamic imports and no interpreter. It was not executed
on the host, nor on the phone, or copied to the phone.

The later run requires root or `CAP_SYS_ADMIN`. It is designed to create a temporary
map over the real BPF syscalls and check prefix resolution, update at full map,
iteration and deletion. Thereafter, the real Verifier should accept the new helper for
Cgroup- SKB /TC and explicitly reject it as an unknown helper for Socketfilter/ XDP.
Positive program descriptors are closed immediately. The program does not pin a map
and is not attached to network traffic, cgroups or interfaces. All temporary objects
are released by closed descriptors or the process end.

This prepared test does not replace running the helper with real packages, nor
side-by-side, hardware or Android network tests. [Proof of build and binary
hash](../reports/kernel-bpf-runtime-probe.json)

## First BPF device test on 8. November

After correcting the UFS callback ABI and missing DSP firmware load step,
`4.9.148-lya-diag-20261108+` starts completely in EMUI. On this kernel, the pre-built
ARM64 sample runs successfully, Boot-ID `5fc6c618-fb71-4ddc-bf05-d278f30b5bb6`. Hashes
of sample, kernel partition and BPF - UAPI were tested before execution. SELinux
remains `Enforcing`.

The real BPF syscalls consist of inserting, longest prefix, updating a full map,
capacity limit, invalid prefix lengths, iteration, deletion and relapse to the parent
prefix. The real Verifier accepts Helper 68 in Cgroup SKB and Sched CLS and discards
it in Socketfilter and XDP. The maps and programs are temporary; all descriptors are
closed.

This test does not attach any programs, does not process real packages and does not
check competing accesses. The remaining Android 17 maps, helpers, Cgroup socket types,
Verifier customizations, and the full loader path remain open. The previous attempt
had been aborted before the copying of the sample by the modem restart, which has
since been corrected.

[device result](../reports/kernel-bpf-runtime-device-test.json),
[Testprogramm](../tests/kernel/bpf_runtime_probe.c),
[Kernelprobe](../reports/kernel-modem-phy-device-test.json).

## BPF -Timer with real package execution

[Patch 0007](../patches/kernel-features/0007-bpf-add-ktime-get-boot-ns.patch)
complements the canonical Helper ID 125, `ktime_get_boot_ns`. Functional body and
prototype originate unchanged from the already established Huawei Dev 4.14 reference.
The helper uses the `ktime_get_boot_fast_ns()`, which is present in our kernel and
whose time base also includes suspension time. The time management itself and the
older `ktime_get_ns` helper remain unchanged. The remaining missing IDs are not
implemented by placeholders.

The host tester compiles the actual function, its prototype and the dispatchers under
ASan/UBSan. It checks four complete 64 bit time values, received old IDs and rejected
gaps. The full ARM64 kernel and module build exists. A new hardware boot with
unchanged configuration reaches EMUI and remains accessible over 14 minutes without a
restart.

The static ARM64 - [Sample](../tests/kernel/bpf_boottime_probe.c) repeats the LPM map
and helper 68 verifier regression. Helper 125 is accepted by the real Verifier for
Socketfilter, Sched- CLS, XDP and Cgroup- SKB; unfilled IDs 69 and 124 are rejected.
The unchanged configuration deactivates Kprobes. A first trial had wrongly assumed
this type of program as available and therefore broke off with `EINVAL`. The corrected
test checks its unavailability separately; the same kernel remains. The tracing
dispatcher is therefore only checked on the host.

For actual execution, a program is attached to a private AF_UNIX datagram socket pair.
Three self-generated datagrams each trigger the helper and store its complete time
value in a temporary ARRAY map. The values are in each case between the surrounding
`clock_gettime(CLOCK_BOOTTIME)` measurements; the test allows a maximum of one
millisecond tolerance. The unchanged packet content and the monotonous order also
exist. No interfaces or cgroups are occupied and no objects are pinned permanently;
the descriptors are closed.

Suspend/resume and concurrent exposure have not yet been tested. This building block
does not replace the LRU - /Socket-Storage-/Ringbuffer-Maps, Socket-
and cgroup connections and other helpers that are still missing at this time. Android
kernel version verification remains unchanged; LineageOS has not yet launched.

[Hosttest](../reports/kernel-bpf-boottime-host-tests.json),
[Probe-Build](../reports/kernel-bpf-boottime-probe.json),
[actual Probeausgabe including Erstversuch](../reports/kernel-bpf-boottime-runtime.json),
[device check](../reports/kernel-bpf-boottime-device-test.json).

## LRU -Caches: separate port of the required map type

[Patch 0008](../patches/kernel-features/0008-bpf-add-isolated-lru-hash.patch)
supplemented `BPF_MAP_TYPE_LRU_HASH` with the canonical number 9. The definitions read
from the finished vanilla image confirm two caches with 100 entries and flags 0:
`local_net_note_op_cache_map` has 4 -byte key and 4 -byte values;
`loopback_access_cache_map` has 12-byte keys and 8-byte values. The internal
orientation of the second key to 16 bytes does not change its 12 -byte- UAPI.

The LRU list implementation and its header are byte-like from [Linux
5.10.274](https://github.com/gregkh/linux/blob/3a323bc22b881a5bdc1646080f93f5ecb22850bf/kernel/bpf/bpf_lru_list.c)
and the already verified Huawei 4.14 reference. The required hash, lookup,
displacement, iteration and change functions from its [Hash map
implementation](https://github.com/gregkh/linux/blob/3a323bc22b881a5bdc1646080f93f5ecb22850bf/kernel/bpf/hashtab.c)
are in the new `kernel/bpf/hashtab_lru.c`. Huawei's existing HASH - /PERCPU_HASH- file
remains byte-like. This limits the intervention, but deliberately introduces a
separate implementation, which must be maintained in later corrections.

The port adopts common values and common LRU lists with local CPU buffers.
`LRU_PERCPU_HASH` (10), `NO_COMMON_LRU`, dynamic allocation, BTF, batch operations and
newer flags are not implemented. Unsupported calls are rejected. Create still needs
`CAP_SYS_ADMIN`. Storage for pool, buckets, map object and local CPU lists is
considered prior to allocation in Huawei's Memlock page report; Overflows and clean-up
paths have been tested. Before the final release, the map type waits for RCU readers
because the old map core does not take over this centrally.

An optional `map_lookup_elem_sys_only` callback separates read accesses through the
syscall from those from a BPF program. Only the latter put the LRU - reference
marking. Reading a statistic from Userspace thus does not protect an otherwise unused
entry from displacement. For all existing map types, the core continues to use their
previous lookup callback.

The lock order remains LRU lock before bucket lock; when deleted and replaced, the
bucket lock is solved before a node is returned to the LRU list. The nulls lists and
re-search in a bucket change are retained. A safe-entry helper missing in Huawei 4.9
is supplemented locally.

The host checker uses the actual map /LRU-Code and Huawei's real list headers, but
controlled allocator, CPU, hash and RCU stubs. For one and eight CPUs, there are
combined 144.000 mixed operations and 108.000 write /deletion operations with pthread
locks. Among other things, invalid attributes, all four allocation error paths,
reference bits, displacement, iteration, different key widths, pool boundaries and
blocking order are tested. ASan/UBSan remain active. Three intentionally built-in
errors are detected: Syscall lookup sets reference bit, pool is missing in memory
billing, and LRU lock is taken under held bucket lock. The existing LPM regression
also exists.

**Inherited marginal case:** The fixed stable Linux code provides a free node before
the existence check and can displace entries for it. For a full map with only one
entry, `BPF_EXIST` can therefore displace the target entry itself and deliver
`ENOENT`. The test expressly records this behavior. No stronger, transactional update
semantics are claimed. Also, the repression order is a LRU approach with CPU buffers,
not a strictly global age order.

The complete ARM64 new building and the testing of all three jointly built, signed
modules pass. Kernel and matching Ramdisk were released on 8. November at 20:09 UTC
installed and fully read back. EMUI starts with boot ID
`4575e546-121d-47a4-8027-7f678b375411`; WLAN - ADB and `sys.boot_completed=1` are
confirmed.

The static ARM64 sample insists on this kernel: a private socket pack marks the actual
entry being used; repeated syscall read accesses do not protect the cold entry from
displacement. Both Android layouts exist 3.000 replacements. Four separate processes,
each bound to a CPU core, exist together 20.000 writing /deletion operations; the map
remains within its capacity. Attributes, values, iteration, release and the documented
entry boundary also exist.

The LPM regression and the previous trial for Helper 68/125 insist on the same launch,
including three actual timer packet executions. An initially incorrect output marker
in the host script was corrected based on the unchanged, successfully completed trial
run: The older wrapper had supplemented the final line itself; it does not come from
the binary program. Raw data and correction are recorded in the runtime report.

No program was tied to a network interface or Cgroup and no map was pinned
permanently. The limited multi-core test proves neither the absence of all RCU -
/concurrency bugs nor Android 17 network function. Socket storage, ringbuffer,
other helpers and socket and cgroup connections remain open; the Android kernel version
check remains unchanged.

[Origin and scope](../reports/kernel-bpf-lru.json),
[Hosttests](../reports/kernel-bpf-lru-host-tests.json),
[Negativtests](../reports/kernel-bpf-lru-negative-tests.json),
[LPM-Regression](../reports/kernel-bpf-lru-lpm-regression.json),
[device trial](../tests/kernel/bpf_lru_probe.c),
[actual Probeausgaben](../reports/kernel-bpf-lru-runtime.json),
[Boot and device check](../reports/kernel-bpf-lru-device-test.json).

## Object IDs and metadata before other map types

Android’s actual loader and ringbuffer library require not only map content but also
object information: type, ID, sizes, flags and for programs the translated or JIT
-compiled length. The nine `bpfGetFd*` wrappers used explicitly check the structure
length returned by the kernel. The loader also lists existing map and program IDs.
These interfaces are completely missing in the Huawei baseline.

[Patch 0009](../patches/kernel-features/0009-bpf-add-object-ids-and-metadata.patch)
complements the canonical syscalls 11 to 15: separate ID enumeration and reopening for
programs and maps as well as `BPF_OBJ_GET_INFO_BY_FD`. The ID management follows the
established [Huawei/Linux
reference](https://github.com/Huawei-Dev/android_kernel_huawei_kirin980/blob/48bda3e412ba343d546382a5f8dc02a00cbaef99/kernel/bpf/syscall.c).
It will only be published after complete initialization. Once an ID is visible, error
paths use normal reference sharing because another process may have already opened the
object. An ID search must not revive a reference counter zero; the previous limit
32768 remains. The last reference removes the ID before the delayed release. Maps held
by a program can live on until its RCU release.

INFO expressly provides only the implemented ** 24 byte prefixes**. All nine required
fields are in it. Short buffers are limited accordingly; modern longer, zeroed buffers
are assumed with returned 24 bytes. Unknown non-zero extensions are rejected. Names,
program dumps, Map ID lists and BTF are not available here. Dump lengths are
explicitly rejected with `EOPNOTSUPP`; no kernel instructions or kernel pointers are
issued. ID enumeration and reopening need `CAP_SYS_ADMIN`. Queries about existing
descriptors do not provide program lengths without this capability. The existing
SELinux tests for FD generation are maintained.

The program tag is actually calculated: SHA1 of the original byte code with normalized
map FD immediate values, shortened to eight bytes. The calculation is done before
Verifier rewrites. The ARM64 - JIT length is taken from its actual image size when the
JIT compilation is successful. In our unchanged configuration, it is correct zero.

** JIT -Request now proven on device:** The separate [Port with Huawei HHEE
release](kernel-rebuilt-modules.md#fallback-point-jit-with-huawei-hhee-release)
adds to memory billing, real icon management and limited sysctls. After a certain
failed attempt, the corrected candidate passes all twelve execution /Regressionstests
under interpreter, normal and hardened JIT. JIT -Lengths are actually positive,
program tags are identical across modes; The visibility and distance of the symbols
are checked. The default values remain after the Tests0. That meets this limited JIT
proof, not the full Android 17 contract or its kernel version verification. Further
ISA - /Verifier-/Socket-/Cgroup- and Map requirements remain open. The [Original
reconciliation](../reports/kernel-bpf-jit-prerequisites.json) is not a complete safety
check of the old kernel.

The native ARM64 single compile and the patch backward /forward pass consist. The
host check runs the actual ID /INFO-/Tag-Funktionen, map generation and sharing paths
with controlled IDR, FD, UACCESS and RCU stubs. Over one million assertions, 21 SHA1
vectors against Python `hashlib`, 16.000 parallel openings, 1.000 generation
/close cycles and 12.000 competing ID queries exist under ASan/UBSan. Two
deliberately built-in errors are detected: reviving a zero counter and assuming an
unknown non-zero INFO extension. This is not proof of all Linux RCU -
/memory ordering cases; Program Verifiers and JIT are not executed in this host check.

The complete new building with three signed modules and the device test pass. Boot ID
`ec763b9c-b772-4f34-be0d-2afd906c86b4` consists of ID /FD-Lebenszeiten, program tags,
buffer limits, error codes and access rights. Two CPU-bound writers perform 2.400 map
life cycles; simultaneously 5.000 enumeration attempts are underway with reopening of
found IDs. A separate process lays down UID 0 and all skills. ID enumeration and
reopening are rejected; in the unchanged global setting `unprivileged_bpf_disabled=0`,
metadata of already held FDs remain readable, program lengths are hidden. The parental
process retains its rights. The child process remains in its SELinux domain; Android
app domains are not part of this rights test.

The LRU, LPM and previous helper samples insist on the same kernel. EMUI remains at
least 327 seconds without restart; DSP - and Modem signature tests pass. JIT and
Android's full loader and network path were still not tested. [Equipment
expenditure](../reports/kernel-bpf-object-runtime.json), [Launch
observations](../reports/kernel-bpf-object-device-test.json).

[Scope and source evidence](../reports/kernel-bpf-object.json),
[host check](../reports/kernel-bpf-object-host-tests.json),
[device trial](../tests/kernel/bpf_object_probe.c).


## Basis of execution for further network helpers

`BPF_PROG_TEST_RUN` (Command 10) is now implemented for SOCKET_FILTER and TC and
proven on the device. The limited 40 byte prefix supports real packet input/output,
return value, repetition and timekeeping. Ethernet inputs are on 14. 4096 Bytes and
repetitions limited to 1024. Unknown non-zero extensions remain rejected. Capacity
zero also limits the copy; NULL / 0 serves as a size query. The API needed
CAP_SYS_ADMIN.

Three packets and metadata-/JIT-Proben each consist in the interpreter, normal and
hardened JIT. Helper 68 is executed for the first time with real MAC -
/NET-Paketdaten. This test path does not require any attached interface filters; the
API is still not a sandbox due to normal helper side effects. Nonlinear/GSO packages
and full Android objects are not covered. [Hardware
findings](kernel-rebuilt-modules.md#previous-fallback-point-packet-execution-over-bpf_prog_test_run),
[Expenditure](../reports/kernel-bpf-test-run-runtime.json).

The subsequently implemented Helper43 port is documented in the following section.
Android's kernel version check, socket lifetimes, SK_STORAGE / RINGBUF and other
Cgroup and verifier requirements remain open; the loader has not been changed.


## TC- Helper43 tested on the device

`skb_change_head` is now implemented TC-only. Package growth, COW, MAC and data pointer update and Verifier disability are tested; Flags and lengths are
limited. The newly requested headroom limit applies deliberately to GSO. The existing
UAPI - Nummer43 has not been renumbered.

Nine BPF - /regression runs consist of three execution modes. A signed, now discharged
test module checks an additional ten real RAWIP - /Clone-/ fragment /GSO cases
together with page references. GSO segmentation and real transmission remain open.
[Detection and
limits](kernel-rebuilt-modules.md#previous-fallback-point-tc-helper-skb_change_head).

This fulfills an actually used helper requirement of the built offload programs. Full
loading of these objects is thus not proven; among other things, more recent
contextual and verifier requirements and Android's unchanged kernel version check remain
open. The following section documents Helper50 `skb_adjust_room`; Socket lifetimes,
SK_STORAGE / RINGBUF and other Cgroup paths are still not complete.

The following section documents the intermediate status before the CLAT checksum
correction described below.

## Helper50 and two concrete CLAT gaps

`skb_adjust_room` is implemented as a canonical helper 50 for TC and tested on the
device. The limited port supports NET mode 0, zero flags, even deltas from − 4094 to +
4094 and IPv4 - /IPv6-Metadaten. COW, header/checksum offsets, TCP - GSO - MSS as well
as Verifier disability are considered. Twelve BPF - /regression runs exist in three
modes and 71 additional real SKB cases. [Scope and hardware
findings](kernel-rebuilt-modules.md#current-fallback-point-tc-helper-skb_adjust_room).

The two built sections `ingress6_clat_ether$4_14` and `ingress6_clat_rawip$4_14` are
now accepted in all six charge attempts. The instructions and original Apache 2.0
license remain unchanged; only the normal Map FD relocation is applied. This
eliminates the previously measured abort `unknown func 50`. [Loading
finding](../work/kernel-bpf-adjust-room/clat-elf-candidate.json).

However, the actual JIT metadata also shows when requested normal and hardened JIT
`jit_len=0`. Each section contains two atomic XADD64 instructions; the ARM64 emitter
ends their translation at Opcode `0xdb` and falls back to the interpreter. The kernel
message confirms this path before the HHEE release. A later XADD port must check both
widths, register/offsets and atomic repetitions. [Source and equipment
findings](../work/kernel-bpf-adjust-room/clat-jit-next-step.json).

Regardless, four true SKBs were passed through the CLAT chain Helper31/40/50. The two
`CHECKSUM_NONE` cases exist; both `CHECKSUM_COMPLETE` cases provide `db05` instead of
the independently calculated `7b20`. The follow-up analysis reproduces the hardware
value and separates two effects: Helper31 already takes into account the remote header
range; in addition, C-integer promotion changes the complement of the 16 bit values.
Only the area on bytes 20.. 39 to change gives `7220` to limit only to 16 bit `ee05`;
both corrections together give `7b20`. A production correction has not yet been
installed. [Separate chain
finding](../reports/kernel-bpf-adjust-room-clat-chain-runtime.json), [Subsequent
analysis](../work/kernel-bpf-adjust-room/clat-checksum-next-step.json).

The approval of individual programs does not check network traffic or Android loader
selection. Its version limits remain unchanged. The tests continue to run on EMUI;
LineageOS has not launched and the full Android 17 network contract remains open.

## Previous CLAT -Checksum status before the XADD port

[Patch 026](../patches/legacy/026-connectivity-fix-clat-ingress-checksum.patch) is
built-in: The Ingress Delta comprises only IPv6 bytes 20 – 39; each complemented word
is limited to 16 bits before the addition. Both changes are necessary. The existing
Helper31/40/50, Egress, Map layouts, license and Android kernel version limits remain
unchanged.

The correction consists of seven device runs: 82 direct helper cases including six
detected error mutations, as well as 342 executions of the actually built BPF programs
on controlled real SKBs. Tested are RAWIP /Ethernet, variants 4.9 and 4.14,
with/without fragment headers, even/odd payload lengths, multiple header values, four
checksum states as well as COW and nonlinear data. Full packet bytes and independent
IPv4 - /TCP-/ COMPLETE checksums agree. The real private map counters confirm 38
packages/ 8838 L3 bytes and 76 packages/ 17676 L3 bytes per run. The test module shall
be discharged in each run; The boat and installed kernel are preserved. [Proof of
time](../reports/clat-checksum-runtime.json), [independent hash/protocol
review](../reports/clat-checksum-runtime-review.json).

At the then Helper50 kernel, interpreters, JIT and hardened JIT were requested
separately; in fact, all twelve CLAT loads `jit_len=0` were reported. The 342 remarks
therefore prove the interpreter path at that time. The subsequently implemented XADD
port was documented in [Then the
employment](../work/clat-checksum-fix/jit-next-step.json) with the new instruction
positions.

Both finished system images contain the exactly tested `clatd.o` (SHA-256
`9dc614201d9cc39048698752ab97ef893290ecf02ae13c804cccb16c8a52a8e3`), verified by
extraction from the tethering APEX. Image- /VINTF-/Policy- Audits and Netd's previous
object contract are again in place. [Total
results](../reports/clat-checksum-fix.json), [Image/APEX
document](../reports/clat-checksum-systemimages.json).

Live network traffic, real fragment composition, NIC - /GSO-Offload and Android's
loader and service sequence are still not tested. LineageOS has not been launched and Google
login has not been tested.
