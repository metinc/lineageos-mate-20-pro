# Mate 20 Pro Bluetooth discovery under Android 17

The installed EMUI 9 exposes `android.hardware.bluetooth@1.0::IBluetoothHci/default`
and lets its Bluetooth stack open `/dev/hwbt`. The device uses the HI1103
BFGX transport on PL011 UART4 at `0xfdf01000`. The archived EMUI 12
`libbt-vendor-hisi.so` still references `/dev/hwbt`. The corresponding
HarmonyOS 4 source implements H4 framing over the BFGX character device.
Its `hw_bt_write` accepts a complete H4 frame or combines a one-byte type
write with a following payload. The ACK build uses this driver and the
UART4 setup verified for [GNSS](ack-gnss.md).

| HarmonyOS 4 source under `drivers/connectivity/hi11xx/hi1105/bfgx/` | Behavior | SHA-256 |
| --- | --- | --- |
| `bfgx_dev.c` | `hw_bt_open`, `hw_bt_write`, `hw_bt_read` and `hw_bt_poll` | `97c424ba84905c2d7b70ec5245a8ab5ba6956f7827c9f68e7cf286c18b8218f8` |

The vendor AIDL HAL holds the character device open while Android Bluetooth
owns the controller. It writes each H4 frame in one operation and uses the
platform packetizer for incoming frames. The Bluetooth profile advertises
classic Bluetooth and BLE and registers `IBluetoothHci/default` before
Android starts the stack. The underlying profile includes MTP and the
GNSS UART setup. Its init configuration advertises two supported modem
slots so that SystemUI can start with subscriptions retained from the
dual-SIM profile.

## Build and boot

```sh
python3 scripts/prepare_ack_bluetooth_profile.py \
    work/ack-gnss-profile-v2/manifest.json work/ack-bluetooth
python3 scripts/stage_ack_mtp_system.py work/ack-bluetooth/manifest.json
python3 scripts/start_android17.py --mtp-system work/ack-bluetooth/manifest.json
```

Use a fresh output directory. The preparation verifies both parent images,
checks the HAL init and VINTF files, and regenerates the matched mount and
handoff checks. Staging verifies both image hashes and the absence of a file
encryption policy on the fresh inodes. The launcher uses the existing
guarded boot and recovery workflow. [Persistent data and recovery](ack-persistent-data.md)

## Device checks

On unified kernel build `5badd7f12379b982fd1645bcf094c9431788a1d5`
(boot `44f5585a-f43e-4ef4-9bc8-06a786567058`), opening `/dev/hwbt`
brought up the BFGX controller over UART4. HCI Reset and Read BD_ADDR
returned successful Command Complete events. The controller-reported
address differs from the address stored by EMUI 9. Pairing, audio, and
suspend still need qualification under enforcing SELinux.

On guarded boot `99baca17-6c44-4185-8345-a888614c401f` with unified
kernel build `1ce06e0298f42d91e18fb600f1aca22cb00e2d39`, the profile
set the supported modem count before boot completion. This prevented the
keyguard crash seen with retained dual-SIM subscriptions in the first
trial. **Settings → Connected devices → Pair new device** displayed
**SHIELD** under **Available devices**. The stack had zero bonded devices
and zero Bluetooth crashes at capture. Classic inquiry completed with
`HCI_SUCCESS`, and the LE scan also reported results.

The screenshot `settings-v2.png` and the framework and boot logs are
under `work/ack-bluetooth-reference/`. The launcher restored and verified
the EMUI 9 kernel and ramdisk before Android handoff.

## Factory Bluetooth address

HarmonyOS 4 `bfgx/bfgx_bluez.c:hci_bt_bdaddr()`
(`1274bd3ac4a5aa37f69badcc4afbb7cfd47ff0df686a8708a6f5f64308f4fbe7`)
programs the HI1103 address with HCI command `0xfc32`. The archived EMUI
12 `libbt-vendor-hisi.so`
(`828adfc6caee40eade4dfb1bdeef57373c81c882769f86ad71a0aec471cf5d07`)
confirms the six-byte, least-significant-byte-first payload.

The shared AIDL HAL applies the validated `ro.boot.btmacaddr` address
after a successful HCI Reset and waits for the controller before
forwarding the reset completion. The address is applied again after
the next controller reset. A missing address, rejection, or timeout
leaves Bluetooth available using the controller's current address.

A bootloader can supply the standard property. For the private LYA
trial, pass the saved stock address as `LYA_BLUETOOTH_ADDRESS_FILE`
to the unified kernel builder. The builder keeps the device-specific
value in the private boot image and clears it from reused build settings
when the input is absent. System and vendor images stay shareable.
The prototype has an address captured from running EMUI 9 under
`work/ack-bluetooth-reference/`. The captured four-byte NVE record
does not contain that address.

The ARM64 HAL compiled and the H4 host tests checked the reset sequence,
command bytes, rejected commands, timeout and late completion.
The compact signed trials passed AVB and VINTF checks against reference
ACK kernel `50d84aa5`. Verify the address after cold boot and after
toggling Bluetooth, then pair, reconnect and stream audio after suspend.
[Vanilla Bluetooth trial](../work/ack-fingerprint/release-integration/vanilla-r18-bt-identity-test/verified-package.json) ·
[GApps Bluetooth trial](../work/ack-fingerprint/release-integration/gapps-r18-bt-identity-test/verified-package.json)
