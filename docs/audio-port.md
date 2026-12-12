# Audio HIDL 4.0 candidate for LYA

Status: 2026-11-07. The reviewed source candidate is preserved in
`patches/legacy-audio/` and registered as patches **014/015** in the main series.
Both project revisions are pinned in the versioned `manifests/legacy.xml`;
the active `.repo` manifest was not changed during synchronization.
The complete 15-patch series was applied and passed its subsequent idempotent
check. Compilation and phone testing have not run. Audio remains an
unresolved runtime gate.

## Confirmed mismatch

The captured `evidence/device-20261107T144108Z/vendor-manifest.xml` declares:

- `android.hardware.audio@4.0::IDevicesFactory/default`, hwbinder.
- `android.hardware.audio.effect@4.0::IEffectsFactory/default`, hwbinder.

This is manifest evidence, not a new test of service registration or playback.
The current framework's `FactoryHal.cpp` enumerates AIDL 1.0 and HIDL 7.1, 7.0,
6.0. It checks each version's **default** service and requires compatible core
and effect versions before loading `libaudiohal@<version>.so`. It therefore
cannot select the declared 4.0 pair. `libaudiohal@4.0` is also absent from the
build definitions and installation dependencies. Supplying VNDK28 alone does
not restore this framework-side client.

## Pinned inputs and source history

