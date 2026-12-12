# Mate 20 Pro flashlight under Android 17

The installed EMUI 9 binds the rear MP3331 at I²C4 address `0x67`. The
phone's probe reads ID `0x18`. The same device tree lists LM3642 and MP3336
alternatives, and their probes fail on this unit. The archived EMUI 12 base
DTB leaves the generic flash candidates disabled and does not identify the
installed part.

Huawei's HarmonyOS 4 and EMUI 9
`drivers/media/huawei/camera/sensor/flash/mp3331.c` agree on
`hw_mp3331_match`, `hw_mp3331_torch_mode` and `hw_mp3331_off`. The
ACK driver uses the existing secure DesignWare I²C4 transport, checks the
masked ID and keeps the stock peak, low-voltage and thermal settings. It
clears faults, selects software torch mode with the output disabled, writes
the board's continuous-current code `0x05` (158.5 mA), then enables the
output. Standby clears the output. The driver uses the LED class hooks to
switch off during system suspend and shutdown.

| Source revision | SHA-256 for `mp3331.c` |
| --- | --- |
| HarmonyOS 4, Linux 4.14 | `b280f54d1b3f7bd5868649a1df98ae01763bb43daabb428dd388d7525e09962d` |
| EMUI 9, Linux 4.9 | `348003bf564bd025cb493d80bea6dc1069ae60f60e70d74960e402990e92d284` |

## Diagnostic Android profile

Launch from the rooted reference with the existing matched GNSS/MTP set.

```sh
python3 scripts/start_android17.py --flashlight --mtp-system work/ack-gnss-profile-v2/manifest.json
```

The launcher derives the vendor and handoff from the selected profile,
checks their hashes and stages the vendor in an unencrypted inode. The
unified kernel keeps its Wi-Fi, graphics, UFS and battery drivers.
The torch-only AIDL camera provider advertises `android.hardware.camera.flash`
for Quick Settings and implements `CameraManager.setTorchMode` at one
brightness. The root diagnostic control is
`/sys/class/leds/white:torch/torch_mode`.

The Android capture profile also uses the MP3331 software flash sequence
shared by the HarmonyOS 4 and EMUI 9 drivers. ACK uses a 253.6 mA pulse
and sets the hardware cutoff to 600 ms. The capture provider stops the
pulse as soon as it has selected a frame within the exposure window.
[Android capture profile](ack-camera.md#android-capture-profile)

The signed Vanilla and GApps builds use the MP3331 through the shared
HISP200 camera provider. [Signed capture and flashlight](ack-camera.md#signed-capture-and-flashlight)

## Verified on the phone

On 2026-11-20, Android 17 completed boot with the unified kernel and the
GNSS, speaker and torch vendor profile. The launcher verified the stock
kernel and recovery ramdisk readbacks before Android handoff. The MP3331
reported chip ID `0x18` and CameraService enumerated rear flash device `0`.

Two taps on the Quick Settings Flashlight tile produced off → on → off in
the MP3331 mode readback and in Android's flashlight state. CameraService
reported `AVAILABLE_ON` followed by `AVAILABLE_OFF`. The bench captures
showed the corresponding tile and lighting changes, and the user confirmed
the rear LED turned on and off. The test ended with the torch off. Torch
behavior across system suspend remains unverified.

[Device report](../reports/ack-flashlight-device.json) ·
[Boot report](../reports/user-android17-261120171025636965.json)

After testing still flash, the Flashlight tile again switched the MP3331
off → on → off. A separate flash pulse had cleared the hardware enable
by the 800 ms readback without a software stop.
[Still-flash evidence](../reports/ack-hisp200-still-flash-device.json)
