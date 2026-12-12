# Android 17 setup WebView investigation

On the unified ACK #60 boot, Android 17 reached Google Play services'
`MinuteMaidActivity`, but the embedded account page remained black and the
renderer used approximately one CPU core. WLAN was connected and Android
reported validated Internet. The first kernel- and Android-side battery
readings were real; no BatteryService override was active in this boot.

A one-second `strace` of the 32-bit `CrRendererMain` thread showed a repeating
sequence: `memfd_create`, `ftruncate64`, successful `F_ADD_SEALS` for both
`F_SEAL_GROW` and `F_SEAL_SHRINK`, `readlinkat` on `/proc/self/fd/<fd>`
returning `EPERM`, and an ashmem ioctl on the memfd returning `ENOTTY`. The
latter produced many SELinux audit messages when enforcing. Changing SELinux
to permissive did not resolve the loop: `readlinkat` still returned `EPERM`.
The renderer had active seccomp filters; this is evidence consistent with a
sandbox restriction, not yet an isolated proof of the specific filter.

The current AOSP `libcutils` checks the fd symlink before verifying size seals;
when readlink fails it misidentifies the sealed memfd as ashmem. The proposed
patch in `device/huawei/lya_ack/patches/0001-libcutils-sandboxed-memfd.patch`
uses the seal check when a regular fd's symlink lookup is denied. Other readlink
errors still fail closed; unsealed descriptors remain rejected. A sealed regular
tmpfs file other than a memfd can also pass this fallback if symlink lookup is
blocked, so this is a diagnostic compatibility relaxation, not an exact proof
of memfd identity.

The patched 32-bit library was built and installed in a staged system image
using `scripts/prepare_ack_webview_system.py`. In a clean ACK #60 Android boot
with SELinux permissive, the Google account page rendered successfully without
the WebView sandbox-disabling flag. This validates the combined diagnostic
configuration, not the patch under enforcing SELinux. The optional Google
account step was skipped and Wi-Fi connected successfully on 2.4 GHz.

Setup subsequently entered biometric enrollment and showed only pattern, PIN
and password choices. The running device advertises a fingerprint sensor and
uses AOSP's `fingerprint-virtual` example service, not a Huawei fingerprint
driver. `base_product.mk` includes its virtual APEX. The enrollment activity
therefore enters the biometric-specific lock picker, which does not offer the
ordinary setup picker's "do later" entry. Removing the virtual service and its
advertised capability from the product is a candidate fix, still untested.
The capability file is copied by the inherited `device/phh/treble/base.mk`;
the example service comes from the virtual fingerprint APEX inherited through
`build/make/target/product/base_product.mk`. Both must be addressed together.
On the follow-up test, image `14cb49b453b3e17505b92c7a8d9dfdfb984d5deceb04c196b32fda358b5518be`
omitted the fingerprint feature XML and virtual APEX. The device no longer
advertised fingerprint, the ordinary "Not now" lock choice appeared, and the
wizard reached the actual Launcher home screen. Google account, screen lock,
backup restore and other optional steps were skipped. `user_setup_complete` and
`device_provisioned` were both 1; WLAN was connected and a router ping succeeded.
The diagnostic data was RAM-backed, so completion and WLAN configuration did
not persist after the automatic return to reference Android. Evidence and the
verified reference return are in `reports/ack-setup-no-fingerprint-v1-device.json`.

The WLAN link also dropped during setup; logs show AP deauthentication and
failed roaming. Android automatically reconnected, but this is not a WLAN fix.
An opt-in `disable_roam` comparison was interrupted by the automatic return;
its effectiveness is unknown. Setup logs also contain Bluetooth HCI aborts,
a Google TTS direct-boot crash, and AudioFX null-session crashes. The source
patch for AudioFX guards the uninitialized backend. The ordinary component build
triggered more than 9,000 steps and was stopped due to limited disk space; the
subsequent cached-input package is described below. The phh product patch also removes
the unsupported Bluetooth feature declarations for the next build; that
change has not yet been validated on hardware. Neither change establishes
working Huawei Bluetooth or audio.

