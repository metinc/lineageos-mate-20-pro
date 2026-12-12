# ACK cellular data

Slot 1 cellular data passed on Android 17 with the unified ACK 6.18 kernel.
The phone received three replies from a public IPv6 address through `rmnet0`
with Wi-Fi disabled in the earlier single-SIM trial.
Both physical slots now load subscriptions in the
[dual-SIM diagnostic profile](#dual-sim-diagnostic-profile).

## Reference and implementation route

[Reference inventory](../reports/ack-cellular-reference-v1.json) captures rooted,
boot-complete Huawei 4.9 build `ca2af5b7bcf5abfad4c633551c2e56d20d0793f2`.
Slot 1 reports LOADED and data registration IN_SERVICE; Slot 2 is absent.
This capture did not enable data or test cellular traffic.

The user subsequently replaced that SIM because it had no internet service in
this country. The replacement is verified as subscription 0 in physical Slot 1
(slot index 0). On the same rooted reference boot/build, disabling Wi-Fi gave
`rmnet0` an IPv4 address. `ping -I rmnet0 -c 3 -W 2 1.1.1.1` received
3/3 replies, with interface TX/RX packet counters each increasing by 3. Wi-Fi
was disabled during the probe and restored afterward; mobile data was already
enabled. This establishes a working SIM/network reference, not ACK acceptance.
[Replacement-SIM evidence](../reports/ack-cellular-replacement-sim-reference-v1.json).

The running 64-bit `/vendor/bin/hw/rild` loads 16 vendor ELF binaries, including
`libril`, `libcommril`, `libbalong-ril` and its two slot libraries. It advertises
standard HIDL radio 1.0/1.1 and Huawei extensions. Its real descriptors use
`/dev/appvcom*`; the reference kernel exposes `rmnet*` data interfaces.
The inventory records DT_NEEDED libraries and device paths. All binary reads
were checked against device SHA-256; binaries stay in ignored `work/`.
`scripts/check_ack_radio_elf.py` verified the capture hashes and checked all 16
binaries against the Android 17 vanilla product's VNDK 28, runtime APEX and
system libraries. The direct imports resolve and the segments meet 4 KiB
alignment. Android 17's ARM64 Bionic linker under QEMU listed 29 dependencies
for `rild` and 33 each for the three Balong RIL libraries with explicit search
paths.

The archived LYA EMUI 12.0.0.142 vendor declares HIDL radio 1.4 for both
slots and RadioConfig 1.1. The archived `libril.so` imports the corresponding
`registerAsService` methods. Android 17's framework supports both versions.
Its Slot 1 Balong library shares 18 literal `/dev/appvcom*` endpoints with EMUI
9. The extracted vendor image SHA-256 is
`3dcdc26af1a8a18c52c76d1928c2ef54f7fe9105d7effa392ade27c0be170364`.
ACK keeps VNDK 28 and built `com.android.vndk.v29.apex` with SHA-256
`0ef9b2aed222905c199bec81f211a9390c85dcd2b44c1c0edf9015b6fdc52e7f`.
All 24 archived vendor ELF inputs passed the dependency check against the
built APEX and the runtime from the matched thermal handoff's system image.
`prepare_ack_radio_runtime.py` stages the 24 pinned vendor files and extracts
the archived radio declarations. Android's VINTF tool merged the fragment
with the thermal v4 vendor manifest. Under QEMU the matched Bionic linker
resolved `rild` and all three Balong libraries in an isolated namespace using
VNDK 29. Substituting VNDK 28 failed on `android.hardware.radio@1.3.so`.
Stock EMUI 9 registers HIDL Radio through 1.1 for both slots. The Android 17
framework requires at least 1.4. Using EMUI 9's Balong library with EMUI 12's
wrapper also leaves unresolved imports, including `RIL_set_meid` and
`getM1LteCap`.
`prepare_ack_radio_system.py` adds VNDK 29 and keeps the framework
`android.hidl.manager` declaration visible at the matched vendor's FCM level.
The existing token manager declaration keeps its level limit. The
optional `--radio-system` launcher path matches that image to thermal v4 and
the private modem handoff. The flash preflight checks the full system hash
and plaintext policy. The read-only mount and supervisor check both files.
The phone has insufficient staging space for a second full system image.
`prepare_ack_radio_extension.py` builds a 210 MiB ext4 image with the
unchanged Compos and VNDK 28 APEX files, VNDK 29 and the adjusted framework
manifest. `stage_ack_radio_extension.py` verified its hash and plaintext
inode on stock EMUI. On Android 17 boot
`1632b538-3955-4a5f-8bf2-b238293d6e81` (unified build
`12da15d74c0c4c675b60f6fa51473f7d656a6a5c`), the guarded handoff attached the
extension read-only before APEX activation. Both VNDK versions activated,
`hwservicemanager` reported ready, and Android completed boot.

`prepare_ack_radio_vendor.py` adds the radio runtime and VINTF fragment to a
separate thermal v4 vendor image. `stage_ack_radio_vendor.py` preserves sparse
extents and verifies the expanded digest and plaintext inode on EMUI. Use
`start_android17.py --radio-vendor` with the compact radio extension. The RIL
uses the existing Android radio UID and starts explicitly during the trial.

The rebuilt radio vendor booted on Android 17 as
`a0be4421-99f5-477c-999b-4fe1f63d5c7d` (unified build
`cd468973f6437c4c8183e1d5dde53b4c778b24f6`). It selected Android 17's `libc++`
and `libbase` and VNDK 29's radio libraries. `ueventd` applied stock permissions
to all 12 modem command ports. The radio process held all 12 descriptors and
registered Radio 1.4 for both slots and RadioConfig 1.1. The modem stayed off,
SIM state was empty and `rmnet0` stayed down.

Port the AP modem stack from source; the preserved 4.9 module cannot be loaded
into ACK. Comparing its imports with the current unified System.map finds 106
absent names, including the five TEEK client calls, mailbox/USB/SOCP dependencies
and removed Linux APIs. Name matches do not prove ABI compatibility either.
The existing ACK TrustedCore components have host coverage. The vendor kernel
client, authentication and lifecycle providers compile and resolve the loader's
five TEEK calls plus their authentication and client lifecycle dependencies.
On Android 17 boot `3b41248c-932f-4997-a8e5-34e8285633ac` (kernel build
`2553681c6c1368f08fdefcdf15f2a18886d57a17`), stock EMUI `teecd` registered
its filesystem, MISC and socket agents. The Huawei libteec 2.0 HAL registered
with Android 17's HIDL service manager. The stock authentication daemon
listened on both original init sockets after the launcher reproduced
their descriptor names. The trial used byte-verified stock policy files and
temporary secure storage. The native context probe still failed at login
with `0xffff5002` after the stock authentication daemon failed to retrieve
an app certificate for the probe. Android's app protection blocked the
separate diagnostic APK. The modem start gate remained unused and `rmnet0`
stayed down, with no caller-policy ioctl observed.

The installed EMUI kernel's `TC_NS_set_nativeCA_hash` limits caller-policy
files to 8 KiB and returns TrustedCore's result. ACK matches that limit and
checks the copied header's length before submitting global command `0x13`.
The archived EMUI 12 kernel and HarmonyOS 4's `tc_ns_set_native_hash` both
use a 16 KiB limit. HarmonyOS 4 maps firmware errors to `EPERM`
(`core/agent.c` SHA-256
`a748875ab3acf9c5428bed607f535ec559242fe7e35b3cdd2af90ab3038172e9`).
The full selected ARM64 source probe compiled. Host checks covered size,
copy and allocation failures, the root check and firmware-result propagation.
The archived EMUI 12 `teecd` reached the policy ioctl on ACK, but its 11,232-byte
record was rejected by the installed limit before submission. Rooted EMUI 9.1
readback confirmed that both installed secure firmware partitions (`teeos`
and `trustfirmware`) differ from the EMUI 12 archive. In the installed kernel
image, the only direct call to `TC_NS_set_nativeCA_hash` from normal and init
text is in `tc_client_ioctl`. On enforcing EMUI 9.1 boot
`336f0c85-d8cf-4174-8e84-752f235dea67`, a worker of the original
`/vendor/bin/teecd` made three successful policy ioctls about half a second
after init restarted `teeauth`. Restarting `teecd` alone produced no policy
ioctls in the 10-second window. A follow-up stock trace tied the upload to a
Binder call from `tee_auth_daemon` to the original Libteec 2.0 HAL. The HAL
sent a socket request, and `teecd` read the three stock policy files and
submitted them successfully. On the guarded ACK boot
`b4d4e155-b441-4d57-a57b-3b5c530c27d8`, all three original services reached
their OEM domains and the HAL registered, but `tee_auth_daemon` reported a
missing notch size and made no Binder call to the HAL. Its startup code
requires a parsed `ro.config.hw_notch_size` to reach its initial TUI call.
On guarded Android 17 boot `d10b3af3-40f8-47f3-9572-d9b7f1a5cdb5` (kernel
build `4d6bc1cd26f6f92b9d195905d1d42db63d8408ad`), setting the installed
LYA's geometry `686,100,377,60` reproduced the Binder call. TrustedCore
accepted all three policy ioctls. The modem loader then failed to open its
secure session with `TEEC_ERROR_CA_AUTH_FAIL` (`0xffffcfe5`, origin 3).
The modem stayed off, SIM state was unset, and `rmnet0` remained down.
The separate diagnostic APK was unnecessary. The trial removed the temporary
OEM services and policy extension and left the recovery gate armed.

The installed EMUI kernel exposes `modem_sysboot_wait_start` in its Balong
module. HarmonyOS 4's `loadm_phone.c`
(SHA-256 `942015c8157096a4477e1b7ecefe05cb2bd688c11c7811ca0443d0caf1038da8`)
also keeps modem startup on a kernel thread and uses the sysfs write to
signal it. ACK's original guard ran the loader in the writing Android task.
The TrustedCore login-data path distinguishes callers with a userspace
address space. The guarded start now uses a dedicated kernel thread with a
private copy of the validated Android filesystem context. It retains the
existing boot-mode, storage and single-attempt checks and waits for the
thread's result. All 342 selected ARM64 objects compiled and 50 startup
checks passed, including worker creation failure and one-shot behavior.
On guarded boot `0f9cebe7-2482-462d-9acd-093fc73b19e8` (build
`cc9cddb528749e84ad372957db37c81124b49a78`), the modem opened its secure
session and tried to reload NV. TrustedCore returned success for the first
`SECBOOT_CMD_ID_COPY_DATA_TYPE` transfer. ACK rejected the reply because
the operation address differed from the original request and stopped the
mailbox, so the subsequent allocation failures were secondary. The modem
remained off and `rmnet0` stayed down.
Guarded boot `79dc4d14-bafd-4853-9738-8dcb3f4ddea9` (build
`cdf4626d1f6321f0aae092aa5b7304864b2dc626`) reproduced the rejection after
checking for an exact echo of the encoded request address. Huawei's
`update_client_operation` in HarmonyOS 4's `core/gp_ops.c`
(SHA-256 `5cf5d35082b28e001f85ce1ccc2a3f8dcfca3c67aca4b5b162d8acb2a85e4a1e`)
uses the original operation and only updates output parameters.
SecureBoot's modem reset, VRL copy, data copy and verification calls have
input-only parameters. ACK retains the original operation allocation for
their successful, authenticated replies and verifies the other metadata.
On guarded boot `e1be165a-fd30-40ef-a2bc-d3b2226cf690` (build
`3acf47d291266fc72a3844145d9f54c9b5300c90`), the loader verified and
reloaded modem NV and transferred the signed `sec_phy.bin` VRL and image.
The PHY verification command stopped in `combine_temp_token` on a
timestamp mismatch before submission. The modem remained off and
`rmnet0` stayed down. The recovery gate remained armed.

A comparison-only trace on boot `d6cbfbde-3fd8-401d-8064-7ee36047b03e`
confirmed that the TEEK caller's timestamp changed after the last PHY
copy while the driver copy retained the last written value. The loader's
`load_session` in that build was 48 bytes. The authenticated provider
writes 24 bytes at offset 32, overlapping the adjacent `g_images_size`
array by eight bytes. The PHY image size overwrote the second half of the
timestamp. The source probe now supplies `CONFIG_AUTH_ENHANCE` to both
Balong and TrustedCore through their common flags. The ARM64 loader's
session allocation is 72 bytes, matching the installed EMUI module.
On boot `c3971c48-de5a-4033-82c1-c184763037c7` (build
`8efaa234873a8de53f959e8ad40e3f36c6eef225`), NV, PHY, the modem device
tree and the signed modem image all passed verification. The CCPU sent
its diagnostic command list and Balong reported `MODEM_STATE_READY`.
The radio service opened its command ports but reported the radio
unavailable, including after a restart. AP VOS startup reported a
load-config failure for `ACPU_PID_ADS_DL`. The ACK device tree omitted
the ADS DMA device required by that PID. Both stock EMUI device trees
declare `hisilicon,hisi-ads`, and stock EMUI 9 binds the node to `hisi-ads`.
With that node restored, boot `33f661c1-5ef9-4676-acc8-a7be01a85795`
(build `1805843328f9f2f8afe8d6d3289ea41b57b01f67`) successfully bound
`hisi-ads` and completed VOS startup. The modem reported ready.
Blocking probes received `OK` for basic `AT` on `appvcom`, `appvcom5`
and `appvcom20`. `AT+CPIN?` timed out on the first two ports. The vendor
radio waits for a successful `^PSINIT` notification before initialization.
On guarded boot `0fd7adf4-94fd-471c-b717-7022916e85b2` (build
`7b84340549bf70eeb80d6a5a6e353ac18e39f1f3`), RIL held all 12 command
ports before the modem start. Logical modems 1 and 2 sent `^PSINIT: 1`.
The primary logical modem received the Slot 1 USIM status and completed
reading its files. It confirmed the initial LTE startup during the no-SIM
phase, then logged a second LTE start request after reading the SIM with
no matching LMM confirmation or `^PSINIT` observed. With the SOCP clock
corrected on boot `6393c113-ca20-41ec-b5a4-2ecb323e2f9d`, the second LTE
start completed and the RIL processed the primary modem's `^PSINIT: 1`
and reported radio availability. Android's SIM-status and radio-power
requests remained unanswered after the RIL sent `AT+CFUN=1`. Android SIM
state remained empty and `rmnet0` stayed down.

With `rild` held stopped on guarded boot
`57aaf823-458a-41f0-a804-b48a441d2e30` (build
`f1071e5dd7d11b07febecf1c1833fa917671696b`), the modem again stalled at
the second Slot 1 LTE start. After up to 30 seconds waiting for primary
initialization, `appvcom3` returned `OK` for `AT`. `AT+CPIN?` and
`AT+CFUN?` each yielded nine bytes and no command result. The modem-only
trial reproduces the stall without framework radio commands. SOCP, IPF, PSAM
and Slot 1 hot-plug drivers were bound. Stock recovery boot
`74db38eb-3b27-42c3-9892-7869c1f17b9e` verified the original kernel and
ramdisk hashes and loaded Slot 1.

On guarded boot `8490a5c0-4432-4bcb-b025-22ff73f3c6dc` (build
`6e99bf9c2daf958617e62c917e84e988d3037c5b`), Android reported Wi-Fi disabled
and `wlan0` was down before the signed modem started. The primary modem
confirmed its first LTE start, then stalled at its second request at tick
292 after reading the SIM. Android SIM state stayed empty and `rmnet0`
stayed down. The trial restored the previous Wi-Fi setting.

With the Slot 2 SCI reply in place, Wi-Fi-off boot
`5bc28a31-1c28-4b75-a25c-0a7aafd0637f` (build
`6e1f46231071d618b0d1050e8616d3c31b561033`) confirmed the second LTE start
at tick 292 and issued the primary `^PSINIT: 1` at tick 293. The modem then
issued a second LTE stop request at tick 297 with no observed confirmation.
RIL reported the radio available, requested SIM status and sent `AT+CFUN=1`.
On the unused primary port, basic `AT` returned `OK` while `AT+CPIN?` and
`AT+CFUN?` timed out. Android still had an empty SIM state and `rmnet0`
stayed down.

In twelve saved ACK traces containing the geolocation, USIM and LTE restart
markers, the two second-LTE confirmations followed USIM-first startup. The
gap from the preceding LTE stop confirmation to the next start request was
21 or 26 ticks. The ten stalls had geolocation first and gaps of 39–42 ticks.
Stock boot `c04fd9a2-5248-41fa-afac-536106402bcb` (build
`ca2af5b7bcf5abfad4c633551c2e56d20d0793f2`) also had geolocation first and a
41-tick gap, then confirmed the second LTE start at tick 293. It reported
the same boot mode `1` and auto-switch flag `0` as the ACK boot that reached
radio readiness. Stock confirmed the ensuing LTE stop at tick 300 and the
next LTE start at tick 341. The ACK stall can occur during either transition.

A blocking probe on the unused primary modem port `appvcom3` received
`OK` for `AT`. `AT+CPIN?` and `AT+CFUN?` received no replies after
draining queued output. The modem advanced the GUOM4 transmit read pointer
over the 64-byte `AT+CFUN?` request without a corresponding receive
pointer change. Its destination PID, message ID and length matched the
installed driver. ARM64 disassembly also matched the phone-mode set and
query request IDs (`0x1004` and `0x102f`), their 16- and 12-byte payloads,
and the response fields used by the AT handlers. The same probe on stock EMUI
boot `729fa37f-5cb4-4250-a62a-aa0481ea2a64` returned `+CPIN: READY`
and a `+CFUN` result without a radio restart.

The HarmonyOS 4 VOS table places the primary MMC and LMM endpoints on
the modem CPU. The installed EMUI module and ACK's AT handler print the
received log text on the AP. `AppDS` in the stock kernel log identifies
the relay for these messages.

After the SIM swap, the stock writable NV files and `modemnvm_backup`
differed from the private copy. A refresh of the writable files alone still
stalled. A second trial used a verified copy of all five stock raw NV images
and all five NV/MBN files. The temporary working tree retained the existing
oscillator trim, eFuse IDs and cold-patch record. On Wi-Fi-off boot
`c846a452-bc3f-45a0-99e4-bae24458af0c` (build
`409155a25f70596f0b01c4458a993a7611957e30`), the mounted working tree was
present and the signed loader verified `nv_rdwr.bin` through the normal
reload path. The second LTE start at tick 290 went unanswered, Android's
SIM state remained empty and `rmnet0` stayed down. After the verified return
to stock, the original ACK working tree was restored by inode and the trial
copy retained.

Stock Binder diagnostics identify `system_server`, `HwSystemServer` and
`tee_auth_daemon` as libteec clients. The stock `HwSystemServer` requires
EMUI's system shared UID and Huawei-signed static framework library.
Its embedded certificate differs from the ACK platform signer. The original
vendor `libteec_vendor.so` also has a direct native context path. On rooted,
enforcing EMUI boot `7795bd76-1907-45b0-86aa-b6a239c99deb`, the stock library's
`TEEC_InitializeContext` called from the ADB shell returned `0xffff0000` after
its socket connection failed with `EACCES`. Stock policy permits the vendor
HAL domain to connect to `teecd` and excludes the core shell domain from that
permission. The live stock `rild` had no libteec mapping. Validate policy
initialization through an authorized service with its real identity.

The official HarmonyOS 4 archive is pinned by its existing download manifest.
Its extracted modem tree is under
`work/reference/huawei-lya-harmony4/modem-reference/Code_Opensource/kernel/`.
Of the prior EMUI9 Kirin980 build's 346 selected object source paths, 332 exist
there and 64 have identical hashes; 14 old PPP paths are absent. This compares
the old selection, not a newer product configuration or a successful build.
The newer Makefiles actually select 336 AP objects under the captured Kirin980/
user configuration, and all 336 source paths are present.
Pinned hashes cover loader, IPC/ICC, init ordering, appvcom and RNIC sources.
Both public loaders omit the standalone DSP load required by the installed
firmware. Preserve the PHY-before-modem sequence proven by patch 0025 and
[the earlier 4.9 trial](../reports/kernel-modem-phy-device-test.json).
The working reference mounts the 56 MiB firmware partition `sdd47` read-only.
Its complete partition and signed PHY, modem and DTB hashes were measured.
The ACK handoff candidate verifies the partition hash and read-only block flag
after arming recovery. It mounts ext4 with journal replay disabled, then passes
the detached read-only mount to Android first stage. First stage attaches it
at `/mnt/vendor/lya-modem/modem_fw`. The loader checks the partition, filesystem and
mount restrictions before starting. Host checks cover the mount transfer and
rejection of writes on tmpfs, plus loader rejection of invalid mount metadata.
[Modem firmware identity](../reports/ack-modem-firmware-reference-v1.json).
[Firmware handoff verification](../reports/ack-modem-firmware-handoff-v1.json).

Stock `fstab.modem` mounts `modem_driver`/`modem_fw` read-only and
`modem_secure`/`modemnvm_img` writable. Do not import that mount recipe into the
ACK handoff. Preserve the rule that only `sdd` and `sdd67` become writable;
provide needed mutable modem state through separately validated private images
under unencrypted userdata. Never format or overwrite the original NV partitions.
The reference exposes a 34 MiB EXT4 NV filesystem, a writable 8.5 MiB secure
modem filesystem, four distinct 16 MiB raw NV partitions for backup,
update, customization and factory data, and a 4 MiB cold-patch NV partition.
The reference NV filesystem contains
separate current and backup NV files plus the common and carrier MBN files.
The port needs the file tree and separate private backings for the raw NV
operations.
[Reference storage metadata](../reports/ack-cellular-reference-storage-v1.json).

The HarmonyOS 4 and EMUI 9 raw NV calls use the flash partition names. The ACK
port resolves those labels to five fixed filenames in a verified private
directory supplied by handoff. It pins exact-size, root-only, unencrypted
regular files together before making them available to workers. Lookup stays
on the same mount. Writes use bounded offsets and require a complete write
and successful sync. The reference eMMC erase hook performs no disk erase,
so removing an NV entry clears its in-memory state.

The ARM64 NV object compiles without raw-block imports. Host fault injection
covers open rollback, invalid backing files, out-of-range requests, short
transfers and sync failures.
The legacy MMC entry points share the same pinned backings and bounds checks.
They reject labels outside the private NV table. The erase entry point validates
the backing and preserves the bytes, matching the EMUI 9 and HarmonyOS 4
implementations. Both releases have the same `adp_blk_mmc.c` SHA-256
`fd462a1fe811be1ee5714eb999eeb159d12e59b7ba6e65d94074e971778aaa93`.

The stock oscillator trim is NVE item 259 (`CALC1C2`). Two read-only reads
matched on rooted EMUI, and both private copies in userdata passed digest and
fscrypt verification. ACK loads the six-byte snapshot read-only during the NV
handoff. The comparison runs after the signed modem loader finishes selecting
NV and before it releases the modem CPU. On Wi-Fi-off boot
`75812210-4570-4dae-882a-b39ebbf94130` (build
`b96a4af74a6a1be674f6c1150ae90c786e8ae061`), both fields matched modem NV
items 10023 and 10071. The factory item was untouched. The second LTE start
at tick 291 still went unanswered. HarmonyOS 4 `hisi_pmic_dcxo.c` SHA-256 is
`39d049c74bfe3310670d0d49e9465d5ce4d1039fec8d939152bf14a28fa87350`.
Host checks cover match, mismatch, read failure and startup ordering.

The modem's chip and die IDs come from a private 28-byte snapshot, read twice
through stock eFuse ioctls and verified in userdata. ACK opens the snapshot
read-only during handoff and serves bounded 8-byte and 20-byte IDs to the same
vendor getters. The Kirin980 ICC agent rejects programming and clears the
request payload before replying. HarmonyOS 4 `efuse_driver.c` SHA-256 is
`d37bbf3711be93f20b0d5cc70fce002497edd1ff5d02ef0fb0e01bef119ee0fa`.
Host checks cover ID sizes, missing data and rejected programming requests.

The five raw images and the five measured NV and MBN files are staged in
`/data/unencrypted/lya-ack/modem-nv-seed-v1` on the rooted reference phone.
Each fresh inode matched its source before publication, returned ENODATA from
the fscrypt probe and passed final readback. The copies and their checksums
stay on the phone. The staging check verifies each source individually.
Use `scripts/stage_ack_modem_nv_seeds.py <fresh-work-output> --name <new-revision>`
to repeat the capture on the reference build. The `--initialize-working`
option initialized ten separate, writable inodes at
`/data/unencrypted/lya-ack/modem-nv-v1`. Published readback matched the
private seed manifest, and each working file returned ENODATA. Initialization
refuses to overwrite an existing working directory. The persistent ACK handoff
candidate binds the five raw working files, the cold-patch record and the
working NV/MBN directory before detaching the staging mount.
[Private seed verification](../reports/ack-modem-private-seeds-v1.json).
[Working copy verification](../reports/ack-modem-private-working-v1.json).

The read-only reference NVE ioctl returned the 88-byte item 260. Run
`scripts/stage_ack_modem_nv_seeds.py <fresh-work-output> --stage-cold-patch`
after creating both NV trees. It verifies the private capture under
`work/ack-modem-cold-patch-reference-v1` and publishes `raw/cold-patch.bin`
in both trees. On the reference phone, both files passed readback, the
ENODATA check and the separate-inode check on `sdd67`. A rerun preserves
an existing working record.
[Cold-patch backing verification](../reports/ack-modem-cold-patch-handoff-v1.json).

Native PID 1 requests the bind after the return watchdog is ready. The ACK
handler requires the writable F2FS root of `sdd67`, the staging mount restrictions
and fixed lookups without symlinks or nested mounts. It reports ready after
pinning the backing files and the working directory. A bind failure leaves
recovery to the armed watchdog.
The kernel object and native supervisor compile for ARM64, and host fault
checks cover caller and mount rejection, lookup and open failures, and readback
of readiness. The modem aggregate and the handoff have yet to run on the phone.
[Private NV handoff verification](../reports/ack-modem-nv-handoff-v1.json).

The HarmonyOS and EMUI file adapters use task-local descriptor numbers and
the old kernel syscall interface. ACK opens the known NV and MBN files relative
to the pinned working directory, keeps VFS file references, and propagates
sync errors. Existing files must be private unencrypted regular files on the
same mount. Host cases cover creation, truncation, failed opens and path
rejection. The ARM64 partial link removed the two legacy seek and tell imports.
Boot checks validate the known paths in the private tree and preserve unrelated
entries. A/B recovery checks the full stored SHA-256 field and retains both
copies on verification failure. A verified backup is promoted by renaming
within the private modem NV directory, syncing that directory and then updating
the slot flag. Explicit cleanup uses the same path validation. The ARM64
partial link dropped seven legacy filesystem imports. Host fault checks cover
invalid entries, rename and unlink errors, and flag update ordering.

The backup status marker and NV diagnostics now use known files at the
root of the private working tree. The backup writer syncs the marker and
its directory before writing the private raw backing. It clears the marker
after a complete write and a successful index refresh. Recovery rejects
an incomplete backup or a marker lookup error. Host fault checks cover each
step, and the ARM64 loader and NV partial link has no remaining legacy
file-adapter imports. Live ACK filesystem and modem operation remain open.

The `--stage-secure` option copied the six secure modem files and four
directories into separate `seed` and `working` trees under
`/data/unencrypted/lya-ack/modem-secure-v1`. Both trees matched the reference
file contents, names, ownership and modes through final readback. Each copied
file returned ENODATA. The live source tree matched before and after copying.
The reference ext4 mount applies a shared SELinux context. Enforcement for
the ACK file trees remains open.
[Secure tree verification](../reports/ack-modem-private-secure-v1.json).

The matched thermal v4 storage handoff replaces the native supervisor and
static Android first stage. The supervisor passes detached bind mounts for
the working NV/MBN and secure trees. First stage attaches them under the
vendor mount tree at `/mnt/vendor/lya-modem/mnvm2:0` and
`/mnt/vendor/lya-modem/modem_secure`, then closes the mount descriptors. Android
`vold` removed the previous `/mnt/modem` mounts during startup. The new paths use
the vendor subtree that `vold` preserves. Firmware RFILE aliases still use
`/mnt/modem`. A host mount namespace test exercised staging detach, exec,
inode identity and preservation of the mount restrictions.
[File tree handoff verification](../reports/ack-modem-storage-handoff-v1.json).

## Reproduce the inventory

From rooted reference Android, choose a fresh ignored capture directory:

```sh
python3 scripts/capture_ack_cellular_reference.py work/ack-cellular-reference-new
python3 scripts/audit_ack_cellular_dependencies.py \
  work/ack-cellular-reference-new/manifest.json \
  --output reports/ack-cellular-reference-v1.json
```

The audit additionally requires the extracted newer sources, prior source audit,
preserved 4.9 module and current unified System.map. The capture reads identity,
service metadata and vendor binaries; it does not capture SIM identifiers or NV,
flash, restart services, change radio settings or mount partitions. Binary data
uses base64 because reference `su` can transform raw binary line endings.

## First RNIC source port

The newer Huawei RNIC `rnic_dev_main`, `rnic_dev_handle`, `rnic_dev_config` and
`rnic_ondemand` objects compile with the existing unified ACK 6.18 headers,
compiler and hardening flags. The focused patch uses `eth_hw_addr_set`, retains
NAPI weight 16 with `netif_napi_add_weight`, uses the CPU hotplug read lock and
`proc_ops`, and replaces removed `netif_rx_ni` with `netif_rx`. ACK's `netif_rx`
handles both interrupt and process context. Internal NAPI helpers are static;
shared init/debug functions have declarations. No new warning suppression or
alternate Linux headers are introduced.

```sh
python3 scripts/build_ack_modem_rnic_check.py work/ack-modem-rnic-new \
  --report reports/ack-modem-rnic-compile-v1.json
```

The script checks the official archive and captured product configuration hashes,
stages fresh sources with LF line endings, applies the patch without fuzz and
compiles four objects using up to 24 jobs. It writes only its new ignored staging
directory and requested report. Generated ACK config and active outputs remain
untouched. [Compile evidence](../reports/ack-modem-rnic-compile-v1.json) records
source, object, configuration, patch and log hashes; full commands stay in work/.
The combined packet link below covers the handoff to the modem control objects.

## Appvcom source port

The newer-source appvcom object compiles alongside all four RNIC objects, with
native alignment assertions for its kernel structures. Shared headers use Linux
string/stdarg includes and balanced packing; private kernel objects use native
alignment. All fields, sizes and alignments in the 17 records defined by the
modified shared headers match the original source's ARM64 compiler layouts.
No production pragma warning suppression is added.

Startup registers owned wakeup sources with checked allocation and initializes
both queues, semaphores and mutex before publishing a cdev. Each fixed-major
collision falls back to the correct minor, and class/device/cdev errors propagate.
Opens and modem entity lookup stay closed until all enabled ports are ready.
Failure unwinds resources with separately allocated, refcounted cdevs, so delayed
VFS lookups do not reference freed entity storage. Failed startup cannot retry;
repeated successful initialization is idempotent. Successful registration has
boot lifetime; hot unload is not implemented.

```sh
python3 scripts/build_ack_modem_rnic_check.py work/ack-appvcom-new --appvcom \
  --report reports/ack-modem-appvcom-compile-v1.json
python3 scripts/test_ack_appvcom_startup.py work/ack-appvcom-new \
  work/ack-appvcom-startup-new --report reports/ack-modem-appvcom-startup-v1.json
python3 scripts/verify_ack_appvcom_layout.py work/ack-appvcom-new \
  work/ack-appvcom-layout-new --report reports/ack-modem-appvcom-layout-v1.json
```

The host test executes the patched startup, unwind, getter and open functions
with kernel/VFS stand-ins. All 1,945 injected registration/allocation failures
pass ASan/UBSan/leak checks, with fixed/fallback majors and synthetic enabled/
skipped-port selections. Early and delayed opens are rejected, resources unwind,
and retry/idempotence rules hold. These are not live VFS concurrency, appvcom
command/response or modem boot results. Separate compiler layout checks cover
native kernel alignment and shared record compatibility.
[Object compilation](../reports/ack-modem-appvcom-compile-v1.json),
[startup failures](../reports/ack-modem-appvcom-startup-v1.json),
[shared layouts](../reports/ack-modem-appvcom-layout-v1.json).

## Selected AP build scope

The full source compile probe now uses the 26 captured modem-local Kconfig
selectors, source-relative include directories, official kernel-capable securec
headers and explicit TrustedCore/secure-image mode. These are compile selections;
their kernel providers are not yet integrated. Standard Linux configuration and
headers still come from the unified ACK output. Common headers use
`linux/sizes.h` (the old asm-generic header only forwarded to it) and kernel
stdarg rather than removed bare headers.

```sh
python3 scripts/build_ack_modem_rnic_check.py work/ack-modem-all-new \
  --appvcom --all-modem --report work/ack-modem-all-new-report.json
```

The probe also compiles four native alignment checks for appvcom,
network-manager, RNIC manager and ADS. The commands and latest compiler logs
stay in `work/`. The [scope report](../reports/ack-modem-selected-compile-v1.json)
pins the captured configuration and source inputs. The compile probe preserves
the captured `_MODULE` selector and aggregate-module metadata.

## ICC/IPC control port

The four ICC core/Linux/debug and IPC objects compile with the unified ACK
headers and hardening flags. Private helpers have local linkage; shared functions
have typed declarations, and platform removal uses the current void callback.
The ICC wakeup source is now allocated through `wakeup_source_register`, checked
before channel startup and retained for the boot. Shared semaphore initialization
also precedes task/IRQ publication. An atomic attempt guard rejects retries,
preventing a second initialization from clearing live control pointers. Shared
packet structures and mailbox algorithms are unchanged.

HarmonyOS 4 and installed-generation EMUI 9 both stop draining the IFC
queue when its head carries data and the function has no registered callback.
ACK reports the function ID and length in that case with a rate-limited
warning. The probe preserves the queued bytes and the existing dispatch.
The HarmonyOS 4 `icc_core.c` SHA-256 is
`4aaeaafb83e128596783a41fda3f8941c60998b0e6d0882e6446119791cd139e`.
With Wi-Fi disabled, boot `30902801-6706-4a91-9adb-7e752a10ce1c` (build
`7fa0b78c7d51c8012bb4332a6a839eb8b355a77b`) repeatedly stopped at a
four-byte message for IFC function 4 before the first LTE confirmation.
Function 4 is the Slot 2 SCI channel in the installed module. That boot
then stalled at the second LTE start request.

```sh
python3 scripts/test_ack_icc_startup.py work/ack-modem-all-new \
  work/ack-icc-startup-new --report reports/ack-modem-icc-startup-v1.json
```

Seven ASan/UBSan host cases cover success and wakeup, channel, debug, task and IRQ
failures. The tests verify that missing shared DDR leaves initialization
retryable, readiness follows IRQ enable, and retries leave published state
intact. Legacy partial teardown, live IRQ concurrency and firmware exchange
remain unverified.
[Host evidence](../reports/ack-modem-icc-startup-v1.json).

## Secure loader source port

The newer loader now compiles against ACK. Its root/vendor tables include PHY,
loaded before DTB and modem regardless of cold-patch configuration. Reset failure
closes the opened TEE session. Empty files and short VRL/data/DTB reads return
errors instead of allowing a zero-byte result to appear successful. Kernel
page-cache declarations and function linkage use current APIs. Image address
overrides are per call and must supply a complete, nonwrapping region. The
loader fixes each staging offset before transferring any chunks and checks
that base and patch images fit without overlap. Read lengths are bounded
before narrowing, image accounting handles the HarmonyOS 4 CAS ID outside the
indexed range, and TEE operations start with zeroed parameter storage.
The loader requires TrustedCore, its kernel client, secure-image loading and
the installed legacy image-ID mode at compile time. Without
`CONFIG_KERNEL_CLIENT` the newer headers supplied success-returning stubs.
The ARM64 object now imports all five TEEK calls and requires a real provider.
The loader opens regular files read-only through the ACK VFS and rejects
symlinks, short reads and oversized requests. Modem, PHY, DTB and cold-patch
images require their signed filenames. Optional image types can use the
existing unprefixed format when the signed file is absent.

```sh
python3 scripts/test_ack_modem_loader.py work/ack-modem-all-new \
  work/ack-modem-loader-tests-new --report reports/ack-modem-loader-host-v1.json
```

Seventy-nine ASan/UBSan host cases execute extracted orchestration and image/data
functions. Eight cold-patch/DTB/certificate combinations cover ordering, TEE/reset/
NV/PHY/modem failures and optional certificate failure. The remaining cases
cover short or failed reads, invalid address overrides, transfer failures,
cold-patch placement and verifier failure. The optional DTB branch compiles.
Four negative full-source compiles check the secure
configuration guards. The compiled ARM64 firmware table regions match the
preserved stock module for the ten required modem/NV image IDs, including PHY
`0x29b00000`/`0x800000`. The CAS ID differs (`0xff` in HarmonyOS 4 and `5` in
EMUI 9). The installed EMUI firmware has no TAS, WAS or CAS image.

Both compiled loaders send the same MCORE interrupt (`2`, `31`) to start the
modem after signed image loading. A host replay of the ACK loader matched all
30 transfers recorded during stock boot, including relative source offsets,
destination offsets and lengths for 22 modem chunks, seven PHY chunks and one
modem DTB chunk. A hash-verified read of installed `sec_modem_dt.img` confirms
that board `0x37015000` selects entry 41. Its gzip payload occupies `0x5000`
bytes from absolute file offset `0xd1000`. The live ACK loader authenticated
this entry using the same VRL offset as stock. Its 16 nonsecure shared-DDR
ICC entries agree with both AP trees on order, channel IDs, FIFO sizes and
function counts. Paired channels reverse the interrupt and FIFO directions.
Channel `0x0d` reserves its FIFO space in the modem table with `skip` set
and is initialized on the AP.

The same replay passes against the exact Balong module loaded by the current
EMUI reference. Its modem, PHY and DTB regions match ACK, as does the `(2, 31)`
release notification. Its Slot 2 SCI status response also sends one byte.

The vendor kernel client, session manager, GP operations, mailbox allocator,
shared-memory helper and three authentication providers compile on ACK with
client authentication and token handling enabled. The authentication code
uses ACK's locked VMA/page APIs for executable hashing and waits for the
kernel RNG before requesting challenge and IV bytes. The ARM64 partial link
resolves the five TEEK entry points, nine calls for login, session key and token
handling, and four client lifecycle and daemon access calls. Client opens
require successful TEE initialization. The daemon still requires path and
executable hashing plus its SELinux label, now checked through ACK's LSM
interface. The command monitor also links. It measures timeouts against
boottime and keeps wall-clock timestamps for optional event reports.
The IRQ notification provider compiles with the 4 KiB reference page layout.
It arms the level-high interrupt after registration, then drains any records
already posted. Host fault checks cover IRQ and worker teardown before
firmware unregistration, and page retention if the firmware command fails.
The ARM64 wire
comparison measures the HarmonyOS 4 command at 102 bytes with 18 queue
slots and the installed EMUI reference at 105 bytes with 19 slots. The newer
command embeds the UUID and a global flag. The installed firmware uses a
physical UUID pointer pair, the CFC PID and an authenticated checksum. The
transport for the installed firmware must emit the reference format and
preserve its authentication processing. The compiled GP, session parameter,
mailbox, notification and client control paths now encode the installed
command format. Their mailbox record keeps the global/local prefix and
16-byte UUID at the same address across pending replies. The ARM64 partial
link reaches the native ring dispatcher through the exchange provider. It
associates pending replies with the original task, mailbox and ring slot.
Host checks cover UUID encoding, physical address splitting, resume and
transport error handling. The pool stays private until registration
succeeds. A transport error with uncertain ownership, an unexpected pending
reply or an abandoned GP resumption disables mailbox reuse and further
submissions until reboot. Host fault checks cover registration rejection,
page retention and submission rejection after quarantine. The composed host
test uses the production ring, dispatcher, exchange, SMC state machine and
power state machine with a synthetic firmware peer. The exchange attaches a
waiter before publishing each command and retains it across pending replies.
The vendor notification driver now links to the real wake and broadcast
handlers. The composed test delivers a wake before the dispatcher sleeps and
verifies that the exchange resumes after consuming it. Session key retrieval
uses the bootstrap for the same ring, keeps the root key in native storage
and checks the installed reply's magic, payload length and CRC before
publishing session keys. The composed host test accepts a synthetic encrypted
reply and rejects one with a bad CRC. The HarmonyOS 4 header for outgoing
authentication data omits the CRC written by the installed EMUI
`set_encryption_head`. The ACK client uses the installed codec for
`OPEN_SESSION` and restores the same 24-byte header in GP login encryption.
Host checks decrypt the client's outgoing session parameters and verify
the challenge and CRC. They also check the generated login header.
The installed source and its hashes are recorded with the reference checks.
[Session reference](../reports/kernel-ack-trustedcore-session-tests.json),
[GP operations reference](../reports/kernel-ack-trustedcore-token-tests.json).

The GP client supplies the session scrambling words and its own mailbox UUID
and token addresses. The exchange keeps that ownership across pending replies.
It updates the token timestamp and encodes the installed checksum after
ring-slot assignment, then cleans the token cache before publishing. Reply identity
and applicable checksums are checked before the payload provider runs.
The ARM64 link and composed host checks cover token ownership and cache-clean
failure, pending resumption, open-session context assignment, and corrupted
reply checksums. The native exchange uses ARM64 read/write barriers for the
coherent live ring and mailbox mappings used by EMUI and HarmonyOS. It cleans
the modified token range to the point of coherency before releasing the slot.
The command adapter checks operation, login and session-parameter addresses
against their owning buffers. The reply provider checks login and session
parameters and retains the host-owned operation address on terminal global
replies. ARM64 disassembly confirms the barriers and cache call. Host checks
exercise changed addresses and an invalid resumption.
[Installed ring reference](../reports/kernel-ack-trustedcore-ring-tests.json),
[Installed mailbox reference](../reports/kernel-ack-trustedcore-mailbox-tests.json).

The opt-in modem control fragment supplies the installed TrustedCore
level-high GICv3 SPI 344 (INTID 376). The notification driver checks the
controller, SPI and Linux IRQ mapping, sets CPU0 affinity before firmware
registration, and queues work on CPU0. Host fault checks confirm cleanup
on affinity failure and queued notification handling after arming. The
unified DT comparison preserves the existing nodes.
[DT comparison](../reports/ack-modem-control-dt-v1.json).

The notification driver starts native CPU0 threads for ordinary shadow
requests and matches exit events to their PIDs through the wait registry.
It runs FIQ shadow requests synchronously in the notification worker, using
the worker's PID. Both EMUI and HarmonyOS use `START_FIQSHD` with target
zero when a FIQ notification was missed. The composed host check verifies
the missed-FIQ frame and an ordinary exit posted before its worker waits.
[Shadow reference and host checks](../reports/kernel-ack-trustedcore-shadow-tests.json).

The HarmonyOS agent register and unregister functions use the same installed
EMUI command IDs and mailbox value parameters. The port submits these through
the installed ring with the explicit agent ID. It keeps the agent buffer pinned
after firmware unregistration until the last userspace mapping closes. Host
checks cover accepted control fields, rejected malformed fields, and release
ordering on success and mapping failure. For a pending or shadow request,
the installed binder uses the agent ID to look up and pin the registered
buffer. The handler serializes requests and orders shared memory before the
agent wake and after the response. An active request prevents unregistration,
and a restarted agent waits for prior references and mappings to close. Host
checks cover request identity, missing registrations, duplicate responses
and agent crash. The built-in vendor client runs after CFC provider
registration and binds the installed exchange before registering the mailbox
pool and notification IRQ. Host fault checks confirm that a failed bootstrap
skips mailbox and IRQ setup, and that IRQ failure quarantines the published
mailbox and stops the exchange. The CFC provider reads the sequence counter
from the registered rules and preserves the caller's context ID around each
CPU0 trace. The ARM64 partial link resolves all 13 events in the pinned rules,
covering TEEK and ioctl entry and return, session manager, GP open, and task
authentication. A task with no memory descriptor keeps the installed zero
digest and fixed event. The process branch hashes the task digest with a
32-bit little-endian salt and traces the same salt. Host checks cover the
hashed salt bytes and errors from the hash or trace. The ioctl records the
session result before copying the handle out and closes the new session if
the trace or copy fails.

The HarmonyOS and installed EMUI service workers post global command `0x1b`.
The ACK worker starts on CPU0 after IRQ setup, uses the installed EMUI mailbox
UUID, and waits for a notification while idle. The installed DT disables SPI0
and SPI1, so the EMUI helpers for those buses leave their clocks alone. The
host checks cover allocation and thread-creation failures, command submission,
quarantine, and waking indefinite waiters when transport ownership is lost.
The ARM64 link resolves the worker. The live service command remains unverified.

The command monitor samples the installed ring bitmaps without modifying the
queue. Deferred CPU0 work requests the installed mode-1 SIQ dump and processes
the log archive request. Host checks confirm the SIQ frame and reject calls
before exchange binding or after transport failure. The agent uses ACK signal
locking, and the unified build omits the vendor callbacks for hibernation,
which is disabled in this configuration.
The loader and TrustedCore rules also partially link with the compiled
slice-timer, board-version, BSP print, NV reset and cold-patch objects. The NV worker
initializes its queues and wakeup source before it registers its ICC callback.
Host fault checks verify that failed startup leaves the worker unpublished.
An unreadable cold-patch record stops the loader before it reads image data.
The private backing requires a complete record transfer and successful fsync
for writes. A failed write disables access to that working record for the rest
of the boot. The independent seed is available for recovery after a failed
write or interrupted update. The full kernel link and live timer, NV and
cold-patch operation remain open.

All 14 NV objects compile on ACK, and linking them with the loader and BSP
providers resolves 34 imports. The NV verifier retains the reference
SHA-256 block calculation through the ACK one-shot hash API. The phone NV
upgrade proc entry uses `proc_ops` and registers after NV initialization.
The remaining loader and NV dependencies include reset execution providers,
dump registration and power-management logging. The official HarmonyOS dump
functions return placeholders. The installed Balong module implements
field and hook registration.
[Agent and transport validation](../reports/ack-modem-teek-lifecycle-v1.json).

The GP operation record matches the installed 120-byte ARM64 payload layout.
Normal-world buffer references stay in the GP call state and never populate
the reserved mailbox slots. Host checks cover bounded copyback and short
buffers. The loader passes image chunks by physical address in value
parameters and cleans each chunk to the point of coherency before the secure
copy command. The ARM64 loader and its 91 host cases pass, including cold-patch
read and write failures. Live DTB parsing and firmware authentication remain
unverified.
[Loader layout and sequence baseline](../reports/ack-modem-loader-host-v1.json).
[Current loader and TEEK import checks](../reports/ack-modem-phone-start-v1.json).
[Direct VFS loader evidence](../reports/ack-modem-loader-direct-vfs-v1.json).
[TrustedCore client lifecycle and authentication partial link](../reports/ack-modem-teek-lifecycle-v1.json).
[Installed TrustedCore wire reference](../reports/kernel-ack-trustedcore-abi-tests.json).

The phone startup control runs in the initiating task so the firmware lookup
uses Android's mounted paths. It requires bound raw NV, both restricted writable
F2FS working mounts and accessible firmware before consuming the one startup
attempt. File service, NV, VOS or secure image failure stops the sequence before
the CCPU notification. HarmonyOS 4 calls Huawei's boot-mode provider. The
EMUI 9 source and EMUI 12 binary check the recovery-update flag, and the
broader stock load gate also checks power-off charging. ACK reads the raw
`/chosen/bootargs` property because the forced kernel command line can
hide the bootloader flags. It rejects recovery updates, charger mode and
malformed or explicitly non-normal modes. The normal reference boot has
`enter_recovery=1` and `recovery_update=0`, which ACK accepts. The ARM64
phone startup object links with file service, NV and the image loader.
Forty-eight host cases cover the boot-mode and mount guards, refusal to
retry a partial start and notification ordering.
[Phone startup evidence](../reports/ack-modem-phone-start-v1.json).

The stock init script gives RIL access to `balong_power/state`. The installed
module also registers the `his_boot` ICC callback, which answers the modem's
AP boot-mode query. ACK retains both interfaces. It publishes the power state
only after the sysfs group is available, rejects malformed commands before
reset dispatch, and requires ICC readiness before registering the boot-mode
handler. Both initializers check synchronous driver binding. The ARM64 link
resolves aggregate startup, modem power entry points and ICC operations.
Host checks cover duplicate power requests, reset readiness, malformed
commands and invalid ICC requests. Stock phone shutdown is a stub and remains
inactive. Live RIL access, modem boot replies and the exception worker remain
unverified.

## Network-manager control port

`NetMgrCtrlVcom.c` compiles against ACK with current class/proc APIs. Private
kernel list, waitqueue and mutex storage uses native alignment; balanced shared
header packing preserves all fields, sizes and alignments in ten message records.
Startup initializes synchronization before publication, checks every registration,
and unwinds failures with a separately refcounted cdev. Opens and message delivery
remain gated until ready; failure cannot retry, and successful repeat init is
idempotent. Registration has boot lifetime, without hot unload.

Reads preserve a queued message on a short buffer (`EMSGSIZE`) or copy fault;
zero-length reads return zero. Nonblocking reads consume available messages and
return `EAGAIN` only when empty. Blocking readers recheck the queues under the
mutex after waking, retaining normal-message priority over bind-PID updates.

```sh
python3 scripts/test_ack_nmctrl.py work/ack-modem-all-new \
  work/ack-nmctrl-tests-new --report reports/ack-modem-nmctrl-host-v1.json
python3 scripts/verify_ack_appvcom_layout.py work/ack-modem-all-new \
  work/ack-nmctrl-layout-new --network-manager \
  --report reports/ack-modem-nmctrl-layout-v1.json
```

Host ASan/UBSan/leak checks cover five startup failures plus success, early and
delayed opens, retry, and queue reads. Native compiler assertions check private
alignment even when the header's caller uses four-byte packing. These do not
prove live VFS concurrency, Android netmanager ABI
behavior or RNIC/firmware traffic.
[Startup/read checks](../reports/ack-modem-nmctrl-host-v1.json),
[shared message layouts](../reports/ack-modem-nmctrl-layout-v1.json).

## VOS runtime source port

All 14 selected VOS semaphore/task, memory, queue/message, timer, initialization
and formatting units compile against ACK. Internal helpers have local linkage;
shared entry points and retained diagnostics have typed declarations. The unused
libc `time.h` include is confined to non-Linux builds, and the OSA DMA platform
driver includes current device declarations and uses a void removal callback.
No warning suppression, stub kernel API or standard ACK config override is added.

The EMUI9 and newer public task-registration functions are identical before this
port: both cast `void (*)(void)` to the four-argument task entry type. The port
carries `VOS_TASK_ENTRY_TYPE` through registration and removes casts from all
four actual ADS/PPP/NFEXT callers, whose definitions already take four arguments.
It preserves structures, message layouts and timer/mailbox algorithms.

```sh
python3 scripts/test_ack_vos_task_entry.py work/ack-modem-all-new \
  work/ack-vos-task-entry-new --report reports/ack-modem-vos-task-entry-v1.json
```

The host check extracts the real typedef, API declaration, registration function
and caller signatures. Strict type assertions, ASan/UBSan and function-type
sanitization pass registration/invocation and null/out-of-range rejection.
This does not qualify live scheduling, hardware timer/ICC providers, DMA mapping
or legacy task deletion and partial-startup teardown. Complete those integrations
before relying on VOS startup on ACK.
[Callback evidence](../reports/ack-modem-vos-task-entry-v1.json),
[compile and reference comparison](../reports/ack-modem-selected-compile-v1.json).

## Protocol packing scope

Two patches balance packing in 231 headers, with no remaining packing diagnostics
in parsed units. Explicit native scopes protect VOS/kernel objects, pointer
lists, diagnostics and NDIS timer/interface state. Byte-packed protocol records
and two-byte-packed NV records retain those alignments. Field
declarations, message IDs and scalar types are unchanged. A mismatched SIM-command
header guard is also corrected.

```sh
python3 scripts/build_ack_modem_rnic_check.py work/ack-modem-before-pack-new \
  --appvcom --all-modem --packing-baseline \
  --report work/ack-modem-before-pack-new-report.json
python3 scripts/build_ack_modem_rnic_check.py work/ack-modem-after-pack-new \
  --appvcom --all-modem --packing-only \
  --report work/ack-modem-after-pack-new-report.json
python3 scripts/verify_ack_modem_packing.py work/ack-modem-before-pack-new \
  work/ack-modem-after-pack-new work/ack-protocol-layout-new \
  --patch patches/ack-modem/0008-balance-protocol-header-packing.patch \
  --patch patches/ack-modem/0009-balance-remaining-protocol-scopes.patch \
  --report reports/ack-modem-protocol-layout-v2.json
```

The before/after compiler comparison observes 902,231 record layouts across 336
selected units, with identical types, fields, offsets, sizes and alignments.
All changed headers are observed, with 229 also observed outside partial units.
Six units stop on missing NVE, PMIC, SPMI or string headers; three others have the
baseline SIM-header guard diagnostic. Two headers occur only in those baseline
guard-error contexts. The verifier preserves all nine partial contexts, reports
gaps and exits nonzero; recheck them against a clean baseline before relying on
complete coverage. Other semantic errors remain explicit. Layout observation
does not establish a successful object or modem build. Only the observation tool
downgrades pragma diagnostics; production flags retain them.
[Latest layout observations and gaps](../reports/ack-modem-protocol-layout-v2.json).
Of the additional 140 paths, 134 exist in the working EMUI9 tree; 97 match the
before-packing sources after LF normalization. Exact hashes are pinned in the
[scope report](../reports/ack-modem-selected-compile-v1.json).
The packing-only stage excludes later runtime ports so the comparison retains
identical C sources and flags.

## RNIC manager runtime port

All seven newer RNIC manager objects compile against unified ACK headers and
hardening flags. Implementation-only helpers are static; shared dispatch and
diagnostic functions have owning-header declarations. Private interface/manager
state uses native alignment for skb queues and kernel pointers; 15 selected
configuration/message/statistics records retain complete original field layouts.
The optional disabled SPE configuration is excluded from this comparison.

The newer source replaced EMUI9 wake locks with embedded wakeup sources and added
the non-delayed device/proc startup branch. Both references ignored reset-semaphore
allocation failure. The port allocates and checks a boot-lifetime wakeup source,
propagates semaphore failure and releases the source on that failure. Context
initialization precedes callback publication, including synchronous device-ready
notification. Netdev/proc and reset-registration errors propagate; repeated load
initialization is rejected before it can clear live state. Dial resets retain the
existing wakeup owner. Source/function comparisons are pinned in the scope report.

```sh
python3 scripts/test_ack_rnic_manager.py work/ack-modem-all-new \
  work/ack-rnic-startup-new --report reports/ack-rnic-manager-startup-v1.json
python3 scripts/verify_ack_appvcom_layout.py work/ack-modem-all-new \
  work/ack-rnic-layout-new --rnic-manager \
  --report reports/ack-rnic-manager-layout-v1.json
```

Twelve extracted-C host cases pass with ASan/UBSan across both delayed-init
branches. The captured product enables delayed init; the alternate branch is
host-tested only. Native compiler assertions also pass with an enclosing pack-4
scope. [Startup checks](../reports/ack-rnic-manager-startup-v1.json) and
[shared layouts](../reports/ack-rnic-manager-layout-v1.json) cover neither live
kernel concurrency nor modem exchange. Later startup failures retain resources
for the boot lifetime; partial netdev/proc/callback teardown remains unqualified.

## ADS startup and callback port

All eight selected ADS objects compile against unified ACK headers and hardening
flags. The newer source replaces EMUI9 wake locks with embedded wakeup sources;
its reset-semaphore initialization and DMA probe match the older implementation.
The port checks four allocated wakeup sources and both reset semaphores before
context initialization, unwinds prepublication allocation failures, and rejects
reinitialization. UL PID startup propagates context and reset-registration errors.
The DMA probe publishes its device only after successful mask setup. Successful
ownership remains boot lifetime; dynamic unbind and partial-startup teardown are
unqualified. Source/function hashes are pinned in the scope report.

VOS message handlers return void, while `RNIC_ProcMsg` returns a status. A typed
adapter preserves the original discarded-status behavior without an incompatible
function-pointer cast. Registration checks retain their actual callback types.
Private queue, lock and filter-list containers now use native alignment; hardware
descriptor definitions are unchanged.

VOS performs FID registration and task creation before PID initialization. FID
setup now registers only VOS handlers/tasks; DL PID setup requires successful UL
ownership and a published DMA device. It checks reset registration, initial ADQ
population and IPF callback registration before enabling callback forwarding.
Adapters stay inert throughout setup and after partial failure. Initial partial
or empty queue allocation returns failure without arming a refill timer; active
runtime refill retains the existing retry behavior. Failed ownership stays pinned
until reboot rather than being reinitialized or freed beneath hardware.

Task readiness and PID activation each signal pending RD/refill work, using
release/acquire publication and full barriers before the readiness cross-check.
This covers either startup order without relying on another hardware interrupt.
The older and newer threshold NV blocks are identical and overwrite fallback
values after a failed read. The port copies NV fields only on success, preserving
the existing fallback thresholds on failed or partially written reads.

```sh
python3 scripts/test_ack_ads_startup.py work/ack-modem-all-new \
  work/ack-ads-startup-new --report reports/ack-ads-startup-v1.json
python3 scripts/test_ack_ads_initialization.py work/ack-modem-all-new \
  work/ack-ads-initialization-new --report reports/ack-ads-initialization-v1.json
python3 scripts/verify_ack_appvcom_layout.py work/ack-modem-all-new \
  work/ack-ads-layout-new --ads --report reports/ack-ads-layout-v1.json
```

[Twenty-four host cases](../reports/ack-ads-startup-v1.json) cover allocation,
registration, repeat-init, typed dispatch and DMA-probe failures with sanitizers.
[Six NV cases and 18 downlink-ordering scenarios](../reports/ack-ads-initialization-v1.json)
pass, including immediate callbacks during registration, retained callbacks after
registration failure, partial/empty initial queues, timer gating and both task
startup orders. A negative control restoring the previous NV overwrite fails the
expected assertion. These are extracted-C checks with provider stand-ins; they
do not test live SMP/IRQ interleavings or real descriptor programming.
[Twenty-seven shared records](../reports/ack-ads-layout-v1.json) retain exact
field/type/offset/size/alignment dumps. Four disabled PC5 message records are
explicitly excluded; the optional startup branch has host-only coverage. Native
alignment and skb control-buffer capacity assertions pass under an enclosing
pack-4 scope. The full AP probe has no regressions among previously passing objects.

The streaming DMA path now checks mapping failures before descriptor submission
and records each mapping's length until completion or cleanup. ADS linearizes
uplink skbs before mapping, reserves receive headroom separately, and checks the
returned packet length before extending the skb. EMUI9 and HarmonyOS 4 used the
same unchecked mapping helper. The extracted DMA checks pass under ASan/UBSan
with a non-identity DMA address. All eight ADS objects and the native skb
control-buffer probe compile.

EMUI9 and HarmonyOS 4 carry a physical skb cookie separately from the receive
DMA address. HarmonyOS 4's PSAM64 writes it into a 48-bit field and the IPF64
receive path reads the returned field. The ACK port preserves that value and
registers each outstanding buffer before submitting it. Completion, rejected
submission and reset cleanup consume the same entry. Unknown cookies and
repeated returns for an already consumed entry cannot recover an skb. The port
checks address width and the scratch descriptor array bounds before submission.

The extracted ownership test passes under ASan/UBSan for both descriptor types.
The hardware IPF/PSAM version and DMA aperture still need validation. A physical
cookie can be reused after its skb is freed, so reset quiescence must prevent
stale completions across generations. The inactive SPE remapping path and live
DMA are also unverified.

The IPF and PSAM ports use managed MMIO, clocks and IRQs and check setup
errors before programming queue bases. IPF checks reset callback registration,
and PSAM propagates HAL submission failures to ADS. Both downlink providers
check readiness before serving ADS. EMUI9 and HarmonyOS 4 both ignored the DMA
mask result. The port checks it and selects the PSAM mask after reading its
hardware version. The IPF reset-register property is present in the Kirin980
reference device tree. These remain boot-lifetime providers.

Wake accounting remains in the descriptor reader. Payload logging was removed
from that path because the vendor code unmapped a physical address using the IPF
device before ADS reclaimed and unmapped the buffer. The eighteen ADS, IPF and
PSAM objects partially link with their packet engine calls resolved. Live DMA,
reset behavior and the full modem link remain unverified.

## Shared memory and system controller

The port checks the two adjacent firmware reservations against the Kirin980
product layout before mapping the 11 MiB shared DDR window write-combined.
Both the working reference and the ACK baseline tree carry the two matching
`no-map` ranges. Disassembly of the installed module and ACK NV object shows
the same `0xaef000` offset for NV global info within that window. The driver
rejects any overlap with System RAM. The aggregate
worker requires shared DDR, system-controller mappings and an IPC driver bound
to its device before invoking the remaining modem callbacks. Prerequisite
failure unwinds acquired mappings and propagates to the caller.

The working EMUI reference loads the Balong overlay from the BPF query boot
bundle, with runtime module build ID `a76598c508069d9a0a68aacff327780b05c45c6a`.
The live module and ACK both map an 11 MiB noncacheable window at `0x10000000`,
check version magic `0x2017` in the record at offset `0xaae2d4`, and use a
shared pool at `0x10aaf000` with `0x40000` bytes and 32-byte allocation
headers. Both call the pool initializer before release. ACK calls it before
registering reset because the reset callback requires the pool to be ready.
[Reference boot bundle](../reports/kernel-bpf-query-preparation.json).

The controller port translates and maps complete DT resources and publishes
them together after successful setup. The working reference tree specifies
two aliases of `0xfff0a000` and one range at `0xe0200000`, each 4 KiB. The
ARM64 loader and NV partial link resolves ten imports through the shared
DDR, system-controller, ICC, IPC and reset objects. Phone startup checks these
providers before consuming its start attempt. All 34 startup host cases pass.
The reset node uses the installed `scbakdata13` offset `0x440`. The port
validates the DT offset against the mapped AO resource, allocates a wakeup
source and publishes readiness after setting up both IPC IRQs, the notifier
and the reset worker. Host checks cover register bounds, DT failures and
IRQ connection and enable failures.

The reset acknowledgement uses the firmware's existing 0x60-byte shared
area, with state bytes at offset `0x30` and the Balong IPC semaphore
protecting lock acquisition. Reset returns before writing the boot reason
if the acknowledgement byte cannot be cleared. The polling deadline uses
the caller's jiffies directly. Host checks cover unavailable shared DDR, peer
acknowledgement, deadline wraparound and semaphore contention. The ARM64
partial link resolves the acknowledgement helpers and the modem secure-call
wrapper through the authenticated TrustedCore client. Live mappings, reset,
secure-world execution and firmware traffic remain unverified.
[Control provider validation](../reports/ack-modem-teek-lifecycle-v1.json).
[Phone startup validation](../reports/ack-modem-phone-start-v1.json).

The [modem control fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-control.dtsi)
provides those controller resources, nonsecure IPC at `0xff011000` with GIC
SPIs 154 and 155, all 16 ICC channel records in the firmware's FIFO order,
and both modem FIQ routes. The FIQ provider validates the two routes and
shared DDR before exposing readiness to reset. It publishes the request
for both cores before clearing bits 12 and 13 at `0xfff3512c`. It retains
the reference's 2 ms acknowledgement check and accepts either core's
response. Host tests exercise invalid routes, trigger ordering and
acknowledgement by one core. Hardware FIQ delivery remains unverified.
The fragment uses the HarmonyOS 4 driver bindings and matches the working
EMUI 9 tree. A host-only compile against the unified tree preserves all 207
existing nodes and enables modem reset on the shared mailbox owner. The fragment is ready to include when
building the integrated modem.
[Control DT comparison](../reports/ack-modem-control-dt-v1.json).

The shared allocator initializes after ICC and before the reset controller.
The installed EMUI module confirms the `0x180`-byte management area,
`0x124`-byte pool record and `0x2c`-byte size table retained from the
HarmonyOS source. Free-list entries stay 32-bit physical addresses on ARM64.
The reset callback clears and republishes the record under the Balong IPC
semaphore. Failure to acquire it leaves the record intact and propagates
to the reset sequence. Host tests cover adjacent size classes, malformed
addresses, repeated frees, and startup and reset with a busy semaphore.
The ARM64 link binds the real allocator readiness and reset callbacks.
[Pool and reset validation](../reports/ack-modem-phone-start-v1.json).

Reset sends two-word manual-acknowledgement requests through the existing
HiIPCV230 owner at `0xe896b000`. The installed DT routes mailbox 16 to
LPM3 and mailbox 29 to HiFi. The headers are `0x90300` and `0x2000`,
respectively. The modem fragment enables the routes on the shared owner.
The reset worker checks that the bound owner is available before changing
the boot reason. The port polls for the reply with the AP IRQ masked and
retains a pending transaction after timeout. It drains an AP-owned late
acknowledgement before reusing the mailbox. LPM3 uses a 300 ms deadline.
HiFi uses one 5 s wait for the request to complete, without retransmitting
while the remote side may own the mailbox.

ARM64 partial linking resolves both mailbox calls. Mock MMIO checks cover
the two frames, claim failure, foreign ownership, timeout, late replies and
AVS mailbox 13 isolation. The working EMUI device tree confirms the
routes. Live acknowledgement with AP IRQ delivery masked remains unverified.
[Mailbox validation](../reports/ack-modem-phone-start-v1.json).

The RFILE worker now checks the delivered ICC byte count before dispatch.
The compiled decoder retains 20 request and reply declarations shared by
the EMUI and HarmonyOS sources. It checks fixed headers, payload lengths,
path terminators and reply size limits. The compiled file adapter keeps
full-width AP handles, rejects byte-count overflow and propagates I/O errors.
Host fixtures cover these checks.

The ARM64 partial link now binds the RFILE worker, native VFS operations,
and reset callback. Startup pins the read-only `sdd47` firmware mount and
the named private F2FS working trees on `sdd67`. It verifies the underlying
directory identities, rejects symlinks and nested mounts, and confines the
legacy log root to a private subdirectory. ICC receive and callback removal
share the channel lock when reading or changing callback pointers. The
worker assigns handles to the requesting channel and closes them before
reset. Host fault checks cover mistaken seed mounts, wrong write policy,
registration unwind, and reset handle closure. The default-off, root-only
`rfile_trace` parameter records bounded operation metadata. A second
default-off switch, `rfile_trace_missing_paths`, adds the escaped paths of
opens returning `ENOENT`. On Wi-Fi-off boot
`423c6201-1806-43d0-9a4a-a610e0458f46` (build
`9b10e18111164e1a4e7543645681202f8def7b69`), ICC accepted the lengths of all 72
logged replies. The three missing opens were `EfSmsOnFlash` SMS stores.
Subsequent opens, reads and writes succeeded. The modem sent its second LTE
start request at tick 290 with no observed confirmation, and `rmnet0` stayed
down. On stock boot `069726cb-a982-4d07-a06c-78989ddbcb47`, the same three
files were absent before and after `rmnet0` received three replies from
`1.1.1.1` with Wi-Fi disabled.
[RFILE validation](../reports/ack-modem-phone-start-v1.json).

The loader and control partial link resolves `mdrv_ver_init` and the print
hook through the HarmonyOS 4 version adapter and Huawei diagnostic service.
The ACK diagnostic initializer publishes the typed hook after initializing
its command list and log state. Each print path acquires the hook before
calling it. The installed EMUI module has the same version and diagnostic
entry points. The ARM64 partial link follows the installed module's
print and structured-report adapters through the native report builder and
frame packer. The service uses an ACK wakeup source and publishes readiness
after the physical-port, channel manager, report and decoder initializers.
Send and receive entry points require readiness. Host mocks cover wakeup
allocation and initialization failures, success and duplicate startup.

HarmonyOS 4 registers the aggregate through `module_init`
(`sysboot_balong.c` SHA-256
`76e7f6621bee600f501818f259470a3fa4d35705c63e23d6a3f58e65b0b787cc`). The
running EMUI reference loads the aggregate as a module. The built-in ACK
aggregate previously ran before deferred clock probing, so SOCP deferred
and its dependent callbacks failed. With `late_initcall_sync`, ACK boot
`31378eb0-5839-4b9a-9238-7ed671403278` (build
`cd39f7e404ed3dc97883119e3dce72883c16d246`) bound the shared clock provider
before the aggregate. SOCP, its debug callback, and the Slot 1 SIM and
overcurrent probes succeeded. `diag_init` reached physical-port setup,
which still returned `-ENODEV`.

The running EMUI module continues to SOCP channel setup even if its USB
and VCOM initializers fail, matching HarmonyOS 4 `PPM_PortInit`
(`OmCommonPpm.c` SHA-256
`3494aaba7632354a04046cb5735293e702771cff65df4d4471b9f9b4df2ee23f`). ACK now
configures the internal channels when neither physical port is available.
The fallback skips external forwarding and leaves diagnostic transport
unavailable. Nine host cases cover the fallback, full transport and
failure paths. Boot `bab9bdbd-d6f8-44c5-bb12-31a48ce13b60` (build
`c4c9b63f9bbb36a6d55eef9bee39cd11f504e29d`) confirmed the fallback on-device.
The second LTE start reached `^PSINIT:1` and Android reported Slot 1
as `LOADED` with subscription ID 1. The default and active data
subscriptions were unset and `rmnet0` stayed down with Wi-Fi disabled.
Stock recovery verified both partition hashes and loaded Slot 1.

Android selects Slot 1 as its active and default data subscription. With
the base framework default of network mode 0 it sends `AT^SYSCFGEX="0201"`
and the modem reports EDGE registration. The archived LYA-L29 profiles
select mode 9 (LTE, GSM and WCDMA). Applying that preference through the
Android telephony shell on guarded boot `92996aeb-d33c-4462-b3f7-01f765e20d6f`
(build `ec187e9d23fe9f1fe5b494d2b0e25d5d7f85c061`) returned LTE home
registration from the modem with Wi-Fi disabled. The interfaces stayed down.
The vendor RIL returned a failed voice-registration query with null info.
Android's registration callback threw before posting completion, leaving
the successful packet-registration result unpublished.

The ARM64 partial link binds the SOCP controller, compression provider and
channel adapters to the diagnostic service. In HarmonyOS 4 and the installed
EMUI driver, `socp_init` registers a platform driver and then finds and
maps the node itself. ACK requires a successful probe with a validated MMIO
range, clock, DMA mask and IRQ. It keeps the IRQ disabled during setup and
publishes the DMA device only after the interrupt workers and log buffer
are ready. Diagnostics and compression check that publication. Ten host
probe cases cover failures, interrupt ordering and duplicate binding.
The installed DT places SOCP at `0xff060000` with a 4 KiB window and
level-high GIC SPI 219, shared by the compression hardware. The SOCP AP
clock uses PERICRG offset `0x10` bit 28 under `div_sysbus_pll`. The
[SOCP fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-socp.dtsi)
adds the installed register window, interrupt and 10 MiB destination
configuration to the modem tree. The shared clock provider exposes the AP
gate at index 12. The Kirin980 CRG uses bit 28 at `0x10`, `0x14` and
`0x18` to set, clear and read the AP vote. It reports the shared SOCP
clock on bit 26 at `0x1c` and reserves bit 28 there. ACK checks the AP
vote and shared status when enabling the clock and checks only the AP vote
on release, since the modem can keep the common clock running. Guarded boot
`6393c113-ca20-41ec-b5a4-2ecb323e2f9d` (build
`d47b20da9960dbb95801ff54fad2768941640d3c`) bound `modem_socp` and
registered its interrupt. The diagnostic watchdog was armed.

The installed EMUI module does not acquire the AP SOCP clock in phone mode.
Its CCF snapshot reported zero references for `clk_socp_acpu` and one each
for `clk_ipf` and `clk_ipf_psam`. On Wi-Fi-off ACK boot
`36c2118c-ac7c-4260-b349-72ec6bb8005a` (build
`3de5ed3d58eaa81cc3e357f1f4e9be67988a763e`), 36 read-only samples from 98.15
to 119.53 seconds showed the IPF, PSAM, SOCP, modem TCXO and modem subsystem
clock status bits set, and the IPF and SOCP reset bits clear. The SOCP AP,
LPM3 and modem votes stayed set. The ABB LPM3 vote stayed set and the ABB AP
vote stayed clear. The second LTE start at 102.95 seconds went unanswered
and `rmnet0` stayed down. The sequential samples rule out a sustained loss
of the measured clocks and leave shorter transitions unresolved.

Wi-Fi-off boot `5880ae5a-c023-405c-97d4-3691a95cc51b` (build
`996f1b5db0b039dab0ada002e709cc7e2e21d287`) sampled the modem core clocks
125 times from 124.48 to 145.24 seconds, with gaps up to 0.21 seconds. The
CCPU, DSP, modem peripheral and BBP2/3 status bits stayed set. The BBP0/1
gate controls stayed set and their status bits stayed clear, including
during the first LTE start and stop confirmations. The modem NoC master,
configuration and bridge reset bits stayed clear. The second start at 129.27 seconds
went unanswered and `rmnet0` stayed down. Stock EMUI exposes no `/dev/mem`
to collect the same register samples there.

The installed modem DTB describes separate LTE baseband and DSP power
domains at `0xe1fc0000`. Their clock, reset and isolation status offsets
are `0x28/0x38/0x18` and `0x228/0x238/0x218`, respectively, all on bit 0.
The firmware tree assigns RF I/O to LDO28, RF analog to LDO1, LDO3 and
LDO22, and front-end power to LDO14. The stock AP regulator and regmap
interfaces do not expose these rails. Stock's SPMI tracepoints observe AP
transactions and cannot sample CCPU writes to the PMIC. The stock suspend
PMIC dump is gated by an unset flag with no setter in the EMUI 9 source.
On stock boot `3ad6d402-3afd-4d3f-b63b-7db5ef5b9cdf`, Slot 1 acknowledged
both radio power requests during a Wi-Fi-off airplane-mode cycle. `rmnet0`
received two replies from `1.1.1.1` after restart. The isolated SID 9 trace
captured 1,272 AP reads, all at `0x400d` or above, and zero AP writes or
dropped events. That rules out direct writes through the stock AP SPMI
driver during this successful radio restart. It does not expose the
firmware's rail state or cover stock cold startup.
ACK's root-only `rf_supply_state` attribute reads their control and voltage
selector bytes through the bound SID 9 PMIC. It also reads the two RF
oscillator outputs' control and frequency selector bytes (`0x3f/0x189` and
`0x40/0x18a` from the installed modem DTB). The host test covers read order
and errors at every register. The AP clock samples do not cover the two LTE
power domains.

