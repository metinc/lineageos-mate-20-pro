# Offline compilation with the Huawei vendor policy

As of 2026-11-07. [check_vendor_policy.py](../scripts/check_vendor_policy.py) runs the
native Android host compiler `secilc` with the generated LYA - CIL files and the
unchanged, actually captured vendor policy. This allows missing types, unresolvable
API - 28 mappings and other errors when merging before a device test to become
visible.

**At present, no combined policy has been compiled:** The generated platform files and
the built host compiler are still missing. The reports for
[Vanilla](../reports/policy-vanilla.json) and [GApps](../reports/policy-gapps.json)
report `not_run`, Exit 2 and `compile_pass=false`. Neither phone nor platform sources
are changed by the reviewer.

## Determined init contract

The arguments and their order correspond to the compilation branch of [OpenSplitPolicy
in system/core
65d661b1a536701e8b118be4e9728d7b5ca727c9](https://github.com/LineageOS/android_system_core/blob/65d661b1a536701e8b118be4e9728d7b5ca727c9/init/selinux.cpp).
Before each run, the script checks this git status and the SHA-256 values of
`selinux.cpp` and `init/Android.bp`. The latter puts `SEPOLICY_VERSION=30`. In
addition, these sources are firmly checked:

| Source | Git stand | Purpose |
|---|---|---|
| `system/sepolicy/compat/libgenfslabelsversion/src/lib.rs` | `d61fd80832f558d52de026097d30d695634e8b0f` | Read or default value of the Vendor Geneva version |
| `external/selinux/secilc/secilc.c` | `fbd5d3e731d34bc2ad6e5cacc43efa3a14a863c4` | Native compilerimplementation; the host module of the same name used `libsepol` |

The already integrated API - 28 mapping patches may change other files from
`system/sepolicy`. A different status of the checked behavior files, on the other
hand, is rejected and must be checked first. The source pins plus logged compiler hash
are proof of origin, not cryptographic confirmation that any pre-existing host binary
was built from exactly these sources. The compiler should therefore be created in the
same controlled Androidbuild.

The compiler call has this structure; the optional file list follows:

```text
secilc PLAT -m -M true -G -N -v -c 30 MAPPING_28
       -o WORK/policy.30 -f WORK/file_contexts
       [OPTIONALE_PLAT_COMPAT]
       [SYSTEM_EXT_POLICY] [SYSTEM_EXT_MAPPING] [SYSTEM_EXT_COMPAT]
       [PRODUCT_POLICY] [PRODUCT_MAPPING]
       PLAT_PUB_VERSIONED VENDOR_POLICY [ODM_POLICY] [GENFS_POLICY]
```

`PLAT` is the platform policy selected according to the explicitly chosen scenario.
Platform and `mapping/28.0.cil` must be present and not empty. The three vendor inputs
recorded are `plat_sepolicy_vers.txt`, `plat_pub_versioned.cil` and
`vendor_sepolicy.cil`. The version string is actually `28.0`.

Optionality and order follow Init: `system_ext` policy, mapping and compat are
considered independently of file presence; as are product policy and product mapping.
A `product/mapping/28.0.compat.cil` is not included because this init branch does not
use it. ODM - CIL is recorded only in the case of proven presence. A missing mandatory
file leads to `not_run`, a faulty existing CIL makes the real compiler fail.

The host adjustments only replace file paths and output sinks. Init writes after
`/dev/sepolicy.XXXXXX` and discards the contextual output over `/sys/fs/selinux/null`;
the offline reviewer keeps both results under a new directory `work/policy-check-*/`.
He doesn't need any mounts. The checked input bytes are frozen there, so that
subsequent changes to the original snapshot do not affect the current call.

A compiler exit 0 alone is not enough: a non-empty output file with SELinux kernel
policy header and binary policy version 30 must exist. The small header check follows
`libsepol/src/write.c`; it does not implement a full policyparser or a replacement for
loading into the kernel.

## Captured vendor and optional files

The basis is the existing snapshot `evidence/device-20261107T144108Z/device.json`. The
script checks model, full stockbuild, VNDK, remote paths, file sizes and SHA-256 for
both CIL files, the mapping version and `/sys/fs/selinux/policyvers`. The last file
confirmed ** 30 **. This is independent of the mapping API value 28.0.

The supplementary reading-only ADB recording is listed under
`work/policy-capture-20261107T154529Z/capture.json`; `work/latest-policy-capture`
points to it. On 2026-11-07 at 15:45:29 UTC all four base files were hashed against
the phone again. They are unchanged. In addition, it was noted that:

- `/odm/etc/selinux/odm_sepolicy.cil` is missing; the parent `/odm/etc` is legible.
- `/vendor/etc/selinux/genfs_labels_version.txt` missing; `/vendor/etc/selinux` is
  legible.

The supplementary inventory is to the SHA-256 of the base `device.json` and the same
four file hashes bound. „Not readable“ is not treated as „not present“. An existing
optional file must also be captured with size and hash. The recording neither requests
root nor writes it to the phone. The offline reviewer itself does not contain a ADB
function.

The designated [Geneva
readers](https://github.com/LineageOS/android_system_sepolicy/blob/d61fd80832f558d52de026097d30d695634e8b0f/compat/libgenfslabelsversion/src/lib.rs)
will use ** 202404** when missing or not interpretable as `i32`. Init therefore
searches here `/system/etc/selinux/plat_sepolicy_genfs_202404.cil`. If the file
exists, it is last recorded; if it does not exist, Init may continue with versions
under 202504. As of 202504, the corresponding file is required. The examiner maps this
distinction and logs the value used and its origin.

The snapshots under `work/` and `evidence/device-*/` remain ignored according to the
repository convention. On another computer, the valid recorded inputs must be
provided; the versioning files do not generate a replacement vendor policy.

## Normal and special user debug policy

The standard `--policy-mode platform` tests `/system/etc/selinux/plat_sepolicy.cil`.
This means the explicit scenario in which `GetUserdebugPlatformPolicyFile()` does not
provide an alternative. It is not a claim about the still untested later boot
environment.

According to the defined init code, the special alternative applies:

1. The environment variable `INIT_FORCE_DEBUGGABLE` must be exact `true` **and*
   `AvbHandle::IsDeviceUnlocked()` must deliver true.
2. Only if Init was built with `INSTALL_DEBUG_POLICY_TO_SYSTEM_EXT=1` is
   `/system_ext/etc/selinux/userdebug_plat_sepolicy.cil` the first candidate.
   `PRODUCT_INSTALL_DEBUG_POLICY_TO_SYSTEM_EXT` controls this compile definition; the
   presence of a file does not prove the definition.
3. This is followed by `/debug_ramdisk/userdebug_plat_sepolicy.cil`. The first
   existing candidate is elected. Without suitable candidates, the normal platform
   policy remains active.

The matching
[First-stage-Init](https://github.com/LineageOS/android_system_core/blob/65d661b1a536701e8b118be4e9728d7b5ca727c9/init/first_stage_init.cpp)
sets the environment variable when `/force_debuggable` is present and copies the debug
ramdisk files if necessary. The actual conditions have not been proven for the future
booting process. In particular, neither a `userdebug` lunch destination nor an
unlocked bootloader alone selects the particular file.

The scenarios can be explicitly examined:

```sh
python3 scripts/check_vendor_policy.py --variant vanilla --policy-mode platform
python3 scripts/check_vendor_policy.py --variant vanilla \
  --policy-mode system-ext-userdebug --report reports/policy-vanilla-debug.json
python3 scripts/check_vendor_policy.py --variant vanilla \
  --policy-mode debug-ramdisk-userdebug --debug-ramdisk-policy /path/to/actual/userdebug_plat_sepolicy.cil \
  --report reports/policy-vanilla-debug-ramdisk.json
```

The selection conditions are assumptions in the respective report; the actual term
selection remains `actual_boot_selection_verified=false`. Also, a debug scenario
requires the normal platform file as a marker for `IsSplitPolicyDevice()`.

## Build and pipeline connection

`scripts/build.sh` also requests the native host module after the sync is completed
and the LYA lunch destination is set up:

```sh
m -j16 systemimage checkvintf apexd_host secilc
```

`external/selinux/secilc/Android.bp` declared `host_supported: true`; `libsepol`
follows as static dependence. Expected `OUT_DIR/host/linux-x86/bin/secilc`. Any
`secilc` from the host PATH is not used. The reviewer requests an executable ELF64
binary for the actual host architecture and logs its hash.

`scripts/pipeline.sh` performs the tester for each successfully generated variant
after the image and VINTF test. The calls can also be repeated separately:

```sh
python3 scripts/check_vendor_policy.py --variant vanilla
python3 scripts/check_vendor_policy.py --variant gapps
```

The product paths correspond to the LYA board: `system`, `system/product` and
`system/system_ext` under `OUT_DIR/target/product/lya`. Alternatively, `--output-dir`
specifies an explicit Android OUT_DIR. `--capture`, `--policy-capture` and
`--source-dir` allow explicitly specified input directories. A standard shot is not
chosen solely by its most recent date.

Exit 0 means only successful native compilation for the chosen scenario. Exit 1 means
compiler error. Exit 2 means missing prerequisites, rejected inputs or a tool error.
JSON and compilerlogs contain the diagnosis. Reports are limited to this list of
projects `reports/`; Symlinks, hardlinks and overlaps with inputs are rejected. The
report file is replaced atomically. Other issues remain in a new `work/` subdirectory.

## Limits of statement and tests

Init uses `-N`, i.e. turned off neverallow exams. This option is retained for the
maturity comparison. A successful run is **not a safety check**. Also, the inherited
PHH product currently sets `SELINUX_IGNORE_NEVERALLOWS := true` and contains
individual permissive domains; therefore, a successful product build also does not
provide Neverallow proof. These already recorded limitations are in
[Vendor-Audit](legacy-audit.md). The offline auditor also does not determine whether
all policy capabilities, classes and permissions used are correctly supported by the
Huawei kernel. Despite a suitable binary version 30, the actual loading and
enforcement of the policy on the device remains open.

The examiner intentionally takes the compilation branch. It does not simulate the
separate selection of a precompiled vendor /ODM-Policy against the platform
/System-ext-/Product-Hashes., so an old stock cannot bypass this test of the new
combined content.

The 19 [Fixturetests](../tests/test_check_vendor_policy.py) check input hashes,
explicit optional inventory, argument order, Geneva rules, separate debug scenarios,
the split policy marker, native ELF selection, output header, write limits and error
forwarding. They do not use a real Android policy and do not pretend to be a native
compiler success. Perform tests:

```sh
python3 -m unittest discover -s tests -p 'test_check_vendor_policy.py' -v
```

`kernel_load_verified`, `boot_verified` and `flash_ready` always remain even with
successful offline compilation `false`.
