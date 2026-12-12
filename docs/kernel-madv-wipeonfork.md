# MADV_WIPEONFORK for the Huawei 4.9 kernel

As of 2026-11-07. **Supplement:** The four patches are now in separate
[GCC-6-Experimentalkernel](kernel-rebuilt-modules.md) fully co-operated; this test
explicitly deactivates the unavailable OEM - CFI. [Proof of
build](../reports/kernel-experimental-build.json). Target tests are still pending. The
following sections document the original isolated source test and its more stringent
baseline requirements.

The isolated candidate adds `MADV_WIPEONFORK` and `MADV_KEEPONFORK` to Linux upstream.
**Qualification, application and complete take-back; Huawei kernel files were not
compiled and the candidate was not executed on the phone.** There is no new core
elimination. The four patches are intentionally not registered in `kernel_prepare.py`.

The specific occasion is the current Bionic: In
`libc/upstream-openbsd/android/include/arc4random.h` of the checked-out commit
`ff3bb041547924ac1a7504e4b3bd3ea18169ca2f`, `_rs_allocate()` relies on a private
anonymous memory region `MADV_WIPEONFORK`. An error leads to `async_safe_fatal()`. The
Huawei source level does not yet know the call. A modified kernel version would not
complement this missing behavior. The origin and possible earlier userspace
alternatives are examined separately in
[bionic-arc4random-port.md](bionic-arc4random-port.md).

## Determined inputs and source

