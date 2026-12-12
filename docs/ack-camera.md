# Mate 20 Pro camera bring-up

Android 17 preinstalls LineageOS Aperture (`org.lineageos.aperture`). On the
verified torch boot, Aperture reaches CameraX initialization and crashes
because the torch-only provider has no stream configuration map. The kernel
has neither a camera media device nor a capture node. The [torch
profile](ack-flashlight.md) currently supports the rear LED.

The backed-up EMUI 12 Huawei Camera package (`com.huawei.camera` version
11.1.4.335) is a base APK and feature splits. The base targets API 28 and
declares the optional `com.huawei.hwpostcamera` and
`com.huawei.audioalgo` libraries. EMUI 12 ships the camera daemon and
provider in vendor. Aperture needs a Camera2 capture session backed by the
phone hardware.

## Rear camera reference

Installed EMUI 9 binds `huawei,imx600hybrid_laya` as rear sensor index 0 on
the Kirin 980 HISP200. The live board tree assigns CSI and ISP I²C indices 0
and 2. HarmonyOS 4's LYA sensor power table uses RT5112 LDO1–4 and buck 1,
the board I/O supply, paired MCLKs and resets. The common power helper
drives the laser shutdown GPIO high during power-up and low during
power-down in both reference kernels.

The rooted EMUI 9 Camera2 service reported rear logical camera ID 0 with a
90° sensor orientation and a 7296 × 5472 active array. Its advertised
outputs include 1280 × 720 private and YUV streams and 3648 × 2736 JPEG.
These are reference metadata. The ACK provider should advertise the sizes
verified through its own capture path.

The EMUI 9 boot trace shows the ISP loading from the raw `isp_firmware`
partition, creating its SMMU mappings, releasing the ISP CPU on the
nonsecure path and advertising RPMsg service `rpmsg-hisi` at address 60.
The driver uses MEDIA1/ISP power, seven ISP clocks and the ISP remap/reset
sequence. Those resources and the ISP address space need ownership in ACK
before running the firmware.

| Reference code | SHA-256 |
| --- | --- |
| HarmonyOS 4 `hisp_loadbin.c`, `isp_bin_load` and `hisp_bin_load_segments` | `466b1f6d34cc9eac1700bbef00b671a510303f234b179472701a0fb20d2ab35e` |
| HarmonyOS 4 `hisp_rsc.c`, memory resource handling | `c5065e77a02be0d886ab6cd9522d4475fd20f5608e399ddb67347a12748cb5c4` |
| HarmonyOS 4 `hisp_pwr.c`, `hisp_subsys_powerup` and `hisp_subsys_powerdn` | `8c29a6431cdeebfcca2ba79495c4b8c4087524042c87f97ff5f0c963127b6e59` |
| HarmonyOS 4 `rproc_share.h`, boot status and clock array | `3afaee26403bcd25573286b5413e20bb36d293533209c77ed17d77b80145e09d` |
| HarmonyOS 4 `isp.c`, CVDR clock programming | `87c1c0221209ee593d334004857d60188046c60d9e4cbe5cc85215e670fd9474` |
| HarmonyOS 4 `hisp200_msg.h`, camera command ABI | `ec6cf59bb5b0516936ee9d6899255fa1da66ac1bb750a769802c5e4c2d8ac6fa` |
| HarmonyOS 4 `imx600hybrid.c`, `g_imx600hybrid_power_setting_laya` | `a0213af03bd1b85613b0a6a1c6b8bb2d9bc91bf18a59b7a29363b75ed08a4bd6` |
| EMUI 9 `nonsec.c`, `hisp_powerup` and `hisp_powerdn` | `4978aa292823c9be4b4c1f982c2f9264a7f854155d28ed56291e64dbab6b4f6c` |
| EMUI 9 `hisp_remoteproc.c`, `hisp_bin_load_segments` | `d1895a5c2ebb63079bf2f1def9b59ed9503273e7e0d1d090210c15d11e9c0710` |
| EMUI 9 `rproc_share.h`, shared clock array | `ca3dfd2bb45e18eb063776c64e53785c0806e7db9b91eed5b39e8ed0e80efcd7` |
| EMUI 9 `isp.c`, SMMU and CVDR programming | `e0e5847f91116e9856cae1d67e4d318e294f1ea8b049a236d2c98b717429fb9a` |
| EMUI 9 `isplog.c`, diagnostic buffer and write cursor | `1c2f7a5122338eb906512ba2a59e71e38fa20f0ecfc81d5e045b28c60910c219` |
| EMUI 9 `virtio_ring.c`, descriptor address conversion | `6f46f4ac33b66988236876e3b2b0dc3b00b8215e65bd594d3e0ccbe9d32b19f8` |
| EMUI 9 `hisp200_msg.h`, camera command ABI | `292decbc535d67388fd8ed3337c6a0489f8e28f8a18689bd2fb55d3be891418a` |
| EMUI 9 `hisi_mailbox_dev.c`, automatic ACK transmit | `98af4c422eb6ad8cf2eea2a7190f07f3aeeb070d6310e23777fc25cc14f4c8c8` |

