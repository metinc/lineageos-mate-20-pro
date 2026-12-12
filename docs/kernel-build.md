# Kernel baseline: setup, actual build attempt and open conditions

As of 2026-11-07. **The strict baseline described here is not built.** Configuration
and compiler work in principle; the build ends with Exit 2 before `Image.gz` or
`Module.symvers` is created. The Huawei public release does not include all the
components needed for our runtime configuration. Modul-Signaturzwang, Huawei- CFI,
RANDSTRUCT, STRUCTLEAK, HHEE and dm-verity were not shut down.

The later [Separate experimental kernels](kernel-rebuilt-modules.md) with GCC 6 and
explicitly switched off OEM - CFI has now been completely compiled. It does not
replace the baseline finding described here.

A concrete advance is the regained Huawei public module certificate: All three
existing vendor modules can be cryptographically tested. Their ABI compatibility with
a new kernel remains unproven.

## Reproducible working area

The following commands run in the project directory and use exclusively
`work/kernel/`. The active Android source tree and the backup archive are not changed:

```sh
python3 scripts/kernel_prepare.py
python3 scripts/kernel_build.py --jobs 8
```

`kernel_prepare.py` loads fixed git commits, does not accept any foreign changes to
the source tree and applies the tested USB patch. It does not start a foreign
buildscript. `kernel_build.py` creates a new directory under `work/kernel/runs/` for
each attempt, checks the hash of the captured runtime config, runs `olddefconfig`,
logs all normalization changes, and attempts `Image.gz modules`. It explicitly checks
the mentioned protection options. Even a successful run in the future does not mark an
image as ready for the phone.

