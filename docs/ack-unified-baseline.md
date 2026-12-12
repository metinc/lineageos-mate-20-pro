# Unified ACK development baseline

The active kernel baseline combines the established Mali/Panfrost and direct
DSS display path with the HI1103 WLAN path and the measured battery power-supply
consumer. Do not advance a feature on a separate kernel head. Keep the
verified reference images and the matched inputs for the maintained profiles.

`scripts/build_ack_unified_kernel.sh <battery-capture.json> <new-label>` builds
the existing ACK output with 24 jobs by default, stages the power consumer on
the WLAN/Mali base while holding the shared lock, checks the three Kconfig
options and linked symbols, and packages a private image. Capture the current
three battery NV records from verified reference Android using
`scripts/capture_lya_battery_power_state.py` before building. Capture again and
compare the records before flashing; both the battery and WLAN calibration are
device-specific. The generated build input manifest is retained in the private
build directory. Follow AGENTS.md for hash, partition and recovery checks.
The wrapper also stages the maintained `lya-dss-display.c` and its DSS helpers
under the same lock, then restores the older generated checkout files. The
per-image packaging manifest embeds both battery and display input snapshots.
Display changes must use these maintained sources; editing only the historical
generator or its generated driver no longer changes the unified build.
The existing policy-v44 diagnostic vendor image contains the battery sysfs
label and the GPU/WLAN services; the complete unified product build is a
separate pending task, not proof of a matching persistent installation.

On 2026-11-16 image SHA256
`93a469166b8b9848e3d028602e9f5149d8dbc0bbbc26389f30d43b4c51d42e4a`
booted on the device with kernel build ID
`664de5e346c4130aec2958244f48be0972085bb2`. Before the Android handoff the
reference kernel and ramdisk were restored and fully read back. In the same
Android boot, BatteryService observed a real present battery at 100%, 32.0 C
and USB online without a simulated override, SurfaceFlinger reported Mesa
Panfrost on Mali-G76, and WLAN connected with Android validating Internet and a
successful router ping. Setup was visible in a captured screenshot and kernel
taint was zero. The diagnostic Android userdata is volatile. These brief checks
do not establish persistent installation, charge-control correctness, complete
GPU fence retirement or long-term WLAN stability. The first combined build did
not capture every build input in one frozen manifest; subsequent builds retain
the battery overlay input manifest. Evidence is in
`reports/ack-unified-battery-v1-device.json` and `work/lya-unified-battery-test/`.

The standalone new Wi-Fi product build previously failed because the same HAL
bridge was exported twice. The private HAL generator now uses the maintained
bridge module in the device tree and declares only proprietary prebuilt modules
in its own namespace. The currently staged generated Android.bp was corrected
accordingly, but a complete vendor build has not yet validated the correction.

## Local build storage

Keep the Android source and toolchains under `work/android` and
`work/kernel-ack-6.18`. Keep the shared signed Android build cache in
`work/android/out/lya-signed-user` and the unified kernel cache in
`work/lya-wifi-private-build`. Diagnostic scripts still use the host tools,
installed images, and specific intermediate libraries under `work/out-gapps`
and `work/out-vanilla`. Prune the other generated intermediates in those
older trees first when reclaiming space.

Keep the EMUI kernel and ramdisk for guarded return, the matched Android
system/vendor/handoff sets selected by the launcher, and the private
calibration and firmware used to reproduce them. Superseded generated
images and build graphs can be removed once their active input references
are checked. Historical protocol layouts ending in `.tar.zst` and kernel
symbol files ending in `vmlinux.zst` can be extracted to their original
paths when needed to reproduce an older analysis.

## USB file transfer

EMUI 9 exposes its Huawei `mtp.gs0` ConfigFS function with ADB. The official
HarmonyOS 4 `function/function-hisi/f_mtp.c` still registers `mtp` and
`/dev/mtp_usb` (SHA-256
`1e779f9f8ad7b6f71760b17d81b0f4ddaeaf347c2b8e1d05b65ebdd0f560b692`).
Its `configfs.c` sends Android USB state uevents (SHA-256
`90b583acd94b9db5a36d42ad85371eae44306d2dc1d58726dadf68d431ab3088`).
Android 17 opens FunctionFS `ep0` in UsbDeviceManager and starts MtpService
when the host configures the gadget. The unified ACK build enables its existing
Android ConfigFS uevent path and unregisters the native gadget's state device
outside the spinlock before Android creates `android0`.

The matched diagnostic profile mounts `ffs.mtp` before system_server starts
and supports ADB-only, MTP, and MTP with ADB. The USB port AIDL service reports
the DWC3 peripheral link as a fixed device/sink port so Android's USB
Preferences can offer File transfer. This profile covers the peripheral port
and uses the existing permissive diagnostic policy.
[Preparation and launcher](ack-persistent-data.md#persistent-android-diagnostic-data)

On 2026-11-20, the unified ACK 6.18.32 build
`36cf479321ba5c03d015ab972a9719a481be88ba` booted with the matched MTP
system/vendor set. The guarded launcher verified the reference kernel and
ramdisk readbacks before handoff. USB Preferences switched the same boot
from `adb` (`18d1:4ee7`) to `mtp,adb` (`18d1:4ee2`) and back over
the normal cable. ADB provided a root shell on both compositions after
USB re-enumerated.

Nautilus 51.1 opened **Internal shared storage / Download** and copied a
256 KiB test file there and back using its MTP backend. The source,
phone-side file, and returned file had SHA-256
`25a4b27d624475194980e78dde490fda53942a54062745209aba52a8db3d15df`.
[Boot and image hashes](../reports/user-android17-261120144438304343.json) ·
[Nautilus round trip](../work/ack-mtp-hardware-v1/nautilus-roundtrip.log) ·
[ADB after switching out](../work/ack-mtp-hardware-v1/usb-adb-after.log)

## Volume buttons

The live EMUI 9 input device `hisi_gpio_key` advertises Volume Up and
Volume Down. Its LYA device tree wires them to GPIO26 lines 5 and 2. The
matching Huawei driver's `hisi_gpio_keyup_work` and `hisi_gpio_keydown_work`
treat low as pressed and use a 15 ms debounce
(source SHA-256 `8e89d276e8cf0ff949092c215c163eca931658599c9500e883429b2e27635b8b`).
The official HarmonyOS 4 `gpio_keys_gpio_isr` path requests both edges
and applies software debounce when the GPIO controller cannot debounce
(source SHA-256 `5a72358cc69e1c285aba5a1336dc9554f2c7bc4369a8eb68b5c48b6f5e2f5c22`).

The unified ACK build uses `gpio-keys` with the same polarity, pull-ups and
debounce. It shares the enabled GPIO26 and pad controller with the touchscreen.
Android's generic key layout maps Linux codes 115 and 114 to Volume Up and
Volume Down.

On 2026-11-20, Android 17 booted with the unified ACK kernel
`3a4a4c23595ed1041545d1f3a08bb6587a71ab55` and the MTP image set.
The running kernel registered both key codes and separate edge-triggered
interrupts on GPIO26. Physical presses emitted down/up pairs, Android showed
the volume panel, and AudioService reported media volume 8 → 9 → 8.
[Guarded boot and image hashes](../reports/user-android17-261120145605857218.json) ·
[Physical key and volume trace](../work/ack-volume-keys-v1/physical-keys.log)