Wi-Fi-off boot `e7baa830-2d62-45df-8759-b3e5319e4fb3` (build
`8e27f1cfb41f848a748290e1dbef5878f55d7f42`) took 80 samples from 104.82 to
119.66 seconds. LDO1, LDO3, LDO14 and LDO22 all read control `0x00` at
109.00 seconds, before the first LTE stop request logged at 109.12 seconds.
LDO1, LDO3 and LDO14 returned to `0x03` by 109.17 seconds. LDO22
(`rfic1_analog0`) stayed at `0x00` through the unanswered LTE start at
109.61 seconds, with its selector stable at `0x09` (1.09 V in the installed
table). LDO28 read `0x02` throughout. The samples establish PMIC
control state with gaps up to 0.22 seconds. The equivalent stock startup
trace is still needed to tell whether the LDO22 drop is expected.

Wi-Fi-off boot `2e033b63-5d16-4423-93e9-c98a6a630779` (build
`dd92430219444c9e0a6df04f5b1a55ee17d90e53`) reproduced the LDO22 drop and
showed the RF1 oscillator control changing with LDO22 in every one of 80
samples. RF0 and RF1 both read control `0x01` around the first confirmed LTE
start and `0x00` at 114.74 seconds, before the stop request logged at 114.88.
RF0 returned to `0x01` by 114.92 seconds. RF1 and LDO22 stayed at `0x00`
through the unanswered second start at 115.36 seconds and the final sample
at 125.75 seconds. Both oscillator selector bytes stayed `0x01` through
that transition. Android's SIM state stayed empty and `rmnet0` stayed down.
Stock recovery boot `3ad6d402-3afd-4d3f-b63b-7db5ef5b9cdf` loaded Slot 1
and both recovery partition hashes matched.

