# LSM6DSM accelerometer and gyroscope

The Mate 20 Pro exposes its ST LSM6DSM through Kirin 980 sensor-hub
I²C1 at address `0x6a`. Rooted EMUI 9 lists both sensors from this chip.
Its live device tree selects driver IDs `0x22` and `0x24` and maps the
chip axes to `-Y, X, Z` for both streams. The installed kernel's sensor
table uses 112-byte accelerometer and 82-byte gyroscope configurations.
The stock HAL's sensor protocol version is 15. It converts accelerometer
samples in thousandths of a 1/1024 g unit and gyroscope samples in
millidegrees per second to Android SI units.

The newer official HarmonyOS 4 `drivers/huawei_platform/inputhub/default`
sources use the same detect → file load → configure sequence. The
driver keeps the live EMUI 9 board settings and installed firmware ABI.
The installed binary and HarmonyOS 4 agree on shared-memory tag `0x8e`.
The public EMUI 9 source enum omits a preceding log tag. Its resulting
`0x8d` let inline flush records through while losing continuous samples.

| HarmonyOS 4 file and function | SHA-256 |
| --- | --- |
| `acc/acc_detect.c`, `read_acc_data_from_dts` | `38c09d0fb8284acba8e99dfe9d805ac281ef4e0d8a05a670746dec998b5fb04d` |
| `gyro/gyro_detect.c`, `read_gyro_data_from_dts` | `f2939bd71fded3d32926a9674d37496ce89e6e0c33821d7b2482114ea4741d82` |
| `contexthub_route.c`, `inputhub_process_sensor_report` | `491c77b3b6acc666eabeca55976fdd8572ce66c84de3b5eb5636319b3f0a32b0` |

## Diagnostic profile

Start with `python3 scripts/start_android17.py --motion`. The launcher
reads the phone's accelerometer, gyro and gyro temperature factory NV
records through the stock read-only interface. The private capture stays
under `work/`. The unified ACK driver checks WHO_AM_I, starts the shared
firmware, sends the live board layout and offsets and exposes the two
non-wake-up streams to the Sensors AIDL v3 HAL. The matched vendor image
declares both Android features. SensorService owns app subscriptions.

The EMUI reference SensorManager probe received 151 accelerometer and
143 gyro events in three seconds at 50 Hz. At rest it measured a median
acceleration magnitude of 9.882 m/s² and angular rate of 0.00070 rad/s.

## On-device validation

Android 17 boot `71e3d9d9-fd57-4834-a997-2e320334cd93`, unified ACK
build `653ef93ab24707d713716e110bb60fed26f035a3`, registered Sensors
AIDL v3 and both LSM6DSM features. SensorManager received 250
accelerometer and 243 gyroscope events in five seconds. Both streams
held sample intervals between 19.90 and 20.10 ms after startup. The
median at rest was 9.872 m/s² for acceleration magnitude and
0.00072 rad/s for angular rate. A fresh three-second subscription on the
same boot received another 150 accelerometer and 142 gyroscope events.
The probe also received both streams as shell UID 2000, with 151
accelerometer and 144 gyroscope events in three seconds.
The guarded start verified the restored stock kernel and ramdisk before
Android handoff. Raw captures are under `work/ack-motion/`.

The diagnostic profile uses permissive SELinux. The shared signed `user`
product starts the existing hub from the system-UID Sensors HAL. Init starts
the service asynchronously after `post-fs-data`. Enforcing policy grants
access to the hub start attribute, the motion event node and its ioctls,
and the FMQs supplied by SensorService. The signed handoff requires the
matching motion, light and proximity calibration inputs at kernel build time.

## Acceptance

Build the app-facing probe with
`python3 scripts/build_ack_motion_hal.py --probe work/ack-motion`.
Run `lya-check-motion` with the capture duration in seconds on the
verified Android 17 boot. It subscribes through SensorManager at 50 Hz
and emits sensor timestamps, delivery times and three-axis SI values.

