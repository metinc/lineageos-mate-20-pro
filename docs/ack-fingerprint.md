# Mate 20 Pro fingerprint bring-up

Rooted EMUI 9.1 identifies this handset's optical sensor as `GOODIX1204--NN`
and its panel as BOE R66451 at 1440 × 3120. The stock fingerprint HAL uses
`/dev/fingerprint`, `/dev/fingerprinthub_ud` and the Huawei TrustedCore client.
It registers Android Fingerprint HIDL 2.1 and the Huawei extension. The
working image also registers hardware Gatekeeper 1.0. The reference kernel
holds LDO34 at 3.30 V, enables the load switch with GPIO53, and receives a
rising-edge interrupt on GPIO226. Firmware owns SPI2, chip select and reset.
This handset has the Goodix fingerprint sensor and a separate Synaptics
touch controller.

| Reference | File and SHA-256 |
| --- | --- |
| HarmonyOS 4 | `drivers/huawei_platform/sensor/fingerprint/fingerprint.c` · `d7c2d52f6f9d78427d8a57a1dfa6fec6d43820c4851b29e9cba619da9538ff2e` |
| EMUI 9 | Same path · `00f4c5f7aa721c1f67ec29e7f6ea8d401e6c3321480cf59a1b0e8849ce1fbacb` |
| HarmonyOS 4 | `drivers/devkit/lcdkit/lcdkit3.0/kernel/hisi/src/panel/boe_r66451.c` · `a98811a55d5b92dbbe18ed51c02e0debabe64b172788820c6916be043f984d34` |
| EMUI 9 | Same path · `535529a79e3b76124bdb0684f21e9488f69755382a095bb12ef87ae47f622660` |
| HarmonyOS 4 | `drivers/video/fbdev/hisi/dss/hisi_fb_vsync.c` · `1d1795b444a477e9e2deb4c3f0c256cfd001f4592edd81a1281eebb5ac9016df` |
| EMUI 9 | Same path · `3dc3b10c8e33c478963716fe5ba57515bec131f5f085f8b35c76982152a727e4` |
| HarmonyOS 4 | `drivers/huawei_platform/inputhub/default/contexthub_boot.c` · `b6ee1c4734fd506eeeff77b73c787638f5d224d510c1eb3bc4c074fc880f57df` |
| EMUI 9 | Same path · `8b4be7d4c6447397d645967279bb34a6163a682ad865d9efa4899878fd4c9238` |

Both fingerprint sources use timing scheme 2, with 10 ms for sensor power
to settle, and report the interrupt through the pollable `irq` attribute.
ACK uses the verified secure SPMI path for LDO34, verifies programmed bits,
and leaves SPI2 with the installed firmware. It enables the AP interrupt
when requested by userspace. Kirin 980 GPIO bank 28 enables its clock through
`SCPEREN0[25]` and reports status through `SCPERSTAT1[7]`.
HarmonyOS adds local-HBM ioctls and uses
panel-version and brightness-dependent BOE commands. The EMUI 12 fingerprint
HAL also opens the sensor-hub channel. Use the installed firmware and its
matched signed Goodix trusted application for verification.

## Diagnostic kernel

```sh
LYA_FINGERPRINT=1 python3 scripts/start_android17.py \
  --mtp-system work/ack-nfc-profile-v3/manifest.json
```

This boots the opt-in GPIO, regulator and interrupt driver with the existing
matched Android 17 images and guarded return. The fingerprint framework
feature is disabled in this profile.

Android 17 reached boot completion on `8eac9169-4da5-4f89-a581-c6b57b239b66`
with build `d272d96516d46c4d6efdea37da2ede2adce55373`. LDO34 and the load
switch passed probe readback, GPIO bank 28 bound to PL061, and
`/dev/fingerprint` appeared.
The AArch64 probe read idle IRQ level 0 and enabled and disabled the
interrupt twice each. The kernel listed GPIO bank 28 line 2 as an edge
interrupt for fingerprint. Sensor-generated IRQs and optical capture remain
unverified. The launcher restored and read back both reference partitions
before handing off to Android. The return boot
`a3d7efa2-1dd9-4e96-a6ba-959d923e68c4` confirmed rooted EMUI, both partition
hashes, live battery telemetry and the stock Goodix identification.

## BOE optical illumination

The BOE revision query uses DCS `0xcf` over the active DSI host. Both Huawei
LCD Kit adapters interpret the start byte in the command as a one-based
index. On Android 17 boot `f6f79f21-9d89-48ce-9b12-87bd4d594962`, build
`fb99d4272d34bf18aa844a8456b798d8dedc0a9e`, the response matched **VN2** and
normal brightness readback stayed at 1003.

The HBM driver uses the revision and applied brightness to select a paired
entry and exit sequence. All nine command streams match the live EMUI 9
board tree (decompiled SHA-256
`984543281871e4680e508f69f0b49a0e917105147f9fad37b78b94af0368d49e`).
HarmonyOS 4 `bl_high_level_process` and `bl_low_level_process` use the same
brightness bands as EMUI 9, including the separate VN2 third-band exit.
ACK retains normal backlight requests during a pulse and restores the
latest target after exit. The root-only `fingerprint_hbm` attribute is
available with the opt-in driver. Each enable schedules an exit after
1.2 seconds. Cancellation and panel shutdown also run the exit sequence.

On boot `3e8b2d5a-1d71-4adb-87f7-1dc0b396d9a1` with build
`8d547477488361eb4188565a8eb23e9d2ba8b9f4`, the DSI host consumed the VN2
entry and exit commands. The driver cleared HBM on explicit cancel and on
timeout with brightness readback at 1003. It deferred a request for 1083
until HBM exited, and a zero-brightness request ended HBM. Optical intensity
and the sensor's response to illumination remain unmeasured.
Rooted EMUI return `1117e3d8-afa2-4a08-8f60-a88aff3b956e` verified both
recovery partition hashes and live battery telemetry.

EMUI 9 and HarmonyOS 4 both call `ud_fp_on_hbm_completed()` after two
display sync interrupts in `hisifb_masklayer_backlight_notify_handler`.
ACK arms the readiness latch only after the HBM command sequence succeeds,
counts two new hardware TE interrupts, and clears readiness on exit.
`/dev/fingerprint` implements Huawei's HBM check and reset ioctls
(`_IO('f', 8)` and `_IO('f', 9)`). The wait uses the installed EMUI 9
550 ms timeout and consumes each success once. The newer HarmonyOS 4
driver waits 50 ms and leaves its result latched until reset.

On Android 17 boot `87a9ce5e-dd09-4abb-b663-bf69ded49f6a`, build
`dc9ac45105290e20c4a96baf06bf798214ee3445`, the readiness ioctl succeeded
17.1 ms after the HBM write returned. A second check, an idle check and a
check immediately following cancellation all timed out. A second enable
while the first was active returned `EBUSY`. The rooted EMUI return
`51659921-9100-452e-b3d7-0ec78237f6c8` verified both recovery partition
hashes and live battery telemetry.

On Android 17 the legacy framework adapter dispatches finger-down and
finger-up only to a HIDL service implementing the Android 2.3 extension.
Huawei's installed 2.1 service opens its sensor-hub path. Both the matching
EMUI 9 HAL and the archived EMUI 12 HAL read a 12-byte hub record and call
TrustedCore for sensor-hub data. The public Huawei route carries a 64-bit
timestamp and a 32-bit event. Android 17 pointer delivery must account for
both paths.
The stock device tree selects the always-on HiIPCV230 controller at
`0xfff22000`, with routes 200 and 201 mapped to channels 0 and 1. Rooted
EMUI boot `84f3fe7c-139e-496f-a1cd-ad2cb27919d1` confirmed both routes and
interrupt activity on GIC hardware IRQs 205 and 204 respectively. Its Goodix
Baikal node selects SPI2, sensor ID `0x1204` and sensor-hub file ID `0x58`.

The ACK mailbox provider uses the stock channel assignments and 20 MHz
APB clock. It uses polled TX acknowledgements and the dedicated RX IRQ via
Linux's mailbox API. The controller probe reads channel modes before it
registers the provider.
On Android 17 boot `28fec9d8-33d4-447d-80dd-81e234711139`, build
`411891d1644ff170a98f5ff724b9efa85276f339`, the provider bound at
`fff22000.mailbox`. TX and RX both read idle mode `0x10` and the RX route
resolved to Linux IRQ 14. The same boot passed the stock HAL linker check.
The rooted EMUI return `21452dd3-8ef1-41be-b159-76a57edaa480` verified both
reference partition hashes and live battery telemetry.

EMUI 9 and HarmonyOS 4 `contexthub_boot.c` both prepare a shared DDR
configuration and timestamp before sending `STARTUP_IOM3_CMD`. The EMUI 9
Kirin 980 map locates that configuration at `0x119bf000`. Its AArch64
layout places `log_level` at byte 224 and the AP timestamp pair at byte
256. The EMUI 9 counter uses `0xfff08000` offsets `0x1008` and `0x100c`,
which also serve the ACK modem timer slice. Both references distinguish
minimum-system and full-MCU ready events before completing sensor setup.
ACK's `119bf000.sensorhub-boot/start` control initializes that layout once
per diagnostic boot using the verified battery calibration. It sends the
startup word with automatic mailbox acknowledgement, then uses manual
acknowledgement for the Goodix file list and terminator.
Boot `9badd320-bf7c-4590-bc5c-8d5116ef1a6b`, build
`c4492584b04fd2248d3528093bcf35d993e0533e`, received the firmware's
minimum-system ready message on GIC IRQ 204. Its header confirmed system
tag `0x89`, packet sequence 1 and protocol version 16.
Android 17 boot `41432f06-7200-44d5-9528-4b074668dbeb`, build
`cf14de2b2d378758a20647df963920879ec33684`, accepted minimum-system ready,
received successful replies to the Goodix `0x58` list and terminator, and
then received full-MCU ready. The exchange took under 3 ms after the
startup mailbox acknowledgement. Per-sensor configuration and event
delivery still need integration. The EMUI 9 `fingerprint_platform_data`
record is 28 bytes on AArch64. ACK sends it with the 4-byte configuration
subcommand and 8-byte header, using the stock `0xff` continuation frame.
The configuration comes from the Baikal node and the EMUI 9 driver
defaults, including its 50 ms poll interval.
The rooted EMUI return `b7f91eb6-e62f-403f-a0fd-27da2d638179` verified both
reference partition hashes and live battery telemetry.

EMUI 9 and HarmonyOS 4 use `send_parameter_to_mcu()` for the same Goodix
record. Android 17 boot `00139707-0e91-4dc8-b4bf-b3bdd5bfe12c`, build
`e6b0fa04de97855d6ac0b172aadb250d927503c0`, reached full-MCU ready and
received firmware error `1` for the fragmented Goodix configuration. The
stock EMUI 9 detection sequence pulses GPIO238, prepares SPI2 and checks
for `04 0a` at register `0xf1` before providing the Goodix file list.
On boot `68a79164-ae58-463a-8a80-1f4c2d8e07fd`, build
`d7b2af2e82aa99bc33608350c41040c1742f2c06`, firmware acknowledged the SPI
transactions but returned two zero bytes before ACK had the reset pulse.
The reset is GPIO bank 29 line 6, with its clock on `SCPEREN4[16]` and
readback on `SCPERSTAT4[16]`.
With the reset pulse in place, boot `38cff902-fa3b-4ddd-b8d4-a11701b3a234`,
build `ec0b31f2ff9ecec97c0dda058758f11ef5297987`, read `04 0a` over SPI2
and reached full-MCU ready. The firmware still returned error `1` for the
Goodix configuration (`0x39/0x07`, response `0x39/0x08`). Stock also lists
the Synaptics touch-hub file `0x6c`, which shares hub GPIO 1005 with
Goodix. The installed kernel's sensor table confirms tag `0x39` and a
28-byte record. Its mailbox sender uses 32-byte frames with the same
continuation header as ACK. The stock `adapt_file_id` list includes both
the conventional fingerprint application `0x0f` and the under-display
application `0x1c`. File `0x58` supplies the Baikal driver, and `0x6b` and
`0x6c` supply the touch-hub application and Synaptics driver.
The rooted EMUI return `5c59b378-1f9a-4a8b-b46e-95829e52cf57` verified both
reference partition hashes and live battery telemetry.

The four-file trial on boot `d8f09a52-e604-4817-8fc7-ad29abc34a77`, build
`ccc9b37b0165c67976405a8c630a7508ffb86485`, still returned error `1` with
`0x0f`, `0x58`, `0x6b` and `0x6c`. The archived stock sensor-hub image
contains a separate `app_fingerprintUD_fingerprint_ud` module. With
`0x1c` added, boot `e24b4cd7-d1d4-4719-957a-4d1ed887a732`, build
`4da96dc00851b6ab986d7ad09f0c1fd3d8a7353d`, read `04 0a`, reached full MCU
readiness and received a successful Goodix configuration response.
The rooted EMUI return `e367c1be-42a0-4814-9449-2c9f25bf98c4` verified both
reference partition hashes and live battery telemetry.

### Fingerprint hub device

ACK registers `/dev/fingerprinthub_ud` after the firmware accepts the
Goodix and Synaptics configurations. EMUI 9 and HarmonyOS 4 `fingerprint_ud_channel.c`
use the same two client types and the same open, close and configuration
subcommands. The ioctl encodings name a `short` but the stock driver
reads a 32-bit type. The handle accepts stock writes of up to seven bytes
and delivers 12-byte records with AP boot time and the 32-bit event code.
Cancellation clears queued events and wakes readers with stock event `0`.

On Android 17 boot `9393e34a-5cfd-4a7a-a5d2-3506e86ed99a`, build
`b5712c610c2e7d53f6dc0d1da84f21f672be6e7d`, the hub accepted both client
types. The stock finger-up query returned firmware event `9` and a local
cancellation returned `0`. The final stop timed out. Rooted EMUI return
`6c4cbc6c-ba57-486d-b251-b3336ed8072b` verified both reference partition
hashes and live battery telemetry.

Boot `dabe5301-4b14-4ec2-9994-c74e73be6a2d`, build
`76a1af965c0a2284f78ea9d688d9d4ddca8e1656`, reproduced the stop failure before
any finger-up query. The app-close request received a transport
acknowledgment but no firmware response. The subsequent generic disable
command also timed out at the mailbox. The driver stops submitting messages
after a transport failure to avoid overwriting a queued frame.

