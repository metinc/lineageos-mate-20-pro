# Bionic arc4random on the original Huawei 4.9 kernel

Status: 2026-11-07. Source review only. No libc patch, kernel change, phone
operation, compilation or runtime RNG test was performed for this assessment.
The target is the pinned Lineage 24 Bionic checkout at
`ff3bb041547924ac1a7504e4b3bd3ea18169ca2f`.

## Decision

There is a real, official AOSP userspace implementation that avoids the
`MADV_WIPEONFORK` dependency while forcing a new seed before returning RNG
output in an ordinary Bionic `fork()` child. It is a credible portability
candidate if rebuilding the Huawei kernel remains blocked by the OEM toolchain
and CFI constraints. It does not require changing the ChaCha generator,
inventing an entropy source, or claiming a newer kernel version.

It is **not yet an approved replacement for the current implementation**.
The historical detector uses Bionic's cached `getpid()`, and therefore cannot
cover arbitrary direct process-creation syscalls. It also differs from kernel
wiping in when inherited key material disappears. These limits must be accepted
as an explicitly scoped compatibility contract or resolved and reviewed before
integration. Normal zygote forking is a promising path; a complete platform
call-site audit and ARM32/ARM64 tests remain outstanding.

This route addresses one Bionic dependency. It does not supply newer BPF,
cpuset or SELinux kernel interfaces, nor establish that the original kernel
boots Android 17. The kernel compatibility gate in [kernel-port.md](kernel-port.md)
remains open.

## Exact AOSP provenance