A controlled physical tilt and turn remain to be checked for axis
direction, angular response and the return to rest.

## Ambient light and proximity

The archived EMUI 9 boot detected the Avago APDS9253 (chip ID `0xc2` at
`0x52`) and ams TMF8701 time-of-flight sensor (chip ID `0x07` at `0x41`)
on sensor-hub I²C0. `replace_by_tof=1` skipped PA224 detection. The
HarmonyOS 4 `als/als_detect.c:read_als_data_from_dts` (`f8e7428327d15557450de0212e18b2038db8db059acb05026a4114652652518f`)
supports APDS9253. Its `sensor_detect.c:read_tof_data_from_dts`
(`4b0a819238ab3b2432a0febdc300a0bf39a05db73b68e4104229d5c76395839c`)
maps TMF8701 to the proximity path as in EMUI 9. The stock detection capture
is under `work/kernel-early-diag/stock-control/boot-logs/early/`.

The ACK light path uses the existing hub transport and Sensors AIDL v3 HAL.
It checks the APDS9253 ID, loads file `0x29`, sends the installed EMUI 9
102-byte ALS configuration plus its subcommand, and supplies the 14-byte
factory `LSENSOR` offset. The installed kernel's coefficient row 54 matches
HarmonyOS 4 `als/als_para_table_avago.c` (`521b31950a843feb5ee98d4773e250f1e20f1e5824fbf35d0c18711a6892c651`).
HarmonyOS 4 `als/als_channel.c` (`fb7745bd8f9149c7c001df51f376f66c02726eb3fd5a23963b78a1ab8238a957`)
also sends the dark-noise offset for LYA. The HAL exposes light on change
after a successful probe and configuration. It keeps both motion handles.

`scripts/capture_lya_light_calibration.py` retains only LSENSOR from the newest
CRC-valid runtime NVME slot on the verified standalone handset. Keep the
private capture under `work/` and pass it as `LYA_LIGHT_CALIBRATION` alongside
the existing `LYA_MOTION_CALIBRATION`. `scripts/prepare_ack_light_vendor.py`
derives the vendor image and handoff from the installed standalone pair.
Use the resulting archive as `LYA_WIFI_HANDOFF_CPIO` in the matching unified
build. The native supervisor and mount script both verify hashes for the HAL,
feature XML and platform-signed overlay before handing off to Android. The
overlay's 13 lux/brightness points match the stock BOE R66451 VN2
`DefaultBrightnessPoints` table.

Android 17 with Google Apps booted on kernel
`6ed03ac438da5fdfc3a0c2bf529c92a90a525596` (boot
`952efec1-c388-4f03-abfc-9146908de675`) with kernel taint zero and
`LYA_USB_SOURCE_MANAGED=1`. The hub identified APDS9253 and configured it
with the factory record. Android's Sensors HAL registered all three sensors,
the native SensorManager probe read live lux, and Display settings showed
Adaptive Brightness enabled. The installed system and vendor loops were
read-only and Android reported charging on the PC USB port after startup.
During the physical cover and uncover test, the app-facing sensor read
227–307 lux, then 4–17 lux, then 176–279 lux. Applied panel brightness
changed from 3251 to 2191 and back to 3224 on the 4095-step scale.
After a screen-off and wake cycle, Android resumed automatic brightness
and delivered fresh 297–321 lux readings. Evidence is in
`work/ack-ambient-light/`.

### TMF8701 proximity

The installed EMUI 9 kernel configures the 76-byte logical proximity record
on tag 5 and the 24-byte TMF8701 record on tag 31. The live LYA device tree
selects firmware file `0x63` and sets all four ToF calibration thresholds to
10000. Stock loads the sensor firmware after both records, then sends 47 bytes
of factory `PSENSOR` data from NV record 334 on tag 31. The working boot log
confirms both configuration replies and the firmware download command. The
stock image used to check the wire layout hashes to
`b5200eac22f7619149461ab394fde6b21e813de16f6b4dcd28b8259eebe915de`.