Both firmware lifecycle handlers call the touch-hub application. ACK now
sends the 80-byte EMUI 9 `tp_ud_platform_data` request after Goodix
configuration, using the stock Synaptics I3C0 address `0x70` and GPIOs.
The AArch64 packet matched the stock layout byte for byte. On boot
`03d7144c-a1f6-40ba-a938-6ce1771c80d8`, build
`9504dc521967dce6bb191e3d8af19923ab5b1159`, the firmware accepted the
touch configuration and the probe passed open, idle stop, restart,
the real finger-up query, cancellation, final stop and reopen.
Rooted EMUI return `5d8cde35-f5f0-42b9-af28-f298c62695ba` verified both
reference partition hashes and reported 97% battery at 33 °C.

## Isolated TrustedCore trial

```sh
LYA_FINGERPRINT=1 python3 scripts/start_android17.py \
  --dual-sim --no-framework-speaker --trustedcore-only 90
```

This reuses the staged radio image set because its kernel contains
TrustedCore and its vendor provides the legacy runtime. The launcher
verifies the existing stock service bundle and starts its agents with a
fresh temporary secure-storage loop. `STOCK_TRUSTEDCORE_READY` marks the
start of the diagnostic window. The modem stays off, and the launcher
stops the guest and restores the temporary service-manager changes when
the window ends.

On combined Android 17 boot `dfc28a61-8e46-4c2f-88ad-1f707ca3ce82`, build
`35c85e94580707b5a010a16de8b61420cf43746b`, both device nodes appeared and
TrustedCore accepted the three stock policy uploads. The separate modem
firmware invocation returned `EIO`. Subsequent policy uploads on that boot
failed to allocate TrustedCore mailbox memory. Use a fresh TrustedCore-only
trial for the fingerprint client.

Isolated boot `2a7790b8-c15b-4131-b8ad-0b21f6b99f74`, build
`7b9ff3fd38f5f63f7e4d65d0a3a3b0f2d055fd82`, accepted all three policies
with `/dev/fingerprint` and `/dev/tc_ns_client` present and the modem off.
The live HIDL libteec service and `teecd` ran with temporary ext4 secure
storage. This exercise used only the existing TrustedCore service bundle.
At the end of the window, the launcher removed the guest and restored the
service-manager configuration. Rooted EMUI return
`e3f166e4-0b48-4223-9848-a97dffa0b7c7` confirmed both reference partition
hashes and reported 99% battery at 35 °C.

## Stock runtime from the archive

The read-only `Mate20Pro-Backup-2026-11-06-USB-Repaired` `vendor.img`
matches the previously verified EMUI 9 vendor readback, SHA-256
`f2d16c790f2e2d300847300b6f02893e1acdf7559efc5aeeda427d81cc976a43`.
`scripts/prepare_ack_fingerprint_stock.py` takes the raw vendor image,
`stock_system_9.1.0.358.img` expanded with `simg2img`, and the verified
TrustedCore service bundle. It prepares 21 private files under `work/`,
including both AArch64 HALs, the sensor-info application, two Baikal
Goodix application candidates and the matched VNDK 28 libraries.
Their ELF dependencies close against the
existing TrustedCore guest runtime and Bionic. The offline reader matched
the stock SELinux policy and two libraries with independent readback hashes.
The Gatekeeper module opens TrustedCore UUID
`0b0b0b0b-0b0b-0b0b-0b0b-0b0b0b0b0b0b`.

```sh
python3 scripts/start_android17.py --dual-sim --no-framework-speaker \
  --trustedcore-only 1 --fingerprint-link-check work/ack-fingerprint/archive-stock-runtime
```

On Android 17 boot `0148dcd9-9f4e-450e-bc33-3b982d16dab5`, build
`0cf586fe8e964f112bf42a0bc0b54f883250e861`, Bionic resolved relocations for
the two stock services, the Goodix module and both Gatekeeper modules in
the temporary TrustedCore guest. This check used `linker64 --list`, which
exits before constructors. The signed applications were held on the host
and no credentials or biometric templates were requested.
The guest was removed before returning to rooted EMUI. Both reference
partition hashes matched, with 100% battery at 32 °C.

An isolated execution probe on boot `9bc9e3fe-b96e-495d-9ac7-8bf8e2e4254b`,
build `b3a2b1231c501f9dfc255bda88e07711ef9872c3`, used stock UID 1000 and
the fingerprint SELinux domain. The HAL selected the optical module and
opened both device nodes. It requested the stock sensor-info application
`fd1bbfb2-9a62-4b27-8fdb-a503529076af.sec`. The verified archive copy reached
the load ioctl, where the HarmonyOS driver read its legacy UUID as a
file type and returned `EINVAL`. Both versions use the same ioctl number
and structure size. EMUI places the UUID and size at offsets 0 and 16,
and HarmonyOS places them at offsets 4 and 20. The legacy fallback
`NEED_LOAD_APP` ioctl also failed. No secure session opened.
Rooted EMUI return `3143caea-97f8-4b49-8e24-f8c22043eb68` verified the
reference partition hashes and reported 97% battery at 34 °C.

ACK translates the sensor-info request into the existing signed TA loader.
Build `8384a58bc3f197f2e6ed8f78335e2877272ee9f0` reached TrustedCore, which
returned success for global command `0x4` with a context ID. ACK now accepts
that output field for a successful global load with no input context.
The mailbox fixture verifies this reply. On boot
`febcea45-e843-4d4a-a761-afc27972df3a`, build
`b6344430b9079562d5a76e44a959ffd2f16108a7`, the HAL advanced to
`TEEC_OpenSession`. ACK rejected the separate 160-byte EMUI session ioctl
`0x40a07401`. It still needs the EMUI session context and token ABI.
Rooted EMUI return `83790119-5b36-42b5-87d2-8bb6253d3bc7` verified both
partition hashes and reported 97% battery at 34 °C.

The EMUI session context has an implicit 24-byte userspace token and a
different caller PID offset. ACK now translates the 160-byte open, close and
command requests into the normal session path and copies back the EMUI
layout. The AArch64 layout check matched all three stock ioctl numbers.
On boot `4f79e9af-dd94-4be0-aac2-62d453e7315e`, build
`3c3ea3f6ce3d08d7e7905a92789d0d36345e6c33`, the session reached the
installed TrustedCore, which returned `TEEC_ERROR_CA_AUTH_FAIL`. The
stock kernel sends a single encrypted executable digest. The port had
sent a library digest followed by the executable digest.
Rooted EMUI return `d340edbd-3269-4319-bfca-7ee476dd2cef` verified both
partition hashes and reported 97% battery at 34 °C.

With the stock digest format, the HAL opened its authenticated sensor-info
session on boot `9e8de75d-6d67-4c56-af7c-840091d1adbe`, build
`543600c9aed323388d8781a0d8d00f19c3b8dc7c`. TrustedCore returned success
for the first sensor-ID command. ACK rejected the reply because its
operation address differed from the original mailbox allocation, so the
HAL never received the result.
Rooted EMUI return `63e5f489-bcca-4f26-881b-2593d4b10001` verified both
partition hashes and reported 96% battery at 35 °C.

ACK retains the original operation address for successful authenticated
trusted-app replies. The mailbox regression test exercises that reply path.
On boot `18297e69-110e-461d-bf43-e40bb209ca45`, build
`7eeb3338be55ecb5a3592131b6d7b61d33b6a5df`, the stock HAL read sensor ID
`0x1204`, selected the 118 × 122 Goodix sensor and requested
`fpkit_goodix_baikal_ud_ta.sec`. That second signed application requires the
same legacy load request translation for UUID
`a423e43d-abfd-441f-b89d-39e39f3d7f65`. Rooted EMUI return
`b7e66b9f-03a9-45e2-9b5a-7eada68ed316` verified both partition hashes
and reported 96% battery at 35 °C.

With both legacy application UUIDs supported, boot
`1c0ed13c-3c4b-4cd1-93b3-733ac531f017`, build
`71929a8271c077ea66503ef426a7fd5cfa34e347`, loaded the signed Baikal
application and opened its authenticated session. The HAL selected secure
file storage. The installed firmware freed the original queue slot for a
storage-agent reply. ACK now submits that reply in a fresh slot while
retaining the original command index, as stock EMUI does. On boot
`5aacfe51-d335-4963-b121-95c44333c72e`, build
`e3bfca38eef83ba0a5c484cdbdbc0aeba18757d1`, the HAL completed initialization,
opened the Goodix module and loaded its database in temporary secure storage.
The later panel-info command `0x62` returned `0xffff0000` from the trusted
application with a changed operation address. ACK now retains the original
mailbox operation address for this terminal error, which carries no output.
Rooted EMUI return `e929cef5-9d78-436a-89a1-85c0600542ed` verified both
reference partition hashes and reported 94% battery at 36 °C.

On boot `d8e72d10-199f-4aea-9c51-9fbfabcf62cd`, build
`07c6f0b6dfee688fc4935bc1578af7406c8debed`, the HAL read the stock
`BOE_R66451` panel name through a private sysfs view and selected BOE
screen ID 1. The trusted application still returned the panel-info error.
The HAL received it with the trusted-app origin, chose the stock BOE
fallback brightness and continued to query the sensor and configure the
hub. The worker stayed idle and both stock HIDL fingerprint interfaces
appeared in the Android 17 hardware service registry. No framework
fingerprint configuration or credential operations were active in this trial.

```sh
python3 scripts/start_android17.py --dual-sim --no-framework-speaker \
  --trustedcore-only 1 \
  --fingerprint-hal-check work/ack-fingerprint/archive-stock-runtime-sensor-info
```

`STOCK_FINGERPRINT_HIDL_REGISTERED` verifies both binderized interfaces and
the live Goodix, sensor-hub and TrustedCore descriptors. The check uses
temporary secure storage and restores the guest mounts and device permissions
when it finishes.

Stock Gatekeeper uses the EMUI load ioctl to look up its resident
TrustedCore application. ACK now decodes the Gatekeeper UUID and keeps the
lookup on the firmware's normal path. Android 17 boot
`92803863-14b7-44d3-991f-267f918f8ee3`, build
`660e9c1e4cbfbe3422c9ae986ecad0a419a99e5c`, registered the stock
Gatekeeper HAL. A disposable credential under an isolated hardware user ID
produced a 69-byte password authentication token for the Goodix HAL's
fresh enrollment challenge. The probe checked the token fields without
recording its contents. Rooted EMUI return
`637d279e-61c5-4882-8b00-fa412ada00d3` verified both reference partition
hashes and reported 100% battery at 22 °C.

On boot `a402d3ef-3f91-4cfe-9e7b-1ba2ac9bf82c`, the signed Baikal
load reached the secure-entry limit. ACK now allows up to 10,000 entries
and logs the preemption count if the transport stops. With that limit,
boot `c0d8f1f2-0e8a-4596-a372-b435dc226d20`, build
`ca10b15c5e60d31dbde79981eda0171d5ad04b98`, opened both HALs, started
Goodix enrollment with a disposable Gatekeeper token and received the
cancellation callback. The probe finished before capturing a sample.

## Framework test session

The fingerprint overlay describes the native 1440 × 3120 Goodix capture
area and registers the HIDL device as Class 2 for this diagnostic. An
Android system-server callback requests illumination for the default
display and checks SystemUI's platform `STATUS_BAR_SERVICE` permission.
Android 17 runs SystemUI with its own UID. The kernel still controls the
panel timing, timeout and restore. On the same verified Android boot,
the SystemUI optical-overlay diagnostic switched the real panel control
from idle to illuminated on simulated pointer down and back to idle on
pointer up.
The fingerprint profile gives Gatekeeper the existing GSI user-ID range
and skips its cold-boot global deletion. The stock agents and HALs write
to the dedicated Android data image on `loop2`.

The command below builds the current kernel and starts the Android 17
fingerprint diagnostic with the v7 framework and HWUI surface-loss fix.

```sh
python3 scripts/start_android17.py --dual-sim --no-framework-speaker \
  --trustedcore-only 1 \
  --fingerprint-hal-check work/ack-fingerprint/archive-stock-runtime-sensor-info \
  --fingerprint-framework work/ack-fingerprint/framework-session-v7 \
  --fingerprint-seconds 1800
```

The launcher checks the optical-illumination code in the bundle before
building or flashing. It stages the framework and stock services in RAM.
Enrollment data uses the dedicated Android data image.

`ACK_FRAMEWORK_FINGERPRINT_SESSION_READY` requires the active overlay,
real `defaultHIDL` sensor provider, Gatekeeper service and a completed
Android frame capture after restarting the framework. On the verified
Android 17 boot above, the maintained session registered sensor 0 with
zero enrolled fingerprints. Launching the Settings enrollment intent
reached `ChooseLockGeneric`. The attempt to create a disposable Android
user for an end-to-end PIN test hit the data-image free-space threshold.
The owner credential was left for the physical test. The standard
session lasts 20 minutes and runs under the existing return watchdog.
Expiry restores the original framework and restarts Android services
on the same kernel boot. When Settings is in the foreground the launcher
allows up to two extra minutes before that restart. The pre-unlock
`FallbackHome` activity does not qualify for the Settings extension.
Boot `a6a95653-8b7a-4e3a-80a4-e0a91f72308b` confirmed both the
expiry restart and a successful reopening of the fingerprint session
with the same kernel and recovery watchdog.
The diagnostic Android base has no Gatekeeper HAL after cleanup. On boot
`ad837406-f3c1-4a2a-841e-6180f1d91e73` it showed “wrong pattern” while
`gatekeeperd` logged `has no HAL to talk to`. Reopening the matched
fingerprint session restored the Gatekeeper service on the same boot.
Use the existing Android credential only once the session is ready.
On Android 17 boot `293cad94-3c65-4264-ad55-a7ed8ffe3ab0`, build
`7110519c53ad68057065ab24c433ffb33d83a278`, expiry again removed the
Gatekeeper HAL. Reopening the v6 session on that boot restored it. The
owner's existing pattern cleared Android's first-unlock requirement, and
on relock the HAL started authentication with one retained template.
Evidence is under `work/ack-fingerprint/fp-auth-reopened-8cu0iw/`.

Cold USB resume interrupted a foreground launcher, tore down its framework
overlay and left the stock guest and two fingerprint sysfs attributes
behind. Framework sessions now run detached in the verified boot's RAM
staging directory. The host follows the log by byte offset and waits for
the worker's cleanup result before removing staging. After restoring the
two original attributes and reopening v8 on boot
`50e6fd6e-ec36-44e1-9fd2-5d7f933bb681`, two RTC-woken s2idle cycles of
12.639 and 12.849 seconds disconnected and re-enumerated USB. Gatekeeper
and `system_server` kept their PIDs, the stock HIDL Gatekeeper stayed
registered, and the host log resumed after reconnect. The owner had
already verified the existing pattern with v8 on this boot.
Evidence is under `work/ack-power-qualification/gatekeeper-resume/`.
The later switch to TCP ADB restarted `adbd` and stopped the detached
session without a cleanup result. The observer now detects a missing
worker and preserves staging for recovery. Configure TCP ADB before
starting the fingerprint session when wireless diagnostics are needed.