In a follow-up on the same unified kernel, reference Android connected on
5180 MHz at approximately -61 dBm. The ACK scan saw the requested 2.4 GHz
AP but did not list its 5 GHz counterpart. Explicitly selecting the latter
failed with vendor code 5251, defined by the Huawei source as an unacknowledged
authentication request; it is not evidence of a password rejection. The
2.4 GHz AP later sent reason 34, `WLAN_REASON_DISASSOC_LOW_ACK`. These facts
point to a radio/link problem but do not identify its cause. A 2.4 GHz retry
did connect, and the wizard again reached the launcher; at that moment RSSI
was -85 dBm and a router ping took approximately 1.35 seconds. AudioFX was
disabled for this volatile test user after its crash; its patch still needs a
device check. See `reports/ack-setup-wifi-5g-v1-device.json`.

On the same unified kernel in boot `8dbd1b12-494a-4ad7-aec3-7b725acb517c`,
the WLAN remained associated at approximately -101 to -103 dBm. A short live
comparison used the Huawei vendor roaming command, with the driver confirming
`hmac_roam_enable::SET[0] OK`. Three router pings before the change averaged
490 ms; immediately after disabling roaming they averaged 925 ms, with signal
around -100 dBm. Roaming was then re-enabled and the driver confirmed `SET[1]
OK`. This brief, noisy sample does not establish a causal effect, but it gives
no reason to use disabling roaming as an immediate workaround. Android reported
the network as not usable despite association; the radio/link problem remains.

The associated-station RSSI follows a different path from the previously fixed
scan-result trailer: `hmac_proc_query_response_event()` copies `c_signal` from
the firmware station-info response. Both the EMUI 9 HI1103 definition and the
newer HarmonyOS host definition put `query_event` first and signed `c_signal`
second, before the differing 16-bit field. Thus the scan-trailer offset issue
alone does not explain the station RSSI of roughly -103 dBm. This is a source
layout comparison, not a capture proving the firmware payload or calibration
correct; high router-ping latency and the access point's low-ACK disconnect
also require investigation.

A later live scan comparison in the same boot was inconclusive: the scan cache
entry for the associated AP was already over 600 seconds old, and the new
single-channel scan was refused by the driver's station state machine with
`hmac_fsm_call_func_sta fail[30801]` and `vap state is=1` (the Huawei source
names state 1 `MAC_VAP_STATE_UP`). The driver also logged
repeated scan timeouts approximately 9.8 seconds apart before the manual scan.
The apparently matching -103 dBm cached scan value must therefore not be treated
as an independent fresh measurement. Some PCIe shared-memory link checks
recovered in the same period; correlation does not establish causation.

A second manual scan immediately after disabling roaming also returned the old
cache entry. Logs identified `hmac_scan_check_is_dispatch_scan_req` as rejecting
the request and reported a scan already running. In the source, state UP is
allowed to enter the scan handler, so the `vap state is=1` exception message
alone should not be interpreted as an unsupported state. Roaming was restored;
this short attempt does not prove why the earlier scan failed to complete.

After disabling roaming again and allowing the existing scan timeout to expire,
one manual 2437 MHz scan reached firmware completion with status 0 in 28 ms.
It reported zero BSS results during its 20 ms channel dwell, so the old cache
entry still could not provide a fresh AP measurement. This shows that the scan
completion path can work in this boot after the timeout; it does not establish
why background scans timed out or whether roaming caused those timeouts. The
normal roaming setting was restored and confirmed by the driver.

A further passive request after allowing the previous timeout to expire
completed and returned the associated AP as a newly reported kernel BSS at
-103 dBm. The driver's BSS-expiry path can retain the connected AP and replace
its RSSI with the associated-station value before reporting it again; therefore
fresh kernel-cache age alone does not prove a fresh, independent RF reading.
The driver logged a 20 ms dwell even for this passive request. Roaming was
restored after the comparison. The result does not establish the physical RSSI
or the cause of the degraded link.

In the same ACK boot, the mounted `/vendor/etc/cfg_laya_lx9_vb.ini` SHA-256
matched the independently captured EMUI reference INI
(`92959deb1e021bfcf5af2784a1eae03aa4dde4e40d420b87e3b12f3898da2de1`).
This rules out an altered staged file at that pathname; it does not by itself
prove which configuration the driver loaded, whether all NVE records were
accepted, or whether calibration succeeded.