On the Wi-Fi-off boot with the deferred-probe ordering change, the modem
confirmed the second LTE start at tick 330 and emitted primary `^PSINIT: 1`.
Its next LTE stop went unanswered at tick 336. The RF1 clock and LDO22
controls stayed at `0x01` and `0x03` in every sample from 119.98 to 132.11
seconds, spanning both transitions. A sampled RF1/LDO22 drop was absent in
this failure. Android's SIM state stayed empty and `rmnet0` stayed down.
Stock recovery boot `b6afb29d-1490-4c08-8372-10c5490fe850` loaded Slot 1
and matched both recovery partition hashes.

The installed EMUI tree disables the 50 MiB `hisi_mdmlog` reservation and
supplies a 10 MiB `dst_chan_cfg`. Both Huawei sources use coherent DMA for
this fallback. ACK uses that configuration and publishes the buffer only
after allocation, DMA aperture validation and timeout programming. An
explicit reserved DMA pool can supply delayed logging through the same
allocator. This replaces the old direct physical mappings driven by
bootloader parameters. Fifteen host cases cover the LYA and reserved-pool
paths, size validation, allocation and timeout failures. The ARM64 partial
link drops all five boot-buffer imports. Compressor MMIO and clock
integration and live DMA and IRQ operation remain open.