Use `--fingerprint-until-return` with the matched framework and HAL
options to keep Gatekeeper and fingerprint available through the guarded
boot. The launcher verifies the running RTC watchdog's executable, live
timer and boot identity. It returns when the detached session reports
Gatekeeper and framework readiness. The session's own window covers the
remaining 40-minute guard, and the guard still owns recovery. On guarded
boot `be1ba98c-627a-4182-9f12-9fd6c1078a28`, the owner unlocked with the
existing pattern. The same Gatekeeper and detached session PIDs survived
standby and USB reconnection and were still live 46 seconds before the
RTC watchdog expired. The watchdog returned to rooted EMUI and both stock
partition hashes matched. Evidence is under
`work/ack-power-qualification/retained-wlan/`.

A physical test on boot `4410b019-0237-461f-bd0b-d8963333541b`, build
`238f34cc0d4f766c403b5901fa766b52610948b5`, reported a frozen display
after a notification-shade swipe. The earlier kernel error occurred during
the framework restart at 127.709 seconds. The `retire-frame-end` wait timed
out and latched a DRM fault while retaining the scanout buffers. Android
remained reachable over ADB, but wake and frame capture failed. The
fingerprint HAL had no active operation and illumination was off when
inspected. The session now exits if frame capture fails on startup.

On boot `d5b3cd65-1624-4da6-9f7d-4cf3c5eb93ec`, build
`f91e2b92e1fbc92a05204cdff7859ecd01434013`, Settings started enrollment
and the sensor hub reported a physical finger down. The stock HAL reported
vendor acquisition 1102, waited 100 ms for optical readiness and timed out.
Secure enrollment command 3 then returned a generic communications error
and the HAL exited without producing a sample.

The stock HAL maps extension transaction 20, command 52 to
`fp_hbm_for_optical_capture_image`. The matched `udfingerprint.kirin980.so`
has SHA-256 `66fadcf2f501cbfee1dbc15e1248861e7416447bbe0acf74c58a8d064941319d`.
The Android HIDL adapter lights the panel on vendor acquisition 1102 and
sends command 52 only after two
fresh TE interrupts. The read-only panel status leaves the existing
consumable HBM ioctl intact. Finger up, completion and cancel restore
brightness, with the kernel timeout as fallback. Boot
`e5d5baca-c1d6-44fb-848b-54c7f2281a71`, build
`3d9bbbbeafa7cd36b2cf81fce506dc4b383aaac1`, verified the new framework,
the idle-to-ready-to-idle panel transition, and firmware log registration.
The first panel identity read required waking the panel, which the launcher
now does on a failed read. Verify the HAL acknowledgement and secure
enrollment result on the next physical capture.

On boot `8e0d8583-4d5a-42e2-966c-b5a6bec5aa3a`, build
`48ced1a3a920dc5d1e6201b698f67d275a32fdb6`, v4 acknowledged confirmed
illumination 15 ms after the HAL began waiting. Firmware reported a checked
image and entered enrollment preprocessing. Command `0x3` then reached
the ACK secure-entry limit of 10,000 preemptions in 382 ms. Firmware also
reported raw-data brightness below its preprocessing threshold. Settings
showed the enrollment error and no sample was saved. The current build
allows up to 100,000 entries per secure exchange and retains the same
cleanup when the bound is exhausted. Boot
`53026370-21f8-405b-ab11-c683e4595d9a`, build
`13fc8261e5be64e25e15ea1ed58d4be416873a31`, verified the v4 framework,
idle fingerprint HAL and active firmware log with the new limit.

HarmonyOS 4 `smc_smp.c` (SHA-256
`8b017559d5b8827229fc5e4c4b5d3621b3091e983831241024c9eaf1c2efe578`)
resumes preempted client calls and uses 10,000 only as a shadow diagnostic
interval. The EMUI 9 `smp_smc_send` loop (SHA-256
`b2cb98aa2beb90fc3ece3e912b4dc1ba56897323b658bed0967845210b101aad`)
also resumes preempted calls.

On boot `d95b89dd-1a16-41cf-9e39-073062cd1a69`, build
`f6392cd14474b4a0c8ee60a3237c437f5509dd40`, illumination succeeded
but command `0x3` failed after 16.168 seconds. The duration is consistent
with ACK's 15-second pending-call wait. Repeated touchscreen I²C errors
overwrote the corresponding kernel entries. Huawei's HarmonyOS pending
handler checks the reply queue after a timed wait and uses `SCHEDTO` to
advance an unfinished call. ACK now checks the queue after 250 ms and
resumes unfinished userspace client calls within its existing deadline.
Global commands keep their existing wait behavior. The dispatcher host
test covers a reply without a wakeup and resumption of an unfinished
command. The fingerprint launcher enables firmware logging at readiness.
On boot `f39fea56-50eb-4b6d-ab31-ec2f59406443`, build
`bb9b9b3b2534974591378468fc3abda94e89ff9f`, the existing pattern
unlocked Android. On finger contact, the HAL received the panel
acknowledgement within 28 ms and the sensor captured a checked image.
Goodix preprocessing measured raw-data averages of 1003 and 1004 against
its threshold of 1100. Secure enrollment failed after 15.36 seconds,
and the HAL exited after repeated communication errors. The kernel and
Android remained up, illumination cleared, and no sample was enrolled.
The RMI4 status-read error flood displaced the kernel timeout record.
The LYA touchscreen overlay now rate-limits this error without changing
interrupt handling.

The installed BOE tree matches all nine ACK HBM payloads. Its command
properties default to high-speed DSI and target DSI0. EMUI 9
`hisi_mask_layer_backlight_config` in `hisi_overlay_online.c`
(`8e4f506505ff767720dd20e6c82b19bb303c3de308de18107f3d5fd281f1e626`)
enters HBM when an overlay frame adds the fingerprint mask. HarmonyOS 4
`handle_mask_layer_on` in `product/hisi_displayengine_utils.c`
(`07d715d257d961f190abdac41112d121b5e4eb51ab0db58e3232d6c3ab093abb`)
also uses the mask transition. In Android 17, SystemUI draws the white
illumination dot in response to a display pointer event. The Huawei HIDL
path can reach its panel acknowledgement from the sensor hub alone. The
failed capture confirmed two panel TE interrupts. At cleanup, SystemUI
reported that its display mode was already disabled. This shows the
fingerprint HAL can begin sampling without SystemUI enabling its
illumination overlay.

The v5 framework renders a white dot at the configured sensor position
when the real Huawei HIDL finger-down callback arrives. A SurfaceFlinger
presentation fence gates HBM entry. Two fresh panel TE interrupts then gate
the optical-ready command to Goodix. The scheduler polls within 85 ms of
receiving the callback, leaving margin for the stock HAL's 100 ms wait.
Finger-up, completion, cancellation and the 1.2-second fallback remove
the dot and end HBM. The physical test must confirm presentation and
acknowledgement timing, the secure brightness measurement and enrollment
progress.

Boot `6b50b47c-3c5f-4a11-bc2d-e1c6d1a97857`, build
`72a097a7af8e8869d7e5132ad32d1c82a7f88a21`, verified the installed v5
services hash, enabled presentation flag, real Goodix provider and
Gatekeeper. On contact, the white dot presented in 33 ms and the HAL
received its acknowledgement at 65 ms. The secure image check passed
and the two raw-data averages were 2091 and 2096. Goodix entered
preprocessing for command `0x3`. About 15 seconds later the HAL returned
`0xffff0000` and exited after repeated secure communication errors.
Android remained on the same boot with HBM cleared and zero enrolled
fingerprints. Over 18,000 RMI4 status-read errors had displaced the
kernel's transport diagnostics. The unified launcher had reused the
prepared touchscreen tree without the later rate limit. Unified staging
now applies the same rate limit as the standalone touchscreen build.

On retry boot `0bd0cf46-0e57-41fa-a139-1b8b58f8100d`, build
`047d92a322878fb85781326c4b13bfeb250ed240`, the rate limit preserved the
TrustedCore record. Enrollment command `0x3` waited 15 seconds for a
reply and returned `-ETIMEDOUT` with the command still published and
the last status `TSP_RESPONSE`. The resident `0x1b` service then lost
transport. Android stayed on the same boot with HBM off. The Synaptics
AP I²C status read started returning `-EREMOTEIO` within roughly 20 ms
of contact, before secure preprocessing. The held touchscreen IRQ
triggered about 100,000 failed callbacks per five seconds and continued
after the fingerprint HAL exited. Compare the stock touch IRQ and sensor
hub behavior as well as the secure call.

EMUI 9 and HarmonyOS 4 `ts_i2c_read` in `huawei_ts_kit_core.c`
(`b8268d7990f7007ae41c3167e5cbf5604b2fc1e311e189be88b4443452cdee42`
and `541b65934b1ac5befb7381a229b0f09c64062853ba6ef84a8684cebd3e8349cf`)
wait 25 ms after a failed transfer while TSKit holds the IRQ masked.
ACK now delays 25 ms on LYA after an `-EREMOTEIO` status read in the
oneshot IRQ thread. This bounds the interrupt retry rate and gives the
bus time to recover. The staging test and ARM64 object check passed.
On-device touch recovery and the relationship to the secure timeout
remain unverified.

On this retry the dot presented after 59 ms. HBM did not confirm both
panel interrupts within the 85 ms framework deadline, and the stock HAL
continued after its own timeout. The raw-data average was 914, below
1100. The earlier v5 sample passed brightness and failed at the same
enrollment stage, so the display timing and secure timeout each need
qualification.

Rooted reference EMUI 9.1.0.358 boot
`553c2610-639b-4827-a2cc-471f3a5ff876` verified both recovery hashes and
matched the tested HAL executable, capture library and both signed
Baikal applications byte for byte. The archived capture library calls
the stock TrustedCore client through separate begin, capture, process and
end calls. EMUI 9 `smp_smc_send_func` waits for a wake before checking the
reply queue and scheduling the pending client. The HarmonyOS 4
`proc_ta_pending` reads the secure timer information and uses it to
schedule retries. ACK polls at a fixed 250 ms within a 15-second budget.

On 2026-11-26, rooted EMUI 9.1.0.358 boot
`1de44deb-28ee-453c-b987-e29c854cf44b`, build
`ca2af5b7bcf5abfad4c633551c2e56d20d0793f2`, completed physical enrollment
after both recovery hashes were verified. The HAL reported zero samples
remaining and the framework reported one stored fingerprint. The
23 optical acknowledgements took 14–26 ms from acquisition code 1102.
Correlating the HAL and secure logs with `TC_NS_CLIENT_IOCTL_SEND_CMD_REQ`
gave 238–240 ms for capture and 120–201 ms for enrollment processing.
All 23 processing calls returned, and secure progress reached 100%.
The secure raw-data averages were 2360–2519. The paired capture and
processing intervals contained zero `teecd` agent response ioctls.

Stock processing ran on CPUs 6 and 7. Both Android 17 failures entered
the same secure routine on CPU0, where those ACK builds made all SMC calls.
Over the 153-second stock capture window, the touchscreen IRQ advanced
by 5,225, its AP I²C controller IRQ by 97,389 and TrustedCore GIC SPI
376 by 43. The dedicated Goodix IRQ stayed at zero while the hub delivered
finger-down reports. The ACK retry logged about 100,000 failed touchscreen
callbacks in five seconds. Remaining candidates for the secure timeout
include touchscreen bus contention, secure wake and resume handling, and
CPU routing. The 25 ms backoff and the paired touch and TrustedCore
diagnostics are ready for an on-device check.
The private capture is under
`work/ack-fingerprint/stock-optical-comparison/stock-1de44deb-enrollment-20261126-095108/`.

Unified staging and 29 sanitized dispatcher cases passed for the masked
IRQ backoff and TrustedCore timeout diagnostics. The guarded Android 17
trial boot `d9d567f7-818c-4364-96d6-91312cb3df07`, build
`b44cf7f5343e4c92ba3d64fc5a98248bc8c3051c`, delivered the optical
acknowledgement 64 ms after acquisition code 1102. Both raw-data averages
passed the secure image check (1969 and 1966). The backoff reduced failed
touchscreen IRQ callbacks from about 100,000 to about 148 per five
seconds. The AP I²C reads still failed with `-EREMOTEIO` after the HAL
exited. Enrollment command `0x3` timed out with zero wakes, 53 polls, 137
secure preemptions and final status `TSP_RESPONSE`. The HAL exited with
zero enrolled fingerprints. Android stayed on the same boot and HBM
cleared. SPI 376 had fired once by the later post-failure snapshot. That
session total cannot assign the interrupt to the stalled command. The
continuing touchscreen bus errors and the missing secure response both
need investigation.
Stock and ACK both receive hub finger-down event 3, then exchange hub
command 9 and event 8 after optical capture. The stock Synaptics nodes
both set `need_wd_check_status=0`, so TSKit's optional periodic reset path
is disabled on this phone.

The installed `ts_kit` node enables hardware semaphore 28. EMUI 9 and
HarmonyOS 4 `ts_i2c_read` hold the semaphore for up to three read attempts
with 25 ms between failures. ACK now uses the same sequence for LYA RMI
reads returning `-EREMOTEIO`, with the existing IRQ backoff for a persistent
failure. The six retry cases verify lock ownership and release, success
after either retry, exhaustion, and the board and error guards. Unified
image `fp-i2c-retry-261126-112829`, build
`9edb0aa60e8e737deb6946737204b8f104e3d30f`, compiled the delays and repeated
transfers before unlocking. Touch recovery and secure enrollment still
need a physical test.

