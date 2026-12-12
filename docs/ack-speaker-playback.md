# Bounded ACK speaker playback

The native speaker path now produces physically recorded music from `test.mp3`
at 40%. The decisive packing comparison used the same Android17 boot, playback
scene and volume: right-justified samples yielded zero waveform matches; placing
S16 in bits31:16 yielded nine matches over 4.5 seconds. The integrated build
also passes its first speaker open after boot: one bounded clock reinitialization
recovers the cold amplifier fault, and the microphone matches 23 windows over
15.5 seconds. The full track completed all 10,726,923 frames in 224.792 seconds
with player exit 0, bus_fault 0, locked amplifier status before/after and kernel
taint 0. The
user also confirmed audible output.
[Integrated acceptance](../reports/ack-speaker-audible-v1-device.json).
[Acoustic controls](../reports/ack-speaker-acoustic-controls-v1.json).

The original successful DMA runs were silent. Two independent faults mattered:
CS35L36 `INT4_RAW_STATUS=0x16020` reported PLL-unlock bit13, and the ASP FIFO
requires the 24-bit payload in bits31:8. Shifting S16 by 8 rather than 16 attenuated
it by another 48 dB. Clearing HI6403 `S4_TX_CLK_SEL` (`0x7207:0x70→0x30`) changed
amplifier status to `0x11ca0`, but clock lock alone still did not establish sound.
The native bypass retains the installed amplifier sequences and S1→M1→S4 route.

Startup waits for both framers/interfaces before reconfiguration, switches to
the codec framer using Huawei's 24.576-MHz root-frequency handoff, then selects
the 6.144-MHz playback scene (gear 8, `0xc28/0xc2e`, 48 kHz). S4 starts after the
codec PLL and bus clocks. If the amplifier remains unlocked, it is muted, the
track is removed and clock ownership returns to the SoC before one bounded
reinitialization. A persistent clock fault rejects playback. The driver checks
amplifier lock after power-up and records status before/after playback. Host transport acceptance also requires
lock, exact DMA frames and no reported bus/audio errors; it explicitly leaves
`audibility_confirmed=false`.

`scripts/verify_ack_speaker_recording.py` verifies actual sound with at least
four consistent 250-ms waveform matches spanning two seconds. Brio 500 recordings
of stock playback and the corrected ACK sample pass; ambient audio and silent
ACK samples fail. Private recordings/builds remain in ignored
`work/ack-speaker-audible-v1/`.

The native diagnostic path uses root and host MP3 decoding. The Music app
path below uses Android's decoder and mixer.

## Music app playback

The Android 17 image had two independent blockers. Codec2 defaulted to HIDL
while this image declared the software store over AIDL. The codec registry
therefore had no MP3 decoder, and Music advanced without creating an audio
track. Selecting `media.c2.hal.selection=aidl` and restarting the media
services exposed `c2.android.mp3.decoder`. The ACK product now selects AIDL.

The reference audio HAL also discarded speaker PCM. Apply
`device/huawei/lya_ack/patches/0006-audio-lya-speaker.patch` in
`hardware/interfaces` and build the core diagnostic HAL and
`lya-speaker-broker` with the ACK product. The patch sends 48 kHz stereo S16
from the Android mixer to the kernel driver through a local sequenced-packet
socket. The HAL verifies a root peer, and the helper accepts the audio HAL's
UID and acknowledges completed writes. The driver took about 1.15 seconds
to prepare after a cold retry, so the HAL allows five seconds to open and
one second per PCM reply.

On boot `fbf62f50-76aa-486e-a76a-a6e7a9bf9cdc` (ACK 6.18.32 build
`3a4a4c23595ed1041545d1f3a08bb6587a71ab55`), the rebuilt HAL was bind-mounted
over its APEX executable in PID 1's namespace. The trial ran the helper as
root, set the native gain to the previously verified 40%, kept media volume
at 11 of 15 and set `audio.offload.disable=true`. Music opened the indexed
`test.mp3`, used the MP3 decoder and played a 44.1 kHz track routed to the
speaker. The mixer converted it to the driver's 48 kHz format. The amplifier
reported PLL lock, the kernel was untainted, and a Brio microphone recording
matched 21 waveform windows spanning 16 seconds. The user confirmed audible
playback. The diagnostic builds and raw evidence are under
`work/ack-framework-speaker/`.

The diagnostic launcher now enables speaker playback by default. It signs the
rebuilt audio APEX with the existing diagnostic keys, packages an init-managed
speaker helper with only `SYS_RAWIO` and Codec2 selection in the selected
vendor derivative, and updates the paired handoff and mount checks. The
launcher stages the new vendor as a fresh ENODATA inode so the original
profiles remain available for rollback.