HarmonyOS 4 and installed EMUI initialize USB and diagnostic VCOM through
the physical-port manager. The installed VCOM code registers the two native
callbacks before routing through CPM. ACK checks ICC readiness, publishes
each sender only after callback registration succeeds, and rejects an NV
route with a missing sender. It removes its ICC callback if transport or
later diagnostic setup fails. Twelve host cases cover startup and partial
registration with USB selected and absent. The ARM64 partial link resolves
11 port-manager symbols, and a separate object check verifies the native USB
and diagnostic VCOM imports with the relevant backend flags enabled.

The installed EMUI UDI adapter registers its ACM devices and calls
`bsp_acm_open` for each open. ACK keeps the backend state per open handle,
rejects stale or exhausted handles, and drains in-flight operations before
closing. The ARM64 partial link resolves registry initialization from
modem startup and the physical-port manager's UDI calls. A host check
covered missing and failed registration, distinct backend state, concurrent
close, stale handles and capacity.

The working EMUI 9 reference kernel exposes all five ACM operations and both
UDI callback registrations as weak symbols. The matching Huawei fallback
source returns failure for these operations (`hisi_usb_interface_fake.c`,
SHA-256 `05a84f7416fa81a66c839d9dc6d92eb6f540bf395a01e2acc4563c91bbe03cbf`).
The HarmonyOS 4 adapter builds with `USB_GADGET` but its declarations use
the USB host flag. ACK uses the gadget setting for those declarations and
requires a separate provider capability to register ACM devices. The
unified build omits the missing provider imports and rejects callback
registration. The ARM64 alternate build imports all seven provider
operations, and a host check verifies callback forwarding, error
propagation and the absent-provider path. Android uses the separate
appvcom and RNIC paths for radio control and packet data. Live diagnostic
ACM and VCOM operation remain open.

