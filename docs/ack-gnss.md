# Mate 20 Pro GNSS under Android 17

The installed EMUI 9 boot uses the HI1103 GNSS receiver through the shared
Bluetooth/FM/GNSS (BFGX) transport. Its kernel rejects the Broadcom GPS
drivers, binds PL011 UART4 at `0xfdf01000`, and records GNSS packets on that
transport. The running stock clock tree reports 110,666,666 Hz from PPLL0
through the shared UART divider. The stock driver configures hardware flow
control and switches between 115200 and 4000000 baud.

HarmonyOS 4's HI1103 board code keeps the shared power sequencing and uses
`open_tty_drv` and a kernel-owned line discipline for the newer platform
driver. The ACK Wi-Fi port already carries that driver and the matched
HI1103 firmware files. The GNSS profile adds the reference UART4 pins, APB
gate and reset release. It selects the stock UART divider and retains the
PLL selection shared with PCIe.
It keeps Wi-Fi, graphics, UFS and battery support in the same kernel.

| Huawei source | Function or behavior | SHA-256 |
| --- | --- | --- |
| HarmonyOS 4 `drivers/connectivity/hi11xx/hi1105/platform/driver/plat_uart.c` | `open_tty_drv`, baud and flow control | `9adb4bf067ef18b14a4be17d596c8a3945d1671ea68ed0965c8a43666e7d58fe` |
| HarmonyOS 4 `drivers/connectivity/hi11xx/hi1105/platform/board/board_hi1103.c` | `hi1103_board_power_on`, WLAN/BFGX co-ownership | `d6116301ece251c522974b5d4f76fc3f2cde34a6e9a2a964964f3d3af73e93e2` |
| EMUI 9 `drivers/connectivity/hi11xx/hi1103/platform/pm/plat_pm.c` | Host wake and baud transitions | `b9016b66ad7feca6b6dd67017b907e3a06e67879a18a6673ef3b26e78af708db` |

Stock `hignss_hisi` and `gps.hisi.default.so` exchange data through the GPS
client socket under `/data/vendor/gnss`. The archived EMUI 12 vendor uses a
newer `hignss_1103` and HIDL GNSS stack. The GNSS profile pins the installed
EMUI 9 files and exposes the legacy GPS client through Android's AIDL
`IGnss/default`. The adapter uses standalone positioning and forwards
receiver fixes, NMEA and satellite reports. Assisted positioning, raw
measurements and the enforcing SELinux policy still need qualification.

## Device validation

The matched GNSS vendor image booted Android 17 on the unified kernel.
UART4 ran at 110,666,666 Hz and the HI1103 exchanged GNSS packets over BFGX.
At the window, a test app using Android's public GPS provider received four
non-mock fixes. Eight satellites were used. The measured fix was 11.9 m
from the supplied reference position, with 4.0 m accuracy reported by Android.
Wi-Fi and ADB stayed connected during the fix with USB unplugged.
[Device report](../reports/ack-gnss-v2-device.json)

### PMIC time aiding

The first diagnostic kernel lacked `/sys/hi110x_ps/gnss_ext_rtc`. The
stock GNSS daemon reads it to correlate the receiver oscillator with the
PMIC time counter. HarmonyOS 4 and EMUI 9 both expose the raw count as
an eight-byte value on ARM64. LYA's live EMUI 9 DT identifies PMIC SID 9
and data registers `0x6000`–`0x6003`.

| Reference file and function | SHA-256 |
| --- | --- |
| HarmonyOS 4 `bfgx/bfgx_user_ctrl.c`, `show_hisi_gnss_ext_rtc_count` | `4a81b0ac13e8c79a9bddc14947401853dcf6ed1f382948145376e7cf88e411c5` |
| HarmonyOS 4 `rtc/rtc_hisi_pmic_spmi.c`, `hisi_pmu_rtc_readcount` | `b6107931b19cb9e44cd46e53f62411b30fa87d0585e5b17fd94cf27393ef153b` |
| EMUI 9 `rtc/rtc-hisi-pmic-spmi.c`, `hisi_pmu_rtc_readcount` | `7cb87797e23025e0a7ec91f797f1f1de402612a76e6dfe45b1baaf4ae2f85763` |

The common kernel now reads those four bytes through the existing secure
SPMI controller. It repeats a sample around a counter rollover and emits
the zero-extended count in the stock format. The existing GNSS SELinux
label and read permission apply to the restored attribute in both signed
products. ARM64 compilation and DT checks passed. Verify the count against
EMUI 9 across suspend, then compare the time to reacquire a fix on the
matched signed kernel.

## Signed user products

Stage the same pinned EMUI 9 files with
`python3 scripts/stage_ack_gnss_prebuilts.py <stock-vendor-directory>`.
Apply the pinned linker compatibility series before building. Android init
uses the Runtime APEX linkerconfig on this release. It assigns the private
library path only to `hignss_hisi` and the LYA GNSS HAL. The services start
after HI1103 initialization, with SELinux access to the GNSS device, local
socket and receiver state. The signed handoff enables BFGX UART for GNSS.
Verify a physical fix, location off and on, Bluetooth and Wi-Fi coexistence,
and resume on each signed product.

## Build and boot

Pass the verified MTP manifest, a read-only extraction of the installed
EMUI 9 vendor, and a fresh directory under `work/` to
[scripts/prepare_ack_gnss_vendor.py](../scripts/prepare_ack_gnss_vendor.py).
The script verifies the stock files against the pinned digests and prepares
the matched GNSS vendor and handoff. The MTP system image is reused.

Stage the new manifest with
[scripts/stage_ack_mtp_system.py](../scripts/stage_ack_mtp_system.py), then
pass it to `scripts/start_android17.py --mtp-system`. The launcher selects
the UART automatically with this manifest. Refresh the staged HI1103
`Makefile` and `lya-bfgx-uart-clock.c` from the repository when reusing
`work/lya-hi1103-kbuild`.
