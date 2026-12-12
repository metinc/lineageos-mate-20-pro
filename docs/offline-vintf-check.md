# Offline VINTF validation against the captured LYA vendor

`scripts/check_vendor_compatibility.py` invokes the built Android `apexd_host`
and `checkvintf` tools. It does not implement VINTF compatibility in Python.
The two initial reports, `reports/vintf-vanilla.json` and
`reports/vintf-gapps.json`, say **not_run**: the generated system outputs and
built host tools are not available. The real snapshot was validated, including
all 12 recorded file hashes. No native compatibility result exists yet.

Run one explicit build variant or supply its Android `OUT_DIR`:

```sh
python3 scripts/check_vendor_compatibility.py --variant vanilla
python3 scripts/check_vendor_compatibility.py --variant gapps
python3 scripts/check_vendor_compatibility.py --output-dir /absolute/path/to/out \
  --capture /absolute/path/to/complete/vintf-capture \
  --report reports/vintf-custom.json
```

`--report` must remain inside this project's `reports/` directory. Symlinked
destinations, hardlinked files, and overlap with capture/build input directories
are refused; reports are replaced atomically instead of truncating existing files.
Without `--capture`, the wrapper reads `work/latest-vintf-capture`. The current
snapshot is `work/vintf-capture-20261107T152732Z`. The wrapper never invokes ADB,
mounts, flashing commands, or phone-side scripts. Extracted APEX payloads,
copied captured inputs, temporary files, and command stdout/stderr remain in
a fresh `work/vintf-check-*` directory for review. Host extraction can consume
significant disk space; the report records the directory rather than deleting
failure evidence.

## Input and result boundaries

The snapshot must be marked complete. Every recorded SHA-256 and byte count
must match. Vendor/ODM directories cannot contain unrecorded files or symlinks.
The legacy file presence/absence inventory must be consistent. Model, stock
build, first API level 28, VNDK 28, kernel 4.9.148, and captured binary policy
version 30 must match the maintained device profile. The compressed kernel
configuration must decode to the recorded text configuration. Empty SKU values
are valid and are passed explicitly; missing SKU properties are rejected.

The generated installed files must exist: `system.img`, system build properties,
framework manifest, genuine FCM3 matrix, generated device matrix, and APEX
payloads. This product nests product/system_ext below the installed system
directory, matching `BoardConfig.mk`. Their mappings are therefore:

| Device path | Host input |
| --- | --- |
| `/system` | `OUT_DIR/target/product/lya/system` |
| `/product` | `OUT_DIR/target/product/lya/system/product` |
| `/system_ext` | `OUT_DIR/target/product/lya/system/system_ext` |
| `/vendor`, `/odm` | Isolated copies of the verified captured XML |
| `/apex` | Fresh host-extraction directory |

`apexd_host --tool_path OUT_DIR/host/linux-x86` receives all five partition
paths and the fresh `--apex_path`. `TMPDIR` is also placed in the work directory
because `deapexer` uses temporary extraction files. The wrapper checks for
`checkvintf`, `apexd_host`, `deapexer`, `fsck.erofs`, and
`debugfs`/`debugfs_static`. It checks native ELF identification only for
`checkvintf`: `apexd_host` and `deapexer` are packaged Python programs.

This upstream host activator scans only `.apex`/`.capex` packages. Flattened
APEX directories are rejected instead of silently omitted. The generated
`apex-info-list.xml` must account for every package and its extracted directory.
Upstream silently ignores additional packages with the same module name; this
wrapper rejects that incomplete receipt. Host extraction is not a reproduction
of runtime package selection, signature verification, or kernel mount support.

After host extraction, the real checker first runs `--check-one` with only
`/system`, `/product`, `/system_ext`, and `/apex` mappings. This checks matrix
HAL definitions and missing HALs in matrices, including the restored definitions
from patch016. The full compatibility mode does not perform those two checks;
on target-level3 its unused-HAL check may also be skipped. Failure of the separate
system metadata gate stops before the full compatibility check.