HarmonyOS 4 `sensor_detect.c:sensor_set_fw_load` retains the download sequence,
`sensor_config.c:send_tof_calibrate_data_to_mcu`
(`8c76bbaa381e5bb412b1233362497f41e6e6040a27db46d7112b4181a49ab8af`)
retains the acknowledged offset command, and
`contexthub_route.c:process_ps_report` confirms zero for near and nonzero for
far. The ACK driver uses the installed layout, enables tag 5 on demand and
arms the sensor-hub mailbox as a wake IRQ while subscribed. Android publishes the states as
0 and 5 cm through the on-change wake-up sensor and acknowledges events
through the Sensors HAL wake-lock queue.

Use `capture_lya_light_calibration.py --proximity --boot-id <boot-uuid>
--kernel-notes-sha <verified-digest> --output <private-directory>` on the
verified standalone build. Pass that capture as `LYA_PROXIMITY_CALIBRATION`
to the unified kernel build and use `prepare_ack_light_vendor.py --proximity`
for the matched vendor and handoff. The packager checks that the proximity
feature declaration matches the embedded offset and wake IRQ.

Use `lya-check-motion --proximity <seconds>` for physical cover and uncover
events through SensorManager. Use Android's `cmd power set-prox` to exercise
display blanking and wake through the same proximity wake lock as the dialer.

Android 17 with Google Apps booted kernel
`c6b574c1bfec2f3721037fdeb6e3041031bf3276` (boot
`187bde1d-a359-42c1-89e5-85a5ccd92687`). The hub read chip ID `0x07`
and acknowledged the board configuration and factory calibration. Android
advertised the proximity feature, listed four hardware sensors and delivered
the initial 5 cm reading through the wake-up SensorManager subscription.
The mailbox wake source enabled during the proximity subscription and
disabled when the test released it. Accelerometer, gyroscope and ambient
light continued delivering samples on the same boot. The kernel and vendor
readbacks matched their paired build. Evidence is under
`work/ack-proximity/`.

On that same boot, the physical notch test delivered alternating 0 cm
and 5 cm events through SensorManager. Android's proximity wake lock
blanked the panel at 0 cm and restored it at 5 cm. The panel backlight
read 0 while covered and returned to 2475 on the first uncover, and the
owner confirmed that the display came back. Evidence is under
`work/ack-proximity/physical.OUQFZsTp/`.

## BMP380 barometer

