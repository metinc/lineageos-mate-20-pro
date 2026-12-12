# Kernel sources and vendor module- ABI for LYA - L29

Status: 2026-11-07. Result: A *** public source base belonging to LYA - L29 9.1.0.358
is not verified**. For research, Coconutats remains on Linux 4.9.148 Based on P30
-Import the closest verified candidate. It is not a proven, unchanged source release
of our Mate 20 Pro. The existing vendor modules make specific ABI and signature
requirements; a successful kernelbuild alone does not prove usability.

## Official Huawei catalogue

The [Huawei Open Source Release Center](https://consumer.huawei.com/en/opensource/)
uses a public GET endpoint on its detail page. This was read with the parameters of
the page, `pageSize=10`, a browser user agent and the detail page referer. HTTP status
and complete payload data are secured in
[huawei-kernel-source-catalog-20261107.json](../evidence/huawei-kernel-source-catalog-20261107.json).
In the subsequent build attempt, the official ELE release was also downloaded and
compared, see [kernel-build.md](kernel-build.md).

The [Search for
LYA](https://consumer.huawei.com/cmkt/servlet/file/list?siteCode=en&keywords=LYA&fileType=openSourceSoftware&pageSize=10&curPage=1)
provides six entries ( `totalRows=6`); `siteCode=worldwide` and `cn` result in the
same releases:

| Huawei package | Catalogue date UTC | Size according to catalogue |
|---|---|---:|
| LYA_PIE_EMUI9.0 | 2018-12-18 | 516,85 MB |
| LYA_10_EMUI10.0 | 2019-11-25 | 527,54 MB |
| LYA_10_EMUI10.1.0 | 2020-08-03 | 529,25 MB |
| LYA_AL00_02_HM / HarmonyOS 2 | 2021-08-04 | 561,47 MB |
| LYA / HarmonyOS 3 | 2023-08-09 | 565,11 MB |
| LYA / HarmonyOS 4 | 2024-05-15 | 565,22 MB |

The description of EMUI9.0 explicitly mentions L29 ( C900). A LYA - EMUI9.1 packet
does not appear in this complete model query; the [Search for
9.1.0.358](https://consumer.huawei.com/cmkt/servlet/file/list?siteCode=en&keywords=9.1.0.358&fileType=openSourceSoftware&pageSize=10&curPage=1)
yields `[]`. This does not prove a general non-existence, but the status of these
catalogue queries.

The [Second P30 result
page](https://consumer.huawei.com/cmkt/servlet/file/list?siteCode=en&keywords=P30&fileType=openSourceSoftware&pageSize=10&curPage=2)
contains `ELE_PIE_EMUI9.1.0`, 464,26 MB, published on 2019-04-29. The regional
download link provided 404; the [Worldwide official
endpoint](https://download-c1.huawei.com/download/downloadCenter?downloadId=DBAB878E645F384DBF28F4C5577F46DC&version=4823F5C953AE78ACA40C4280E9472539&siteCode=worldwide)
worked. In the later comparison, 67.280 kernel files were byte-like and 2.245 only
differed by row endings. Six content differences and 52 missing files prove that the
Git import is not an unchanged copy. [Evidence of
comparison](../evidence/kernel-baseline-20261107/official-ele-comparison-summary.json).

## Tested Git sources

| Source and Pin | Observation | Use |
|---|---|---|
| [Coconutat, Base](https://github.com/Coconutat/android_kernel_huawei_kirin980/tree/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d) `e8787d9a77f81aa0a4a65e7b6ff18b12322b553d` | Makefile 4.9.148; README calls P30 / EMUI9.1; Mate20 -Configuration derived from a runtime configuration | Current state of investigation, not yet confirmed stock basis |
| [Supersonic LYA](https://github.com/Supersonic/android_kernel_huawei_lya/tree/75b396ac4614da663b5cd2711539a888f540213b) `75b396ac4614da663b5cd2711539a888f540213b` | Ein Importcommit, 4.9.97, EMUI9.0, `merge_kirin980_defconfig` | Older device-specific comparison |
| [yaoshouxiang Mate20Pro](https://github.com/yaoshouxiang/kernel_huawei_mate20pro/tree/8bf1ea3d71ef5c4cc2468819061f775ce10508af) `8bf1ea3d71ef5c4cc2468819061f775ce10508af` | Ein Importcommit, 4.9.97 | No more accurate 9.1 replacement |
| [shmbpp201205 LYA](https://github.com/shmbpp201205/kernel_LYA_android_pie/tree/1a18f3102b77e8c4e1b623c9dfb5f68288216335) `1a18f3102b77e8c4e1b623c9dfb5f68288216335` | 4.9.97; Repository Description Claims Official Origin | No evidence for 9.1.0.358 |
| [Huawei-Dev, main](https://github.com/Huawei-Dev/android_kernel_huawei_kirin980/tree/dc7456e3078a9414b0b626aa5b1c9d46cb96842e) `dc7456e3078a9414b0b626aa5b1c9d46cb96842e` | 4.9.97; Import message is called EVR_PIE_EMUI9. 0 | Mate20 -X-Import, not an exact LYA base |
| [Huawei-Dev, emui9](https://github.com/Huawei-Dev/android_kernel_huawei_kirin980/tree/0e58c61689b681e2c4146aaaf8260f3bf500158a) `0e58c61689b681e2c4146aaaf8260f3bf500158a` | Makefile 4.9.154 | Branchname alone does not prove stock compatibility |

`Huawei-Dev` here is a GitHub organization name, not evidence of an official Huawei
release. Its EMUI10 branches use 4.14.116, `android@16` uses 4.14.357 -openela; they
are not interchangeable kernels for the present EMUI9 vendor.

In the Coconutat tree
[README_Version.txt](https://github.com/Coconutat/android_kernel_huawei_kirin980/blob/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d/README_Version.txt),
the source release dates to 2019-03-15. Our running kernel was built on 2019-11-13
with GCC 4.9.x 20150123. The [11 follow-up commits since
import](https://github.com/Coconutat/android_kernel_huawei_kirin980/compare/57dad9ed58d517c4ce0c937a0320d0a2f1c9b5f7...e8787d9a77f81aa0a4a65e7b6ff18b12322b553d)
only change `.gitignore`, README, two `_mod_defconfig` files and the buildscript. This
facilitates the separation of later configuration changes, but does not certify the
first import.

## Comparison with actual device configuration

Basis is [kernel-config.gz](../evidence/device-20261107T144108Z/kernel-config.gz), SHA
- 256 `9c315e9752ed7452a03ba1ec2cff6007b8b5962126e03e0d981cc9d70ab07fba`.
`CONFIG_X=Wert` and `# CONFIG_X is not set` have been read in; missing symbols are not
automatically treated as `n`. This is a comparison of explicit values, not a
comparison normalized or compiled by Kconfig. Full deviations:
[kernel-config-source-comparison.json](../evidence/kernel-config-source-comparison.json).

| Configuration | Explicit symbols | Common values deviating | Only in the term config |
|---|---:|---:|---:|
| Duration of the device | 5.055 | — | — |
| `Mate20_kirin980_defconfig` | 5.054 | 1 | 1 |
| `Mate20_kirin980_mod_defconfig` | 5.025 | 32 | 30 |
| `P30_kirin980_defconfig` | 5.024 | 9 | 31 |

The [Mate20-Config without
mod](https://github.com/Coconutat/android_kernel_huawei_kirin980/blob/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d/arch/arm64/configs/Mate20_kirin980_defconfig)
differs only by `CONFIG_HISPFD=n` instead of `y`; `CONFIG_HISPFD_V130=n` is missing.
This very large match is a robust clue for configuration proximity, but not evidence
of identical driver sources or generated ABI. The maintainer explicitly describes the
import from `/proc/config.gz` and the necessary adjustment for the published sources.

The `_mod` configuration turns off module signatures, RANDSTRUCT, Huawei- CFI, HHEE,
dm-verity, and `HISI_SUBPMU`, battery identification, and `HUAWEI_SOC_CONTROL`, among
others; it also modifies `LOCALVERSION` and allows SELinux development mode. These
changes are not a neutral build repair and must not be adopted as a tested device
configuration. The maintainer only declares `_mod` compilable. The subsequent own
build attempt with runtime config is documented in [kernel-build.md](kernel-build.md).

## Actual vendor module

The main instance has only read the modules; SHA-256 on the phone and after copying
match. The binaries are only in the ignored `work/vendor-modules/`. Inventories: [File
list](../evidence/kernel-modules.txt), [Hashes](../evidence/kernel-module-sha256.txt),
[ELF, signatures, all import CRCs and export
names](../evidence/kernel-module-elf-inventory.json).

| Module | Path on the device | Bytes | Import-CRCs | Export names | Result of maturity |
|---|---|---:|---:|---:|---|
| hisi_dummy_ko | `/vendor/lib/modules/hisi_dummy_ko.ko` | 4.096 | 1 | 0 | Loaded |
| sw | `/vendor/lib/modules/sw.ko` | 90.888 | 84 | 1 | Not loaded in controlled `/proc/modules` |
| balong_modem | `/vendor/modem/modem_driver/balong_modem.ko` | 5.990.936 | 314 | 471 | Loaded, permanent |

All are ELF64 / AArch64 with `vermagic=4.9.148 SMP preempt mod_unload modversions
aarch64`, GCC 4.9.x 20150123, `module_layout` - CRC `0xc3a13926`. Empty `depends=`
does not mean any other named modules; the numerous kernel symbol imports remain
necessary. `sw`, according to the embedded description, denotes a Huawei pogo pin
driver, not the WLAN driver.

All three carry a 712 -byte PKCS # 7 signature block: SHA - 512 / RSA, signer `Kernel
Signing Key`, Huawei-issuer, Key-ID `A1:BA:22:AF:EA:2B:7C:18`. The PKCS # 7 contains
**not a certificate**, but issuer and serial number. Subsequently, the public
certificate was extracted from the archived stock kernel; thus, all three unchanged
modules successfully validate cryptographically. The SHA-256 fingerprint is
`b1d52b69a8ef294813fe361121d26754755954c78bcfb3924df7916a6d3a90df`. An external
certificate chain has not been checked; the origin is proven by the archived stock
image. [Demonstration of
evidence](../evidence/kernel-baseline-20261107/stock-module-signature-verification.json).

## Prerequisites before a separate kernel on the device

1. **Symbol- ABI:** Check the fully built kernel and `Module.symvers` against all
   captured import CRCs, in particular the 314 of the modem. Required exports and data
   layouts must be maintained. Also RANDSTRUCT-Seed, Huawei- CFI and compiler- ABI are
   to be investigated; an identical version string or matching CRCs alone do not
   guarantee functional equality. `modules_prepare` does not produce a complete
   `Module.symvers` ( [Kernel-Kbuild
   documentation](https://docs.kernel.org/kbuild/modules.html)).
2. **Signature Trust:** The term config sets `CONFIG_MODULE_SIG_FORCE=y`,
   `CONFIG_MODULE_SIG_ALL=y`, SHA - 512 and
   `CONFIG_MODULE_SIG_KEY="huawei_signing_key.pem"`. A kernel built with a new key
   does not automatically trust Huawei modules. The now extracted and tested public
   Huawei certificate must be integrated into the built kernel; self-built modules
   need their own trusted key. Huawei private keys are not required for testing
   unchanged modules. Merely turning off signature verification does not solve ABI
   problems ( [Kernel signature
   documentation](https://docs.kernel.org/admin-guide/module-signing.html)).
3. **Configuration and sources:** Starting from the captured runtime config; Kconfig
   normalization and then document a reasoned, small change scope. Missing
   manufacturer components must be identified before removing their options. The
   existing USB - PHY repair take place separately, as described in
   [kernel-port.md](kernel-port.md).
4. **Validation:** Only a reproducible build, testing of all three modules and the
   existing USB repair enables a prepared device test. Mobile, USB / ADB,
   Suspend/Resume, camera, graphics and sensors remain real runtime tests. At present,
   neither such a kernel nor Android 17 compatibility is proven.

Recommendation: use Coconutat `e8787d9…` as a hard-wired research base with documented
official ELE comparison; `_mod` treated only as a list of previous porting decisions.
The separate restore patch resulting from this comparison restores removed published
sources. Even the official ELE archive does not provide the required Huawei CFI chain.
The official LYA - 9.0 sources help with device-specific differences, but do not
replace a missing LYA - 9.1.0.358 base. The open build and ABI points remain to be
resolved before a flash; the device has not been altered in this investigation.