## Firmware preparation

The ACK phone readback of `isp_firmware_a` from read-only `sdd33` matches the
14 MiB EMUI 9 USB-repaired backup. Both Huawei loader revisions locate a
4 KiB resource table at file offset `0x3000` and copy 6 MiB each for text and
initialized data. The stock EMUI 9 loader also copies the first 60 KiB into
the bootware mapping at device address `0xffff0000`.

The ISP payload in the official EMUI 12.0.0.170 download has the same
resource table as the 12.0.0.132 partition readback. It reports HISP firmware
`v200` and retains the two virtio rings. Its six entries omit the bootware
and MDH regions, and the shared-parameter entry uses type 8. The 12.0.0.170
kernel's ISP loader and shared-parameter setup match the 12.0.0.142 routines
byte for byte. They copy the first 4 KiB of ISP text to the reset window and
write the shared clock array at byte 204, as in HarmonyOS 4. ACK uses the
EMUI 9 reset copy and writes the array at byte 212. Keep using the verified
EMUI 9 partition until the EMUI 12 loader can start the downloaded ISP and
capture on the phone. [Download evidence](huawei-driver-reference-policy.md#emui-1200170-official-recovery-offer)

Run [the firmware staging tool](../scripts/prepare_ack_isp_firmware.py) with
the EMUI 9 `isp_firmware.img` and a fresh output directory under `work/`.
An optional `--emui12-reference` records the .132 layout alongside the
installed input. Both real images parsed successfully. The tool rejected the
newer image as an installed input, a truncated image, an overlapping table
and an altered RPMsg ring address. [Firmware and device evidence](../reports/ack-camera-isp-reference.json)

## ACK firmware mappings

The EMUI 9 `hisi_smmu_lpae.c` and HarmonyOS 4 `hisi_smmu_lpae.c` agree on
the 4 KiB nonsecure page-table format and on MAIR indices 4 for cacheable
RAM and 5 for non-cacheable RAM. Their SHA-256 digests are
`96f4478b36e5472f033f679b1853c108e9891a083c51fe8ef7a698a5794da1f5` and
`9702f31d3c933b8fcc14bd0ad493cc7f0e4e894189aa9c2d5900c8133444d7b2`,
respectively. The stock LYA tree sets `ispsmmu-init-byap` to zero. EMUI 9
provides the LPAE root to firmware through `dynamic_pgtable_base` in the
shared page. Stock allocates the reset window as one aligned 64 KiB extent
and aliases its last page at `0xc2000000`. HarmonyOS 4's `hisp_dtsi.c` keeps
that alias at offset `0xf000`.

The opt-in `LYA_HISP200_MEMORY=1` unified build links a loader that admits
the installed raw image by SHA-256, copies text, data and bootware into
kernel-owned pages, and builds private mappings using the ACK display's
Huawei LPAE builder. The shared page provides the 19.2 MHz timer, reset
window, LPAE root and MDH addresses in the installed firmware's ABI.
The QEMU fixture also checks the six frequency values at the installed
clock-array offset `212`. Stock leaves the fixed SYS clock entry zero.
HarmonyOS 4 moves the array eight bytes earlier.
The reset window, MDH, RDR log, IPC buffers and virtio rings use owned
coherent memory. The RDR buffer maps the installed resource at `0xc1800000`
with cacheable ISP page permissions. EMUI 9's virtio ring code calls
`hisp_sg2virtio` to convert the RX buffer DMA addresses to offsets in the
ISP's IPC aperture at `0xc2020000`. The 256 receive descriptors use those
device addresses.

The unified `hisp200-transport-v1` build linked the loader and the receive
poller (build ID `4ec484e5557506af30a135501d6dcaa9ed0b7ac4`). The host test
checked the unchanged DSS descriptors, the ISP descriptors and boundary
cases. In ARM64 QEMU the actual firmware passed a byte-for-byte segment
check, and the fixture verified the shared fields, ring addresses, and
recognition of a simulated `rpmsg-hisi` announcement at address 60. The
poller rejected invalid ring completions and ignored other services. No
camera trial was flashed. The phone remained on verified rooted EMUI 9.
[QEMU test](../scripts/test_ack_hisp200_memory_qemu.py)

The installed kernel uses mailbox 23 toward the ISP and mailbox 8 toward
the AP. Before releasing reset, it verifies MEDIA1 and ISPTOP power and
writes the reset-window address to ISP subcontroller offset `0x40`. HarmonyOS
4's `hisp_disreset_ispcpu` retains that check and adds a write to the canary
register at `0x6fc` (SHA-256
`8c29a6431cdeebfcca2ba79495c4b8c4087524042c87f97ff5f0c963127b6e59`).
The handset trial below uses these reset and mailbox assignments with the
installed firmware.

## Live clock and power baseline

The opt-in `LYA_HISP200_CLOCK_AUDIT=1` build exposes `hisp200_clocks` on the
shared display power device. It requires the display's MEDIA1 and VIVOBUS
leases and samples the camera clock registers under the AOD hardware lock.
The register fields match the installed LYA tree and HarmonyOS 4
`soc_media1_crg_interface.h` (SHA-256
`aa446ac4bc6204815cd1b519e71dcde9be12bcc0752a4d690581280a120d1c87`).

Android 17 boot `4dd49734-83bc-4315-abfd-e2a23e5b2978` returned two matching
snapshots after boot completion. MEDIA1 was powered and the ISP top domain
and leaf clock latches were off. The ISP CPU mux selected locked 1.2 GHz
PPLL3 at `/16`. The four functional muxes selected 1.66 GHz PPLL0 at `/16`.
The stock EMUI 9 idle clock tree reports 300 MHz for the CPU branch and
166 MHz for each functional branch, corresponding to `/4` and `/10`.
[Live register evidence](../reports/ack-hisp200-clock-audit-device.json) ·
[Guarded boot](../reports/user-android17-261120181516040455.json)

The opt-in `LYA_HISP200_CLOCK_TRIAL=1` build adds `hisp200_clock_pulse`.
Android 17 boot `bbac5204-fbf1-4ab9-8a6c-3df48ff15878` verified the CPU
divider at `/4` and the four functional dividers at `/10`, with all five
gates acknowledged. The ISP stayed unpowered and the register snapshots
matched after restoring the original dividers and gate state. The guarded
launcher verified both reference partition hashes before handoff.
[Clock pulse evidence](../reports/ack-hisp200-clock-pulse-device.json) ·
[Guarded boot](../reports/user-android17-261120182734542020.json)

The same build option enables the root-only `hisp200_power_pulse`. HarmonyOS 4
`hisp_subsys_common_powerup` and `hisp_subsys_powerup` preserve the installed
EMUI 9 sequence for LYA. The ISP clock dependency uses ATF regulator 5.
After seven clocks are enabled, ATF regulator 10 powers the core, followed
by the ISP top firmware call. ACK checks the installed parents, uses the
verified idle dividers, and runs under the shared MEDIA1 hardware lock
and the display's existing VIVOBUS lease. The pulse powers down in reverse
order without issuing a CPU reset-release call. A failed power-down or
unconfirmed restore prevents further pulses on that boot.

The MEDIA TCXO gate is in PERICRG. With all seven clocks acknowledged,
`PERPWRSTAT` recorded `0x0007fc21` at clock dependency power-up,
`0x0107fc21` at core power-up, and `0x0387fc21` after the top call.
ATF turns off the CPU upstream AND gate at `0x084` bit 5 during shutdown.
The CPU leaf's effective status (`0x00c` bit 12) can remain asserted
after its request and all ISP domains are off. With the original reset
state and ISP power-off confirmed, the pulse briefly feeds the CPU gate
from its trial clock and reissues the leaf disable. Android 17 then
observed `0x0b8dd040` change to `0x0b8dc040`. All sampled registers
matched the original snapshot after cleanup. The ISP reset-release call
remains a separate boot step.
[Power-down investigation](../reports/ack-hisp200-power-pulse-down-device.json) ·
[Verified reversible power cycle](../reports/ack-hisp200-cpu-gate-device.json)

## Firmware start

`LYA_HISP200_BOOT_TRIAL=1` adds the root-only `hisp200_boot_pulse` control
when the clock and firmware-memory options are enabled. It loads
`lya/isp_firmware.bin` through the kernel firmware loader and enforces the
installed image hash. The pulse configures the ISP NoC and nonsecure
CVDR/SMMU registers, programs the reset window, drains inbound mailbox 8
and polls for the RPMsg name service announcement. It powers the ISP back
down and retains firmware pages if safe shutdown cannot be confirmed.

Restoring the ISP NoC service registers after power-down caused a kernel
panic. The recovery boot verified both stock partition hashes. Restoring
the registers while the ISP is powered fixed that fault on the handset.
The retest also found that the ISP module clock register read zero after
the enable write. The installed driver's sequence issues separate SMMU and
CVDR writes and does not require those bits to read back.
[NoC fault](../reports/ack-hisp200-firmware-boot-panic-device.json) ·
[Cleanup retest](../reports/ack-hisp200-firmware-clock-device.json)

The stock clock sequence reached reset release with the programmed reset
window. The firmware wrote status `0x7`, confirming entry, early boot and
hardware driver initialization. The one-second trial received no mailbox
data or RPMsg announcement. After the ISP domains powered down, MEDIA1 trace
was still out of reset. The driver retained the firmware memory when the
reset snapshot differed. The handset retest reasserted trace reset after
confirming that it was the sole difference, restored every sampled register
and released the firmware memory. The firmware stayed at `0x7` for the
stock ten-second channel deadline with no mailbox traffic or announcement.
[First firmware start](../reports/ack-hisp200-firmware-start-device.json) ·
[Verified shutdown](../reports/ack-hisp200-firmware-shutdown-device.json)

The trial captures the firmware's error, warning and informational log
buffer and records the header and write offsets from the shared page.
`hisp200_boot_log` exposes the 256 KiB snapshot to root after the ISP is off
and its resets are restored. ARM64 QEMU verified the buffer boundaries,
permissions and shared logging flags.
The handset snapshot showed the RPMsg receive task start and attempt to
announce `rpmsg-hisi` on port 60. `memcpy` in `rpmsg_send_to_vq` took a
data abort at `0x852c0010` while writing the name payload. The initial
descriptor used the host buffer address. With the ISP virtual addresses,
Android 17 received the `rpmsg-hisi` announcement at port 60 about 8 ms
after reset release, with one mailbox notification and no firmware
exception. Shutdown restored all sampled registers and freed the firmware
memory. [Firmware log capture](../reports/ack-hisp200-firmware-rdr-device.json) ·
[Verified RPMsg announcement](../reports/ack-hisp200-firmware-ready-device.json)

The firmware log confirmed an outbound RPMsg command reached its camera
dispatcher. Although both reference headers define the version query
`0x101a`, the installed binary's 54-entry dispatch table omits it. The
root-only `hisp200_capability_pulse` instead sends a 472-byte `0x1000`
capability query with an invalid I²C index, exercising the firmware's
validation path before sensor access. It expects a matching `0x2000`
reply with status `-3`. The outbound ring uses the ISP IPC aperture and
queue ID 1 through mailbox 23 in automatic ACK mode. ARM64 QEMU verified
the request and matching simulated response. Android 17 received the real
`0x2000` response with status `-3` about 2 ms after the mailbox kick. The
firmware reported no exception and shutdown restored every sampled register.
[Unsupported version query](../reports/ack-hisp200-firmware-version-device.json) ·
[Verified capability reply](../reports/ack-hisp200-firmware-capability-device.json)

## Rear sensor power

The rooted EMUI 9 handset binds the RT5112 at I²C4 address `0x20` and
`huawei,imx600hybrid_laya`; the alternative FAN53880 probe fails. The
sensor's I/O supply points to HI6421V700 LDO21, reported at 1.8 V and off
at stock idle. RT5112 controls the four analog/drive LDOs and the 1.1 V
buck. The HarmonyOS 4 and EMUI 9 RT5112 camera drivers agree on the rail
enable bits and voltage selectors. A stock rear camera session logged
`0xb0` for 2.8 V on LDO1, LDO2 and LDO4, `0x60` for 1.8 V on LDO3,
and `0x28` for 1.1 V on buck 1. The RT5112 LDO selectors occupy bits 7:1.
The stock session enabled both rear master clocks at 19.2 MHz and PHY
configuration clocks 0 and 2 at 80 MHz. [Pinned RT5112 sources](ack-vibrator.md)

`LYA_IMX600_POWER=1` registers the five RT5112 outputs through the existing
I²C4 owner and adds LDO21 through the secure SPMI controller at SID 9.
Both providers verify the camera outputs are off before registering them.
The LDO21 selector clears across the ACK boot. The sensor sequence must
request 1.8 V explicitly, as the stock consumer does.
On Android 17 all six regulators registered disabled. The corrected
RT5112 decoding matched every raw idle selector and the torch controller
read back off, on and off. [Regulator and torch evidence](../reports/ack-imx600-iovdd-device.json)

The `LYA_IMX600_CLOCK_TRIAL=1` diagnostic enables receiver configuration
clocks 0 and 2 from the existing 1.92 GHz PPLL2 and master clocks 0 and 2
from the 19.2 MHz system source. Android 17 observed both clock pairs
live and verified that their gates and mux fields returned to their
initial state. The ISP register snapshot was unchanged. The sensor was
unpowered during the pulse. [Sensor clock evidence](../reports/ack-imx600-clock-device.json)

The `LYA_IMX600_SENSOR_TRIAL=1` pulse follows the reference rail order and
delays, asserts both active-low reset lines during setup and verifies each
GPIO level through its PL061 controller. On Android 17 it enabled all six
supplies at the sensor's requested voltages, latched both clock pairs and
released both resets. Shutdown reasserted reset, disabled every supply
and restored its idle selector and the camera clock fields.
[Sensor power evidence](../reports/ack-imx600-sequence-device.json)

The combined `hisp200_sensor_pulse` powers the sensor and selects the
stock 110.667 MHz ISP I²C path. A capability request for rear camera 0 on
ISP I²C 0 returned `IMX600DUALHYBRID_LITEON` with status 0 in about 22 ms
on Android 17. Shutdown settles the I²C gate on its idle source before the
CPU gate. Every sampled ISP register and all six regulator states and
selectors matched their starting values.
[Sensor identification evidence](../reports/ack-hisp200-sensor-query-device.json)

## ISP camera session

The first Android 17 acquire request reached the firmware but stopped at an
uninitialized pipeline manager. The faulting ISP address was `0x29c`.
The firmware log from a working EMUI 9 rear session shows
`MEM_POOL_INIT`, `MAP_BUFFER`, then `ACQUIRE_CAMERA`. The installed
firmware creates the pipeline manager in `MAP_BUFFER`.

The root-only `hisp200_acquire_pulse` allocates and maps zeroed,
kernel-owned pages before starting the ISP. The firmware and ISP firmware
pools use 42 MiB and 35 MiB. The ISP pool uses 185 MiB. The MPU command
describes the stock 159 MiB region starting at the firmware pool. The
fourth map descriptor points to the existing 1 MiB MDC window at
`0xc1400000`, as observed in stock firmware. Replies come from endpoint
2048. Requests use the advertised endpoint 60. The capability query opens
the sensor, so the acquire pulse uses a separate firmware session and the
verified Lite-On module name.

On Android 17 the installed ISP initialized the pool, mapped the buffers,
acquired rear camera 0 as `IMX600DUALHYBRID_LITEON`, and acknowledged
release. The trial then faulted in `cfg_tab_public_pool_destroy` when
asked to unmap an unconfigured usecase. Guarded reset still restored all
sampled registers and supply selectors. The acquire-only path now uses
that reset to retire the mapped pages after releasing the sensor.
[Session evidence](../reports/ack-hisp200-camera-session-device.json)

The installed EMUI 9 library `pq.kirin980.laya.imx600.so` (SHA-256
`d95e6a7ac5b3e7c39a2d7c325377081cd2878ff1f9ef83d4e6c13a0ca50ed209`)
exported the Lite-On `pq_preview` tuning table twice with identical bytes.
Its size is `0x1a2c98`, matching the installed firmware's acquire ABI.
The backed-up EMUI 12 tuning library exports a `0x1a2ca8` structure.
The extracted table stays in local work storage.

On Android 17, the root-only `hisp200_configure_pulse` loaded the installed
EMUI 9 table at `0x1b310000` and the ISP accepted it. The cold EEPROM read
extended acquisition to approximately 1.15 seconds. The ISP acknowledged
the single-camera usecase and reported `3648 × 2736` sensor output for
the configured `1440 × 1080` NV21 preview port. It then acknowledged
release. The guarded reset restored the sampled registers and all six rails.
[Configuration evidence](../reports/ack-hisp200-camera-configure-device.json)

The first successful Android 17 preview used the stock `CONNECT_CAMERA`
command to bind the rear CSI receiver and `SUBCMD_SET_PREVIEW_CAMERA` to
select sensor 0. The ISP sent an autofocus-only completion before the
image completion. The diagnostic waited for the preview target and
exported a `1440 × 1080` NV21 image with a 1,440-byte stride. The decoded
image showed a ceiling light. Stream-off and release were acknowledged,
and the sampled registers and all six rails returned to their idle state.
The raw frame stays in local work storage.
[Preview evidence](../reports/ack-hisp200-camera-preview-device.json)

The opt-in `LYA_HISP200_VIDEO` build exposes a single NV21 capture queue
through V4L2. A handset trial dequeued twelve timestamped
`1440 × 1080` frames at about 13 frames per second. The decoded last frame
showed the ceiling and lamp after autoexposure settled. `STREAMOFF` stopped
the worker, received ISP stop and release acknowledgements, and restored
the sampled clocks and rails. Frame data remains in local work storage.
[Stream evidence](../reports/ack-hisp200-camera-video-device.json)

## Android capture profile

`scripts/build_ack_camera_hal.sh` builds the provider against the matched
Android 17 vendor ABI. The capture provider uses the AOSP external-camera
implementation for buffer import, preview, and JPEG encoding. The LYA
adaptation consumes NV21 from the HISP200 V4L2 node and reports it as rear
camera 0. The provider converts the private preview stream to linear
RGBA because the LYA display allocator cannot allocate the AOSP external
provider's YUV compositor buffers. The same provider exposes the MP3331
torch and software-triggered still flash.

```sh
python3 scripts/start_android17.py --camera --mtp-system work/ack-gnss-profile-v2/manifest.json
```

The launcher derives a read-only vendor image with the provider and the
hash-verified ISP firmware and Lite-On tuning. The diagnostic profile sets
the firmware loader's search path to `/vendor/firmware` on that boot.
The profile exposes the rear main camera as ID 0 at `1440 × 1080`
and the IMX576 front camera as ID 1 at `1280 × 960`. The two
streams share the ISP and are opened one at a time.

The initial preview faulted during autofocus metadata processing, including
in standalone V4L2. Rotating the metadata buffers alone left a translation
fault inside the stock ISP MPU window. The driver now rotates 12 metadata
slots and backs the rest of that window with private scratch pages. The
minigbm backend allocates JPEG BLOBs as single-row byte buffers.
[Initial Aperture evidence](../reports/ack-hisp200-aperture-first-device.json)

The verified Android 17 trial streamed in Aperture for about 74 seconds
before opening Gallery. The rear preview visibly changed when the scene
lighting changed. Aperture saved a decoded `1440 × 1080` JPEG and opened it
in Glimpse. The ISP acknowledged stop and release without a firmware
exception or a register restore fault. After leaving the camera, the
Quick Settings tile switched the MP3331 on and off and ended with it off.
This trial covers rear Photo mode. Front and secondary sensors and video
recording remain open.
[Aperture evidence](../reports/ack-hisp200-aperture-device.json)

Aperture can request a pulse for rear photos through Camera2. Forced
flash uses the first V4L2 frame with an end-of-frame timestamp 150 to
450 ms after triggering the LED. Auto uses a threshold on the ambient
NV21 luma and requests the same pulse in low light. The provider reports
the selected frame's flash state in Camera2 and JPEG EXIF.

On the phone, Aperture saved paired `1440 × 1080` JPEGs of the same scene.
The forced-flash frame completed 244 ms after triggering the MP3331,
showed clear illumination, and reported flash fired in Camera2 and EXIF.
The user also confirmed the shutter flash. The test under mixed lighting
showed a blue cast. Low-light Auto flash and flash white balance still
need qualification.
[Still-flash evidence](../reports/ack-hisp200-still-flash-device.json)

## Huawei Camera from EMUI 12

Huawei Camera 11.1.4.335 from the archived LYA `12.0.0.142` image uses
Camera2 for its normal Photo mode. The original APK starts onboarding
with an uninitialized controller when the EMUI install directories are
absent. The port checks Camera2 availability, retains the LYA provider's
`1440 × 1080` JPEG size through Huawei's resolution filter, and handles
an empty video-profile list during Photo mode startup. It replaces four
EMUI animation elements with Android path interpolators and handles the
unavailable Huawei CPU boost and shutter light effect.

The official 12.0.0.170 base ZIP supplies the same base APK and all 23
splits with matching SHA-256 hashes. Build from the prepared
`work/stock-inputs/emui12/camera/base-master.apk`. Pass a local signing key
and keep the APK and key in ignored work storage.
[Build inputs](build.md#extract-huawei-inputs)

```sh
python3 scripts/prepare_ack_huawei_camera.py work/stock-inputs/emui12/camera/base-master.apk \
  work/ack-huawei-camera/huawei-camera-android17.apk \
  --keystore work/ack-huawei-camera/local-key.p12 \
  --password-file work/ack-huawei-camera/local-key.pass
```

The local signature requires a fresh install if the Huawei-signed build
was previously installed. The port keeps the original target SDK 28 and
Android 17 displays its compatibility notice at first launch. The
archived mode splits can be re-signed with the same local key and
installed with the patched base via `adb install-multiple -r -g`.
Installing all 23 splits made the additional mode grid accessible.

On 2026-11-21 the Android 17 trial showed the Huawei preview, processed
the Huawei shutter request through Camera2, and saved a visible
`1440 × 1080` JPEG to `DCIM/Camera`. The same test also passed after
installing the APK rebuilt by the repository script.
[Device evidence](../reports/ack-huawei-camera-photo-device.json)

### Firmware preinstall

Both LYA flavors and the ACK products include the adapted Huawei Camera as
the regular system app `/system/app/HuaweiCamera`. The base and all 23 feature
splits keep the local Camera signing certificate through the LineageOS release
signing step. Aperture is also available.

Prepare the APK set from the patched base and the matching signed splits before
building or deriving an alpha system image. The helper uses the Android host
tools and `protoc` to check and package the APKs. Use the same Camera key for
the base, all splits and future updates. Use the `*-master.apk` splits
alongside the prepared `base-master.apk`.
Re-sign each feature APK with the Camera key and keep its filename. The
base APK is rebuilt separately with `prepare_ack_huawei_camera.py` above.

```sh
python3 scripts/package_ack_huawei_camera.py \
  work/ack-huawei-camera/rebuilt/huawei-camera-front-trial.apk \
  work/ack-huawei-camera/rebuilt/splits
bash scripts/stage_device.sh
```

The APK set and signing key stay under ignored `work/` storage. The standalone
previews use the same APK set and record every installed APK's digest in their
manifests. Camera operation still requires the matched HISP200 kernel and
capture provider from the camera trial. Qualify those components together with
the standalone firmware before claiming capture on either preview.

## Signed capture and flashlight

The Vanilla and GApps `user` products select the same V4 AIDL capture
provider in the enforcing camera HAL domain. The provider identifies the
front and rear HISP200 capture nodes with `VIDIOC_QUERYCAP` before registering
with CameraService. It shares the MP3331 with Camera2 still flash and the
Quick Settings tile. The LED class uses an adapter-independent sysfs path
and a device link that orders LED suspend before its I2C supplier.

Run `python3 scripts/stage_ack_camera_prebuilts.py` before building the signed
products. It stages the capture sources, checks the allocator patches and
verifies the ISP firmware and four Lite-On tuning files. The signed handoff
selects the capture, sensor and flash drivers. The ACK kernel loads the
pinned files directly from the signed vendor image. The installed policy
grants firmware loading to the kernel for those files. Signed camera kernels
omit the HISP200 diagnostic attributes and host firmware-log snapshots.

Qualify Aperture and Huawei Camera on both signed products. Check rear main,
ultra-wide, telephoto and front JPEG capture, still flash, the torch before
and after capture, and operation after resume. Verify NFC detection with the
MP3331 and RT5112 present on the shared I2C4 bus.

## Secondary lenses and Huawei modes

Stock Camera2 reports rear logical camera 0 with physical IDs 2, 3 and 4
for the main, ultra-wide and telephoto lenses. Camera 1 is the IMX576
front camera. The installed EMUI 9 ISP starts the secondary lenses as follows.

| Huawei Photo zoom | Sensor | Firmware ID | ISP I²C | CSI / PHY | Sensor output |
| --- | --- | --- | --- | --- | --- |
| Wide | IMX350, `IMX600DUALHYBRID_LITEON` | 2 | 2 | 2 / 2 | 5120 × 3840 |
| 3× | OV08A10, `OV08A10_LITEON` | 3 | 2 | 1 / 3 | 3264 × 2448 |

The stock use cases both use extension `0x2000` and firmware sensor
mode 12. The IMX350 is Sensor-C on the IMX600 hybrid power sequence.
It enters slave sync when paired with the IMX600. The OV08A10 uses
automatic D-PHY with work mode 2, the PHY3 configuration gate, MCLK2
and reset GPIO1.6. The HarmonyOS 4 and EMUI 9 OV08A10 sequences
agree on the 1.205 V DVDD, 1.8 V I/O, VCM and RT5112 LDO2/4 order.
The stock regulator summary confirms Hi6421V700 LDO38 at 1.205 V
during 3× preview. Its register and voltage table also match the archived
EMUI 12 device tree.

The ACK telephoto pulse saved a decoded `1440 × 1080` NV21 image after
seven additional exposure frames. Sensor shutdown restored the sampled
rails and clocks. The IMX350 standalone pulse acquired the module and
started the stream, then returned frame status 2 with reformatter
overflows. Pairing with the IMX600 moved the IMX350 to ISP front end 1
while the overflow persisted. Applying the functional dividers
measured during EMUI 9 Wide preview (/6, /7, /8, /9 from 1.66 GHz PPLL0)
allowed the paired ISP to return wide frames with status 0. The
decoded frame 7 is underexposed and shows the expected wider field of
view at `1440 × 1080` UYVY stride 1472. The captured clock and
regulator state was restored after the two sensors stopped.

The rear V4L2 device exposes the IMX600, IMX350 and OV08A10 as inputs
0, 1 and 2. The capture queue converts the IMX350's padded UYVY frames
to NV21. The AIDL provider publishes Huawei's zoom metadata, registers the
optional `isoState` result key and drains its buffers before switching
sensors.

The IMX350 was underexposed when started with both sensors already
configured as a pair. The stock hotplug path first streams and meters
the IMX600, then attaches the IMX350 while the master continues producing
frames. The installed firmware reads the respective support and transition
flags at use-case-initial offsets `0x90` and `0xa0`. In the Android 17
path, the wide stream-on acknowledgment and outstanding master frame
both complete before the shared preview buffers pass to the IMX350.
The firmware trace showed repeated IMX350 exposure and gain adjustments
with `slave_run_flag=1`.

A cold boot with the matched read-only vendor produced Huawei Photo JPEGs
at Wide, 3× and 1× with EXIF focal lengths of 2.35, 7.48 and 5.58 mm.
The Wide preview and JPEG exposed the interior in the room-and-window
scene. The saved JPEG recorded flash off. The app also saved a front
Beauty JPEG, reopened the rear Photo stream and saved a second
correctly exposed Wide JPEG in the same session.
[Secondary lens boot and capture evidence](../reports/ack-huawei-camera-secondary-lenses.json)

The first Huawei port only had rear camera 0. With forced flash
selected, Huawei sent
`AE_MODE_ON_ALWAYS_FLASH` and `FLASH_MODE_SINGLE`. The provider
triggered the MP3331 and reported that the saved frame missed the
exposure window. The JPEG recorded flash off.

With the splits installed, Beauty and Documents saved readable JPEGs.
Night and Light Painting aborted on the missing
`com.huawei.capture.metadata.lightPaintingExposureTime` result tag.
Panorama aborted with no picture size after applying its filters.
Time-lapse showed its recording UI. Stickers reached its package
permission prompt. AR Lens did not open a capture UI.

The camera vendor profile offers a `1440 × 1080` H.264 recording
profile. The diagnostic codec stack requires the platform AIDL encoder
input surface. The Huawei port uses its silent recording path while the
microphone input is unavailable. The first video test saved a readable
MP4 with 17 frames before buffer requests timed out. A YUV encoder
input test produced no frames. The camera provider keeps the RGBA
encoder input from the working short capture.
[Video, flash, mode and reference lens evidence](../reports/ack-huawei-camera-split-modes-device.json)

HarmonyOS 4 `g_imx576_power_setting_laya` and EMUI 9
`imx576_power_setting_laya` agree on RT5112 LDO1 at 2.8 V, its buck at
1.1 V, LDO21 I/O at 1.8 V, MCLK1 at 19.2 MHz and active-low reset.
The live reference routes sensor 1 through CSI index 0, PHY 1 and ISP
I²C index 1. The ACK front probe received a successful
`IMX576_LITEON` reply from the installed ISP firmware. The sampled
clocks and regulator selectors returned to their initial state, with
all three rails off. The matching EMUI 9 preview tuning was extracted
from the stock module library. The front preview diagnostic checks that
tuning's SHA-256 before powering the sensor and scopes firmware messages
to camera ID 1. The rear camera continues to use its own tuning.
The first front acquisition with tuning succeeded. Firmware usecase
initialization failed because both sensor and algorithm master IDs
still pointed to rear camera 0. The next trial configured both
masters as camera 1 and connected CSI. The preview-selection
command then looked up camera 0 in its separate parameter slot.
After correcting that slot, firmware accepted selection of camera 1.
Its format chooser rejected the inherited rear usecase extension
`0x2000` for the IMX576, returning a zero-size sensor output. The
Android 9 trace recorded the stable IMX576 usecase with product
`LAYA`, extension 0, binned `2816 × 2112` sensor output and
`1280 × 960` NV21 preview. The front diagnostic uses that profile
and the two-output preview request observed during stock startup.
The ARM64 fixture verifies the front and rear usecases, master and
preview-selection camera IDs.
On Android 17, the stock-matched diagnostic acquired the IMX576
and saved a decoded `1280 × 960` NV21 frame from camera 1. The
scene matched the front view in EMUI. The ISP acknowledged stop and
release. The sampled clocks and regulators matched their initial
state and the firmware reported no exception.
[Mode and sensor evidence](../reports/ack-huawei-camera-modes-front-probe.json)

Android Camera2 enumerated both V4L2 nodes. The Huawei app switched
from rear ID 0 to front ID 1 and configured the `1280 × 960` stream.
The front session initially discarded frames delivered about
330–370 ms after ISP completion with a 167 ms lag budget. A fresh boot
with a 500 ms front lag budget showed the front preview and saved a
decoded `1280 × 960` JPEG in Huawei Beauty mode.

After the first front session, the app exited with SIGKILL and later
opens of both lenses returned `EBUSY`. Regulator readback still
showed RT5112 buck1, LDO3 and LDO4 enabled after the session ended.
The source of that state remains open. The driver keeps the
preflight check for disabled rails. Normal front Photo mode and
repeatable front-to-rear switching remain unqualified.

| IMX576 driver reference | SHA-256 |
| --- | --- |
| HarmonyOS 4, Linux 4.14 | `c14f28136aace95af25bea2bf8fa5e23fd5f72e9b777ba8c04b608941830a855` |
| EMUI 9, Linux 4.9 | `58826e52e34cc92cb0d95c1dbae0da766c5d6d80eb6d9265e9f79c01000d45cd` |

| OV08A10 driver reference | SHA-256 |
| --- | --- |
| HarmonyOS 4, Linux 4.14 | `885eec117e4bef9181b5bd55026fe2647d5e30a8424d3c9cb09ffac1550d89c2` |
| EMUI 9, Linux 4.9 | `3f1bb77c01237e98b125d661c0ced837e9eee7e571373a3f02713933a65ceae4` |