EMUI 9's `i2c_dw_xfer` in `i2c-designware-core.c` (SHA-256
`af2925322f3e089537a4e8b60c72a7b47c9f854025a4c4dfa20184d9fff2851c`)
selects the default I²C7 pins for each transfer and returns them to idle on
exit. The running stock driver confirmed the idle state for `fdf0b000.i2c`.
The installed DT switches GPIO191/192 from mux value 2 to 0 and uses
identical pad settings in both states. HarmonyOS
4 `i2c_v300_designware.c` (SHA-256
`238fa8ab8654370285dc1ce22e39ed286600cc385eba975fc40f7540c174c77e`)
also uses those named states for controller reset and recovery. The stock
driver invokes bus recovery after timeout. ACK's `-EREMOTEIO` indicates
a NACK, so the fingerprint profile carries over the normal pin handoff
without adding a reset on NACK. The DesignWare lock covers both switches,
and the RMI caller retains hardware semaphore 28 through the transfer.
Eight sanitized host cases verified switch ordering, errors and the board
guard. Unified image `fp-touch-pins-261126-120607`, build
`cce18973cee68ea7b4e50c2e98622da07b3b2722`, contains both pin states and
the linked handoff. The guarded Android 17 smoke boot
`d2b4652b-bc77-46a1-a411-cf671ef457cd`, build
`948b7d19d531ac45ba024dc3f6b1b0aa217b35a9`, exposed both pin states in the
live tree and registered Synaptics S3718AR firmware 2889601. The fingerprint
HAL, Gatekeeper and Android HIDL provider registered. The streamed idle
sample contained the wake and waiter counters, all zero, with high
brightness off. The guarded return verified both recovery hashes again on
rooted EMUI boot `d10aeb5c-5e20-4c1d-a0cd-9d922feb38c2`, with one stock
fingerprint enrolled and battery at 100% and 29 °C. Physical touch and
enrollment remain unverified. Evidence is under
`work/ack-fingerprint/fp-touch-pins-261126-120607/startup-smoke/`.

The subsequent physical test on Android 17 boot
`62921a56-7013-444c-9e8f-9d4033068c05`, build
`20c60e66783877c4d43d79b4d7b07efc536ae1ab`, acknowledged optical readiness
75 ms after acquisition code 1102. Both raw averages passed the image
check (1956 and 1953). Secure enrollment timed out after 15 seconds with
52 polls and 5,806 preemptions. SPI 376 delivered one shadow notification.
The firmware sent zero ordinary wakes, and the reply was absent at the
deadline. The user reported no crash. Android
kept the same boot, HBM cleared, and touchscreen IRQ totals stopped
increasing at idle. The preserved kernel trace contains no RMI status-read
errors. Zero samples were enrolled. The guarded return verified both
recovery hashes on EMUI boot `295a37a5-a176-468e-ad46-0e1d2970a624`, with
one stock fingerprint and battery at 100% and 32 °C. The private trace is
under `work/ack-fingerprint/fp-touch-pins-261126-120607/physical-test/trial-EKlvfN/`.

The stock HAL's `do_capture` passes `getChargerType()` to Goodix command
`0x4f` before optical capture. EMUI's successful trace sent `0` through this
path. Android 17 sent `-1` because the guest lacked Huawei's charger path.
The fingerprint build now maps ACK's live USB source to EMUI's
`huawei_usb_charger_type` (`hisi_charger.h` SHA-256
`de564104cc7a664d4dc6b9810d2b4ea2ce5ea0c24548a3c1aec5ca7f4b1efe9b`),
binds the value read-only inside the guest, and exposes the real battery
temperature at the HAL's expected path. Eight host cases cover source
types, disconnect, stale source and invalid battery samples. Unified
image `fp-charge-state-261126-140635`, build
`d4e1b9dcb31877a1759f2b574ea56e3f93b9b84f`, contains the read-only charger
attribute. On Android 17 boot `2a42e944-4645-42a7-9e28-d334dbf13443`,
build `cc627ee516fca049619daf8dff8f429da7a61b47`, the shell remount failed
with `EBUSY`. The existing read-only bind helper mounted the file on the
same boot. The HAL guest read `2` (connected, unknown subtype), matching
ACK with USB source classification disabled, and battery temperature
31.6 °C. During the physical test the HAL sent `2`, optical capture
completed, and raw averages 1981 and 1984 passed the image check. Enrollment
again timed out after 15 seconds, with zero wakes, 55 polls, 5,139
preemptions and one shadow notification. The kernel stayed up, HBM cleared
and zero fingerprints enrolled. Both recovery hashes matched on EMUI boot
`225596e0-dd45-4ad0-81fd-c46676db9f97`, which retained the stock fingerprint.
The trace is under `work/ack-fingerprint/fp-charge-state-261126-140635/trial-Af7Tzm/`.

HarmonyOS 4 `proc_ta_pending` checks the reply ring after a wait expires
and can complete a command whose wake IRQ was missed. ACK now also checks
once after the final deadline. A published reply follows normal validation.
An empty ring still times out without another secure entry. The deadline
regression case failed on the old dispatcher and passed with the change.
The unified image `fp-deadline-261126-113159`, build
`8ee2ecf8b500adf4aedbd0c3b0baa7ca3c9721f0`, includes both the touchscreen
retry and deadline fixes. The physical trace has yet to show whether
enrollment publishes a reply at the deadline.

The fingerprint profile now exposes root-only `notify_state` under
`/sys/class/tc_ns_client/tc_ns_client/`. It reads the existing shared
page's firmware-send and host-receive counters, occupied slot totals and
missed mask. `wakes_matched` counts received wake records delivered to a
registered waiter. `wakes_unmatched` counts direct wake records with no
recipient or failed delivery. The driver clears the shared missed mask
when it handles broadcast recovery. The launcher saves the snapshot at
session start and teardown.
While Settings is available, the session samples the counters, high brightness
and the TrustedCore, touch and sensor-hub IRQ totals once a second. It streams
changes with boot-relative timestamps to the host so the last samples survive
a phone reset. Compare these records with the dispatcher's wake and poll counts.
A backlog can distinguish an unconsumed notification from a command that
produced no wake record. Unified image
`fp-notify-261126-113710`, build `7b470edb19841affcb3d01c0041574ffd2869362`,
links the readout with removal ahead of notification-page teardown. The
guarded smoke boot `ae97b145-2779-463b-90fd-687402c7cafb`, build
`4d460bb8cfb2d6e0e55a2767694a16541b324a5d`, registered both fingerprint
HAL interfaces, stock Gatekeeper and the Android HIDL provider with Baikal
calls on CPU0. The secure firmware log captured Baikal startup. The counters
and IRQ 90 were all zero at idle, and high brightness was off. Physical
notification behavior remains unverified. Unified image
`fp-wake-route-261126-115856`, build `d673837a8095f97d89f817274bde5ee0fc6c79ce`,
links the two waiter counters. The staged handler passed six host cases
under address and undefined-behavior sanitizers. The image has yet to boot.

The guarded return verified both recovery partition hashes before restart.
Rooted EMUI boot `dc1ff4d3-a98c-4bcf-b7a0-bdd5fb189e99` completed.
Wi-Fi ADB verified both hashes again after boot, with one stock fingerprint
still enrolled and battery telemetry at 100% and 25 °C. Both tested host
controllers logged USB descriptor timeouts and AMD IOMMU faults. On the
front port, GVfs/libmtp logged a failed MTP session followed by a USB reset
immediately before the wired ADB drop.
The private capture is under
`work/user-android17-261126091652941826/fingerprint-touch-retry/`.

Disassembly of the installed EMUI 9 kernel Image (SHA-256
`98594e2ef631baee3d84968ab6a6ad31f539439901f103100175a67eb228b5d2`)
confirms the local `smc` instruction in `smp_smc_send` and the
`prepare_to_wait_event`/`schedule` loop in `smp_smc_send_func`.
`tc_notify_fn` routes a wake to `smc_wakeup_ca`. This installed kernel
rechecks the reply ring after a wake and issues `SCHEDTO` only if the
reply is still pending. The ARM64 code confirms the operation and target
registers match the ACK normal resume path. ACK can also enter that path
after a timed poll. The HarmonyOS 4 packed timer fields have yet to be
observed on this firmware.

Routing Baikal userspace commands to CPU6 passed the SMC host checks but
failed before enrollment on Android 17 boot
`5ad540e9-a120-404a-9373-706680bc4939`, build
`45f5f157007371d4d19683298b482c96eef8837c`. The HAL loaded the secure app
and opened the three required device nodes. Command `0x29` remained
pending through the HAL registration window, with zero wakes, 35 polls
and zero secure preemptions. The startup teardown interrupted the wait.
The fingerprint HIDL service never registered. Routing only fresh Baikal
userspace enrollment requests (`0x3`) to CPU6 restored HAL registration
and capture on CPU0. On Android 17 boot
`949c157b-6339-4c39-a70f-72f8bdbfeee0`, build
`a79dd72897d6277d0fdc3dee50783ab3a6892a19`, the first touch reached optical
capture. Enrollment timed out after 15 seconds with 52 polls, zero wakes
and zero preemptions. The secure trace recorded capture and no entry to
the enrollment command, so it supplied no enrollment brightness reading.
Settings showed the enrollment error and Android stayed on the same boot.

The restored EMUI recovery kernel's decompressed Image (SHA-256
`b5200eac22f7619149461ab394fde6b21e813de16f6b4dcd28b8259eebe915de`)
matches the retained device Image. Its `smp_smc_send_func` calls
`hisi_secs_power_on`, the local secure command, and `hisi_secs_power_down`
on its caller CPU. The ACK CPU6 trial issued the power and clock calls
on CPU0. The next trial used the selected command CPU for the first and
last shared power lease transitions, retaining the secondary-core timer renewal
and existing transport error handling. Host SMC, power, dispatcher and
shadow checks passed. Unified image `fp-secs-cpu6-261126-150047`, build
`57b75b7f7cfb17636b176d68019832fe1efdf5b8`, compiled before the guarded
physical trial. The prior trace and stock disassembly are under
`work/ack-fingerprint/fp-enroll-cpu6-261126-143947/trial-lcAAxO/`.
The guarded return verified both stock recovery partitions and rooted EMUI
boot `eac31b4e-0cd0-4ed7-9069-50312dcdb779` with one fingerprint enrolled.

The guarded same-CPU power trial booted
`1ea0540a-a59d-4dde-b992-535dd8e2db3c`, build
`ca95676c62ca32bc4404d48909a4432868b441de`. The touch reached optical
capture on CPU0. CPU6 enrollment again timed out after 15 seconds with
52 polls, zero wakes and zero preemptions. The secure trace showed no
enrollment entry. Settings showed the error with zero stored samples
and HBM cleared. An injected swipe opened the notification shade and
Back returned to Settings on the same boot, with screenshots of both
states. The guarded return verified both stock recovery partitions,
one enrolled fingerprint, and 29 GiB free on stock `/data`. The evidence
is under `work/ack-fingerprint/fp-secs-cpu6-261126-150047/trial-8wOMQT/`.

All 23 capture/processing pairs in the successful stock secure log
executed on CPUs 6 and 7. Nineteen pairs stayed on one core and four
crossed between those two cores. The installed capture library
`lib_ud_fpc_tac_shared.so` (SHA-256
`a0d406f0ba3ac6e9d12aed9d22fe0ad2846ecc2652e3853ae730dd0e7b2bd7c5`)
passes capture command `0x16` to `TEEC_InvokeCommand`. The guarded Android
17 trial `d1908709-7948-4422-a741-3bcc0a89b02d`, build
`f512dce32ea09a4c0c00c7ffcb2edef750863c3a`, routed both commands to CPU6.
The HAL acknowledged optical readiness 71 ms after finger-down. Capture
`0x16` then timed out after 15 seconds with 53 polls, one preemption and
zero wakes. The secure trace recorded neither capture nor enrollment.
Hitting the same Settings error at capture rules out moving both commands
to CPU6 as a fix. Android stayed on the same boot with HBM off and zero
enrolled samples. The I²C7 controller delivered 100,415 CPU0 interrupts
between the contact and post-timeout snapshots, about 17 seconds apart.
The private evidence is under
`work/ack-fingerprint/fp-capture-enroll-cpu6-261126-152027/trial-3yMG9t/`.

The guarded return verified both stock recovery hashes and one enrolled
fingerprint on rooted EMUI boot `436c2e5c-7eeb-4a4c-b997-f2fa0e4eff2f`.
The unsuccessful CPU6 experiments were removed. The CPU0 route reached
optical capture and secure enrollment preprocessing in earlier physical
tests. Unified image `fp-cpu0-restore-261126-153531`, build
`af820bb11b7bfd33517fb143fd57762f55de4f9c`, rebuilt with that route and
passed the SMC, power, dispatcher and shadow host checks. Investigate the
I²C7 interrupt load and TrustedCore wake delivery during CPU0 enrollment.

The installed EMUI Image confirms that `i2c_dw_init` writes `15` to
`IC_RX_TL`. The pinned stock source drains the remaining bytes at STOP.
The ACK master uses threshold `0`, so a full F12 report can generate a
receive interrupt per byte. The HarmonyOS 4 V300 source also reads the
FIFO depth from hardware. The fingerprint profile now sets the receive
interrupt threshold to 16 bytes on I²C7, with a clamp for smaller FIFOs. STOP drains short reads,
SMBus block reads keep the one-byte threshold, and transmit interrupts
pause while the receive FIFO has no spare capacity. The sanitized host
checks passed for long reads, early STOP, SMBus, aborts, and the other
controller path. The guarded Android 17 boot
`24692a57-ac06-41b6-b94f-0f9a53e5a554`, build
`7f8d12bbdab6b0d158486a063d51a32d622271b4`, bound the Synaptics S3718AR
and registered the fingerprint HAL. At the enrollment session's idle
baseline, I²C7 had delivered 167 interrupts, down from 471 in the preceding
boot at the same stage. Physical enrollment and the IRQ rate during contact
remain to be measured. The private capture is under
`work/ack-fingerprint/fp-i2c-fifo-261126-190322/trial-OHlUZ7/`.

On the retry, boot `598d720e-fe3b-46d2-8d2b-718ff547352c`, build
`f0d431cb63bf39c0b49fffa7499c56b3c725068f`, the display went black after
an ADB interruption and fingerprint session teardown. `system_server`
repeatedly failed to start `BiometricService` because Gatekeeper was
stopped. Restarting the original `gatekeeperd` restored the lock screen
on the same boot with the backlight at 1003. The fingerprint session now
waits for Gatekeeper's Binder service before starting zygote, including
after unmounting the trial files. Host checks passed for normal cleanup,
disconnect, and missing Gatekeeper. The manual recovery is verified on
the phone.

The physical retry on boot `4e64597b-d1d7-4221-8b53-b27b6ef92dc2`, build
`89d694a7d0100071a54f6f7489a5c2c80a2875a8`, recorded about 11 I²C7 interrupts
per touchscreen IRQ during 17.1 seconds around contact, down from about
112 in the preceding instrumented trial. The I²C trace retained 3,355
completed two-message transfers with status 2. The common reads were
one byte for interrupt status and 107 bytes for touch data. CPU0 reached
Goodix preprocessing with raw averages of 2070 and 2071. The secure trace
stopped after the raw-data check, before `gf_adjust_enroll_scheme`, which
appears in the successful EMUI trace. Command `0x3` timed out with zero
wakes, one shadow event and 701 preemptions. No sample was enrolled.