After returning to EMUI and starting the matched GNSS profile, Android init
started the helper and software Codec2 exposed the MP3 decoder. On build
`ce686b378d44993e525c7c08a05919e20ddba621`, Music played `test.mp3` through
the speaker without a live audio override. The amplifier locked, the Brio
recording matched 16 windows over 12.5 seconds, and the user heard playback.
The GNSS AIDL service remained registered. Android rejected the vendor
offload-disable property at startup, so this validates the PCM mixer route
used by Music. [Restart evidence](../reports/ack-framework-speaker-boot-v1-device.json).

Use `--no-framework-speaker` to start the original profile for isolation.
Receiver, call audio, Bluetooth and offload remain open.

## Built-in microphone capture

The default Android 17 launcher prepares the audio APEX and a vendor service
for the built-in mic. The AIDL primary input advertises buffered 48 kHz S16
mono and stereo. Mono uses the stock main mic (MIC4); stereo also includes
MIC3. The HAL implements microphone mute before handing PCM to Android.
The vendor service opens the privileged capture device for the audio HAL.

Both EMUI 9 and EMUI 12 LYA mixer files route `media-main-mic` through
MIC4 → LINEINR → ADC0L → U1 and MIC3 → LINEINL → ADC0R → U2.
HarmonyOS 4's `audioup_power_event` and `u12_select_pga` agree with the
EMUI 9 PGA bypass sequence. Its `slimbus_select_scenes` and
`slimbus_da_combine_v3.c` select gear 10, subframe 1/32, channels 3/4
and segments `0xc87/0xca7` for normal capture. The port uses that
scene when recording, with playback segments `0xcc1/0xce1` when both
directions are active. The kernel uses the EMUI 9 HI6403 ASP request
mapping (ports 2/3, DMA 7/8) and the linked descriptor programming
shared by EMUI 9 and HarmonyOS 4. It reads completed periods and reports
DMA errors or overruns to the HAL. [Pinned source inputs](../device/huawei/lya/ack/audio/inputs.json)

The matched thermal-v4 set derives all three size checks from the same
compact vendor image. The initial native handoff guard had retained the
original image size, which blocked boot. The corrected
`v-aud-3f9e9a0acd74.img` has 689,464 sectors and retains 128 MiB for
further overlays. Its staged hash and `ENODATA` policy were verified.

The original Android 17 recordings contained only zero samples despite active
SLIMbus sink ports and DMA transfers. A live EMUI 9 Recorder session provided
working codec readbacks. The port now initializes the stock LINEIN PGA and
physical ADC1, sets `ADC_SOURCE_SEL=0x1f`, and clears both uplink SRC FIFOs.
The shared codec bring-up carries register values forward in software during
ordered bias and PLL writes. This preserves earlier bits across successive
SSI writes and gives the VREF and PLL transitions time to settle. The active
VREF readback now matches EMUI 9 at `0x74`.

On unified kernel build `44ed1b81b46cd451a2648d0e2174d488ac040707`,
LineageOS Recorder showed a waveform for music from a nearby speaker.
Two saved stereo WAVs had signal on both channels after the startup transient,
including after reopening Recorder. During a third recording, Android's
microphone privacy switch produced three seconds of zero samples on both
channels, and signal resumed after microphone access was restored. Speaker
DMA completed before and after capture without a bus fault. Audible speech
and Huawei Camera video with sound remain to be qualified.

## Signed user builds

Vanilla and GApps use the same Audio APEX and init-managed brokers for the
speaker, built-in microphone and cellular voice route. The brokers run as
`audio` in the enforcing `lya_audio_broker` domain. Ueventd assigns the three
character devices to `audio` with mode 0600. The domain can access PCM and the
voice mute ioctl. The APEX runs as `audioserver` and verifies the broker UID
with `SO_PEERCRED`. Each broker calls `listen()` after init switches to
`audio` and checks the caller UID when it accepts a connection. The signed handoff
selects device-node access and the previously validated 40% native speaker
gain in the matched kernel. The receiver test devices and raw HiFi controls
still require `CAP_SYS_RAWIO`.

Verify Music playback, Recorder capture and microphone privacy, and a two-way
Slot 1 call with mute on both signed products. Check cold start, routing
changes and resume on the installed builds.

## Reproduce

`scripts/start_android17.py` includes the dormant speaker endpoint in the same
unified kernel as Wi-Fi, graphics, UFS and battery. Use its fresh device report:

```sh
python3 scripts/play_ack_speaker.py $HOME/Music/test.mp3 \
  --device-report reports/<selected-boot>.json --work-dir work/<playback> \
  --volume-percent 40
```