EMUI 9 detects chip ID `0x50` at `0x77` on hub I²C0. The installed kernel's
`airpress` table entry is tag `0x0a` and uses an 80-byte record. The stock
DT selects file `0x52`, a 500 ms polling interval and the board's touch
calibration fields. HarmonyOS 4 retains this configuration in
`airpress/airpress_detect.c:read_airpress_data_from_dts` (`955adcff39cc335bfc69eb2550f49a51edb809d66b74f2595a4eb600287ed2f8`)
and the four-byte AIRDATA offset in `airpress/airpress_channel.c:send_airpress_calibrate_data_to_mcu`
(`cf876eeaae9cf7fda4423feb065909a5c0b8bf0233d92d33d59ea3e36c24c3a6`).
[Stock detection](../work/kernel-early-diag/stock-control/boot-logs/early/dmesg.txt#L4506)

ACK selects the file after successful identification and supplies the
factory offset from NV record 332. The Sensors AIDL v3 HAL exposes a
continuous non-wake-up stream after successful hub configuration. It
converts the hub's fixed-point pascals to hPa using the installed EMUI HAL's
factor of `1 / (2048 × 100)`. The configured range follows the BMP380 rating.
[Bosch sensor specifications](https://www.bosch-sensortec.com/media/boschsensortec/downloads/product_flyer/bst-bmp380-fl000.pdf#page=1)

The host build verified the emitted 84-byte configuration against the
installed EMUI kernel and DT. The DT staging checks covered configurations
with and without an AIRDATA capture. Both compact signed trials passed AVB,
exact reconstruction and VINTF against the reference ACK kernel. Their vendor
policies grant the Sensors HAL the pressure capability ioctl and passed
enforcing policy compilation.
[Vanilla pressure trial](../work/ack-fingerprint/release-integration/vanilla-r18-pressure-test/verified-package.json) ·
[GApps pressure trial](../work/ack-fingerprint/release-integration/gapps-r18-pressure-test/verified-package.json)

Use the existing factory capture tool with `--pressure` and pass the resulting `capture.json` as
`LYA_PRESSURE_CALIBRATION` alongside the motion capture. The kernel packager
checks that a signed pressure trial embeds that offset in its device tree.
Use `lya-check-motion --pressure <seconds>` to compare SensorManager readings
against reference pressure at the same height and during a measured
altitude change. Qualify both signed builds before advertising the Android
barometer feature.

## AK09918 magnetometer

EMUI 9 detects AKM company ID `0x48` at `0x0c` on hub I²C0. ACK also checks
device ID `0x0c` in WIA2. The installed kernel selects firmware file `0x43`,
tag `0x03` and a 102-byte configuration record. The LYA DT maps the axes
to `Y, X, -Z`, selects calibration method 2 and supplies a 27-byte soft-iron
matrix. The AK09918 uses its internal reset. The ACK record keeps the GPIO
fields at their default values. [AKM datasheet](https://cdn.sparkfun.com/assets/d/a/e/4/5/AK09918C_Datasheet.pdf)

HarmonyOS 4 `mag/mag_detect.c:read_mag_data_from_dts`
(`487dbf87b548c172c2096942f4e8cffbf15cd3b02785b2a71e97fd50ab6bf38d`)
retains the axis and soft-iron configuration. Its
`mag/mag_channel.c:send_mag_calibrate_data_to_mcu`
(`7474d701179ac193949b88c57a77597053aaa1219fa4ede7b6ec9df47173702f`)
retains the stock offset command. The LYA DT selects the standard 12-byte
`msensor` record, NV item 233. ACK loads that saved calibration after
configuring the hub. SensorManager receives the calibrated magnetic field in
µT using the stock HAL's `1 / 16` scale and the hub's reported accuracy.

The host build checked the ARM64 configuration against the installed EMUI
binary and DT, including all 27 matrix bytes. The Sensors AIDL v3 HAL and
SensorManager probe also compiled. Both compact signed trials preserve the
pressure stream and passed enforcing policy compilation, AVB, exact
reconstruction and VINTF against the reference ACK kernel.
[Vanilla magnetometer trial](../work/ack-fingerprint/release-integration/vanilla-r18-magnetometer-test/verified-package.json) ·
[GApps magnetometer trial](../work/ack-fingerprint/release-integration/gapps-r18-magnetometer-test/verified-package.json)

Use the existing capture tool with
`--magnetometer` and pass the resulting `capture.json` as
`LYA_MAGNETOMETER_CALIBRATION`. Select `--native` for recovery ADB and supply
the verified boot ID and kernel notes digest. For handset qualification, capture
`lya-check-motion --magnetometer <seconds>` during controlled turns and
compare axis direction, field magnitude and headings with a reference.
Check calibration accuracy again after a reboot before advertising the
Android compass feature.

## Step events and significant motion

The official HarmonyOS 4 `sensor_channel.c:send_sensor_cmd`
(`e22ef044e1d213059eed2b09ebe61410a19629599bf0833213b0b4a60b9bcee3`)
uses a separate 16-byte command to enable standard pedometer reports. The
installed EMUI kernel confirms tag `0x11`, the 32-bit count at packet offset
12, and the flush flag at offset 8. Its board data and Sensors HAL list
separate step detector (`0x10`) and significant motion (`0x0f`) events,
both streamed through the calibrated LSM6DSM hub. The ACK implementation
uses the installed packet format and shares the hub device across all
three. No additional calibration file is needed.

Sensors AIDL v3 exposes the counter as a cumulative 64-bit value and the
detector as a separate event for each reported step. Significant motion is
a wake-up one-shot. The HAL closes the stream after publishing its event,
and closing either wake-up stream leaves the mailbox IRQ armed while the
other stream is active.

The host check compiled the ARM64 hub driver, the Sensors HAL, and the app
probe. Packet tests covered a 100-step batch, flush ordering, invalid
packets, and the shared wake IRQ state. Both compact signed trials passed
AVB, enforcing policy and VINTF checks against the reference ACK kernel.
[Vanilla motion event trial](../work/ack-fingerprint/release-integration/vanilla-r18-step-events-test/verified-package.json) ·
[GApps motion event trial](../work/ack-fingerprint/release-integration/gapps-r18-step-events-test/verified-package.json)

Run `lya-check-motion --steps <seconds>` on each signed build during a
counted walk. Compare the increase in type 19 with the number of type 18
events and check that reopening the subscription preserves the count.
Use `lya-check-motion --significant-motion <seconds>` to verify one type 17
event on movement after real suspend, then repeat to confirm rearming.
Keep an independent proximity subscription active during one repeat to
verify that proximity still wakes the phone afterward. These handset
checks remain pending.

## SX9323 radio proximity

The EMUI 9 boot identifies the SX9323 by ID `0x23` at I²C0 address
`0x28`. The hub loads the SX9323 driver `0x3e` and the radio proximity
application `0x18`. Its installed AP kernel sends a 116-byte board
configuration to tag `0x1a` with subcommand 2, followed by the 28-byte
`Csensor` factory calibration (NV record 310) with subcommand 3.
The installed kernel uses a separate 132-byte tag `0x19` radio table
from the live LYA device tree. It writes the table at `0x11922600`
and notifies IOMCU via shared-memory command `0x3d`.
[Stock detection](../work/kernel-early-diag/stock-control/boot-logs/early/dmesg.txt#L4546)

HarmonyOS 4 `cap_prox/cap_prox_detect.c:read_capprox_data_from_dts`
(`6697922e23aec78b8f7d7911d0c1a6440565315e18e248cfca86bef2ad78d47d`)
retains the Semtech threshold and register tables. Its
`cap_prox/cap_prox_channel.c:send_cap_prox_calibrate_data_to_mcu`
(`1434506e2e5ff0d258f2a8a7e650bc36f7031e13f1da03eac8eda05d4142d09e`)
uses a shorter calibration union. ACK preserves the installed 28-byte
payload. HarmonyOS 4's `modem_route.c` AP ICC relay
(`6a6e3fee56c79dc5326e9ee1f9007a50dbc021892d39baa426c7a7bfc05b79c7`)
has no matching relay in the installed EMUI 9 sensor-hub receive path.
Modem event delivery on this firmware still needs a device capture.

Use the existing read-only calibration capture with `--sar` and pass
its private `capture.json` as `LYA_SAR_CALIBRATION` alongside the motion
calibration. The opt-in kernel verifies the chip ID before loading the
firmware, waits for both sensor configuration responses and checks the
radio shared-memory acknowledgement. Both signed products can use this
kernel support. Android screen proximity continues to use the TMF8701.

The ARM64 object matched every SX9323 configuration byte and all 132
radio table bytes against the installed EMUI kernel layout and live LYA
device tree. Host checks covered calibration slot CRC rejection and DT
staging with and without the SX9323 capture. On the handset, confirm that
the modem reports near and far correctly before and after suspend, using
the corresponding stock EMUI behavior as the control.