Ending the session with its stop marker restored the original
`services.jar`, brought up Gatekeeper and restarted `system_server` once.
A screenshot verified the lock screen and brightness 1003 on the same
boot. The guarded return verified both recovery hashes and one enrolled
fingerprint on rooted EMUI boot `2ba1f7a4-e952-4968-b77e-fb2f00cbc5f0`.
The fingerprint timeout and the cleanup exercise are in
`work/ack-fingerprint/fp-i2c-fifo-261126-190322/trial-fNh9u9/`.

The successful EMUI enrollment ran on CPUs 6 and 7 while I²C7 interrupts
arrived on CPU0. The ACK retry processed both on CPU0. The fingerprint
session now moves only GIC SPI 346 (`fdf0b000.i2c`) to CPU1 and checks the
effective affinity. It restores the prior mask during cleanup. Host
checks cover activation, rollback, a different controller and an offline
CPU. On Android 17 boot `ea12e0bd-e2cd-45aa-8738-8c26a494af2c`, build
`ec102129f5ba7c15430078b3f730cfb70e880e8d`, I²C7 delivered over 15,000
interrupts to CPU1 and none to CPU0 after routing. TrustedCore preemptions
fell from 701 to 186. Enrollment still stopped after the raw-data check
with averages of 2031, zero wakes and one shadow event. Settings showed
the enrollment error on the same boot. Cleanup restored affinity `0-7`
with CPU0 effective, and Gatekeeper and the window service returned.
Both recovery hashes matched on rooted EMUI boot
`5c1ada97-da8a-4dbe-aa38-5f7e2f51cf30`, with one fingerprint enrolled.
The private trace is under `work/ack-fingerprint/fp-i2c-affinity-Jd4zDO/`.

Disassembly of the restored EMUI recovery Image confirms distinct
TrustedCore shadow paths. `tc_notify_fn` at Image offset `0x14131d0` sends
ordinary shadow requests to an unbound kernel thread with SMC operation 2.
It executes FIQ shadow requests synchronously with operation 3 and the
notification worker's PID. The HarmonyOS 4 source uses the same FIQ dispatch.
The previous ACK build started a separate CPU0 thread for either request
type. The installed kernel and ACK both clear `x3` and `x4` on an idle
ordinary-shadow resume and pass the returned TA and target on a
preempted resume. The recorded shadow totals
combine ordinary shadow, FIQ and exit events, so they cannot identify
which path enrollment reached.
The annotated disassembly is under
`work/ack-fingerprint/stock-shadow-analysis/`.

ACK now makes the FIQ call in the notification worker. Host checks cover
the worker PID, preempted continuation, missed notifications with target
zero, and transport failure. Ordinary shadow requests still use a separate
CPU0 thread. The fingerprint build reports ordinary shadow, FIQ, missed
FIQ and exit counts separately in `notify_state` and records the first SMC
and shadow-agent ring check outcomes. The unified image
`fp-fiq-worker-261129-103135` built as `92ec409b33c09dcba492ec0524c793cea521f78c`.
The compiled notification paths resolve to the synchronous FIQ function
and ordinary work queue.

The guarded physical trial booted `f4bd1e95-7b3c-459d-aeab-85c815900fad`
with the FIQ change under build `a6f5317ffb20a024eecc8cfeb0c1fe9d211d56f2`.
Fingerprint and Gatekeeper registered. A swipe opened Quick Settings on
the lock screen. The camera confirmed visible security settings, and a
screenshot captured the enrollment error on the same boot. Goodix reached
the raw-data check with averages of 2004 and 2007. Command `0x3` timed out
with 51 polls, 198 preemptions and zero wakes. SPI 376 delivered one
ordinary shadow request and no FIQ requests or shadow exits. The contact
snapshot contained the request at uptime 275.15 s, at least 15.26 s
before the timeout at 290.414766 s. The kernel log contained no first
shadow SMC result, and no shadow thread was present when the timeout was
inspected. The counters capture the queue result and whether the target
is zero. The worker trace records startup and the boundary before the
first secure call, alongside the existing return result. The session waits
for the restarted framework to finish drawing before opening its test
window. The queue instrumentation built as
`947f29cefd1ba57332ee5d2ed9ebbfd4247a060f`, and the display readiness host
checks passed.
The guarded return verified both recovery hashes, one stock fingerprint,
and ADB-only USB on EMUI boot `d7405474-8b07-42cb-a8ee-f0d84989632b`.
Evidence is under `work/ack-fingerprint/fp-fiq-boot-7EcMYQ/`.

The queue counters and display gate ran on Android 17 boot
`44427b0d-51c2-4246-9be8-117069e52fce`, build
`ec0e9e8e99fbe65a56de2c6a0001997b842126da`. The camera confirmed the
lock screen after wake. The notification counters stayed at zero during
the idle window, which captured no physical enrollment attempt. The phone
returned to verified EMUI boot `bc07dbe0-069f-4111-943f-9849261a2603` with
ADB-only USB and one enrolled stock fingerprint. Evidence is under
`work/ack-fingerprint/fp-shadow-queue-live-p3jOgi/`.

The installed `smc_queue_shadow_worker` at Image offset `0x1402a00`
passes the firmware target through to the ordinary shadow thread, including
zero. ACK now forwards the same opaque value to `START_SHADOW`. Host
checks cover zero and nonzero targets and the existing worker exit path.
The unified kernel with the target fix and worker entry markers built as
`930d8fd9d14575f5e6e1acdb3b4db5df0f36a4d5`. Physical validation is pending.

The installed EMUI kernel issues the client SMC directly in the calling
thread. ACK uses a CPU0 kernel worker when a caller runs on another CPU.
The Settings trial now pins the stock fingerprint HAL before it spawns
workers and verifies their effective CPU0 affinity. This keeps secure
calls from that HAL in their calling threads on the existing secure CPU
route. The Android ARM64 launcher built and the host affinity checks
passed. Guarded Android 17 boot `7d7d7a82-c349-4adc-90bb-04bc108a062a`,
build `f46080133086c562c55fb3a9bc7f2eb7995a9a75`, registered both fingerprint
interfaces and Gatekeeper. The launcher and a second `/proc` readback
found all three HAL threads limited to CPU0. The camera confirmed the
lock screen after wake, and the idle trace contained no sensor contact.
The guarded return verified both recovery hashes, ADB-only USB and one
stock fingerprint on EMUI boot `7f96ec78-55ab-411b-a4a2-6fdb4292d12a`.
Evidence is under `work/ack-fingerprint/fp-caller-device-rRGOsb/`.

Physical enrollment completed on Android 17 boot
`a12cc15a-f291-4711-a5a5-955505e7ce25`, build
`bff31eb0bb31f20e21f333df4d85fc2bfd41393b`. Settings confirmed enrollment,
the HAL reported zero samples remaining, and the framework counted one
fingerprint. Firmware supplied 30 ordinary shadow requests with target
zero. ACK queued all 30 and matched all eight client wakes. High
brightness cleared and the panel returned to brightness 1003.

After the confirmation, returning to Fingerprint Settings failed to
allocate a `1440 × 3120` graphics buffer. The Settings RenderThread
aborted in `SkiaOpenGLPipeline::getFrame` with no EGL surface. Android
still counted one enrolled fingerprint and started lock-screen
authentication. The trace captured no authentication result. Both
recovery hashes, one stock fingerprint and ADB-only USB were verified
on EMUI boot `e4dea8e2-11db-4ae7-a10e-c4b6ba7b56a6`. Evidence is under
`work/ack-fingerprint/fp-caller-enroll-yB7zVC/`.

The HWUI patch reports failed EGL surface recreation to `CanvasContext`
so it can drop the frame. Host checks exercised failed recreation,
successful recreation and offscreen drawing. The ARM64 `libhwui.so`
built as `38ca7bf9d95fdc5eca4c258d1720ad90`, retaining the original dynamic
exports and dependencies. `work/ack-fingerprint/framework-session-v6`
contains the checked library. The session verifies the active library
hash and mounts the replacement read-only before restarting zygote.

On Android 17 boot `56db0bed-46cc-46ec-9cea-b33f13889f74`, build
`50d09f755d066b6faaf4d8014ed71592c90efb88`, Android reported one enrolled
fingerprint. The secure app reported one template and the HAL enumerated
the same identifier as on the enrollment boot. The verified renderer
was mapped in `system_server`. Screenshots confirmed that Quick Settings
expanded and collapsed on the lock screen, and panel brightness cleared
when idle. Android still required the first credential after reboot, so
the fingerprint authentication counters stayed at zero. The post-enrollment
Settings transition remains to be tested. The guarded return verified both
recovery hashes, ADB-only USB and one stock fingerprint on EMUI boot
`d256ccda-5ca1-453d-813a-0d70210b6e95`. Evidence is under
`work/ack-fingerprint/fp-saved-unlock-kZSqGB/`.

Android 17 boot `714d130b-c32e-46c2-a114-61ddb92e0b28`, build
`b6088d36d26fdab6b3f874248d92b39c35f9d252`, completed another physical
enrollment with the v6 renderer. All 45 secure wakes matched, and panel
brightness returned to normal. Screen lock Settings then reproduced the
RenderThread abort twice. Minigbm's `DRM_IOCTL_MODE_CREATE_DUMB` returned
`ENOMEM` for a full-screen credential window. HWUI used a scratch buffer,
then dropped the native surface. The retained `SurfaceControl` still made
the next frame look drawable. Before the new enrollment the HAL reported
ten non-matches and zero matches. Removing one fingerprint after enrolling
the second left a removal operation pending with one saved template.
Evidence is under `work/ack-fingerprint/fp-auth-evening-Z4L8Vr/`.

The v7 renderer requests window relayout when the drawable surface is
lost and skips drawing while it is absent. Host checks cover a missing EGL
surface with a retained `SurfaceControl`, a ready surface, a stopped
context, and an offscreen hardware buffer. Build
`e26d7f76564ff5fcde6dffa498a9fe5f` retained the 168 dynamic exports and
49 dependencies and was verified mounted on the same Android boot.

With v7 on that boot, the user confirmed Screen lock Settings stayed open.
The activity trace showed the pattern confirmation opening and returning
to Settings without a RenderThread abort. After relock, the Goodix HAL
reported one non-match followed by a successful match. Android stayed
locked after the non-match and unlocked on the match. The optical
acknowledgements took 64 and 66 ms. The framework counted one accept and
one reject, with no HAL death. HBM cleared after capture and brightness
read zero after screen-off. The guarded return verified both recovery
hashes, the stock enrollment and ADB-only USB on EMUI boot
`711eb710-6948-4e07-a192-a9782e5138dd`. Evidence is under
`work/ack-fingerprint/fp-settings-surface-nDZDKI/`.

For a single deletion, the stock LYA HIDL HAL reports how many templates
remain stored. Android's removal client needs the number still to delete.
The adapter now completes a single LYA removal when it receives the
requested ID. Host checks covered matching and mismatched IDs, group
deletions, unrelated HIDL sensors and the AIDL path. The rebuilt services
JAR is in `work/ack-fingerprint/framework-session-v8` with the v7
renderer, overlay and Gatekeeper binary. Verify the deletion and next
lock-screen authentication on the phone.

The smoke boot freed 90 MiB in the Android 17 data image by removing the
duplicate `/data/local/tmp/Settings-fixed.apk` upload after matching its
SHA-256 to the retained `work/ack-sound-settings-v1/Settings-fixed.apk`.
The guarded return verified stock EMUI boot
`c8485a71-6c28-49c4-ae5b-e3c4eb9fdd4d`, both recovery partitions, one
enrolled stock fingerprint, and battery telemetry at 100% and 28 °C.
Evidence is under `work/user-android17-261126101904992969/fingerprint-cpu6-smoke/`.

On stock EMUI with configfs enabled, switching directly to
`sys.usb.config=adb` can leave MTP and mass-storage bindings in place even
if `sys.usb.state=adb`. The installed `/init.usb.configfs.rc` removes them
at `none`. Use a detached root shell over Wi-Fi ADB to set `none`, wait
for the state to update, then set `adb`, since teardown restarts adbd.
EMUI's `/init.usb.rc` reads `persist.sys.usb.config` at boot. Linux
unmounted the read-only HiSuite volume, and EMUI saved
`persist.sys.usb.config=adb` after the active transition. The front
port (`3-1`) re-enumerated as `12d1:103a` with only ADB (`ff:42:01`), and
the HiSuite block device disappeared. Wired and Wi-Fi ADB both reached
the same rooted EMUI boot. Evidence is under
`work/ack-fingerprint/emui-hi-suite-usb/`.

When the default native ADB backend missed the front port, an isolated
libusb server tracked the phone through EMUI, native diagnostics, Android
17 and back to EMUI. Start that server with
`ADB_LIBUSB=1 ADB_MDNS_AUTO_CONNECT= adb -P 5038 --one-device usb:3-1 start-server`
and run the launcher with `ADB_SERVER_SOCKET=tcp:localhost:5038`. Scope the
server to the USB path so it follows all three serials. Wi-Fi ADB on the
default server works in EMUI. The guarded transition uses wired ADB.

The smoke test returned to rooted EMUI boot
`68b875f3-7e2a-4828-bb11-847b4c6f86b4` with both stock partition hashes
verified and one stock fingerprint enrolled. Battery was 100% at 29 °C.
Both ADB transports reached the same boot. The private smoke evidence is
under `work/user-android17-261126104151337498/fingerprint-notify-smoke/`.

To prepare another local bundle, apply fingerprint patches `0010` and
`0012`–`0014` and the HWUI fixes `019`–`020` in `patches/ack-graphics/` to
`frameworks/base`, and apply `0011` to `system/core`. Build `services`,
`gatekeeperd` and `libhwui` with 24 jobs. Pass the resulting DEX JAR,
executable, matched `framework-res.apk` and ARM64 `libhwui.so` (with
`--libhwui`) to `scripts/prepare_ack_fingerprint_framework.py`. It builds
the overlay, verifies its platform signer and records hashes for the launcher.

## Signed firmware integration

The shared ACK build applies the optical framework patch series under
`device/huawei/lya_ack/patches/fingerprint-framework-series.json`. The Mali
vendor configuration grants `system_server` panel illumination access and
labels the Huawei HIDL extension as a fingerprint HAL. The Gatekeeper
diagnostic user-ID mapping requires `ro.debuggable=1`.
The framework, Gatekeeper, optical overlay and SELinux policy compiled
for `lineage_lya_ack_mali_gapps-aosp_current-user`. The optical overlay
was built for validation and kept outside the release staging tree.