The public HarmonyOS 4 and EMUI 9 `dump_area.c` stubs omit the installed
module's field allocator. The installed module and both reference headers
agree on a `0x200` global header, a `0x28000` AP map and a `0xd1c00` LR
area. The stock and staged unified device trees reserve the same 1 MiB at
`0x10b00000`. ACK validates the no-map reservation and rejects overlap
with System RAM before mapping it. It publishes the AP map before the
aggregate ICC initializer and leaves LR and the tail of the reservation
untouched. The ARM64 partial link resolves field registration for ICC,
reset, cold patch and NV. A sanitized host check verifies mapping failure,
physical and virtual lookups, duplicate and oversized fields, table
exhaustion and rejection of malformed LR entries.

Both Huawei source drops stub out dump-hook registration. The installed
module adds hooks at the head of its list and runs them from the AP dump
callback. ACK preserves this order with opaque integer handles and waits
for running callbacks before freeing an unregistered entry. ICC prepares
its dump buffer before publishing its callback. The ARM64 partial link
resolves the ICC and cold-patch registration calls, and a host check covers
allocation failure, callback order and removal during invocation. The
exception worker still needs to call the registry. Live firmware access,
the reference tail load information and TrustedCore/SOCP secure-channel
cleanup remain open.
[Version, diagnostic and installed-module evidence](../reports/ack-modem-teek-lifecycle-v1.json).