The maintained HI1103 customization-ID translation was also compared with the
EMUI 9 HI1103 source enum: all 41 legacy IDs, including calibration and thermal
IDs, map to their corresponding old numeric values. This checks enum mapping
only. It does not validate the serialized payload layouts, the runtime values,
or whether the archived source exactly matches the firmware binary.

The DTS calibration payload has a separate, concrete source-layout difference:
EMUI 9 HI1103 defines five DPD words per RF chain, while the HarmonyOS host
defines seven. Both source trees use configuration ID 608; the newer WAL/HMAC
path forwards its supplied length and bytes. A previous V60 log reported the
host sending this configuration, but that is not firmware acceptance evidence.
The first five DPD keys have matching names and order for each chain in the two
Huawei sources. The maintained staging script now serializes those five words
per chain, followed by the old-layout dynamic-calibration and band fields.
This is a proposed compatibility correction based on the source comparison;
the exact installed firmware ABI and whether this caused the link problem remain
unproven. A host layout/copy check and temporary source regeneration passed;
the changed HI1103 driver object also compiled successfully in the ACK tree.
At that point, a full kernel build still required a fresh battery capture.

The `legacy-dts-cali-v1` unified image was subsequently built with a fresh
reference battery capture and the calibration rechecked before flashing. The
test kernel and reference recovery images were read back; the reference kernel
was restored before Android handoff. Android reached the actual launcher with
setup complete and the requested WLAN associated. Initially the connection
reported -77 dBm and three successful router pings. By the home screen it had
fallen to -97 dBm and Android marked it unusable, although three router pings
still succeeded with variable latency. This single trial does not establish a
WLAN fix. The driver also logged missing dynamic-calibration entries;
the same messages are present in the earlier V60 log.
The setting was enforcing when checked at the home screen and was then changed
to permissive as requested. Test data remains volatile. Evidence:
`reports/ack-wifi-legacy-dts-cali-v1-device.json`.

In a later short check of that boot, Android still assigned the associated WLAN
a score of 5 and `isUsable=false` at approximately -93 dBm, while three router
pings succeeded in 2.1–3.0 ms and two Internet IP pings in 7.4–9.6 ms. Android
also reported the network validated. These observations show that traffic was
possible at that moment; they do not establish sustained connectivity or that
the reported RSSI is wrong.

An `iw station dump` exposed an independent driver bug: the Huawei dump stub
returned success for every index without filling a station, yielding an
unbounded stream of empty zero-address entries. The maintained staging script
now enumerates the connected access point once for an UP station interface,
using the existing `get_station` path, and returns `-ENOENT` for further
indices or when disconnected. Source regeneration and ACK WLAN-driver
compilation passed; this correction has not yet been built into a full image or
tested on the phone and does not address the low RSSI or provide AP-mode dumps.

The targeted `iw station get` on the same boot reported -91 dBm, an impossible
0 dBm beacon average, and an unknown receive bitrate. In the EMUI 9 HI1103
station-response rate structure, the bytes interpreted by the newer host as
beacon RSSI and RX bitrate are reserved; the initial station `c_signal` field
is separate. The maintained port no longer marks those two unsupported fields
as valid in nl80211. This avoids misleading clients but does not change the
reported station RSSI or fix the WLAN connection. The source staging audit and
WLAN driver compilation passed; a new image and device check remain pending.

For NVE IDs 386, 387 and 396–401, the preserved reference ioctl snapshot
contains successful 104-byte reads, but each value begins with a NUL byte.
The V60 driver log separately confirms successful `read_conf_from_nvram`
calls for these IDs. The later `NVRAM get fail` message is shared by two
branches: a failed read or a missing parameter name; the latter follows when
the parser searches these empty C strings. Bytes after that initial NUL are not
valid evidence of usable calibration and must not be promoted into radio
settings. This does not establish whether the reference firmware expects those
entries or whether their absence causes the WLAN degradation.