Kernel `goodix-unified-v1`, build `5f0eafc5107fe7266c22fe223e86bd08a821eb15`,
compiled the Goodix and sensor-hub drivers alongside the installed unified
baseline. A read-only capture matched the prior battery calibration and
the factory light and proximity records. The kernel was verified offline.

`checkvintf` accepted the current signed product metadata. Adding stock
Fingerprint HIDL 2.1 and Gatekeeper HIDL 1.0 made it incompatible because
both interfaces are deprecated at FCM 202604. The verified stock
`udfingerprint.kirin980.so` and `gatekeeper.kirin980.so` export legacy HAL
module descriptors for evaluating in-process AIDL adapters.

The vendor Gatekeeper AIDL V1 adapter opens the original Huawei module,
preserves secure retry timeouts and returns the original hardware token
fields and MAC. Its binary compiled on the signed-user product and the
generated manifest passed `checkvintf` at FCM 202604. The same compatibility
check rejected the stock Keymaster
HIDL 3.0 instance. EMUI 9 and the archived EMUI 12 vendor both declare that
version. The EMUI 9 hardware module exports the Keymaster 2 C HAL and
imports the stock TEEC functions. `prepare_ack_fingerprint_stock.py
--with-keymaster` stages the matching Keymaster service, C module and
VNDK 28 dependencies from the verified EMUI 9 system and vendor images.
The Android 17 `user` Bionic linker resolved the stock Keymaster service,
HIDL implementation and C module under QEMU. The C module also linked
with the current `libkeymaster_portable.so` and its matching C++ and
crypto dependencies. These checks cover ELF relocations before constructors
and leave the TrustedCore session and key operations for device validation.

The KeyMint AIDL V1 service selects the Huawei C module explicitly and
reuses Android's in-process Keymaster translation. It checks hardware
characteristics on key creation and reports an error when the backend
cannot enforce a requested authentication or usage constraint. Existing
platform Keystore compatibility keeps its own software handling. The service
reports hardware `EARLY_BOOT_ONLY` and wrapped storage keys as unsupported.
Gatekeeper and KeyMint AIDL V1 passed FCM 202604 together. The earlier ELF
mapping check passed before relocation. Executing the provider exposed
incompatible EMUI and Android 17 Binder library symbols. The KeyMint adapter
now uses a private VNDK 28 namespace that shares only the Bionic C runtime.
The stock extractor verifies and stages the full legacy dependency closure.
The Vanilla `user` adapter compiled and loaded the stock module and its
legacy Binder libraries in the host probe. Startup stopped at the probe's
deadline while opening the hardware backend. A boot trial needs Android's
legacy `MAX_USES_PER_BOOT` strategy and verification that the Huawei TA
enforces it.

The Goodix AIDL V3 adapter uses the original `udfingerprint.kirin980.so`
module and per-user fingerprint directories prepared by vold. It reports
the verified BOE panel geometry and Class 2 strength. The shared framework
waits for the illumination dot and two fresh panel TE interrupts, then
acknowledges readiness through the AIDL session. The adapter passes the
original hardware tokens and handles the stock template-removal callback.
The stock C ABI exposes no authenticated lockout reset. Qualify lockout
and credential recovery on both release candidates.

The Vanilla `user` service, framework and SELinux policy compiled. Host
Bionic loaded the stock module and reached `/dev/fingerprint` after
resolving an older libbase symbol used by libxcollie. Fingerprint, Gatekeeper
and KeyMint declarations passed FCM 202604 together against the signed
GApps target-files metadata. The handset still runs the diagnostic kernel
without the TrustedCore and fingerprint device nodes.

Both Huawei releases mount the dedicated `secure_storage` partition before
starting the early HALs. Stock EMUI 9 mounted `sdd7` as EXT4 with journaled
data. On ACK boot `187bde1d-a359-42c1-89e5-85a5ccd92687`, build
`c6b574c1bfec2f3721037fdeb6e3041031bf3276`, the preserved partition mounted
in a private namespace with `ro,noload,nodev,nosuid,noexec` and remained
read-only after cleanup. Its full hash differs from the older off-device
copies. The owner-only 32 MiB backup in
`work/ack-fingerprint/release-integration/stock-secure-storage-187bde1d/`
matched the on-device hash. A forced EXT4 check found unset padding at the
end of the inode bitmap. Repairing a private copy changed only the
superblock and inode bitmap blocks, and the repaired copy passed
`e2fsck -fn`. Keep the original byte-for-byte recovery image.

The same boot uses temporary `/metadata` and software KeyMint. Normal
boot needs secure storage available before vold's first KeyMint calls,
with the TrustedCore agents and hardware Keymaster path qualified under
enforcing SELinux.

The signed Android 17 linker loaded the stock `tee_auth_daemon` and libteec
service with their respective private legacy library paths. Their host
processes reached Binder and HwBinder. The shared LYA matrix declares the
stock libteec endpoint required by these agents, and the declaration passed
FCM 202604 with all three AIDL providers. The preserved `sdd7` partition stays
read-only during qualification.

On ACK boot `187bde1d-a359-42c1-89e5-85a5ccd92687`, build
`c6b574c1bfec2f3721037fdeb6e3041031bf3276`, a private EXT4 loop backed by
F2FS userdata retained a marker after sync, unmount and read-only remount.
The trial accepted journaled writes and the backing inode returned
`FSCRYPT_POLICY_ENODATA`. The unmodified 12 MiB empty seed is now at
`/data/unencrypted/lya-trustedcore/secure_storage.img` with root-only access.
The test loop was detached, and the original `sdd7` hash still matched the
private recovery copy. Normal-boot TrustedCore has yet to open this store.

The shared `user` boot profile prepares this store after mounting userdata
and before starting early HALs. A system service reuses a valid backing
inode or copies the verified empty seed on first boot. Init mounts the
journaled loop at `/sec_storage` and applies the platform TEE data label.
The helper checks the mount flags and userdata backing before setting
`sys.lya.trustedcore.storage_ready`. The Vanilla `user` helper and SELinux
policy compiled, and the GApps `user` configuration selects the same
modules. On the diagnostic handset the compiled
helper reused the staged inode, created and reused a fresh seed in a private
mount namespace, and rejected the unmounted store. Both the original
partition and staged seed retained their hashes after cleanup.

Both release products select the OEM runtime and all three AIDL adapters.
Init starts teecd, libteec, the stock authorization daemon and KeyMint after
the mount check. It starts Gatekeeper and Goodix at the later boot event.
The authorization daemon runs in the stock `system_teecd` domain and uses
the vendor libteec HwBinder service. Its multi-user listener and the stock
TUI library require the two control sockets from the EMUI init service.
Signed builds preserve their root ownership, system group and mode 0660.
Linkerconfig selects a private VNDK 28 namespace for the adapter libraries
and separate library search paths for the two standalone OEM daemons.
The release signing script checks the installed runtime against the verified
stock hashes and requires the seed, AIDL services and hardware boot-key
strategy in both products.

The Vanilla `user` providers and SELinux policy compiled. In the Bionic host
probe, all three providers loaded their stock modules. Gatekeeper and KeyMint
reached the TrustedCore socket connection and Goodix tried to open
`/dev/fingerprint`.

`scripts/prepare_ack_signed_user_handoff.py` checks the release AVB keys and
hashtrees and reads back the TrustedCore runtime, init configuration, mount
point and authorization link from the actual EXT4 images before pairing
them with a standalone ramdisk. The supervisor checks both raw image hashes
and starts Android with its normal ADB authorization. The ramdisk omits the diagnostic ADB server
and its public key. The kernel builder selects quiet, enforcing
boot and drops the freezer-only USB and UFS suspend trial for this ramdisk.
The signed supervisor starts the TrustedCore kernel driver after private
modem NV binding and before Android takes over. The kernel package requires
the corresponding startup callback. The archived signed GApps pair passed
AVB verification and compiled with this supervisor. The package check
rejected a kernel symbol list with the callback removed.
The kernel packager verifies the paired image hashes and checks that the
compiled Image embeds the exact ramdisk. It records the kernel build ID for
the handset boot check. The signed kernel profile enables Goodix and requires
the matching TrustedCore source report. Packaging checks their built-in
configuration and driver symbols.
The first stage uses the signed framework and APEXes
directly while retaining the private modem mounts. The archived Camera GApps
image pair verified and the new ramdisk compiled offline. Verify handset boot
and cellular service with the new signed pair.

Readback on diagnostic boot `187bde1d-a359-42c1-89e5-85a5ccd92687` matched the
stored rollback kernel and system byte for byte. The preserved proximity
vendor image matched the full vendor partition with zero padding to the GPT
size. The rollback inventory is under `work/ack-fingerprint/release-integration/`.
That boot also staged all three rollback images under
`/data/unencrypted/lya-ack/signed-user-vanilla`. Every file matched the physical
partition hash and reported `FSCRYPT_POLICY_ENODATA`.
`scripts/stage_ack_signed_user.py` pairs the signed handoff with its kernel
manifest and checks the diagnostic boot identity before uploading. It checks
hashes and Fscrypt policy on the handset and reuses matching staged files on
retry. On diagnostic boot `187bde1d-a359-42c1-89e5-85a5ccd92687`, it verified
the staged Vanilla release with kernel build ID
`9e2695e1ce1de8483f719f23d909887782fc730f`, and the three rollback images.
The native installer checks the staged release and rollback images before
writing, verifies each partition, and writes the kernel last.
`scripts/install_ack_signed_user.py` selects the installer from the current
checkout and binds it to the verified recovery kernel and rollback inventory.
A host test exercised successful installation and recovery from an
interrupted system write with the TrustedCore and recovery ramdisk
partitions preserved.
The installer tracks the booted recovery kernel separately from the prior
release kernel. A host test exercised a GApps install from native recovery
and restored the staged Vanilla kernel. The retained guarded ACK kernel's
image, embedded ramdisk, ADB key, and captured calibration matched the
recovery inputs in `work/ack-fingerprint/release-integration/signed-native-recovery.json`.
Fastboot wrote the retained recovery kernel. Reboot from the eRecovery menu
reached authenticated ADB with the expected recovery build ID. Native boots
`3988a91d-2883-4fac-961f-4555388b2861` and
`c1d9369c-ef96-464d-9089-21b61c71f0f9` exposed ADB briefly. During a later
native boot, full partition readback verified restoration of the previous
optical diagnostic kernel (`c6b574c1bfec2f3721037fdeb6e3041031bf3276`). The
restored kernel reached diagnostic Android ADB, then restarted again before
Android reported boot completion. The temporary SELinux and ART diagnostic
profile applied successfully during one boot. Later boot IDs still changed.
During the loop, the gauge reported 99% at 33.5 °C. Both Huawei diagnostic
rings last recorded `AP_S_PMU` (`0x50`) at 18:46:37 UTC on December 4,
before the recovery trial. A read-only pstore mount had no records. The
restored optical kernel also restarted in a native-only trial, with the
standalone boot marker held, no handoff mounts and userdata read-only.
Native ADB reported different boot IDs before and after the reset. A
verified rename restored the original boot marker. The reset-diagnostic
kernel preserved a panic at 47.52 seconds in `default_handle_fiq`, entered
from CPU0 idle. Its read-only SP805 snapshot showed control `0x3`, reload
`0x1e0000` and a falling counter. The firmware-enabled watchdog was due
to reach its first interrupt at the observed panic. The unified kernel
now adopts the running SP805 and schedules keepalives before its first
stage. Native recovery boot `8364bda3-1e32-4fe1-ab87-a5771fcf864d` reached
129 seconds on one boot with 19 observed watchdog counter reloads.
Both signed kernels were repackaged with SP805 ownership and without
pstore console capture. The installer verified Vanilla's system, vendor
and kernel partitions. On its first boot the display showed init still
waiting for `android.security.maintenance` at 86 seconds, past the former
reset point. The build had yet to reach the lock screen or expose ADB.
The storage helper compared the loop backing path without the `/data`
mount prefix. The corrected helper accepted the canonical path in host
checks and rejected a different image, a non-journaled mount, or an
unmounted store. Both system images and their matched kernels were rebuilt
with the correction and verified against the existing release AVB keys.
Fastboot lost its write status for the recovery kernel, but native recovery
boot `ebecee43-c5b7-4135-8207-cfa0d5a8e942` verified the kernel build ID and
physical partition hash. The installer preserved rollback images and verified
the corrected Vanilla system, vendor and kernel partitions. The first boot
of kernel `8f91212cfbdb094dd689253a0de8d43cc95db062` again showed init waiting
for `android.security.maintenance` with no USB ADB. The display also showed
ueventd permission errors for `/dev/block/loop0` and `/dev/block/loop1`.
Read-only recovery found the existing 12 MiB TrustedCore store with a nonzero
EXT4 mount count. A subsequent boot of the same signed Vanilla images with
capture kernel `15d55f19f70574220331b861b1e8100291e7c27e` showed the journaled
store mounted and the storage-ready action starting the stock services.
Huawei's `teecd` exited after an enforcing SELinux `execmem` denial. The
libteec and authorization services also exited, and the boot log reported
HIDL unavailable. Android 17 filters the default HIDL manager declarations
at LYA's target FCM level. Both user products enable the manager through
`PRODUCT_HIDL_ENABLED` and grant executable memory to the `tee` domain
used by the stock daemon. The compiled user policy passed neverallow checks
and contains no permissive domains. The capture kernel also logged an unsuccessful
default mount namespace switch. The two `-trustedcore-startupfix-target-files.zip`
archives passed AVB and direct policy and manifest readback. Their matched
kernels have the watchdog and quiet release settings. Recovery boot
`e437a3a7-fb40-4a13-afa9-4d8d4a2ae33d` verified the prior and protected
partition hashes, preserved rollback, and verified the updated Vanilla
system, vendor and kernel writes. Its first boot still waited for
`android.security.maintenance`. The display showed four exits each from
`teecd`, `libteec-2-0`, `teeauth` and `vendor.lya-keymint` before boot completed.
The earlier verbose console had no record after the Fastboot round trip.
Restored EMUI boot `1c695e2f-31a5-45d4-ad52-4d610314cb98` registered stock
Keymaster 3.0, Gatekeeper and Huawei libteec and mounted its journaled
TrustedCore store. An Android 9 control app generated a hardware-backed
AES-256 key, encrypted with GCM, and decrypted with the key reloaded from
Android Keystore under enforcing SELinux. It deleted the test key and was
removed. Results are in `work/ack-fingerprint/release-integration/emui9-keystore-control/`.
The stock libteec service requests the passthrough implementation before
registering with hwservicemanager. EMUI 9 places it in `/vendor/lib64/hw`.
The earlier signed archives put it in a private library directory outside
HIDL's search paths. The `-trustedcore-libteec-path-target-files.zip` archives
place the stock module in `/vendor/lib64/hw`; both passed AVB and direct
payload checks. The matching internal Vanilla `libteec-path-log-boot`
handoff adds a bounded logcat file before late-fs to capture any remaining
startup errors. Verify framework boot and live hardware services before
releasing either variant.
After the EMUI userdata reset, the signed handoff needs the two modem working
trees, `modem-nv-v1/raw`, and `.partition-storage-v1` under
`/data/unencrypted/lya-ack`. Native recovery restored all eight raw NV inputs
from the verified off-device snapshot on fresh inodes and checked Fscrypt
policy. The signed handoff starts TrustedCore after the bind, before the
optional diagnostic ADB cleanup. Internal Vanilla kernel
`b8ad50661afca1058d3243e846768f4807d2685b` reached Android init with that order.
The boot capture showed `teeauth` and `vendor.lya-keymint` exiting with
status 1 while vold waited for `android.security.maintenance`. The same boot
reported an Fscrypt `-34` reading the EMUI userdata encryption context on
inode 17, then `mkdir /data/misc/keystore` failed with `EOVERFLOW`. Recovery
confirmed the incompatible metadata and retained 60 existing userdata entries
under `/data/unencrypted/lya-ack/emui9-userdata` by same-filesystem rename.
The next boot verified the journaled store and started its startup logger.
`enter_default_mount_ns` failed, and both `teeauth` and `vendor.lya-keymint`
still exited while vold waited for `android.security.maintenance`.
The signed products can mount their built-in APEXes before userdata is ready.
In that configuration init assigns both roles to one mount namespace. Its
previous switch code still called `setns()` on that namespace, which returns
`EINVAL` while init shares its filesystem state with the property threads.
The shared init patch skips the switch when only one namespace is needed.
A host test exercised the shared, distinct, and private namespace paths,
and the Android `init_second_stage` target compiled.