EMUI 9 and HarmonyOS 4 both treated successful IPC driver registration as
successful probing. The ACK port checks the synchronous device binding,
translates the DT resource, and acquires both IRQs with delivery disabled
before initializing controller state and clearing the interrupt masks.
Failed probes release managed resources. Fault injection covers five aggregate
registration and prerequisite failures, including a registered driver with
an unbound device. IPC runs before the remaining callbacks in the aggregate
build, while interrupt sources stay masked until their consumers enable them.
Live GIC delivery and suspend/resume behavior remain unverified.

## Modem timer resources

HarmonyOS 4 selects its hard timers by DT request ID. The installed tree
enables AP IDs 0, 3, 7 and 8, all at 32,764 Hz. It supplies separate wake and
non-wake software timer IRQs and a 1.92 MHz high-resolution counter. The
[timer fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-timers.dtsi)
matches the installed registers, IRQ triggers, counter offsets, wake and
suspend flags, and IRQ ownership. The two low-frequency counter names use
one DT node. The source and staged unified trees pass the comparison, which
rejects altered IRQ triggers and ownership flags.

The slice driver binds the LYA counters directly from DT before firmware
startup. Both Huawei references select the low-frequency node through the
version record in shared memory. The ACK driver validates the offsets and
frequencies and publishes the counters together. A failed second mapping
releases the first and leaves zero frequencies visible to software timers.

The ACK hard-timer provider validates IDs, mappings and IRQs before publishing
readiness. It claims each timer’s 32-byte register block because two stock DT
windows overlap. The adapter keeps the modem OS and maintenance IRQs disabled
until the full probe succeeds. Managed cleanup removes partial IRQ ownership and a
failed probe can be retried. The noirq suspend path bounds the two-tick wait.
The installed modem module and HarmonyOS 4 use separate workers and IRQs for
wake and non-wake software timers. The ACK port retains those paths and their
FIFO priority. It initializes worker state before IRQ registration, registers a
wakeup source for the wake path, and publishes both paths after successful
startup. A partial failure frees the IRQs, stops the workers and unregisters
the wakeup source. The ARM64 aggregate link and host failure checks pass.
Interrupt delivery on the phone remains unverified.
[Modem timer DT evidence](../reports/ack-modem-control-dt-v1.json).

## Packet and modem status link