The AudioFX source patch was subsequently compiled and packaged using the
existing product's cached Soong inputs and targeted build recipes, without a
full dependency rebuild. The APK has the same platform signing certificate as
the system APK, and its `classes.dex` differs from the original. The resulting
APK SHA-256 is `2018f567400da2f7fb18cb4e489c4e1e9d9276113647b6ed5811b10444e132b6`.
In boot `5eca076f-03ac-4772-bf23-baea2d4ff884` an initial update session
remained pending; after it was abandoned, a retry with ADB install verification
temporarily disabled returned `INSTALL_FAILED_INVALID_APK`, because AudioFX is
a persistent system app and Android does not allow updating it that way. The
package remains disabled in the volatile test user. The 1 GiB RAM data volume
also showed a low-storage notification. `scripts/prepare_ack_audiofx_system.py`
now stages the signed APK into the system image and removes the stale odex and
vdex. On ACK boot `8dbd1b12-494a-4ad7-aec3-7b725acb517c` the running system
reported the expected APK hash. The effect backend still failed to initialize,
but explicit open and close audio-session requests caused no AudioFX fatal
exception. This checks the previously failing path, not sound output or effect
functionality. Cached-input packaging is a diagnostic shortcut, not a clean
product build. Evidence: `reports/ack-setup-audiofx-v1-device.json`.

The later `legacy-dts-cali-v1` boot additionally recorded repeated aborts in
`android.hardware.audio.effect.service-aidl.example` with `create
EventFlagGroup failed`. The AOSP `EffectContext` creates the event flag from
its status FMQ and aborts when that creation fails. This is distinct from the
fixed AudioFX null-session crash; the available crash record does not establish
why the FMQ/event flag failed. It remains unresolved and no audio output has
been demonstrated.

In that same boot, after switching to permissive, one explicit AudioFX
open/close broadcast produced audit denials for audio HAL and audioserver
access to `memfd:MessageQueue` with `permissive=1`; no new
`EventFlagGroup` abort appeared in the captured crash buffer. AudioFlinger
still returned an error while creating an effect, so this does not demonstrate
working effects or prove that SELinux caused the earlier abort. The denials
identify a policy interaction to investigate before returning to enforcing.

In the same boot, `media.audio_policy` was registered but its dump showed a
null `AudioPolicyManager`. Restarting `audioserver` once after switching to
permissive produced a non-null manager and primary output handle 13. This is a
runtime recovery of framework initialization, not evidence of usable physical
audio or proof of the original failure's cause. A subsequent test broadcast
used an artificial session ID and returned `-22`; that result cannot establish
whether effects work for a real playback session. The boot-time initialization
and hardware audio path remain unresolved.

The maintained authenticated bring-up profile now switches SELinux to
permissive and verifies the result immediately after its boot/build identity
checks. It runs after Android ADB appears, so it does not guarantee that the
earliest services started permissive, and it does not automatically restart
audioserver. This profile change has not yet been exercised in a fresh boot.

The unified diagnostic-kernel build now also includes
`androidboot.selinux=permissive` in its forced command line. AOSP init reads
this argument when permissive mode is enabled for a debuggable build; the
running test product reports `userdebug`. The staging configuration check and
WLAN-driver build succeeded. No complete image with this boot argument has
yet been tested, so early permissive operation and its effect on audio startup
remain unverified.

The system-image build now checks that the libcutils, phh feature and AudioFX
setup patches are present in their Android source checkouts before starting.
The check does not apply patches or reset existing changes, and its success is
not evidence that an image has been built or booted.

In that same boot, Bluetooth manager reported seven HCI crashes and still had
`bluetooth_on=1`, despite the adapter being OFF. The explicit Android shell
command `cmd bluetooth_manager disable` succeeded and changed that setting to
0 in the volatile test user. This avoids a requested automatic restart in this
test session; it does not implement Bluetooth or prove the next boot is fixed.
The product source already stops advertising Bluetooth, but that change has
not been boot-tested. The recorded Google TTS exception occurred during
`StartupAfterPackageReplaced` because credential-protected data was accessed
during direct boot; its proprietary code remains uncorrected.

The official HarmonyOS HI1103 source has an unrelated misleading diagnostic:
`hwifi_config_init_iq_lpf_nvram_param` substitutes a default when the optional
INI lookup fails, but adds the failed lookup status to the following `memcpy_s`
result. Consequently the message saying the copy failed can be emitted even
when that copy succeeds. The source staging script now checks the copy result
independently. This change has not been built or tested and does not establish
the cause of the WLAN link failures or validate the fallback calibration data.