Native recovery boot `45c14ed1` read the retained startup log. Init could
not relabel the two inherited system and vendor loop nodes from `tmpfs` to
`loop_device` under enforcing SELinux, and apexd and vold were denied access.
The device policy now allows init to apply that block-node label. The
Huawei libteec and authorization executables failed before `main` because
secure exec discarded `LD_LIBRARY_PATH`. KeyMint's private namespace also
failed to resolve `libc.so` through the vendor default namespace. The two
OEM executables now select dedicated linker sections by their installed
directories. The three AIDL adapters keep the standard vendor dependencies
and import the three bionic libraries directly into their private HAL
namespace. The Runtime APEX, all three adapters and the boot policy compiled.
A host linkerconfig test verified the isolated sections, the bionic links
and the unchanged system and vendor sections. Internal Vanilla kernel
`337acf6b60f0a93c9104946d12e2d07f50522cc6` loaded the relocated KeyMint
module under enforcing SELinux. Native recovery read the stored service log
on boot `b60b8357`. SELinux denied `teecd` access to both system
`native_packages.xml` files and the KeyMint process directory. The daemon's
`getpidcon()` call failed, and its allowlist check rejected the caller.
`TEEC_InitializeContext()` then failed with `0xffff0000`, and vold waited
for Keystore maintenance. Android's
Treble policy bars direct access by the vendor daemon to system config
files. The verified client lists now install under vendor config paths
with symlinks at the Huawei paths used by the daemon. The new rules allow
the daemon to inspect the KeyMint caller's procfs metadata. The policy
compiled with neverallow checks, and the built client lists matched the
stock hashes. The variant uses the original client authorization tables
and keeps authorization in the Huawei daemon. The kernel also requires
`process getattr` when `getpidcon()` reads another process's context. The
compiled follow-up policy grants that read to `tee` for `hal_keymint_default`
and adds no process-control permissions. The client-list trial with kernel
`29a03b818617588e440251fd1bf9b64295f113d4` reproduced the `process getattr`
denial at 26 seconds on the boot display. Vold was still waiting for
Keystore maintenance at 57 seconds. The follow-up Vendor image passed AVB
and compiled-policy checks with the same System image. Native recovery boot
`49b533d8` retrieved the client-list service log and confirmed failed
`getpidcon()` with `process getattr` denials. The captured window contained
no denials on the client-list files or the KeyMint process directory. The
follow-up Vendor image and kernel `a9c235e03372ac62184fbf790b128c245ee1db5d`
installed in that same recovery session. At 58 seconds, vold still waited
for Keystore maintenance. Recovery boot `b62cb45b` retrieved the persisted
log. `teecd` now read `u:r:hal_keymint_default:s0` and explicitly rejected
the caller at its native client allowlist. KeyMint then failed to open the
Huawei backend, with `TEEC_InitializeContext()` returning `0xffff0000`.

EMUI 9 boot `1c695e2f` registered `IKeymasterDevice/default` over HwBinder
in Huawei's original `hal_keymaster_default` process and passed the
hardware AES-256-GCM control under enforcing SELinux. The verified stock
service loads its HIDL 3.0 implementation, which selects
`keystore.kirin980.so`. That module calls TrustedCore through Huawei's
`libteec_vendor.so` in the same process. The service binary registers one
Keymaster endpoint. Huawei's separate `ILibteecGlobal` endpoint provides
generic TEE operations.

The AIDL adapter compiled for both `user` targets with an out-of-tree
probe that feeds a remote `IKeymasterDevice/default` handle into Android's
existing `Keymaster3` wrapper. The probe requires HwBinder and retains the
adapter's hardware level check. The original Huawei service would open
the TrustedCore session under its own domain with the original client
list. For both signed target-files sets,
`checkvintf` accepts the stock Keymaster declaration at device FCM 7 with
kernel FCM 202604 and the extracted ACK `6.18.32-lya-early+` configuration.
Device FCM 202604 rejects Keymaster 3.0. Without the explicit kernel level,
FCM 7 has no entry for the ACK kernel. The unmodified Vanilla archive also
declares the deprecated Media CAS 1.2 HAL at FCM 202604. The signed archives
and device used for this investigation remain unchanged. The remote adapter
and original service still need a signed Android 17 boot and a hardware key
test under enforcing SELinux.

Both `user` products now stage the verified Huawei executable and declare
its Keymaster 3.0 instance. The AIDL adapter requires a remote HwBinder
handle and the original service retains its own TrustedCore session. The
signed ACK build reports its Android 17 kernel level through the
`-android17-0-lya-early` release suffix, as required by `assemble_vintf` for
a device manifest at FCM 7. Both metadata sets passed `checkvintf` with
this release format and the extracted ACK configuration. Bionic loaded
the original service, HIDL implementation and C module in the host probe
using the staged legacy libraries. The Vanilla adapter, Runtime APEX and
SELinux policy built successfully. The compiled policy permits the AIDL
adapter's HwBinder call and grants the original Keymaster service access to
the TrustedCore socket. The internal signed Vanilla image and matched
kernel `20de63b29981f4b9f769a5bcb4d36e55c84277ca` passed AVB and VINTF checks.
Native recovery boot `b62cb45b` staged the image set and matched fresh
calibration. The installer stopped at 23% battery before writing the boot
partitions. After charging, the updated cycle count was embedded in kernel
`d1a66921be1be92bef72933d079309f76875bad1`. The matched pair passed VINTF.
Recovery boot `ca157912` installed the three images in a device-local job
after a USB interruption aborted the first attempt during preflight. The
boot capture shows the original Huawei binary running in
`hal_keymaster_default` under enforcing SELinux. Vold was still waiting
for `android.security.maintenance` at kernel time 49 seconds, and Android
ADB did not enumerate. Recovery boot `d2f2bb3c` retrieved the persisted log.
The original HIDL service loads the Huawei Keymaster module, reaches
`teecd`, and is rejected by its native client allowlist even though the
daemon reads `u:r:hal_keymaster_default:s0`. The TEEC context fails with
`0xffff0000`; the HIDL endpoint never registers. The property denials in
this window name Huawei's `hwlog.remotedebug` logging property.

The signed trial's Keymaster binary, implementation, legacy C module,
`teecd` and three client-list files match the verified EMUI 9 inputs.
That trial placed the executable under `/vendor/bin/lya-keymaster/` for
its private linker section. Both current `user` configurations install
the verified binary at Huawei's `/vendor/bin/hw/` path. Linkerconfig scopes
the legacy libraries to the full executable path. The Vanilla build
verified the original binary hash at that path. All six ARM64 linker
configuration tests passed, including the sibling executable check. The
signed Vanilla trial passed VINTF with kernel
`31da9f7ff0b8851e0c1af8b00ff59dafed486f4e`. Native recovery boot
`d2f2bb3c` confirmed successful installation of System, Vendor and kernel,
then started the normal boot. The display showed vold still waiting for
`android.security.maintenance` at kernel time 315 seconds. Android ADB
did not enumerate. The executable path correction alone did not unblock
the boot. Authenticated recovery boot `4e7d79c2` read both rotated startup
files from a read-only F2FS mount. All 163,914 bytes were zero, and the
pstore mount was empty. The first failing service on this build remains
unverified. The next internal Vanilla image takes two bounded snapshots
of the authentication logs and syncs each to storage. Host checks verified
the init syntax, the signed System payload and the unchanged Vendor hash.
The pair passed VINTF with kernel `dc3257ce809c1cfa54c881ed05d30d49a19aee1d`.
After charging, the updated battery state was embedded in kernel
`0518527f5665a5269808a8fd18ef4bc351572605`. The recalibrated pair passed
VINTF and installed from native recovery boot `a2dfa6ff`. The boot
recording shows the original Keymaster executable at `/vendor/bin/hw/`
running as `hal_keymaster_default` under enforcing SELinux. Vold still
waited for `android.security.maintenance` at kernel time 179 seconds, and
Android ADB did not enumerate. Authenticated recovery boot `88b7caf0`
retrieved both synced snapshots from Android boot `6098ac8b`. Across six
Keymaster starts, the stock service found the Huawei Keymaster2 module.
`teecd` rejected its `hal_keymaster_default` caller, while the module logged
`hisi_km_open success`. The subsequent configure call failed to open the
Keymaster session with `start app error`, result `0xd` and origin `1`.
The HIDL endpoint did not register, and Keystore2 repeatedly found no
KeyMint instance. The original executable path moved the observed failure
from context initialization to preparing the Keymaster session. The effect
of the daemon rejection on subsequent session authentication is unverified.

The verified EMUI 9 `libteec_vendor.so` returns `0xd`, origin `1`, when
its two application-start attempts fail before the open-session ioctl.
The stock Keymaster module requests `07070707-0707-0707-0707-070707070707`.
The hash-matched EMUI 9 vendor image has no corresponding `.sec` file in
the library's `/vendor/bin` search path. The original EMUI driver looks up
the UUID before loading an external image. HarmonyOS 4 adds a file-type
field at offset zero in the same-sized ioctl. The ACK port recognized the
legacy Goodix and Gatekeeper layouts, while the Keymaster UUID was read as
an invalid file type. ACK now sends the stock Keymaster zero-length lookup
through the existing TrustedCore query. Host checks covered firmware
errors, malformed requests and the existing Gatekeeper and current-format
load paths. The selected modem and TEE objects compiled, and kernel
`5f444b4df07b45e71ab1368cb900b6cb4a683c1b` passed VINTF with the existing
signed snapshot images. Recovery boot `88b7caf0` installed the kernel alone.
The recorded boot still waited for Keystore maintenance at kernel time 58
seconds and exposed no Android ADB. Recovery boot `54ad6027` retrieved both
snapshots from Android boot `4cd3cf77`. The stock provider logged its first
hardware session, successful configuration and registration of
`IKeymasterDevice/default` over HwBinder. The daemon still reported a caller
rejection. Keystore2 found no `IKeyMintDevice/default` in four retries.
The signed Vendor image placed KeyMint, Gatekeeper and Goodix under
`/vendor/bin/hw/lya-auth/`, while all three installed init files named the
old executable paths. The current source init files use the installed
locations. The signing and handoff verifiers now reject each mismatched
provider path. Host checks reproduced the rejection on the signed trial
and checked all three paths independently.

The repacked Vanilla Vendor passed AVB and the path checks with the
existing signed System. VINTF passed with kernel
`b41624e96c79a6bc19f5f82c7ff46b2adc0b4d01`. Recovery boot `54ad6027`
installed Vendor and kernel. Recovery boot `4ceca0f8` retrieved the
synced logs from Android boot `e95ea8f2`. Keystore2 found the AIDL KeyMint
provider on retry, identified it as a trusted environment and registered
maintenance. The stock Keymaster generated the boot-level key and completed
the corresponding `begin` and `finish` calls. Keymaster 3.0 has no
`earlyBootEnded` implementation. APEX activated with 43 modules.

A later capture showed repeated service restarts and a lookup for the missing
`IGatekeeper/default` instance. No Android UI or ADB was observed. Recovery
retrieved 32 SurfaceFlinger reports, all aborting in
`SkiaGLRenderEngine::chooseEglConfig`. The signed System selects Mesa EGL
and Panfrost and the signed Vendor contains the matching EGL libraries.
The trial kernel and its inherited supervisor gate instead expected Huawei
KBase. Signed handoff preparation now selects the Panfrost binding at the
gate. The signed kernel builder and packager require Panfrost, and staging
rejects earlier KBase bundles.

Panfrost kernel `b0473c54bb3ea6d0957dac8e1ebc572017d2cb43` passed VINTF
and was installed from recovery with the same signed partitions. The
screen stayed on the native boot console throughout the capture. The
embedded setup script still waited for `/dev/mali0` before it could call
the supervisor gate. Signed setup now checks the Panfrost binding, its
DRM render node and the display binding before mounting Android storage.
The generated setup passed host checks for the expected binding and for
missing and mismatched devices.

Kernel `8a3da654bf115f06ccf4087fdf34c3e2ac3662dc` passed VINTF with the
corrected setup and the same signed partitions. After the Fastboot
install, the phone reached the LineageOS animation. The animation was
still running six minutes later, with no Android ADB over the normal
data cable. Recovery boot `24093431` retrieved startup snapshots and 155
matching `system_server_crash` reports from Android boot `78b7185f`.
Keystore2 registered and selected the trusted-environment KeyMint provider.
The legacy keymaster also returned `0xffff0000` from a later HMAC key
generation request in that boot.
The framework restarted repeatedly while constructing `BiometricService`,
which could not obtain the system Gatekeeper Binder service. AOSP's
`gatekeeperd` waits for the declared vendor HAL before publishing that
Binder service. The current reports do not establish why the vendor HAL
is absent. Gatekeeper and credential-bound key tests remain open.