The transition is official AOSP commit
[`10893f6c91802b01a8e467ed6fcdaf814a9620bf`](https://android.googlesource.com/platform/bionic/+/10893f6c91802b01a8e467ed6fcdaf814a9620bf),
committed 2025-06-23, titled “Rewrite and simplify thread support for upstream
OpenBSD code.” Its parent is
[`fff0acdd0f47af2159f03f0a2ce89c521df0f743`](https://android.googlesource.com/platform/bionic/+/fff0acdd0f47af2159f03f0a2ce89c521df0f743),
and its Gerrit Change-Id is `I3804a648414b222ad752ab4b6b940d54fd7dd16f`.
The commit replaces the fork detector, reorganizes OpenBSD threading glue,
and changes allocation failure diagnostics. It changes seven files and no tests.
Its message describes a simplification; it does not cite a security advisory.

The historical behavior is also present in the official
[`android-16.0.0_r1`](https://android.googlesource.com/platform/bionic/+/android-16.0.0_r1)
tag, resolved during this review to
`09a271af557444c9a6b3f3146d6d474156fd6cdb`. Its Android arc4random glue differs
from the transition's immediate parent only by a comment. Its
`libc_init_common.cpp` is byte-identical to that parent. This establishes an
official released source reference, not a claim about any particular shipping
vendor binary.

The current local `libc/upstream-openbsd/android/include/arc4random.h` is
byte-identical to that file immediately after the transition. The core generator
`libc/upstream-openbsd/lib/libc/crypt/arc4random.c` is byte-identical between
the transition's parent and the current target. A narrowly scoped port would
therefore concern process-lifetime integration and allocation, rather than
cryptographic algorithm changes. Reverting the whole seven-file cleanup would
also undo unrelated threading changes and is not a suitable integration unit.

## What the historical implementation actually does

The [old Android glue](https://android.googlesource.com/platform/bionic/+/fff0acdd0f47af2159f03f0a2ce89c521df0f743/libc/upstream-openbsd/android/include/arc4random.h)
stores the last PID and a `volatile sig_atomic_t` fork flag. Before every RNG
request, its detector compares `getpid()` with that stored PID and checks the
flag. On first use, a PID change or a set flag, it resets the counters in `_rs`.
It does not immediately erase the separate `_rsx` fields containing the ChaCha
state and buffered output, although both structures occupy one allocation.

The [old initialization hook](https://android.googlesource.com/platform/bionic/+/fff0acdd0f47af2159f03f0a2ce89c521df0f743/libc/bionic/libc_init_common.cpp)
registers a prepare callback that sets the flag and then locks the RNG mutex.
Both parent and child callbacks unlock that mutex. The flag is set in the
prepare callback, so it can affect both processes and also a failed `fork()`;
it is not a child-only callback.

The unchanged [core generator](https://android.googlesource.com/platform/bionic/+/fff0acdd0f47af2159f03f0a2ce89c521df0f743/libc/upstream-openbsd/lib/libc/crypt/arc4random.c)
checks these counters before serving cached output. A reset forces a 40-byte
`getentropy()` request. Existing state is rekeyed with that seed, source seed
bytes are erased, and cached output is invalidated before application output
is returned. Allocation or entropy acquisition failure terminates the process;
there is no branch that intentionally continues with unseeded output.

The [current glue](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/upstream-openbsd/android/include/arc4random.h)
instead requires `madvise(..., MADV_WIPEONFORK)` to succeed and aborts if it
fails. The detector is empty because kernel zeroing of the entire allocation
resets counters and state in a new address space. Current Bionic still locks
and unlocks the RNG mutex through `pthread_atfork()`: kernel memory wiping
does not replace this lock protocol.

## Process creation and security boundaries

The following statements are source deductions, not device test results.

| Path | Historical behavior and material limit |
|---|---|
| Bionic `fork()` | Runs prepare/parent/child handlers, serializes RNG access across the actual fork, updates the child's cached PID, and detects the child before returning RNG output. This is the strongest supported restoration case. |
| Ordinary threads | Public RNG entry points hold a process-wide mutex. `pthread_create()` shares the same process and RNG state; a separate reseed per thread is neither required nor supplied. |
| Multi-threaded `fork()` | The RNG mutex prevents another thread being inside the generator at the actual fork. The historical flag is set **before** that mutex is acquired; a concurrently active RNG thread can consume it before the fork. The child's changed PID is therefore still important. Do not claim that every parent necessarily reseeds after every racing fork. This flag access also deserves an explicit concurrency review in any port. |
| Bionic `clone()` without `CLONE_VM` | The wrapper invalidates or updates its PID cache, so the PID detector can identify the child. It does not run `pthread_atfork()`: a child can inherit a mutex held by a parent thread which no longer exists in the child. Safe RNG use cannot be promised for arbitrary multi-threaded clone callers. |
| Raw `syscall(SYS_clone, ...)` or architecture-specific raw fork syscall | Bypasses both atfork handlers and Bionic's PID cache maintenance. With warmed RNG state and a copied nonzero cached PID, the historical detector can see the parent's PID and leave copied output available. This is a concrete source-level gap relative to kernel state wiping; it was not reproduced on this phone. Even on a modern kernel, raw cloning can still inherit a held RNG mutex. |
| `_Fork()` | Bionic updates process identity but deliberately omits atfork callbacks. Its public header explicitly limits subsequent child calls to async-signal-safe functions because libc state may be inconsistent. `arc4random()` takes a mutex and cannot be treated as such a function. |
| `vfork()` and process-like `CLONE_VM` | The address space is shared. Kernel WIPEONFORK is not an independent-state mechanism for these calls either. Do not promise an independent child RNG or unrestricted libc use before `exec`; in particular a vfork child can wait on a lock held by its suspended parent. Proper `pthread_create()` is the ordinary supported shared-memory case. |

These conclusions follow from the pinned
[`fork.cpp`](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/bionic/fork.cpp),
[`clone.cpp`](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/bionic/clone.cpp),
[`getpid.cpp`](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/bionic/getpid.cpp),
[`pthread_atfork.cpp`](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/bionic/pthread_atfork.cpp)
and [`unistd.h`](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/include/unistd.h).
The old and current `getpid.cpp` are byte-identical: the old detector does not
perform an uncached kernel PID query.

There is a second difference even for a correct ordinary fork: the historical
child initially inherits the parent's key and cached output in memory. The
counter reset prevents those bytes from being returned through the RNG API,
and subsequent reseeding replaces the usable state, but this is not immediate
zero-on-fork erasure. A process-memory disclosure before that first RNG call
has different exposure from the kernel-wiped allocation. Historical AOSP use
does not prove equivalence to the stronger current property.

## Entropy and limited platform inspection

The pinned [getentropy implementation](https://github.com/LineageOS/android_bionic/blob/ff3bb041547924ac1a7504e4b3bd3ea18169ca2f/libc/bionic/getentropy.cpp)
first tries `getrandom(..., GRND_NONBLOCK)` and falls back to `/dev/urandom` on
an error, including early-boot `EAGAIN`. Its comments explicitly acknowledge
the early-boot entropy limitation. A fork fallback must retain the actual
existing failure behavior and must not be described as guaranteeing a blocking,
fully initialized kernel RNG. Changing entropy policy is a separate security
change outside this review.

Selected local platform sources were inspected to avoid treating all forks as
the same. This was a limited call-site inspection while source sync continued,
not a transitive audit of all code or third-party native applications:

- `frameworks/base` at `1df617a1093e41562fd1f43f27de0cfb4af817e5`,
  `core/jni/com_android_internal_os_Zygote.cpp:2532`, calls ordinary `fork()`
  in the inspected zygote path. The surrounding code states that it is single
  threaded there. That path is compatible with the historical atfork contract.
- `art` at `747707d6ce1c145f2249f120c692e0aeb2b8a257`,
  `libartbase/base/mem_map.cc` and `utils.h`, uses Bionic `arc4random` for runtime
  work. Child reseeding therefore matters beyond a synthetic libc test.
- `system/core` at `65d661b1a536701e8b118be4e9728d7b5ca727c9`,
  `debuggerd/handler/debuggerd_handler.cpp:556`, deliberately uses `_Fork()`
  before executing the crash-dump helper. The inspected immediate child path
  does not explicitly call `arc4random`; this does not certify every callee.
- `external/minijail` at `26ff82bac9c77ef25d0a913ee09ed11ccdfdab78`,
  `libminijail.c:3761`, uses a direct `SYS_clone` when creating PID namespaces.
  Its surrounding comments already restrict that path's mutex-using libc calls.
  Thus raw process-creation calls are present in the platform; absence of
  problematic RNG use has not been established.

## Tests and integration gates

The AOSP transition adds no tests. A search for `arc4random` under the current
Bionic `tests/` found no dedicated regression test. Related tests do exist:
`pthread_test.cpp` verifies callback ordering for `fork()` and omission for
`vfork()`/`_Fork()`; `unistd_test.cpp` checks PID/TID correctness after Bionic
fork/clone wrappers. Those tests do **not** establish child RNG reseeding.

Before selecting a userspace candidate:

1. Define supported process creation semantics and explicitly decide how the
   raw-syscall/cached-PID and inherited-key differences are handled. Merely
   ignoring the failed `madvise()` with the current empty detector is invalid.
2. Keep changes limited to the Android process-lifetime glue; preserve the
   generator, entropy acquisition, fail-closed behavior, existing mutex
   protocol, and both static/dynamic libc initialization. Any deviation from
   historical AOSP semantics needs its own review.
3. Compile and exercise both ARM64 and ARM32 Bionic. Test first-use and warmed
   RNG states, repeated and nested forks, fork failure, concurrent RNG threads,
   parent and child calls, callbacks that use RNG, allocation failure and
   entropy failure. Use bounded timeouts for lock regressions.
4. Verify that child entropy acquisition occurs **before** any buffered output
   can escape. Different parent/child output alone is not sufficient evidence;
   an instrumented entropy boundary or equivalent deterministic test is needed.
   Separately demonstrate the deliberately supported and unsupported clone,
   `_Fork()` and shared-memory cases.
5. Test the final selected zygote/runtime and sandbox paths on the actual
   platform, then proceed through the unchanged full image/kernel boot gates.

No speculative crypto workaround was implemented. No entry was added to any
patch series, and all runtime/boot/flash readiness flags remain unchanged.

## File digests for reproduction

SHA256 values below refer to decoded source contents, not Gitiles base64
responses. Official AOSP files and commit metadata were fetched directly from
`android.googlesource.com` on 2026-11-07. Current files were read from the pinned
local checkout, whose worktree was clean at the time of this review.

| Revision | File | SHA256 |
|---|---|---|
| `fff0acdd0f47af2159f03f0a2ce89c521df0f743` | `libc/upstream-openbsd/android/include/arc4random.h` | `af007e60173485540c2d3492e1f5063095d1c8f1e7af6e08ea47d9df12916d27` |
| `09a271af557444c9a6b3f3146d6d474156fd6cdb` | same header | `db9b7a92cb8bbf27c133978def7bc015e8e7604c8bc7ab7f76b847bc127ff9f7` |
| `fff0acdd0f47af2159f03f0a2ce89c521df0f743` and Android 16 r1 | `libc/bionic/libc_init_common.cpp` | `6838e79d1f9fcecce6d8d03f40b4bc9ba1c76ef6b986666df29a12c1ac1d33eb` |
| `fff0acdd0f47af2159f03f0a2ce89c521df0f743` | `libc/bionic/thread_private.cpp` | `c7c0ecf2f72fd440674afc3df3b127c410afdd2c017b0f6aec93809bf7a47ee2` |
| `10893f6c91802b01a8e467ed6fcdaf814a9620bf` and current target | `libc/upstream-openbsd/android/include/arc4random.h` | `85a8fa9d9e95e2811fccfa588a81f452bdb4d0398113fc27e86bdfed8e44eab5` |
| `fff0acdd0f47af2159f03f0a2ce89c521df0f743` and current target | `libc/upstream-openbsd/lib/libc/crypt/arc4random.c` | `fec36e00592721727f08953015b72864328b0192d5d223bd9c802c6a331ca4a2` |
| `fff0acdd0f47af2159f03f0a2ce89c521df0f743` and current target | `libc/bionic/getpid.cpp` | `04b27c690b333d7e69eeae0584e0c8a6a2bb5d5377f60f139907bfd2a5c2515a` |
| current target | `libc/bionic/getentropy.cpp` | `77c8d1a98ad8b020cd45bcdee6e3714c964011309c9c3a966af15270ca416fe5` |