The combined ARM64 link binds the loader and control objects to VOS, appvcom,
DMS, RNIC, ADS, IPF and PSAM. It checks both IPF descriptor paths, the RNIC
interface callbacks, the skb allocator and the modem reset notification adapter.
DMS resolves the AT PID and message entry points. The link also checks native
NV reads, AT client setup, command parsing and response output, SIM session
requests, APN and PDP context configuration, PDP origination and teardown,
flow-control channels, PPP/HDLC and NDIS IPv4/IPv6 address services. The
unified Kbuild image includes all 338 selected Balong objects, 33 TrustedCore
objects and the CFC rules. Kbuild regenerates export metadata, kallsyms and
the built-in DT. The DT passes the reference resource checks and retains 207
baseline nodes with the shared clock and mailbox opt-ins and freshly measured
battery values. The kernel packages as gzip within the original Huawei
payload boundary and preserves the AVB bytes. [DT comparison](../reports/ack-modem-control-dt-v1.json)

Use `start_android17.py --cellular-source-probe <report.json>` with a full
modem source probe from `build_ack_modem_rnic_check.py --appvcom --all-modem`.
The launcher matches the private modem handoff to thermal v4 and uses the
normal calibration, reference readback and watchdog checks.
The kernel reserves the 4 MiB mailbox before Android can fragment memory and
registers it during guarded TrustedCore startup. The root-only `firmware_log`
control uses EMUI's two-parameter RDR registration and 256 KiB buffer.
HarmonyOS adds a cache-mode parameter in `register_mem_to_teeos` (`tlogger.c`
SHA-256 `cde7bc3bc5bc3b9f4a9bf7b5ee80f7f0785e42793560a48a81a598f417d71348`).
On Android 17 build `a33c1ac7731794fab662de21a3f0a4c80b2592f5`, the original
EMUI daemon opened `/dev/tc_ns_client` and registered its MISC and socket
agents using the legacy one-page `mmap` followed by the agent-ID ioctl.
HarmonyOS uses an ioctl that allocates and returns the mapping. The trial used
temporary daemon storage and the guarded boot with eight CPUs and verified
stock readback. The secure firmware still reports missing caller-authentication
hashes at `sec_boot`. The modem remained off and `rmnet0` had no address.

VOS initializes ICC with the voice DSP mailbox disabled. Voice messages
release their buffers and return the existing mailbox-not-ready error. ARM64
builds with the mailbox enabled retain all three vendor mailbox calls used by
both Huawei releases.

The ACT endpoints `/dev/act` and `/dev/actr` retain the VT/VoIP and RCS
subchannels of the installed 4 KiB ICC channel and the 256/3796-byte payload
limits in both Huawei releases. ACK publishes the endpoints after both ICC
registrations, bounds each receive queue, and retains packets after short
buffers or failed user copies. The ARM64 link resolves the startup entry and
ICC calls. Sanitized host checks exercise the receive queues. HarmonyOS 4
`act_acore.c` SHA-256 is
`c593b86f1c0c4de9bda4f1dacf8194d616138101b4dd0ffacb7c3cb520ddb90c`.

The aggregate startup links the standalone Bastet character device selected
by the installed LYA configuration. The RNIC query passes an interface name.
The port uses naturally aligned Linux queue structures and serializes reads
through a shared file description. Sanitized host checks covered maximum-size
packets, queue limits, short reads and retry after a failed user copy.
The power-log platform and debug objects link the controller getter present in
both Huawei releases. HarmonyOS 4 source hashes are
`1166513b5193fabe4437463b9913a485867fcf677c49a74b1897f1de6224908b`
for `BastetComm.c` and
`c0817f94b5e9569ef81a82c4ddc101d5070fea1668bfac3b138408be6d4ed6d7`
for `pm_om.c`.

The AT settings build requires a reachable Huawei NVE provider for the
diagnostic logging write and a reachable Huawei GPS provider for the modem
reference clock. Both commands report failure on the current baseline when
their provider is absent. The port removes unused factory-test directory
helpers that called legacy syscalls. Huawei's EMUI 9 and HarmonyOS 4 versions
use the same provider APIs, and neither calls the factory-test directory
helpers outside their own file. The HarmonyOS 4 SHA-256 values are
`b5bc36aca38ae238755cfe4008203362b6f1d76a4d9874e11540cebe42acfab6`
for `AtSetParaCmd.c` and
`3b3e0c9dcb7cf943a3d0644ae9133b25c7c1f5f7f79b72e8cee911501657128e`
for `at_lte_common.c`.

The AT client bitmap retains Huawei's three 32-bit words and uses a valid
shift count in each initializer. Host checks covered every bit and out-of-range
indices. The CPM receive callback uses the declared unsigned return type and
preserves the vendor status values. The bitmap macros and callback cast match
in the HarmonyOS 4 and EMUI 9 sources. The HarmonyOS 4 SHA-256 values are
`2a853e952cdd7e71165712babf9976fc3bf2a89fae09f111083ee6b8f91dd7a8`
for `AtCtx.h` and
`a7a2e93e7407dc1ed8f47ca3ed02708488045b2d1fc970f3b4685d228236c72c`
for `AtInputProc.c`.

The combined-command buffer uses a flexible array with the same four-byte
header and payload offset as the zero-length array in both Huawei releases.
A sanitized host test covered copies through the maximum command length. The
port preserves the vendor call-failure fall-through and the bytes of legacy
diagnostic strings. HarmonyOS 4 source hashes are
`cf1da8824983d1652c2d1d2a7b2ac2b2b1d366b92e2394a921607da9211b7df6`
for `AtParse.h` and
`55699c07e23138378a2f7a71b4b7f9aff67bbca0873c1b4e1497ba40be274026`
for `AtEventReport.c`.

The diagnostic agent holds a boot-lifetime ACK wakeup source. Its load-config
phase checks allocation before registering reset and message handlers, and
message handling requires the wakeup source. This preserves the suspend
protection in the EMUI 9 wake lock and HarmonyOS 4 wakeup source. The
HarmonyOS 4 `diag_acore_common.c` SHA-256 is
`ad43d6817432d11f879abc3ea973fc1bead474ff05e4b212d9950a434666a537`.

The agent links the baseband diagnostics handler. DMA sampling requires the
vendor `modem_socp_enable` boot opt-in and an enabled, matching `no-map`
reservation outside system RAM. The CDMA sampling response requires its own
validated reservation and successful secure registration. Stock LYA sets
`modem_socp_enable=0` and disables both reserved nodes. The unified build
keeps the diagnostic NVE update gated on a reachable provider. Host checks
covered disabled and malformed reservations, frame length bounds and secure
registration failure. The HarmonyOS 4 `diag_msgbbp.c` SHA-256 is
`06e243475acc2baba43152b600a1ca95c43f84ca4a66cf7a053cd8cbfda82713`.

The NV adapter keeps the installed modem-to-card ID translation and uses the
validated native shared-memory path. Reads reject access before the mapping and
NV state are ready, and propagate failed item address resolution and copies.
Host tests exercised both card IDs, unmapped and uninitialized NV, item bounds
and copy failures.

The DMS port keeps the vendor proc filenames and the captured configuration
with the logcat netlink channel disabled. The USB NCM callback checks command
length before narrowing it to the vendor 16-bit ABI. Fault injection confirmed
that VOS registration failure releases the wake source before the USB callbacks
are registered. The phone has yet to exercise these paths.
[ARM64 link and unresolved imports](../reports/ack-modem-teek-lifecycle-v1.json)

## Modem power log

The ACK port links the ICC and IPC power log callbacks to the Huawei PM log and
retains the installed shared-memory record layout. It checks the ring size
against the mapped region and validates firmware-provided offsets before use.
A busy IPC semaphore returns immediately. The alternate SOCP log window
requires an enabled matching reservation outside system RAM. The installed
LYA DT marks that reservation disabled. ARM64 partial linking and host checks
covered ring wraparound, malformed offsets, IPC contention and reservation
rejection. The guarded trial opened the device and observed zero bytes from
the reader during modem startup.
[ARM64 partial-link evidence](../reports/ack-modem-teek-lifecycle-v1.json)

## Modem hardware adapter

The [opt-in adapter fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-hwadp.dtsi)
preserves the installed LYA register and IRQ lookup table, including aliases and
disabled entries. Both Huawei drivers register physical addresses for the
by-name API. ACK translates these addresses without retaining unused mappings.
A typed Linux IRQ handler preserves the delivered IRQ number and uses the
registration parameter to match disconnects. The Huawei AP VIC implementation
is a stub, so IRQ registration requires a Linux IRQ mapping. The stock DT
comparison, IRQ registration failure checks and ARM64 partial link pass.
[DT and build evidence](../reports/ack-modem-control-dt-v1.json) ·
[ARM64 partial link](../reports/ack-modem-teek-lifecycle-v1.json)

## Packet engine clocks and resources

The working LYA tree places the IPF and PSAM gates at PERICRG offset zero,
bits 7 and 8, under the system-bus divider. HarmonyOS 4's
`hi3xxx_clkgate_enable` and `hi3xxx_clkgate_disable` use separate set and clear
registers. The ACK clock provider reuses its existing system-bus parent and
checks the gate latch and status before returning success. It preserves
inherited votes and scopes modem leaf faults to their own leases.

The [packet engine fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-packet.dtsi)
opts into clock slots 10 and 11 and supplies the reference MMIO ranges,
interrupts, IPF reset controls and PSAM idle control. Compare the modem
fragments against the unified DT using `verify_ack_modem_control_dt.py
--packet --socp`. The staged tree changes only the modem clock and reset
mailbox opt-ins on existing nodes. The ARM64 provider compiles and the
shared clock suite passes 685 host cases. Include these fragments with the
integrated modem build. Hardware clocking, IRQ delivery and DMA remain
unverified.
[Modem gate verification](../reports/ack-modem-packet-gates-v1.json).

## SIM hot-plug PMIC interrupts

Stock LYA routes modem slot IDs 0 and 1 to HI6421v700 interrupts 11 and 13.
They are bits 3 and 5 of mask register `0x2a3` and status register `0x2b4`.
EMUI 9 and HarmonyOS 4 request them as `hpd0_falling` and `hpd1_falling`.
The [opt-in SIM fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-sim.dtsi)
wires physical Slot 1 (Balong slot 0) through GPIO22 pin 7 and nested IRQ 11
from the shared power-key and VBUS provider. The port routes tray and HPD
events over ICC. It validates the same SID 9 PMIC for IRQs and SPMI and verifies
the stock HPD register values on write. Slot 1 touches only `0x244` and
`0x246` and restores their prior values if probe fails or the driver is removed.
The original Slot 1-only profile gated physical Slot 2 pending mux support.
Its Slot 1 node declared Slot 2 disabled and supplied the SCI callback on its
behalf. The callback reads the installed four-byte request ID and responds
to `REQUEST_CARD_STATUS` with the one-byte `STATUS_NO_CARD` value (`7`).
The reply uses only ICC and leaves the shared MMC mux disabled.
On Wi-Fi-off boot `ada2b657-b75b-4108-bc09-7052ca0c2171` (build
`81dfd06386ac4dfbab0f40e9b018a32d21d594e0`), ACK sent the response before
the first LTE start and the IFC blocked-head warnings cleared. Slot 1
still stalled at the second LTE request (tick 291), with an empty Android
SIM state and `rmnet0` down.

The default-off, root-only `icc_trace_unclaimed` parameter checks the other
receive FIFOs for missing callbacks and all FIFOs for out-of-range function
numbers. Wi-Fi-off boot `b7a9f743-6f98-45ae-a57e-92f7c833e242` (build
`024b0dd02f55c9ddd163fa10af751d5875e42880`) showed the Slot 2 reply and no
such messages in the captured interval. The second LTE start at tick 290
went unanswered, and `rmnet0` stayed down.

The preserved EMUI 9 `balong_modem.ko` sends a one-byte payload for tray
detection, HPD leave, insertion notification and SCI card status replies.
HarmonyOS 4 sends four bytes in those paths. ACK now uses the installed
firmware's one-byte payloads and retains the four-byte SCI request ID.
The installed source `hisi_sim_hotplug_spmi.c` SHA-256 is
`7bbc12b51e217a939a0d4b8307203ad7d0c14679249bd821b6c09169c0e4086a`.
The rebuilt ARM64 object passes length 1 at every compiled SIM event send.
The guarded cold start on build `099e6a4688f7b8197deea54d9a44e1bc75aa1082`
(boot `d9935e62-c0af-4546-a4ca-7e689e5e4e75`) confirmed the first LTE start
with Wi-Fi disabled. The modem read the installed Slot 1 SIM, then stalled at
the second LTE start request (tick 291). Android SIM state stayed empty and
all `rmnet` interfaces stayed down. Stock recovery boot
`e73a45b3-9e2e-43a6-ae5a-c2d26f19941a` verified both recovery partition hashes,
loaded Slot 1 and reported live battery telemetry. The physical tray removal
and insertion test remains pending.

Stock EMUI's `pmom_cat` holds `/dev/pmom` open. ACK and EMUI report the same
power-log enable mask (`0x00007ffe40000000`). A reader opened that device
before signed modem startup with Wi-Fi disabled on build
`4035d1162203054584550bcc3440737e71197466` (boot
`3ae3c7d8-a288-498a-b40c-bfa4fcae189d`). ACK stalled again at the second LTE
request (tick 290) and `rmnet0` stayed down. The reader received zero bytes,
so this test verifies the open-reader condition only. Stock recovery boot
`bca3b211-a42f-4fdc-a953-936e08456cc1` verified both partition hashes and loaded
Slot 1.

The driver and shared provider link on ARM64. The staged DT matches the
installed tray resources and preserves the existing unified nodes and modem
opt-ins. Sanitized host checks exercise Slot 1 configuration and rollback.
HarmonyOS 4 `hisi_sim_hotplug_spmi.c` SHA-256 is
`375625db203c875b4dbc7c3bf3c8c4ec85daafd848cbae9f519aa5180f2067c3`.
[PMIC IRQ host results](../reports/ack-pmic-vbus-host.json).

### Dual-SIM diagnostic profile