The internal follow-up kept the same Vendor and passed AVB and VINTF checks
with kernel `8d91040047081d8795a54524e161cb095d774571`. Recovery boot
`4ddc2dc2` retrieved both snapshots from Android boot `bc203587`. Under
enforcing SELinux, init started the relocated vendor Gatekeeper and Goodix
executables. Both exited with status 1 before registering and repeated the
failure on restart. `gatekeeperd` waited for the declared AIDL instance.
The retained log did not contain either executable's failure message. The
installed Runtime APEX contains the LYA authentication linker mapping.
Android started `adbd` through the legacy USB trigger with
`sys.usb.configfs=0`, so that start did not give the host Android ADB.
The next internal System separates the Android and kernel buffers so init
messages cannot consume the service-log budget. The archived target files
passed AVB and VINTF with the same Vendor. Recovery boot `18d3d75d`
installed the System and kernel
`e2f92fdde70309a2b80f1f7ab2b5d7bf25c02a43` after refreshing the battery
capture. The device reached the LineageOS animation without Android ADB.
Recovery boot `35665da1` retrieved both snapshots from Android boot
`b7980a2c`. The two vendor services reported that their legacy modules
could not resolve `libc.so` in the dynamically created namespace
`lya-trustedcore-v28`. Both installed executables contained the earlier
namespace creation code. The current source and compiled providers use
the exported `lya_trustedcore` namespace in Runtime linkerconfig. Signing
and handoff validation now reject either obsolete provider. The matching
Vendor kept the same direct dependencies in both replacement executables
and passed AVB and VINTF with kernel `8374b49f873bb71f16e227f082f0f1cae4718f2f`.
Recovery boot `35665da1` installed Vendor and kernel with the same signed
System. Recovery boot `346e268e` retrieved the logs from Android boot
`5f766e0d`. Both Huawei modules loaded and called `teecd`, but enforcing
SELinux denied access to the callers' procfs directories. The daemon's
`getpidcon()` calls failed, so both providers exited before registration.
The missing Gatekeeper service caused `system_server` to restart. The
shared vendor policy grants `tee` directory traversal, file reads and
process context reads for the Gatekeeper and fingerprint domains. The
policy compiled with neverallow checks against the signed System. The
matched Vanilla candidate passed AVB and VINTF checks. Native recovery
boot `346e268e` installed Vendor and kernel
`c94fc8822e6c579f6203a77f0a2e697ca9fedb61`. The phone reached the LineageOS
animation without exposing Android ADB. Recovery boot `9fc46312` retrieved
both snapshots from Android boot `aff09167`. `teecd` read both callers'
SELinux contexts, then explicitly rejected both at its native client check.
SELinux separately denied `getattr` on the callers' procfs `cmdline` files.
Goodix opened `/dev/fingerprint` before the TrustedCore failure. The
missing Gatekeeper service still caused `system_server` to restart.

A host check replaced the two AIDL declarations in the extracted Vanilla
metadata with the stock Gatekeeper HIDL 1.0 and fingerprint HIDL 2.1
instances. Both passed VINTF together at device FCM 7 with kernel FCM
202604. The Android 17 Bionic linker also resolved both stock service
binaries and their three HAL modules with the legacy dependencies on the
host. The framework retains Gatekeeper's HIDL fallback and the fingerprint
HIDL adapter.

Both `user` configurations now declare the original Huawei Gatekeeper 1.0
service and start its verified EMUI 9 executable after TrustedCore storage.
Linkerconfig selects the legacy libraries by exact executable path. The
signed preflight checks registration over HwBinder and rejects the obsolete
AIDL declaration during packaging. The linker's configuration test and
the policy compiler passed. The repacked Runtime APEX retains both release
signing keys and changes only `bin/linkerconfig` in its payload. The first
device trial isolates Gatekeeper before switching the Goodix provider.
The signed Vanilla images and kernel `8cab2dcfd870d027dc6ad1b51da7fd9cec4b3148`
passed AVB and VINTF checks. Native recovery boot `9fc46312` installed
System, Vendor and kernel after matching fresh battery and sensor calibration.
That trial reached the LineageOS animation and exposed no Android ADB.
Recovery boot `3504f7be` recovered both snapshots from Android boot
`d747f7d8`. The original Gatekeeper process stayed running, and the
framework advanced past BiometricService startup to boot phase 600 and
SystemUI startup. The capture did not directly enumerate the HIDL endpoint.
LockSettings then failed to create the synthetic-password protector for
user 0. Both AES-GCM key imports, with and without rollback resistance,
reached the Huawei Keymaster trusted application and returned `0xffff0000`
with origin `4`. Keystore2 propagated `-65536` and `system_server` exited.
Goodix still exits before registration on this Gatekeeper-only trial.

AOSP 9 also uses a raw AES-GCM import for a decrypt-only synthetic-password
protector. Its caller lets the provider choose the AES key size. Android 17
explicitly uses 256 bits. Both Keystore implementations support a 96-bit
minimum GCM tag. The adapter reports the underlying Keymaster version in
`getHardwareInfo`, but Keystore2 uses the declared AIDL interface version
for a registered KeyMint service. It treats this adapter as version 100 and
appends `CREATION_DATETIME` to key-creation requests.
[AOSP 9 protector](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/android-9.0.0_r1/services/core/java/com/android/server/locksettings/SyntheticPasswordCrypto.java)
[AOSP 9 AES parameters](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/android-9.0.0_r1/keystore/java/android/security/keystore/AndroidKeyStoreAuthenticatedAESCipherSpi.java)

The off-image Keystore probe now supports API 28 and later. Its
`import-control` mode compares hardware AES-256-GCM generation, raw
decrypt-only imports at 128 and 256 bits, and a raw 256-bit import allowing
both purposes. Each test uses a disposable alias, checks hardware backing
and verifies decryption of a known ciphertext. This tests the public
no-credential import path corresponding to the fallback without rollback
resistance. EMUI 9.1.0.358(C432), boot `c74fa7d7`, ran all four cases with
enforcing SELinux and confirmed hardware backing for every key. Huawei's
Keymaster service logged three successful imports on a repeat run. The
missing `07070707-0707-0707-0707-070707070707.sec` lookup also appeared on
the successful stock path. The four Huawei libraries in that path (the
Keymaster 3.0 implementation, Kirin 980 module, `libkeymaster3device.so`
and `libteec_vendor.so`) match their counterparts in the signed Vanilla
Vendor by SHA-256. Evidence is under
`work/ack-fingerprint/release-integration/emui9-aes-import-control-c74fa7d7*`.

AOSP 9 appends `MIN_MAC_LENGTH` after `NO_AUTH_REQUIRED` for the
decrypt-only control. Android 17 adds it before `BLOCK_MODE`. AOSP 9's
Keystore forwards the supplied authorizations to the HAL and records the
critical-encryption flag in its own key blob. On EMUI boot `c74fa7d7`,
`pie-import-order` submitted both orders to the legacy Keystore with the
same disposable AES-256 key and the same six authorizations. Huawei's
HAL accepted both requests. Both imported keys reported secure hardware,
256 bits and decrypt-only purpose, and recovered the same plaintext.
Build this temporary control with `--pie-import-order`, which targets
API 27 to use Pie's legacy Keystore compatibility interface. The probe
deletes its disposable aliases. The standard APK still targets API 37 and its
four import-control cases passed on the same boot. Evidence is under
`work/ack-fingerprint/release-integration/emui9-aes-import-order-v3-c74fa7d7*`.
[AOSP 9 import arguments](https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/android-9.0.0_r1/keystore/java/android/security/keystore/AndroidKeyStoreSpi.java)
[AOSP 9 Keystore service](https://android.googlesource.com/platform/system/security/+/android-9.0.0_r30/keystore/key_store_service.cpp#994)

On the same EMUI boot, adding only `CREATION_DATETIME` to the Android 17
parameter order reproduced `TEE_ImportKey` failure `0xffff0000`, origin 4,
and the app saw `-65536`. An equivalent HMAC-SHA256 generation control
also completed a hardware-backed MAC without the timestamp, then failed
with the same TrustedCore error when the timestamp was included. These are
the two operations previously observed failing on ACK. The shared Huawei
adapter omits the informational tag for AES import and HMAC generation.
The original request still drives hardware authorization validation.
Keystore2 records the key creation date separately. The fixed adapter
compiled and linked for AArch64 against the frozen KeyMint V1 and Keymaster
3.0 interfaces. The signed Vanilla trial repacked only the adapter and the
Vendor AVB chain. It passed image, AVB and handoff verification, and its
target files were archived by SHA-256 as `vanilla-keymaster-creation-time-v1`.
The matched kernel `ecba72b6ebd607c1d444f30b1db023b8b63041ab` passed
VINTF and installed with the signed images in native recovery boot
`e390e759`. The former EMUI userdata tree was moved aside under
`/data/unencrypted/lya-ack/previous-emui9-userdata` for the fresh Android
17 data layout. The installed trial reached the LineageOS animation and
remained there without Android ADB. Recovery boot `76ad1b2a` retrieved
both snapshots from Android boot `171978b0`. The framework reached boot
phase 600. Both protector attempts failed in `NeedLoadApp` while opening
the Huawei Keymaster session, with result `0xd`, origin 1. The earlier
Vanilla failure returned `0xffff0000`, origin 4, during the import command
itself. The new trial did not reach that command. Recovery counted 174
`system_server_crash` reports and found no prior kernel trace in pstore.

HarmonyOS 4 `drivers/hisi/tzdriver/core/session_manager.c` at SHA-256
`811d1b26fa1f73e829d3cc5801d1919c12c29ee3464cdda9f3a36df42fb3415e`
matches EMUI 9's 4 KiB in/out resident-app query and distinguishes three
outcomes: resident, load required, and SMC error. ACK translates the
EMUI request layout and uses the installed-firmware mailbox transport.
The shipped `libteec_vendor.so` issues the 32-byte EMUI load ioctl with
zero size and address when the named image is absent. EMUI 9 logged the
same missing file on successful imports.
The internal trial with kernel `4a339c0e` reached the LineageOS animation
without Android ADB. Recovery boot `a34eb33e` retrieved both snapshots
from Android boot `5e364a48`. In both captures, `libteec_vendor.so`
reported a failed load ioctl and a failed fallback, then returned `0xd`,
origin 1, to the Keymaster session caller. The snapshot's `logcat` tag
selector admitted only init and auditd, so the subsequent message filter
could never capture the driver's results. Both captures now admit all
kernel tags before applying the existing bounded message filter. A
fixture verified that each command retains a representative `tzdriver`
error line. The corrected System passed AVB and the matched kernel
`6fc9d61e` passed VINTF. Recovery boot `a34eb33e` installed the pair after
a fresh calibration comparison. The boot capture showed the LineageOS
animation and the host did not see Android ADB. Recovery boot `51c75e15`
retrieved both corrected snapshots from Android boot `5e6dabda`. The first
transport failure occurred when Keymaster command `0x4` returned
`IMPORT_PARAMETER_MISMATCH` (`0xffffffd4`, trusted-app origin) with changed
operation metadata. The validation failure quarantined the mailbox. The
later resident-app requests returned `-ENOMEM` because the quarantined
mailbox rejects allocations.

HarmonyOS 4 `core/gp_ops.c` (`5cf5d35082b28e001f85ce1ccc2a3f8dcfca3c67aca4b5b162d8acb2a85e4a1e`)
and EMUI 9 `gp_ops.c` (`97bd35a73cf316dae93a2ae23858441c631c19f735cecdee8e53f8e87091afbd`)
read output from the originally allocated command pack on success and
handle short-buffer lengths separately. ACK now keeps that original
operation address for the specific Keymaster import-mismatch reply and
returns the firmware error to the caller. The host regression reproduces
the discarded reply and verifies that the next exchange can complete.
The patched kernel `0f2902aff1a388d7de435699d439eae652385ac8` passed VINTF
with the same signed diagnostic System and Vendor. Recovery boot `51c75e15`
installed the kernel after refreshing the calibration. At 77 seconds into
the boot recording, Vanilla displayed the LineageOS setup wizard. Android
ADB did not enumerate, so live KeyMint and credential-bound key checks
remain open. EMUI evidence is under
`work/ack-fingerprint/release-integration/emui9-key-creation-timestamp-c74fa7d7*`.
Installation, display and startup evidence is under
`work/ack-fingerprint/release-integration/keymint-creation-time/`.

For the second variant, `ack-signed-user-stage-native.sh` mounts only userdata
and verifies the installed system and vendor rollback copies. The stager's
`--native` mode checks the recovery build ID and transfers the signed images
and prior release kernel. A host test exercised staging, installation, and
Vanilla restoration through that route. The kernel job can capture and verify
the battery and sensor calibration through the authenticated native serial.

Build the temporary acceptance APK with `scripts/build_ack_keystore_probe.py`.
On diagnostic boot `187bde1d-a359-42c1-89e5-85a5ccd92687`, its `check` mode
reported `SECURITY_LEVEL_SOFTWARE` and failed the hardware check. Its
`provision` mode rejected the diagnostic build type before generating keys.

On each signed build, run `python3 scripts/verify_ack_signed_auth_device.py
<target-files.zip> preflight` from an authorized ADB shell. It checks matching
system and vendor fingerprints, init and VINTF files, enforcing SELinux, the
journaled TrustedCore mount and live daemon and AIDL status. The report includes
the boot ID. The signed handoff verifier checks private binaries offline. Install the
temporary APK and use the same command with `provision` within 30 seconds of
device-credential unlock. Reboot the same build. After the credential
authorization expires, run `verify-expired`. The unbound key must decrypt the
stored ciphertext, and the bound key must reject the expired credential.
Unlock again with the device credential and run `verify-unlocked` within 30
seconds. Both keys must report `TRUSTED_ENVIRONMENT`, and the bound key must
report hardware credential enforcement and decrypt the original ciphertext.
Finish with `cleanup` and uninstall the probe.

Qualify the fingerprint and hardware KeyMint AIDL providers, then test
credential verification, Goodix enrollment and unlock, and use of
authentication-bound keys after reboot in both signed `user` builds.

## Acceptance

Verify real touch and optical capture, completion of enrollment in Settings,
successful unlock with the enrolled finger, rejection of a different finger,
and brightness restoration after success, cancel and screen-off.