The second native invocation uses `--check-compat`, all six
directory mappings, `--kernel 4.9.148:<verified-config.txt>`, and the captured
properties including both SKU keys and `ro.product.first_api_level=28`.
`COMPATIBLE` with exit 0 is required for the report to say `compatible`.
`INCOMPATIBLE` with a nonzero exit is reported as `incompatible`. Other output,
execution failures, and missing inputs never become a compatibility pass.

Exit codes are 0 for both completed native gates passing, 1 for a failed native
system metadata gate or completed incompatible check, and 2 for missing prerequisites, invalid input, or tool
failure. Reports include the exact arguments, tool SHA-256 hashes, generated
input hashes, system image hash, extracted APEX receipt, log paths, and explicit
`flash_ready: false`. The installed-file check should immediately follow the
independent static `system.img` inspection on the same completed build.

## What a native pass cannot establish

The pinned Android17 checker constructs `StaticRuntimeInfo` when `--kernel`
is supplied. That object reads the actual configuration and version, but
sets `mKernelSepolicyVersion = SIZE_MAX` when `POLICYVERS` is requested. The
captured value 30 is retained in the report and **is not validated by this
native checker**. No command-line property can correct that substitution.
SELinux binary policy limits and enforcement require separate validation.

The XML-only Android9 snapshot contains no vendor/ODM APEX payloads. This
matches the intended legacy baseline but is not a general solution for modern
vendor APEXes. The checker also does not demonstrate that restored HAL client
code works, that every current framework feature supports this vendor, or that
APEXes activate on the Huawei kernel. See `docs/fcm-compatibility.md` for current
libvintf's compatibility/deprecation semantics and the separate FCM3 audit.

## Pipeline proposal

The pipeline owner can add `checkvintf apexd_host` to the existing build command:

```sh
m -j"${BUILD_JOBS:-16}" systemimage checkvintf apexd_host
```

Upstream `apexd_host` requires `deapexer`; that module in turn requires
`debugfs_static` and `fsck.erofs`, so the normal Android build supplies them.
After each successful `check_image.py` call, run:

```sh
python3 "$PROJECT_ROOT/scripts/check_vendor_compatibility.py" \
  --variant "$variant" --report "$PROJECT_ROOT/reports/vintf-$variant.json"
```

Keep `set -e` so absent tools and incompatible results stop the pipeline.
This task did not edit `scripts/build.sh` or `scripts/pipeline.sh`.

## Primary implementation references and wrapper tests

- Releasetools `PrepareApexDirectory`, build/make
  `90d006387398ae6899145e6531a304500cfa0f70`:
  [check_target_files_vintf.py](https://github.com/LineageOS/android_build/blob/90d006387398ae6899145e6531a304500cfa0f70/tools/releasetools/check_target_files_vintf.py).
- AOSP system/apex `ce2bb9f710183c864040401d859874b5723e44d8`:
  [apexd_host.py](https://android.googlesource.com/platform/system/apex/+/ce2bb9f710183c864040401d859874b5723e44d8/tools/apexd_host.py),
  [deapexer.py](https://android.googlesource.com/platform/system/apex/+/ce2bb9f710183c864040401d859874b5723e44d8/tools/deapexer.py),
  [Android.bp](https://android.googlesource.com/platform/system/apex/+/ce2bb9f710183c864040401d859874b5723e44d8/tools/Android.bp).
- AOSP system/libvintf `df89ad736e14ac375f61d50fa543ae7cd746a140`:
  [check_vintf.cpp](https://android.googlesource.com/platform/system/libvintf/+/df89ad736e14ac375f61d50fa543ae7cd746a140/check_vintf.cpp).

`python3 -m unittest discover -s tests -p test_check_vendor_compatibility.py -v`
passes all 15 tests. These test wrapper guards, exact native argument wiring,
failure propagation, and result classification using synthetic fixtures and
mock tool execution. They are **not** native VINTF validation. The real initial
runs only verified the captured inputs and reported missing build prerequisites.