A temporary `webview --disable-seccomp-filter-sandbox` command line was written
inside volatile data, and the Google Play services process was stopped to reload
it. Setup returned to its update/account loader; a subsequent stalled screen and
UI command made this attempt inconclusive. SELinux was temporarily set to
permissive for diagnosis; it is not a demonstrated fix. The reference image and
recovery hashes had been restored before Android was started.

The `station-permissive-v1` kernel was started twice with
`androidboot.selinux=permissive` but returned to reference before Android ADB.
The same staged system/vendor and current combined WLAN/battery/GPU sources were
then started using `late-permissive-v1` without that boot argument: Android 17
ADB appeared in enforcing mode and the verified bring-up profile switched it
to permissive. This comparison implicates the early boot configuration but
is not a root-cause proof. The unified build therefore defaults to omitting the
boot argument; `LYA_WIFI_ANDROID_PERMISSIVE=1` remains an explicit diagnostic
option. The profile still requests permissive after authenticated handoff.
In this boot WLAN associated with the reference network. Android reported VALIDATED and usable,
and `iw station dump` returned exactly one station and terminated successfully.
The previously observed declining RSSI remains unresolved. AudioPolicyManager
was null until audioserver was restarted in permissive mode; after restart it
was non-null. This is not evidence of physical audio support.

On `late-permissive-v1`, setup subsequently stalled. A SurfaceFlinger native
stack and a read-only inspection of its blocked `ppoll` FD identify a pending
`drm_sched/pan_js` fence. Exported reservation snapshots also show pending
`lya-dss/lya-scanout` and Panfrost fences on several shared DMA buffers; this
coexistence alone does not establish their precise dependency chain. The DSS
log contained `direct diagnostic update failed: -110`, but did not distinguish
the four timeout sites. The maintained DSS source now logs the failing phase,
sequence counters, current scanout address and LDI state while retaining all
existing fail-closed buffer lifetime semantics. The arm64 driver object
compiled; the added diagnostic has not yet run on the device. Never signal the
retained read fences merely to unblock the UI without proving DMA has stopped.

For the current setup image, `pm list features` advertised both Bluetooth
features, and BluetoothManager tried to enable the unsupported adapter on boot.
The same Android boot contained `/dev/hwbt` from the Huawei BFG driver but no
`/dev/ttyAMA*` devices and no Bluetooth HCI service; `/dev/hwbt` alone does
not establish a usable controller. `cmd bluetooth_manager disable` stopped the
request in this volatile session. AOSP SystemServer gates BluetoothService on
`FEATURE_BLUETOOTH`. `scripts/prepare_ack_no_bluetooth_system.py` now applies
the already-maintained product feature exclusion to the verified AudioFX system
image by removing its two Bluetooth feature declarations. The new image passed
an ext4 readback and read-only fsck, but has not been boot-tested. This avoids
advertising unsupported hardware; it is not a Bluetooth driver or HCI fix.

The no-Bluetooth v1 image did not fix the crash on device: `pm list features`
still included classic Bluetooth. The remaining declaration came from
`/vendor/etc/permissions/handheld_core_hardware.xml` (AOSP
`full_base_telephony.mk`); BLE was absent. AOSP SystemConfig collects
`unavailable-feature` entries and removes them after reading its configuration.
The product now installs an explicit system permissions XML marking both
Bluetooth features unavailable. The v2 diagnostic image includes that XML with
the existing permissions label, and its ext4 readback/fsck passed. It has not
been booted. Bluetooth remains disabled in the v1 test session and actual HCI
support is still missing.

V2 was booted on the combined ACK kernel. Neither Bluetooth nor BLE appeared
in `pm list features`, `bluetooth_manager` was absent from the service list,
and no Bluetooth HCI abort was found in the initial crash buffer. This proves
only the feature-exclusion mitigation, not Bluetooth hardware support. WLAN
associated and was initially usable, but later fell to a reported -103 dBm,
with two router RTTs of approximately 899 and 1620 ms; setup remained at phone
preparation at that observation. Google TTS still had its direct-boot crash.
Evidence: `reports/ack-no-bluetooth-v2-device.json`.