| Project | Revision |
|---|---|
| [LineageOS frameworks/av](https://github.com/LineageOS/android_frameworks_av/tree/1c5914737a1a89d0c5b3e52e8289019eab3f8cbf) | `1c5914737a1a89d0c5b3e52e8289019eab3f8cbf` |
| [LineageOS frameworks/base](https://github.com/LineageOS/android_frameworks_base/tree/1df617a1093e41562fd1f43f27de0cfb4af817e5) | `1df617a1093e41562fd1f43f27de0cfb4af817e5` |
| [LineageOS hardware/interfaces](https://github.com/LineageOS/android_hardware_interfaces/tree/a0221f11248a924532444fc7de85d41998b9fe1e) | `a0221f11248a924532444fc7de85d41998b9fe1e` |

All three revisions were resolved from `lineage-24.0`. Exact hashes of 40
inspected input files and both candidate patches are in
`patches/legacy-audio/inputs.json`.

The AOSP-origin [removal commit
`5e327e94a31c7e58c74e793a99c896e8e9bacbc2`](https://android.googlesource.com/platform/frameworks/av/+/5e327e94a31c7e58c74e793a99c896e8e9bacbc2)
removed the V4 build module, install dependency and native selection entry.
It did not remove the shared client's V4 conditional implementation. Historical
[Lineage 20 sources](https://github.com/LineageOS/android_frameworks_av/blob/673733ea38f2fae2552b43ff0b01338c6393b5d2/media/libaudiohal/impl/Android.bp)
also confirm the six HIDL4 libraries used by this client.

The selected [RestlessOS/TrebleDroid audio restoration](https://github.com/cawilliamson/treble_restlessos/blob/a10dd1c044535e04d3743ebc21b79319a0db0cc4/patches/trebledroid/platform_frameworks_av/0025-Revert-Remove-framework-support-for-audio-HIDL-HAL-V.patch)
reverts removal commit `559e9765c5352686c9b3954a3c930f614c338196` for **V5**.
It uses the same build-and-discovery approach but does not enable this phone's
V4 pair. Its patch is a reference; it was not applied or presented as a fix.

## Candidate changes

`0001-av-restore-audio-hidl4-client.patch` restores only the missing V4 module,
its installation requirement and its position after HIDL6 in native discovery.
It uses the current HIDL defaults, core/effect source groups and current factory
entrypoint files. It does not copy an old binary or replace the modern client
implementation. It builds against the current generated HIDL interfaces:

```text
android.hardware.audio.common@4.0
android.hardware.audio.common@4.0-util
android.hardware.audio.effect@4.0
android.hardware.audio.effect@4.0-util
android.hardware.audio@4.0
android.hardware.audio@4.0-util
```

All six definitions remain in the pinned hardware/interfaces tree. In
particular, its V4 `IDevicesFactory.hal` includes `openPrimaryDevice()`; the
current factory does not require a V5 service to use that call.

The still-present implementation handles these relevant version differences:

- `DeviceHalHidl` and `StreamHalHidl` use the V4 core namespace for source/sink
  metadata, with the retained `CoreUtils` conversions.
- Devices before V6 release their binder reference instead of calling the V6
  device `close()` API. Audio-patch updates take the old release/recreate path.
- Effects before V6 use the old `createEffect` signature. Unsupported modern
  stream controls return `INVALID_OPERATION` through existing guarded branches.
- Microphone direction/zoom operations before V5 use the existing fallback.

`0002-base-report-audio-hidl4-version.patch` adds the already defined `HIDL_4_0`
constant to Java's `AudioHalVersionInfo.VERSIONS`. Native and Java lists both
require this synchronization; adding only the native entry leaves framework
version reporting/comparison inconsistent.

These changes do not alter the vendor manifest, vendor binaries, audio routes,
SELinux policy, or sound-dose behavior. They do not add the unrelated V2/V5
clients or change the preference for existing newer clients.

## Static verification performed

`patches/legacy-audio/verify.py` checks exact input/patch hashes, applies and
reverse-checks both patches in temporary snapshots, checks native/Java version
agreement and all six HIDL4 module definitions, and inspects active V4 method
names against the retained HIDL contracts. The last check runs the C
preprocessor with includes removed; it does **not** type-check C++, validate
argument signatures, resolve libraries or build a Soong dependency graph.

The recorded run uses the pinned HEAD baselines from all three actual Git
checkouts. It also requires inspected working files to equal either the
baseline or the exact reviewed patch result, rejecting other local changes.
This allows the same check to run before and after integration without
reversing patches in the work tree.
Results are in `patches/legacy-audio/static-verification.json`:
`static_pass=true`, `build_verified=false`, `runtime_verified=false`,
`flash_ready=false`. A changed-input negative check was also rejected before
source application. Following review, the main patch installer applied 014/015
to the real source tree. `reports/legacy-patch-application-with-audio.json`
records the complete 15-patch application, and
`reports/legacy-patch-check-with-audio.json` confirms that all 15 are present.

Repeat on the baseline or already patched checkouts without network access:

```sh
python3 patches/legacy-audio/verify.py --source-dir work/android
```

The verifier rejects unexpected input revisions and unreviewed changes to
inspected files. It is a review tool, not a patch installer. The reviewed patches
are now copied without content changes to
`patches/legacy/014-av-restore-audio-hidl4-client.patch` and
`patches/legacy/015-base-report-audio-hidl4-version.patch`. The main
`scripts/apply_patches.py` handles ordered application and idempotent checks.
Existing unrelated changes in hardware/interfaces are acceptable to the audio
verifier provided the inspected audio files still match their pins.

On the already patched work tree, verify integration with:

```sh
python3 scripts/apply_patches.py --source-dir work/android --check
```

The standalone audio verifier also runs successfully on this patched work tree;
its report lists the inspected files containing the reviewed changes.

## Remaining checks and Bluetooth boundary

With the complete configured Android tree, compile at least
`m libaudiohal libaudiohal@4.0` and then the selected LYA product to check Java
and installation integration. Verify that the system image contains the
framework client and its current system-side dependencies. VNDK28 vendor
libraries and the newly built framework client serve different linker
namespaces; copying the old vendor library set into the framework namespace
is not the proposed solution.

The selected [PHH device tree](https://github.com/cawilliamson/android_device_phh_treble/tree/ad694645eb591f00b3acced10b546397812435ec)
includes a system Bluetooth-audio service exposing
`android.hardware.audio@4.0::IDevicesFactory/sysbta`, alongside other versions.
That non-default instance cannot replace the missing core/effects **default**
pair during discovery. The restored V4 client can subsequently receive
non-default factory registrations through its existing notification listener.
This does not prove that audio policy routes Bluetooth to `sysbta`.

The upstream [optional system Bluetooth policy patch](https://github.com/cawilliamson/treble_restlessos/blob/a10dd1c044535e04d3743ebc21b79319a0db0cc4/patches/trebledroid/platform_frameworks_av/0004-APM-Optionally-force-load-audio-policy-for-system-si.patch)
changes XML policy loading when
`persist.bluetooth.system_audio_hal.enabled` is set. That adaptation and its
Bluetooth-framework counterpart are separate work; the candidate here does not
enable them. The upstream personal AIDL-module patch targets AIDL core audio
and does not close the Huawei HIDL4 policy gap.

Before claiming audio support, check vendor policy XML parsing and XIncludes,
default factory registration, all necessary SELinux accesses, speaker/earpiece,
microphones, USB audio, media effects, call/SCO routing, Bluetooth A2DP, and
suspend/resume. Stock Huawei effects may depend on additional vendor services
or parameters. Neither a successful compile nor this static candidate establishes
that those services or routes work with Android17.