The live EMUI 9 DT confirms that both slots share GPIO22 pin 7 and use HPD
interrupts 11 and 13 respectively. Physical Slot 2 shares the Nano Memory
interface. The ACK cellular DT selects the stock SIM function on GPIO160,
162 and 163 and leaves the removable MMC controller disabled. Slot 2 owns
PMIC register `0x245` for its HPD rail. Slot 1 owns the shared `0x244`
and `0x246` setup. The Slot 2 SCI response permits the modem to probe a
card when the tray is closed. Nano Memory auto-detection requires the stock
MMC classification path.

From rooted Android 9, the standard launcher selects the prepared dual-SIM
profile when its local inputs are available. This combines the radio with
the default microphone and speaker support. Use `--dual-sim` to require the
profile or `--no-dual-sim` for the base diagnostic boot. Custom radio and MTP
profiles select their own image sets.

```sh
python3 scripts/start_android17.py --dual-sim
```

The preset reuses the already staged images on this phone. Regenerate the
modem source probe when the modem patches change.
Android uses dual SIM dual standby (`dsds`). The startup reconnects Android's
phone process after the late Huawei HAL registration so telephony drops its
cached unavailable proxy. The combined handoff, including the radio extension,
keeps the launcher hash checks.

On Android 17 boot `94d27c14-5248-4831-a36b-a87c59edd5fc` (kernel
`f4beee86e48ce788b9223a176185485176f1c009`), both tray IRQ handlers and
both HPD lines registered. Slot 2 replied `STATUS_SIM` to the modem.
After radio startup returned, Android reported `LOADED,LOADED` and distinct
subscriptions for logical slots 0 and 1. The return watchdog remained armed.
The guarded follow-up boot `17e45d41-b2a6-48e3-8079-f867045848c2`
(kernel `f51110e1f47201bc41e7418e561c982bd5379920`) again reported
`LOADED,LOADED` in `dsds` mode with two distinct subscriptions. Both
cards also loaded on the Android 9 reference boot immediately before it.
Dual-SIM voice, data switching, and tray hot-plug still require qualification.

The [opt-in overcurrent fragment](../device/huawei/lya/ack/modem/kirin980-lya-modem-ocp.dtsi)
uses shared PMIC IRQ 8 and the stock SID 9 status registers `0x2b5`–`0x2bc`.
The five modem rail IDs match the installed DT and are sent as 32-bit ICC
messages. The ACK diagnostic policy retains fault latches and leaves rail
controls untouched. A live fault or failed IRQ status read masks the OCP
line and requests hardware-protection shutdown. A pending latch or failed
status read at probe blocks registration. Huawei's maintenance driver also
closes rails, clears status and applies board-specific retry policy.
HarmonyOS 4 `hisi_pmic_mntn.c` SHA-256 is
`d7ab9979310ccf6a3660ff8f66a8f5d5a3a364dffe91c61f78bbfdbb401fe9e9`.
The board and modem objects link, and the PMIC fault and ICC mapping passed
host checks. Hardware delivery remains unverified.

## Slot 1 ping validation

The [telephony patch](../patches/android-telephony/0001-complete-failed-network-registration-requests.patch)
posts an error completion for a null registration result so the framework
can publish the completed packet-registration poll. Apply it in
`frameworks/opt/telephony` and build `telephony-common` with 24 jobs.
`prepare_ack_radio_extension.py --telephony-jar` puts the rebuilt dex JAR
in a distinct compact extension. The matched handoff verifies the image
hash and mounts the JAR read-only before ART starts. The JAR tested on
the phone matched the regular `telephony-common` build byte-for-byte
(SHA-256 `89ec21a5d0acea4343445983f175675d972edf53231f170e6e2341e54e59ace0`).

On Android 17 boot `1997ad52-506d-4701-b0e0-92b51fc74f95` (unified kernel
build `97e63069e3be8b05f4476255a97d7d4c60861d44`), physical Slot 1 was the
active and default subscription (ID 1) with LTE enabled. `rmnet0` received
a global IPv6 address and recovered data after a framework radio cycle.
`/system/bin/ping6 -I rmnet0 -c 3 -W 2 2606:4700:4700::1111`
received all three replies with a 16.5 ms mean RTT. The interface TX and RX
counters each increased by three. Android reported Wi-Fi disabled and
`wlan0` was down both before and after the ping. The test used the guarded
persistent handoff with the GPU gate, thermal policy and return watchdog.
Stock EMUI boot `d614b6cd-3023-447a-aa28-0a2ffee521c2` completed recovery
with Slot 1 loaded and both original partition hashes verified.

## Slot 1 voice

On the data-qualified Android 17 boot, Slot 1's modem reported home
registration on LTE through `AT+CREG?`. The Huawei HIDL 1.4 radio invoked
the 1.0 voice-registration response, which Android 17 translated to
`REQUEST_NOT_SUPPORTED`. The recovered EMUI reference reported Slot 1
voice and data in service on LTE and LTE IMS registered.

Apply the [voice-registration patch](../patches/android-telephony/0002-accept-legacy-voice-registration-responses.patch)
alongside the registration-poll fix. It forwards the 1.0 response with its
original status and uses the existing voice registration conversion for its
fields. New telephony overlays have a JAR-derived staging name so the
data-qualified image remains available for rollback. The 24-job
`telephony-common` build passed and the extension readback matched the
installed JAR (SHA-256
`5c7a32cae08847e521c9876fb4e33e927107949e852794177c9dcffb99b10975`).

The [guarded Android 17 boot](../reports/user-android17-261120140946441635.json)
published voice and data in service with physical Slot 1 as the default
voice and data subscription. The Android Dialer placed one call at 15:14:54
CET on 2026-11-20. The modem reported call origination and the user confirmed
the second handset rang. Android received an empty `GET_CURRENT_CALLS`
list despite the modem returning a `CLCC` line, and dropped the pending
call from its UI. Answered-call audio and the bearer still require validation.
After the call, with Wi-Fi disabled and `wlan0` down, Slot 1's `rmnet0`
received all three public IPv6 ping replies and its TX and RX counters each
increased by three.

The GPU gate and thermal profile were active and the return watchdog was
armed. The guarded recovery booted rooted EMUI
`23fe8d2d-7a3c-4e68-8fbc-d0829f1946da` with Slot 1 loaded.
Full kernel and ramdisk hashes matched the reference.

### Data-radio retries without a HAL

On the guarded power trial with dual SIM enabled and no running radio HAL,
`setDataAllowed` returned `RADIO_NOT_AVAILABLE` immediately.
`PhoneSwitcher` retried the same fallback in the response handler, using
about one CPU core and repeatedly logging a full stack trace. This held
the charger at its input-current limit and interrupted taper qualification.
The [framework patch](../patches/android-telephony/0003-bound-unavailable-radio-data-switch-retry.patch)
keeps the immediate fallback from the preferred data modem command. A
failure of the fallback itself uses the existing five-second retry and
still checks whether the subscription is eligible. Apply it alongside the
two registration patches and stage the rebuilt JAR in a separate compact
extension. The 24-job `telephony-common` build produced JAR SHA-256
`1126e13ebc40243e5d7c0d12085ddac2bec91a6908f295db88475a26de736615`.
Guarded boot `20412186-a1ff-4f1d-af43-e42a84017124` verified the mounted
JAR. The phone process gained zero CPU ticks over six seconds and the
handset reached hardware DONE with the phone service running. The matched
handoff and extension are selected by the default dual-SIM preset.

### Call list and voice transport

On the dual-SIM Android 17 boot, the latest failed Slot 1 call showed that
Balong stayed connected after Android dismissed the call. The RIL decoded
CLCC as outgoing, alerting and active, all with its internal IMS domain 2.
Huawei's standard call-list handlers kept only domain 1 and returned an
empty list. Android dropped the pending call even though the recipient
could still answer it. The combined radio and audio image now retains both
parser-validated domains in both call-list handlers on the pinned vendor
RIL. The profile uses modem-managed IMS and the standard Android call
tracker.

Android's `IN_TELEPHONY_RX` patch used the example HAL's synthetic input,
which writes random bytes into the receive mix. The LYA audio overlay
zero-fills this stub route while retaining its stream pacing.

Stock EMUI 9 exposes `hi3660_voice hi6403-voice-dai` as ALSA card 0 device
1 with an ASoC dummy PCM platform. A local earpiece mode switch without
dialing selected 32 kHz, four microphone channels and two downlink
channels. The call widgets show S3 for uplink and S1 for the receive
mix. S4 drives the separate CS35L36 receiver at I2C address `0x52`. HarmonyOS 4
retains voice uplink and downlink in `slimbus_da_combine_v3.c` (SHA-256
`a2034830bb847a595e10db779bcecc7d8bef876257d653fbd053d96ed78c85ed`).
The stock HAL sends mode `0xdd97`, routing `0xddc0` and volume `0xdd70`
through `/dev/hifi_misc`. Bootloader logs show verification and loading of
`fw_hifi` from `sdd34`.

Guarded Android 17 boot `55fd679e-83df-452f-a11d-4ffe4db71eb2` (kernel
`4a05f27f9896b1e28a1fecd685bf2a534d005a2e`) loaded all three patched
Balong libraries and the rebuilt audio APEX from the verified vendor image.
Both subscriptions remained loaded after radio startup.

The guarded cellular profile maps the AP and HiFi control rings in the
reserved firmware area. It sends the stock audio mailbox notification on
IPC channel 18 and waits for the DSP to consume the frame. The ring layout
matches EMUI 9 and HarmonyOS 4's `drv_mailbox_cfg.h` (HarmonyOS SHA-256
`4debc0e937ee9b4f7317bf7e30a6258a7f966e66f267409c2c8c4f5863f6e0f4`).
On Android 17 boot `e67259ae-89f7-460a-bc9e-78f134e36690` (kernel
`97e0e58d957587917899adcd306ccb7c6a8cbaaa`), the local NORMAL command
changed the DSP power word from `0x55ff55ff` to `0x55aa55aa` and
advanced both TX ring pointers by 13 words. Both SIMs were loaded and the
return gate stayed armed.

The cellular profile activates the 32 kHz call scene when Android enters
`IN_CALL`. It programs four microphone tracks, two downlink tracks and
two 48 kHz echo-reference tracks. GPIO32.1 follows the installed
high-then-low reset sequence for the CS35L36 receiver. The audio broker
holds the route for the call and relays microphone mute to the codec.
Closing the lease returns the DSP to NORMAL.

On guarded Android 17 boot `e25a5a04-bf54-4bde-be97-96065e9759ef` (kernel
`d072296f4db5441ada334a2192a2d5138c153c2f`), both SIMs loaded. A local
AudioSystem mode switch verified port readback, receiver PLL lock, codec
mute transitions and teardown. A live Slot 1 call progressed through
DIALING, ALERTING and ACTIVE in both Balong and Android. ACTIVE lasted
20.4 seconds. The native voice lease closed after call end and the DSP
reported a `0xddcc` voice BSD record. The recipient confirmed hearing
the Mate 20 Pro. Its earpiece stayed silent.

The first downlink candidate used the installed `s3_downlink` mixer path.
S3L feeds the modem mux and both DAC mixers, and the right DAC drives the
receiver's S4 slot. On boot `d5463def-5669-43d1-9b7e-4d40fb7c75bd`
(kernel `ef0ed7ca5bb0dfec83b0d5c8c707f6a9233d80f5`), the local call-mode
probe read back `S3=c5 MDM=00 DAC=60/60 SRC=88` and verified receiver
PLL lock and route teardown. The readback verifies the programmed
path. A second Slot 1 call on clean boot
`607a54b6-773d-4726-924e-9f7314a8b096` (kernel
`afe9ea17d55ca533fa30a792992fd263e1e359e3`) stayed ACTIVE for 20.8 seconds.
The recipient again heard the Mate 20 Pro clearly. The earpiece remained
silent with the new mixer setting and the receiver PLL locked.

The root-only `/dev/lya-receiver-test` endpoint drives the same CS35L36
receiver using the established 48 kHz local PCM playback path. On boot
`d9697a96-6a38-4eb7-a9a5-44ce12bf378d` (kernel
`d1100e6f1750735dec58255076e32b6d50404ce8`), a microphone captured all
three injected tones at the expected two-second spacing. The transfer
completed 336,000 frames with no bus fault and the amplifier read back
unmuted with PCM selected. The receiver can play when fed locally.
The remaining fault is in delivery or routing of modem downlink samples
before they reach the receiver.

The root-only `/dev/lya-receiver-s3-test` injects local 32 kHz PCM through
the real S3 downlink ports. On boot
`bd00307a-7e78-43cf-aead-f60bafbdff6b` (kernel
`0e895841322bf41cc2b73ff36e25fc945e317c5b`), DMA channels 1 and 2
completed 224,000 frames with the receiver unmuted and no bus fault.
The acoustic capture did not reproduce the three tones in sequence.
The stock call-mode capture shows S3L/S3R input widgets powered off
and S1L/S1R input widgets powered on. Its SLIMbus call scene also kept
the separate 48 kHz playback channels 1 and 2 active.

The active call route follows the installed `call-earpiece-common` S1
mixer. In the 12.288 MHz scene it adds the 48 kHz D1/D2 playback tracks
with segments `0xc48` and `0xc68`, matching EMUI 9 and HarmonyOS 4.
The existing voice and echo-reference tracks stay enabled. On boot
`ee9a9ccb-8076-4025-ae4a-c9fb3a30d8e5` (kernel
`d78e16f62264a30a907d767336cfbeff11397ca7`), the local receiver probe
used the same S1 mixer and call scene. Readback was
`S1=03 DAC=c0/c0 SRC=88`. Acoustic capture recovered all three tones in
order, and 336,000 frames completed without a bus fault.

The subsequent Slot 1 test call stayed ACTIVE for 84 seconds until the
local hangup. The HiFi DSP enabled its speaker output, initialized the
EVS decoder and ran playback DMA channels 5 and 6 alongside microphone
channels 3, 4, 9 and 11. The user confirmed the call audio worked in
both directions. The voice lease closed and both SIMs remained loaded.