Basis is [Coconutat
e8787d9a77f81aa0a4a65e7b6ff18b12322b553d](https://github.com/Coconutat/android_kernel_huawei_kirin980/tree/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d),
which has already been studied for the Kernelbuild. The candidate touches eleven
files. [madv-wipeonfork.json](../patches/kernel-features/madv-wipeonfork.json) records
the source commit, all eleven input hashes, patch hashes, original patch hashes and
the reference version.

| Sequence | Candidate | Exact Linux origin | Purpose |
|---|---|---|---|
| 1 | [0001](../patches/kernel-features/0001-vma-reserve-wipeonfork-bit.patch) | [df3735c5b40fad8d0d28eb8ab065fe955b3347ee](https://github.com/torvalds/linux/commit/df3735c5b40fad8d0d28eb8ab065fe955b3347ee) | Moves the x86 - MPX flag to the high VMA bits and releases the later WIPE bit. Unchanged original patch file. |
| 2 | [0002](../patches/kernel-features/0002-correct-mpx-bitmask.patch) | [fa87b91c94a8fd2c8502b6761be2d08a8e9bcf55](https://github.com/torvalds/linux/commit/fa87b91c94a8fd2c8502b6761be2d08a8e9bcf55) | In the predecessor, corrects the confusion of bit number and bit mask for `VM_MPX`. Unchanged original patch file. |
| 3 | [0003](../patches/kernel-features/0003-mm-add-wipeonfork.patch) | [d2cd9ede6e193dd7d88b6d27399e96229a551b19](https://github.com/torvalds/linux/commit/d2cd9ede6e193dd7d88b6d27399e96229a551b19) | Introduces both madvise operations, the VMA flag, fork treatment and diagnostic mark. Context adapted to Huawei 4.9. |
| 4 | [0004](../patches/kernel-features/0004-fork-defer-wipe-anon-vma-until-fault.patch) | [93949bb21b52aae924fd26f9775c8655dd9e885e](https://github.com/torvalds/linux/commit/93949bb21b52aae924fd26f9775c8655dd9e885e) | Postpones the creation of the child `anon_vma` until the side error. Context adapted. |

All four patches belong together. Patch 3 alone still contains the later corrected
premature `anon_vma_prepare()` operation. Because the VMA still carries the
neighboring pointers of the parental process at this time, it can reuse a false
`anon_vma`. Patch 4 Leave `anon_vma` First, `NULL`; if necessary, the existing side
error path builds it.

The [Pixel 4.9 reference, Commit
5a72ebfd04ec1d3199873ea8b7334c7bb251be1b](https://github.com/xbill9/android_kernel_google_msm-4.9/blob/5a72ebfd04ec1d3199873ea8b7334c7bb251be1b/backport-tools/README.md),
calls `df3735c5`, `d2cd9ede` and `93949bb2` for this bionic error. The additional MPX
correction `fa87b91c` was added to the dependency check. MPX is not used on the mate;
however, the shared header should not contain a known false mask. The Qualcomm
reference kernel 4.9.337 does not prove runtime compatibility with Huawei's 4.9.148.

## Adaptation to Huawei and audited semantics

`MADV_WIPEONFORK=18` and `MADV_KEEPONFORK=19` use for ARM64 and ARM32 the existing
generic UAPI integration. No new system call and no new system call number is created.
The original deviating values 71/72 for PA- RISC are retained; only the patch context
has been adjusted there.

`VM_WIPEONFORK` used `0x02000000`, previously `VM_ARCH_2`. A search in the full base
tree found no Huawei use of this bit. The previous uses concern the header, the trace
output and x86 - MPX; the series replaces or relocates them. No structures are
extended or exported function signatures are changed. This is not yet proof of the
entire vendor module ABI.

The existing `madvise()` processing already takes the write access for these flag
changes `mmap_sem`. WIPE is only allowed for private anonymous VMAs; provide
file-based or shared areas `EINVAL`. KEEP removes the flag. Existing VMA split-
and merge processing remains responsible for subdivisions. `is_mergeable_vma()`
compares the flags with the exception of `VM_SOFTDIRTY`, so differently marked areas
do not coincide unintentionally.

On the fork, the child's VMA remains valid, but `copy_page_range()` is skipped for
marked VMAs. The child does not take any side pictures and does not `anon_vma` of the
parental area. The existing anonymous page error path provides zero content and
creates its own `anon_vma`. The parental content is retained. The WIPE flag itself
remains set in the child and thus acts on further forks until KEEP deletes it.
`VM_DONTCOPY` is further checked beforehand and accordingly `MADV_DONTFORK` removes
the entire child image. The existing `CLONE_VM` path divides the memory without
`dup_mmap()` and is not changed.

Huawei adjustments are deliberately narrowly limited:

- This older forkpath resets `VM_UFFD_MISSING`, `VM_UFFD_WP` and the userfaultfd
  context in the child. This is preserved; the `dup_userfaultfd()` call existing in
  the newer upstream is not introduced additionally.
- The five `CONFIG_SPECULATIVE_PAGE_FAULT` blocks in `kernel/fork.c` remain byte-like.
  In particular, `last = mpnt` and `vm_write_begin(mpnt)` are still prior to the
  optional copying of the page tables. The existing degree runs over all started VMAs
  and calls `vm_write_end()`. Also a WIPE - VMA receives a balanced start/end pair.
- `retval` is zero before the skipped copy by the successfully completed
  `vma_dup_policy()` call. The new branch does not take an error value from an earlier
  iteration.
- Validation in `mm/madvise.c` and the PA RISC constants needed contextual adjustments
  to 4.9. All other changes correspond to the upstream purpose.

These statements are based on the source comparison. In particular, incidentality in
Huawei’s speculative page errors was not tested on the target system.

## Reproducible test

From the project directory:

```sh
python3 patches/kernel-features/verify_madv.py --host-oracle
python3 patches/kernel-features/verify_madv.py --source work/kernel/source-restored
```

The reviewer reads the base files, checks commit and hashes, and creates only a
temporary clipping under `work/kernel-feature-review/`. It runs `git apply --check`
and `git apply` for each patch, controls the source invariants mentioned, and takes
back all four patches in reverse order. Finally, all eleven files must be byte-like
with the input. Neither `work/kernel/source` nor `work/kernel/source-restored` are
described. No device commands are executed.

[madv-validation.json](../patches/kernel-features/madv-validation.json) contains 20
successful source /application checks and the successful host test.
[madv-restored-validation.json](../patches/kernel-features/madv-restored-validation.json)
proves the same 20 checks against the separate tree with restored official Huawei
files. This restoration does not overlap with the eleven inputs of the MADV candidate.

The optional [C-Test](../patches/kernel-features/tests/wipeonfork_semantics.c) is
translated as `cc -std=c11 -Wall -Wextra -Werror -O2`. He checks on the actually
running kernel:

- Zero content in the child and unchanged content in the parenting process;
- the inheritance of WIPE through a further fork and cancellation by KEEP;
- a marked central area between two unchanged sides;
- the priority of DONTFORK and the continuing effective WIPE after DOFORK;
- `EINVAL` for shared anonymous areas, private file images and a non-page-accurate
  start address.

This test existed under x86_64 Linux `7.2.11-arch1-1` with GCC 16.2.1. This checks the
test and the expected interface on the host. The test will **do not** run the Huawei
patch and will not replace target validation.

## Release steps still open

A build even of the affected kernel files remains stuck with the runtime configuration
to be maintained on the already proven missing OEM - CFI -
/RANDSTRUCT-/STRUCTLEAK-Komponenten. Additionally, the CFI runtime implementation is
missing. The [Kernel build diagnostics](kernel-build.md) documented the real build
error. For this candidate, no other similarly blocked overall build was started and no
protection option was switched off. Modul-Signaturzwang, Huawei- CFI, HHEE, RANDSTRUCT
and STRUCTLEAK remain guidelines.

Before integration into the kernelbuild, at least: complete matching OEM build chain
and configuration; Compilation of the affected units and the whole kernel; Vendor
module and structure ABI test; then a separately released target test. This must cover
the semantics for ARM64 and ARM32, real bionic `arc4random` calls before and after
fork, as well as exposure to active speculative page errors and the relevant Hugepage
path. Other Android 17 kernel requirements remain to be considered separately.

The machine-readable results are therefore recorded `kernel_units_compiled=false`,
`target_runtime_tested=false` and `flash_ready=false`. The MADV candidate is a
testable porting work, not a bootable or flash-released result.