| Component | Fixed stand |
|---|---|
| Research source | [Coconutat e8787d9a77f81aa0a4a65e7b6ff18b12322b553d](https://github.com/Coconutat/android_kernel_huawei_kirin980/tree/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d) |
| Crosscompiler | [Offizielles Android GCC 4.9, 5f0aa27de21fbc608e48def3647cdcaef0422820](https://android.googlesource.com/platform/prebuilts/gcc/linux-x86/aarch64/aarch64-linux-android-4.9/+/5f0aa27de21fbc608e48def3647cdcaef0422820/) (`ndk-r14-release`) |
| Actual GCC version | `4.9.x 20150123 (prerelease)` |
| Host | GCC 16.2.1, GNU Make 4.4.1; existing bc/flex/bison/OpenSSL/ ELF headers |
| USB - source patch | [0001](../patches/kernel/0001-usb-hisi-clear-vregbypass-at-phy-init.patch), patched source file SHA-256 `1f815924424ecc68b30684ade06f871df0394e1a21f01d4d34f97815a98a5bda` |
| Config | `evidence/device-20261107T144108Z/kernel-config.gz`, SHA-256 `9c315e9752ed7452a03ba1ec2cff6007b8b5962126e03e0d981cc9d70ab07fba` |

No host packages were installed. A small freestanding C program was successfully
translated with the crosscompiler as ELF64 / AArch64; the same test with
`-fstack-protector-strong` also works. [Compiler
document](../evidence/kernel-baseline-20261107/stackprotector-smoke.txt).

## Actual build error

[Buildlog](../evidence/kernel-baseline-20261107/build.log) and [Machine-readable
report](../evidence/kernel-baseline-20261107/report.json) are derived from the
experiment carried out. The message reads:

```text
Cannot use CONFIG_CC_STACKPROTECTOR_STRONG: -fstack-protector-strong not supported by compiler
```

This report is misleading. The compiler supports the option, but `cc-option` takes on
another `KBUILD_CFLAGS`. In it, the Huawei makefiles demand three non-existent OEM
-Plugins:

```text
../../prebuilts/gcc/linux-x86/aarch64/aarch64-linux-android-4.9/
  libexec/gcc/aarch64-linux-android/4.9.x/cfi.so
  libexec/gcc/aarch64-linux-android/4.9.x/randomize_layout.so
  libexec/gcc/aarch64-linux-android/4.9.x/structleak.so
```

A [Isolated call with the CFI plugin
path](../evidence/kernel-baseline-20261107/missing-vendor-plugin.txt) reproduces the
actual error `cannot load plugin`. The official Android cross-compiler does not
include these Huawei extensions, nor does it provide GCC plugin development headers
here. The kernel contains sources and building instructions for `randomize_layout.so`
and `structleak.so`, including Huawei-specific RANDSTRUCT arguments. A simple renaming
of a foreign plugin would not be a ABI proof. For `cfi.so`, the compiler plugin source
is missing.

The 64 byte file `randomize_layout_seed` is in the official ELE archive and in the Git
pin byte-equal: SHA-256
`9a91153964bc56c5d30af8fa9579383d62f94001c0797461fc6dccc37374a89f`.
[Comparison](../evidence/kernel-baseline-20261107/randstruct-seed-comparison.json).
The build passes it to the OEM plugin along with
`CONFIG_GCC_PLUGIN_RANDSTRUCT_OPERATIONS` and
`CONFIG_GCC_PLUGIN_RANDSTRUCT_PERFORMANCE`. That the installed LYA firmware used the
same seed and plugin implementation is not proven. As a result, jointly used data
structures can differ despite matching version string, symbol CRCs and valid
signatures. The actual layouts remain an additional ABI verification requirement.

In addition, expected `drivers/cfi/Makefile` at `CONFIG_HUAWEI_CFI=y` a non-delivered
`cfi_report.c`. `sw.ko` and `balong_modem.ko` import ** `__cfi_report` with CRC
`0x4a0370c0` **. This is a specific vendor interface, not just a build script problem.
A text audit finds suitable export points or export macros for the other 342 of the
343 different module imports; this does not replace compilation or CRC comparison.
[Raw search](../evidence/kernel-baseline-20261107/vendor-symbol-source-search.json)
still contains the separately resolved macrocases `cpu_number` and `param_ops_uint`.

## Comparison with the official Huawei package

The [Global Huawei
download](https://download-c1.huawei.com/download/downloadCenter?downloadId=DBAB878E645F384DBF28F4C5577F46DC&version=4823F5C953AE78ACA40C4280E9472539&siteCode=worldwide)
delivered the official `ELE_PIE_EMUI9.1.0` release:

- Archiv: `work/kernel/reference/ELE_PIE_EMUI9.1.0-Code_Opensource.tar.gz`
- Size: 486.809.452 Bytes
- SHA-256: `a68b103c020c5302157adadb589b99f839abe78b0e58061ddeaefda1a21ca26b`
- [Downloadnachweis](../evidence/kernel-baseline-20261107/official-ele-source-download.json), [Vergleich](../evidence/kernel-baseline-20261107/official-ele-comparison-summary.json).

The entire archive was inventoried; all 69.583 regular files under
`Code_Opensource/kernel` were compared against the git pin. 67.280 are byte-like,
2.245 differ only by CRLF /LF. Six have other content: the two security build files,
`hi64xx_utils.c` and three Python bytecode files. 52 Files are missing in the Git
import. The official release also contains neither OEM crosscompiler nor `cfi.so` or
`drivers/cfi/cfi_report.c`.

[Patch 0002](../patches/kernel/0002-restore-official-ele-source-content.patch)
restores 48 missing published security files, their Kconfig and makefile integration and
the commented codec DIEID function. The three `.pyc` files, maintainer help files and
the foreign P30 defconfig are not adopted. It was tested against the pin and applied
only in the separate `work/kernel/source-restored`. All 51 affected files are returned
to the official content normalized to LF by
[Hashes](../evidence/kernel-baseline-20261107/official-restoration-files.json). The
original build tree remains at USB patch 0001.

This restore patch is a traceable origin correction, not a release of the previously
removed manufacturer functions for a Android 17 port. It neither fixes the missing CFI
chain nor the deviation between P30 release of March 2019 and LYA stockbuild of
November 2019.

## Why the term config alone is not enough

`olddefconfig` on Coconutat removes 69 explicit symbols. 56 have no Kconfig definition
there; 13 are present in the tree, but are not reached or are dependent on other
options. 26 removed symbols were active on the phone:

| Range | Active remote symbols | Examples |
|---|---:|---|
| Audio and camera | 4 | Resistance detection, camera FPGA / LM3644, analog headset switch |
| Power supply and performance diagnostics | 6 | VENUS - DPM, Frequency Diagnosis, Battery Identification, SOC Control |
| Security and integrity | 16 | DDR -Protection, HKIP, EIMA, Root /SELinux-Diagnose, Slab-Sanitizing, TEE -Measurement |

The remaining 43 were already `n`; their removal does not prove a new function
shutdown, but shows source deviations. [Full
classification](../evidence/kernel-baseline-20261107/config-normalization-categorized.json)

After patch 0002, `olddefconfig` was run again in the separate tree: the differences
decrease to ** 47, of which 17 previously active symbols**. [Log
log](../evidence/kernel-baseline-20261107/configure-official-restoration.log) and
[Residual
deviations](../evidence/kernel-baseline-20261107/config-normalization-restored.json).
This improves the match, but does not yet generate a complete stock config. Another
complete build was not issued as a success because of the unchanged missing CFI
components.

## Reclaimed module certificate

The original image is unchanged in the backup archive. `kernel_extract_trust.py` first
checks its known hash and searches in the limited decompressed kernel only for the
expected public X. 509 certificate:

```sh
python3 scripts/kernel_extract_trust.py --image \
  "${LYA_ARCHIVE_ROOT}/Mate20Pro-Diagnose-2026-11-06/LoaderLab/artifacts/android-usb-runtime-20261106-161210844/stock-package-kernel-9.1.0.358.img"
```

Stock Image SHA-256:
`d560582da6d299e3d1445b0a9b3ea58aefef6745a951bbb77a05de2077ecaeed`. The gzip payload
starts at offset 6.144. In the 41.838.600 byte large unpacked image, the same 1.430
byte certificate stands twice, at 32.699.904 and 41.540.276. Certificate SHA-256:
`b1d52b69a8ef294813fe361121d26754755954c78bcfb3924df7916a6d3a90df`; Serial number
`A1BA22AFEA2B7C18`.

The script writes the public PEM under `work/kernel/recovered-trust/`. All three
module files match the SHA-256 values captured by the phone. OpenSSL successfully
validates the CMS content and its signature. `-noverify` skips the external
certificate chain check. [Testing
test](../evidence/kernel-baseline-20261107/stock-module-signature-verification.json)

The kernel makefiles expect additional external `build/tools/signkernel` assistance
programs and a public `signing_key.x509` under the Huawei key name. This integration
has not yet been repaired. A later build can embed the regained public certificate as
a trusted key and use its own build key for its own modules, with the active signature
requirement unchanged. The certificate alone does not solve the CFI -
/RANDSTRUCT-/Symbol-ABI.

The next reliable step is the procurement or traceable reconstruction of the missing
Huawei CFI compiler and runtime components and the remaining active configuration.
After that, a complete build and the comparison of its `Module.symvers` with all
module CRCs captured are required. There is currently no new core elimination and no
result that justifies flashing.