The player verifies root, boot UUID, SDK37 and the actual kernel build ID,
decodes to 48kHz stereo S16_LE, then streams PCM on Android to `/dev/lya-speaker`.
Transport success requires player completion, the exact hardware DMA frame
count, amplifier PLL lock and no reported audio/bus errors. It explicitly leaves
`audibility_confirmed=false`; use a physical recording for acoustic acceptance.
`--seconds 1` bounds diagnosis of a specific failure.
`LYA_SPEAKER=0` omits the endpoint for isolation diagnostics.

Opening the endpoint powers ASP, enables codec MCLK, initializes HI6403 and
SLIMbus, and enables only the speaker's CS35L36. The root-only
`volume_percent` control accepts 0..100%; the kernel default retains the original
6.25% (-24dB) level. The player sets and reads back an explicit requested level
before streaming. This directly scales native PCM rather than Android media
volume. Close stops DMA and mutes the speaker. Playback holds a wake source. Probe
performs no audio MMIO. Existing boot, calibration, thermal, readback and return
watchdog safeguards remain; the diagnostic profile retains permissive SELinux
and ART skip. No unrelated functionality was retested for this bounded task.

## Sound & vibration settings

The no-Bluetooth diagnostic profile exposed a SettingsLib constructor bug:
`LocalMediaManager` returned before creating `InfoMediaManager`, then
`MediaOutputPreferenceController.onStart()` registered a callback on that null
backend. Build `d66a6797f4abef15af76dcb4744208cdeed0ed25` reproduced the crash
through both the Sound intent and direct activity.

`device/huawei/lya_ack/patches/0004-settingslib-media-without-bluetooth.patch`
always creates the routing backend, whose Bluetooth manager parameter is
nullable and whose Bluetooth-only paths already handle its absence.
Patch `0005-settings-unavailable-media-output.patch` in `packages/apps/Settings`
also keeps the unavailable media-output preference hidden and skips its lifecycle
and queued UI callbacks. Both patches are required by the normal system build's
setup-patch check. Apply with `git apply` in their respective checkouts, then run
`bash scripts/check_ack_setup_patches.sh`.

A cached-input build compiled both changed Java classes, replaced them in the
existing Settings input JAR, and ran the generated R8, alignment, packaging and platform
signing commands. The normal `-j24 Settings` build was stopped after it queued
18,068 unrelated rebuild actions. Inputs, commands, original/fixed APKs and logs
are preserved under `work/ack-sound-settings-v1/`. The fixed APK was installed
successfully with `pm install -r` in PID1's mount namespace, as a persistent-data
system-app update; the read-only system image remains the original baseline.
On the same boot, the Sound intent, Settings menu tap, Home/reopen and scrolling
passed with Settings PID6170 unchanged. Inspected screenshots show the volume
controls and lower sound preferences; no Settings exception followed the final
install. [Acceptance evidence](../reports/ack-sound-settings-v1-device.json).
This change does not integrate the audio HAL or connect Android's volume UI to
the separate native PCM endpoint.

## Hardware and source decisions

Working EMUI9 identifies HI6403 and CS35L36 at secure I2C4 addresses 0x50/0x52.
The installed DT maps chip0 to the speaker and chip1 to the receiver. Only 0x50
is operated. Its GPIO30.5 reset sequence is exactly `<1 1 0 1>`; I2C4 uses the
installed GPIO29/30 alternate function, with bounded 100kHz controller timing.
The installed XML's INIT_CHIP slot0 and POWER_ON_L sequences are preserved.

HarmonyOS4's Cadence engine supplies SLIMbus enumeration/channel messages.
DMA5/6 feed SoC ports0/1 into codec ports0/1, channels1/2, at 48 kHz with 24-bit
samples and playback-scene segment distribution `0xc28/0xc2e`. Codec M1L/R selects
S1L/R directly, bypassing DSPIF8; S4 transmits I2S to the amplifier. No proprietary
audio DSP firmware or speaker-protection algorithm is claimed.

Both Huawei generations require analogue isolation release (register0x7161,
initially0 on ACK); this resolved the PLL timeout. Their shared PLL initialization,
EC-dependent bias selection and separate power/reset/isolation transactions are
retained. The installed amplifier reset and I2C pin setup resolved address NACK.
Later `da_combine_v3/{resource_widget,da_combine_v3}.c` and
`smartpakit_i2c_ops.c` were compared with EMUI9 and the actual board configuration.
Input hashes are pinned in `device/huawei/lya/ack/audio/inputs.json`; the tested
unified build manifest records the staged source hashes.

The initial transfer used build `5eedbd320d0d9b7283e38fb32c9fa789b9d23569`
and took 224.137 seconds including setup. Raw evidence and prior trial identities
remain under `work/ack-audio-speaker-v1/`; large images and reference sources
remain in ignored storage.
