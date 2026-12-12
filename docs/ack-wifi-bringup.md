# LYA WLAN on Android 17: starting point

Current PM integration: the unified host now preserves a private root-port PCI
snapshot, excludes unsupported standard D3 transitions and verifies D0 after
native power-on. WLAN reopen, DHCP and gateway/Internet traffic passed after two
RTC-woken s2idle cycles with WLAN closed during sleep. With paired cfg80211
quiesce/wake callbacks and transport PM enabled, one Wi-Fi-enabled RTC sleep
trial also passed automatic reconnection and traffic with taint0. Association
is not retained; automatic/repeated suspend remains unproven, and USB descriptor
timeouts remain. [Quiesce evidence](../reports/ack-wlan-quiesce-v1-device.json). See [display/PM state](ack-display-reliability.md#pcie-state-across-native-wlan-power-cycles)
and [device evidence](../reports/ack-pcie-native-pm-v1-device.json).

The phone's existing EMUI 9.1 reference boot is already associated with the
requested access point and has a working route to its gateway. On 2026-11-16,
`wlan0` had an IPv4 address. A ping to its gateway succeeded.
This is reference-kernel evidence only, not an Android 17 WLAN test. Do not put
the user's WLAN password in source files, reports, command logs, or Git.

The actual PCI endpoint reports vendor/device `19e5:1103`, class `028000`, and
is bound to `hi110x_pci`; the live device tree says `hi1103`. The PCI root port
reports `19e5:3680`. Firmware files for unrelated Broadcom devices also exist on
the phone and must not be used to infer its active WLAN hardware.

The live board selects `/vendor/etc/cfg_laya_lx9_vb.ini` (SHA-256
`92959deb1e021bfcf5af2784a1eae03aa4dde4e40d420b87e3b12f3898da2de1`).
Firmware is under `/vendor/firmware/hi1103/pilot/`. Selection and redistribution
of firmware must preserve the matching board configuration; the TUGL file is a
different variant. The active endpoint's BAR0 and BAR2 were assigned
`f6000000-f67fffff` and `f6800000-f6803fff` by the reference boot; these are
runtime PCI resource assignments, not fixed device-tree addresses.

The archived HarmonyOS 4 source contains both an older `connectivity/hisi`
tree and a newer `connectivity/hi11xx/hi1105` tree. The latter explicitly
contains HI1103 support, but its applicability to this particular firmware is
not yet verified. Run `python3 scripts/extract_huawei_wifi_references.py` to
verify the Huawei archive hash, extract those two trees, and create a file-hash
manifest under `work/reference/huawei-lya-harmony4/wifi-reference/`.
The 4.9 source at `work/kernel/source/drivers/connectivity/hi11xx/hi1103/`
contains the `19e5:1103` PCI ID and the `hi110x_pci` driver name matching the
running phone. Stock config also contains the legacy `HI110X_DRIVER_PATH`; do
not assume that value alone determines which of the separate trees is active.

The live 4.9 config and the 4.14 Kirin-980 reference select `KIRIN_PCIE_MAR`;
the latter's `drivers/pci/dwc/pcie-Mar.c` is a useful 4.14 comparison but has
not been proven identical to EMUI 12. ACK's upstream `pcie-kirin.c` lists only
Kirin 960/970, not 980. The LYA reference describes controller DBI at
`0xf4000000`, APB at `0xfc180000`, PHY at `0xfc000000`, a 32 kHz board
clock and GPIOs for chip/WLAN power and wake. Board-specific values must be
checked against the live device tree before use; the `LAYA_TUGL_VA` overlay is
not the active LX9 variant.

Next implementation steps are PCIe root-controller clocks, reset, PHY, power,
interrupt and DMA support; matching HI1103 power, PCI and firmware loading;
then cfg80211 and Android Wi-Fi HAL/supplicant integration. No ACK WLAN driver,
network association, or persistent Android 17 configuration has been verified.
Keep the existing stock-kernel recovery workflow while testing.

The initial PHY ECO sequence is staged in
`device/huawei/lya/ack/wifi/lya-pcie-phy.c`, derived from the MAR and common
4.14 reference routines. It requires an explicitly supplied 16-bit PHY SRAM
firmware image and powered, mapped controller resources; no caller, Kconfig,
device-tree node, or firmware packaging is wired up yet. The code has not been
run on hardware and does not implement a PCIe host or the Wi-Fi driver.

The 4.14 MAR firmware array is byte-for-byte present in the pinned EMUI 12
kernel at offset 54292560. Its 8,560 bytes have SHA-256
`4f33011baf50feb8b71eb3ba99fbb37695c493d9260a8ab44eff57e50d078e08`.
This establishes the firmware bytes match, not that the entire third-party
controller source matches EMUI 12. `scripts/extract_ack_pcie_phy_firmware.py`
verifies both the pinned kernel and firmware hashes and generates a C array in
the requested output path. It is not yet connected to the kernel build.

`lya-pcie-power.c` stages the 4.14 MAR APB clock, isolation, reset, AXI and
auxiliary clock sequence. The live EMUI 9 `clk_summary` reported PCIe AXI
207.5 MHz, PHY APB 83 MHz, system APB approximately 237.14 MHz and auxiliary
19.2 MHz while Wi-Fi was connected. The code requests 207.5 MHz through the
clock provider. The subsequent sections describe the staged provider, endpoint
callback and NOC handshake; none is linked into a kernel or tested on hardware.

`lya-pcie-refclk.c` stages the MAR FNPLL and PCIe output clock sequence. The
live phone's device tree confirms `pll_source=1` (FNPLL),
`ioref_clk_source=2` (PLL), and `eco=1`. The helper is not wired into a host or
clock provider; its caller must own and serialize the shared MMC1 registers.
No device or ACK kernel build has exercised it.

`lya-hi1103-power.c` stages the newer Huawei HI1103 chip, WLAN and BFG enable
pulses (10 ms low, 20 ms high) and host-wakeup GPIO handling. WLAN enable is
separate because Huawei calls it from the PCIe bus power callback. This helper
assumes exclusive diagnostic ownership, active-high output GPIOs, a caller-held
shared supply and an actual 32 kHz clock; it does not coordinate Bluetooth/GNSS
or implement the newer `buck_power_ctrl`. The live DT confirms separate chip,
WLAN, BFG and wake GPIO properties, but their controller mappings and pinmux
must be connected and checked before invoking this code. No kernel or hardware
test has been run.

`lya-pcie-bringup.c` now joins the staged APB/reset, RC configuration, FNPLL,
core clocks, PHY SRAM load, endpoint callback, PIPE status, eye parameters and
NOC idle handshake in the MAR reference order. It does not register a DesignWare
PCIe host, allocate resources, or provide the clock/GPIO providers and remains
unlinked and untested on the phone. Shutdown requires the future host to quiesce
DMA first; if NOC does not become idle it retains power.

The five staged C files were subsequently compiled as individual arm64 objects
against `keymint-kernel` 6.18 and the project's pinned Clang using a temporary
defconfig output. The host lacked `bc`; preparation reused an existing generated
`timeconst.h` after confirming both configurations use `HZ=250`. This is a
compile check only: the files have not been linked into a kernel image, and no
resource-provider, PCIe enumeration or WLAN functionality has been verified.

`lya-pcie-dwc.c` supplies the Kirin sideband DBI accesses and link status and
LTSSM operations to the ACK DesignWare core. Its object compiled against the
same temporary arm64 configuration. It is a callback adapter, not a platform
driver: no probe, PCI host registration, device tree, MSI setup, or actual link
training has been demonstrated.

`lya-pcie-host.c` stages a platform probe that connects those operations and
the generated, hash-pinned PHY firmware. It also compiled as an individual
arm64 object. This is deliberately not enabled: shared SCTRL and PMCTRL windows
are now mapped through validated phandles without claiming existing resources,
but MMC1's read-modify-write fields still need a coordinated owner. Its probe-error path cannot
yet safely release resources if the NOC idle request fails. A matching device
tree, PCIe interrupt/MSI and DMA handling, supplies, recovery behavior and live
enumeration remain to be implemented or verified before use.

`lya-pcie-clocks.c` stages four CCF clock outputs using the shared PPLL0 and
system clock, checking inherited mux/divider state and enabling the required
PCIe leaves. It compiles as an arm64 object but has not been linked or tested;
the provider does not yet own the MMC1 PLL/reset registers used by the host.

The first ACK compilation attempt for Huawei's HI1105-family PCIe transport
is staged by `scripts/prepare_ack_hi1105_port.py`. It verifies the extracted
official source manifest, copies the tree into `work/`, and adapts the kernel
`stdarg` include, Ethernet random address API, and five obsolete `set_fs`
file-operation wrappers. This is an initial port, not a functioning driver.
The next compilation reports remaining incompatible time, timer, wakeup-source
and networking interfaces. A second staged pass replaces selected obsolete
timespec, timer, MAC-address and receive APIs; compilation advances but still
fails on wakeup sources, timeval, netlink and DMA interfaces. No WLAN traffic
has been tested with this code.

The staged transport now uses the modern DMA direction constants and always
requests DMA synchronization through the kernel DMA API, instead of inspecting
private `dma_map_ops`. NAPI registration and netlink configuration were also
adapted. The PCIe transport object still fails to compile, notably on wakeup
source lifecycle, legacy timeval handling and strict prototype diagnostics;
these changes do not establish DMA correctness on the device.

The staging script also converts embedded wakeup sources to registered kernel
wakeup-source pointers and unregisters them at teardown. Registration failure
currently emits a warning because the existing Huawei initializer cannot return
an error; this limitation and teardown races need review before enabling the
driver. The PCIe transport still does not compile due to timeval and other
remaining source incompatibilities.

The staging script now replaces the driver's legacy `timeval` declarations
with the arm64 kernel's explicit legacy-layout type, switches calendar
conversion to `rtc_time64_to_tm`, and preserves the original microsecond field
units. The PCIe transport build advances past those header errors but still
fails. In particular, the current compile profile does not define the Huawei
Kirin PCIe host contract; branches then leave two non-void functions without a
return. The host contract must be implemented, not hidden with warning flags.
Driver data structures using those time fields still need ABI review.

With `CONFIG_ARCH_KIRIN_PCIE` supplied to the isolated compile and the staged
compatibility header on the include path, `platform/oal/pcie/pcie_linux.c`
now compiles to an arm64 object against ACK 6.18. The staging script adds
missing prototypes and replaces a removed CPU clock helper with monotonic
nanoseconds. This checks only one object: the remaining HI110x objects, the
Kirin power-management ABI, linking, initialization and device behavior are
not yet verified.

A wider transport compile now gets `pcie_firmware.o` and `pcie_edma_linux.o`
through ACK 6.18. The staging script replaces obsolete address-limit wrappers
with existing kernel file APIs, adapts `ioremap_nocache` for arm64, and changes
PCIe DMA direction names to their current equivalents. At that point other
transport and HI1103 objects failed on missing prototypes; build success for
individual objects does not establish a linked or functional driver.

After adding local declarations for Huawei's one-image definitions, seven
selected transport/HI1103 objects now compile and can be combined with `ld -r`.
That partial object intentionally still has unresolved symbols from the rest of
the Huawei driver and the PCIe host, including `kirin_pcie_pm_control` and
`kirin_pcie_lp_ctrl`. This is not a complete link or a functional test.

The next staged build compiles fourteen selected objects, including the shared
PCIe chip, iATU, EDMA host, WLAN power-management and wakeup scheduling code.
The WLAN watchdog uses ACK's `timer_delete` and `timer_container_of` APIs.
These individual compile results do not cover the remaining vendor tree or
establish that the timer and power-management behavior is correct at runtime.

The separate Huawei firmware loader and PCIe diagnostic object now also
compile with the same ACK setup after their obsolete address-limit changes
were removed. This is still only object compilation; actual firmware loading
and the interaction with Android's vendor firmware paths are unverified.

The source extraction now also pins Huawei's NVE and shared-PMIC interface
headers. With these headers and the current platform remove callback signature,
the generic HI110x board source compiles as an individual ACK object. Header
availability does not provide the NVE or shared-PMIC implementations: actual
calibration data and power ownership remain unresolved and must not be replaced
by invented successful results.

`scripts/capture_ack_wifi_nv_reference.py` captured 19 fixed, read-only NVE
requests from the running EMUI 9 reference without restarting it. All ioctl
calls returned success; 16 records had nonzero payloads, while 235, 236 and
352 were all zero. Success alone does not validate record contents or show they
are usable by the newer driver. The result contains device-specific data and a
MAC address, stays mode 0600 under ignored `work/wifi-nv-reference/`, and is not
part of Git. No live writable ACK NVE provider or persistence mechanism is implemented yet.

`lya-wifi-nve.c` stages a read-only adapter for that snapshot format. It checks
record size, duplicate IDs and bounds, returns recorded errors, and rejects
writes with `-EROFS`; it does not fabricate calibration data. Its arm64 object
compiles against ACK with Huawei's NVE interface header. The adapter has not
been linked, loaded, supplied to the vendor driver, or tested with a firmware
search path; it is not a general NVE implementation. The snapshot has not been
established as a substitute for live writable NVE or newer firmware calibration.

The shared platform power-management source now also compiles as a single ACK
object after adapting completion wait queues and timer APIs. The hardware power
and NVE calls remain external dependencies, and runtime behavior is untested.

The experimental host now delays hardware power-up and DesignWare enumeration
until the HI110x driver has registered Huawei's endpoint power callbacks and
requests enumeration. It no longer claims the HI1103 chip/WLAN/BFG GPIOs that
the vendor driver must own. These two initial host ABI functions compile, but
runtime power management, safe error recovery and callback lifetime have not
yet been fully verified. The host remains
disabled; no hardware enumeration has taken place.

The host also stages the Huawei callback-style link-down event ABI and IRQ work
delivery. Deregistration clears the subscription and waits for pending work;
deregistration from inside the callback is rejected. IRQ behavior, event
delivery and the ABI with the vendor driver remain untested on hardware.

The host additionally stages the HI110x PCIe power API for power-on and the
no-PME power-off variant, including root-port state save/restore, link training,
and the existing NOC/PHY sequence. Low-power requests use PCI core ASPM APIs.
The PME power-off and clock-only modes deliberately return `-EOPNOTSUPP`;
these paths, endpoint callback semantics, DMA quiescence and error recovery
remain unverified. The updated host object compiles against ACK.

A broader experimental platform build was attempted with the staged Kirin PCIe
compatibility interface and `CONFIG_HI110X_KERNEL_MODULES_BUILD_SUPPORT=yes`.
It did not produce a complete driver: among other errors, the Huawei cfg80211
code uses obsolete roam-information fields and station notification signatures,
and several functions lack declarations under ACK's stricter diagnostics. The
build profile itself still needs validation against the intended device
configuration. The log is temporary (`/tmp/lya-hi1105-platform-all-v2.log`);
no device test or successful full link is implied.

The staging script adapts the Huawei cfg80211 notification wrapper to ACK 6.18:
non-MLO roaming uses link zero, station notifications use the wireless-device
pointer, and channel-switch notification supplies link zero. The wrapper now
compiles as an individual arm64 object using the staged configuration. Its
runtime behavior and its interaction with the full driver remain untested; this
does not resolve the other platform-build errors.

The firmware-file helper no longer uses removed address-limit APIs; its retry
loop now stops on success and checks the signed file length and seek results.
The INI timestamp accessor and the event trace/panic notifier includes were
adapted to ACK. With the staged configuration, the firmware helper, INI
source, event source and HCC test source compile separately under the normal
missing-prototype diagnostic. The full platform still has substantial API,
configuration and hardware integration failures; these objects have not been
linked into a running driver or exercised on the phone.

Huawei's separate `hisi_conn_nve` block-file helper is now staged with current
kernel read/write APIs and checks for partition-relative bounds and short I/O;
its ARM64 object compiles, including the actual read/write symbols. The running
EMUI 9 reference did not expose the vendor's expected
`/dev/block/by-name/hisi_conn_nve` path. This helper is not wired into the ACK
image and must not be enabled until the backing storage layout, ownership and
write semantics are established. It is separate from the staged read-only NVE
snapshot adapter; neither constitutes a tested calibration provider.

The HI1103 customization source calls `hisi_nve_direct_access` and the shared
`read_conf_from_nvram` helper; the separate `hisi_conn_nve_interface.c` is in
the HI1106 chip-object list. The missing `hisi_conn_nve` block path therefore
is not, by itself, evidence that HI1103 calibration is blocked. The compiled
HI1103 customization object retains unresolved references to the normal NVE
provider and its shared helper; their integration and data remain untested.

The HI1103 calibration parser was given buffer capacities using the true
`int32_t` array element counts instead of twice that count. The obsolete random
MAC helper and one missing declaration were also adapted. Both HI1103 chip
objects compile separately against ACK using the module-support profile; this
profile omits Huawei's optional CPU-frequency locking and still requires a
full configuration review. No runtime calibration or wireless operation is
established by this compile.

A broader Wi-Fi composite build was attempted with 24 jobs and a diagnostic
profile that downgrades missing-prototype errors. It did not link: the WAL
cfg80211 operation signatures and channel state need substantial adaptation,
Huawei's network-latency QoS API is absent, and the included HI1106 NVE code
has excessively large stack frames. This diagnostic profile is not a production
configuration.

Three HMAC objects now compile separately with the normal declaration checks.
The staging script uses the current net-device MAC setter, corrects a diagnostic
connection-code getter that previously only changed its local pointer, and
fixes an always-true hexadecimal character check. Two ioctl objects compile
only with missing-prototype errors downgraded; 26 such warnings remain. None of
these results demonstrate a linked or functional wireless driver.

The staged WAL source now contains ACK 6.18 adapters for key operations,
station callbacks, AP updates, bitrate masks and remain-on-channel. Unsupported
multi-link IDs are rejected and the vendor's existing no-op management-frame
registration behavior is retained. A compiler diagnostic with missing-prototype
errors downgraded no longer reports the adapted callback type mismatches, but
the WAL object still fails on channel state, net-device address mutation and an
unused parameter. The adapters have not been fully compiled, linked or tested;
the underlying vendor callbacks, including their security and AP semantics,
still require review before use.

The staged WAL cfg80211 translation unit now compiles as an individual ARM64
module object with normal missing-prototype checks. AP channel configuration
uses the chandef supplied to `start_ap`, P2P MAC updates use the supported
net-device setter, and an off-channel device pointer is passed back to its
caller instead of being assigned only locally. The wrappers, security handling,
AP/P2P behavior and actual device interaction remain unverified; the complete
Wi-Fi driver is still neither linked nor functional.

The 24-job Wi-Fi composite diagnostic build now produces `wifi_1105.o` from
141 compilation units when Huawei's optional low-latency switch is disabled and
missing-prototype errors are downgraded. This is a relocatable intermediate,
not a loadable module: 372 symbols remain unresolved against the other driver
components/kernel, and the build emitted 489 missing-prototype warnings. Its
configuration and linkage remain to be completed and reviewed.

Two blockers were addressed: the DDR QoS removal now follows the same config
guard as its addition, and a HI1106 calibration macro no longer copies an entire
large structure onto the stack when indexing a member. This removes the
approximately 324 KiB frame reported by the compiler. Neither the optional
QoS behavior nor the HI1106 calibration path has been tested at runtime.

The matching staged platform and Wi-Fi composite objects now both build in the
same diagnostic module profile. This uses standard SDIO card IDs for the
included optional SDIO code, disables the optional Huawei low-latency switch,
and downgrades missing-prototype errors; the platform build compiled 88 files
and emitted 127 such warnings. Timer, tty, platform-remove and SSI file APIs
were adapted, including fixing the SSI segment-count arithmetic. TTY line
discipline registration/open/close and recovery behavior are untested.

A direct `ld -r` of the two module objects fails because each has its own
`init_module` and `cleanup_module`; they are intended as separate modules, not
one object. Neither has passed modpost, unresolved-symbol validation, device
tree integration or a device test. The extra SDIO compile flag is exploratory
and is not evidence that this LYA device uses SDIO for Wi-Fi.

Symbol comparison of the two module intermediates identified 213 Wi-Fi
references defined by the platform object; 212 were exported. The missing
`is_hisi_chiptype` export exposed a more serious configuration issue: the
vendor fallback active without `CONFIG_HWCONNECTIVITY` returned true for every
chip ID. The staging script now uses the vendor's board-device-tree chip check
in that fallback and exports the selector across the two modules. The platform
composite builds in the diagnostic profile and contains the exported, nonconstant
selector. The required LYA device-tree properties, initialization order and
actual selection have not been tested; no driver has been loaded.

The previously captured EMUI 9 live device tree
`work/touch-battery-reference/live.dtb` (SHA-256
`c955011da0490d7db54d6840820c9d34ae76ee8a0259582fc336d096183d4088`)
contains `/hi110x` with compatible strings `hisilicon,hi110x` and
`hisilicon,hi1102`, and `hi110x,subchip_type = "hi1103"`; this matches the
vendor board selector. The staged `kirin980-lya-hi1103-identity.dtsi` records
only these verified identity values and compiles as a standalone tree. It is
not included in any image. GPIO providers, pinctrl, clocks, power and interrupts
remain required. Vendor lookup uses `of_find_compatible_node`, so a disabled
node alone does not prevent an unmodified vendor driver from finding it.
A fresh ADB check was unavailable in the current sandbox because the USB
bus and local ADB listener could not be accessed; the existing captured tree,
not a new live reading, is the evidence above.

`scripts/extract_ack_wifi_gpio_reference.py` verifies the captured DTB hash and
resolves seven HI1103 board/wake/SSI GPIO phandles to controller paths and
line numbers; the checked result is in `reports/hi1103-gpio-reference.json`.
The lines use four PL061 controllers at `fff00000`, `fff01000`, `fff02000`
and `fff0e000`. These are reference assignments, not proof that the ACK tree
has matching registered GPIO controllers, clocks or pinmux. No GPIO is claimed
or driven by the extraction.

A disabled, unintegrated device-tree draft now describes the four verified
PL061 controllers and the seven HI1103 GPIO connections. Its clock provider is
staged in `lya-wifi-gpio-clocks.c`: the four SCTRL gate offsets and masks come
from the captured Huawei DT and use the shared syscon regmap. It deliberately
keeps enabled gates on and does not alter parent dividers. The clock source
compiles as an ARM64 object and the device-tree draft compiles with placeholder
external providers. The fixed APB rate is inherited from the existing touch
bring-up and is not a measured WLAN clock rate. Pinctrl, GPIO sharing, clocks,
interrupts and device behavior remain unverified; none of these nodes is in the
active image and the disabled status does not itself gate vendor DT lookup.

The vendor HI1103 board code also requires BFGX-to-host wake even when working
on Wi-Fi. The reference DT resolves it to GPIO25 line 6 and names the BFGX UART
`/dev/ttyAMA4`; both are recorded in the still-disabled draft and the GPIO
extraction now validates eight lines. The UART pathname is a reference value,
not proof of ACK UART enumeration or availability.

The captured pinctrl tree contains explicit zero-function mux entries for
GPIO200, GPIO202, GPIO206, GPIO258 and GPIO263. Corresponding named mux entries
for GPIO252, GPIO265 and GPIO266 were not found, and the HI1103 board node has
no `pinctrl-0` reference. Therefore the reference does not establish a complete
safe pinmux/pad sequence; the draft intentionally does not write guessed mux
registers or claim hardware readiness.

An exploratory symbol comparison against a generic ACK kernel `Module.symvers`
identified missing diagnostics, secure-C, CPU topology, NVE and PCIe-host
symbols as well as cfg80211 symbols whose availability depends on the final
kernel configuration. This is not an exact modpost check against the final LYA
kernel. The earlier platform compile had Huawei's `_PRE_CONFIG_HW_CHR` enabled
without compiling its CHR provider. With `CONFIG_HI1102_PLAT_HW_CHR` also
supplied, the provider was adapted to the kernel stdarg header and the platform
composite builds in the diagnostic profile. Its CHR symbols are now present as
exports. The provider and its module initialization remain untested on device;
other unresolved dependencies and the final configuration still need work.

The official HarmonyOS 4 archive contains Huawei Secure-C v2 sources with an
explicit kernel mode. Their selected tree is hash-pinned in
`reports/huawei-harmony4-securec-reference.json`; `prepare_ack_wifi_securec.py`
stages it and applies the ACK stdarg/fallthrough compatibility adjustments.
The resulting ARM64 relocatable object compiles and contains exports for nine
secure-C symbols referenced by the platform intermediate and ten referenced by
the earlier Wi-Fi intermediate. This is an object-level symbol comparison, not
modpost, ABI or runtime verification. The library has not been integrated or
loaded, and module license metadata has not been asserted; its licensing and
compatibility with the Wi-Fi header must be established before module packaging.

The Wi-Fi and Secure-C headers declare identical parameter and return types for
all eleven `_s` functions referenced by the two Wi-Fi intermediate objects;
this checks declarations only, not error semantics, symbol versions or runtime
behavior.

The staged PCIe host now implements the vendor diagnostic `show_link_state`
ABI using ELBI state registers 0x410/0x414, with the LTSSM and L1 substate
encoding cross-checked against the locally available Kirin 4.14 comparison
source. Invalid, unavailable, powering or faulted hosts return the vendor's
powered-off value rather than reading potentially inaccessible registers. The
host object compiles; its locking, register semantics on the actual LYA firmware
and the L1.2 diagnostic remain untested. The 4.14 comparison source is not
proven to match the archived Huawei release exactly.

The staged read-only NVE adapter now exports its load, release and access
interfaces for the planned module arrangement. It rejects name mismatches and
requests longer than the captured record instead of reporting a truncated read
as successful, and clears the output tail before copying. The saved snapshot
contains successful records of lengths 12, 88, 32 and sixteen of 104 bytes;
this checks metadata only, not calibration validity. The revised ARM64 object
compiles. Firmware placement, initialization ordering, names used by every
caller and actual use by the vendor driver remain unverified. The adapter must
not coexist with another provider of `hisi_nve_direct_access`.

An optional diagnostic board-probe hook now loads the NVE snapshot before
`ini_cfg_init()` and registers a device-managed release action. A missing
snapshot fails the board probe rather than silently supplying invented data.
The board object compiles with this hook explicitly enabled. This is staged
source only: the provider, private firmware placement and board device are not
integrated into a running image, and initialization/unload order and actual
calibration remain untested. The flag must only be used with the staged
snapshot provider and must not be combined with a second NVE implementation.

The attached reference Android's 14 HI1103 pilot firmware/config files and the
active LYA INI were copied read-only into ignored `work/wifi-device-firmware/`.
All 15 extracted files matched independent SHA-256 hashes read from the phone;
the raw firmware is not in Git. The INI selects the PCIe download channel and
`wifi_cfg` refers to the captured `WL_ITCM.bin` and `PLAT_RAM_EXCEPTION.bin`.
The disabled DT draft now records the matching customization path and ASIC
property. This preserves the inputs but does not establish compatibility of
2019 EMUI firmware with the HarmonyOS 4 driver or provide firmware in the
Android 17 vendor image. The initial binary ADB tar stream was corrupt, so the
verified copy used a text-encoded transfer; failed transfer files were removed.

`stage_ack_wifi_vendor_firmware.py` verifies all 15 reference file hashes and
stages private inputs plus an opt-in `PRODUCT_COPY_FILES` fragment under
`work/android/vendor/huawei/lya_wifi_reference/`. The fragment preserves the
vendor paths expected by the Huawei firmware loader and board INI. The staged
copies match the recorded hashes. No product includes this fragment yet, no
vendor image has been rebuilt, and firmware/driver compatibility remains
untested. The private calibration snapshot is deliberately not part of this
firmware fragment; it needs its own access and initialization design.

`stage_ack_wifi_private_nv.py` validates the 19 captured NVE record identities,
operations, statuses and lengths and copies the private snapshot to a fresh
mode-0700 diagnostic overlay as
`lib/firmware/huawei/lya/hi1103-nve.bin` (mode 0600). This matches the kernel
firmware loader's default path and the adapter's requested name. The staged
copy matches the source and stays outside Git. It is not yet part of a boot
image: access to this path after the Android root/mount handoff, firmware
loader timing, SELinux and lifetime remain untested. A device-specific ramfs
must remain private; no calibration content is written to reports.

`lya-wifi-cpu-topology.c` stages the two Huawei affinity-mask symbols missing
from ACK. It maps logical CPUs through their MPIDR values, using the four
little and four middle/big CPU addresses in the captured LYA device tree. If
both groups cannot be established, it follows the Huawei comparison source's
fallback of treating possible CPUs as fast and leaving the slow set empty. The
ARM64 object compiles; the implementation is not linked or exercised on the
phone, and mask behavior with CPU hotplug and reduced CPU availability remains
unverified. It must not coexist with another provider of the same symbols.

The matching platform and Wi-Fi composites also compile in an exploratory
profile with the staged NVE hook and Huawei CHR provider enabled; this still
uses downgraded missing-prototype diagnostics and is not a complete module or
runtime test. The vendor's optional global-variable debug command depended on
unexported `kallsyms_lookup_name` and allowed arbitrary named kernel memory
access. The ACK staging now explicitly rejects that command as unsupported;
the affected WAL object compiles and has no kallsyms reference. Other debug
commands and unresolved kernel/provider symbols remain to be reviewed.

The reference EMUI 9 phone has an ARM64 `libwifi-hal.so` exporting the legacy
HAL entry point; its copied bytes match the phone's SHA-256 and remain outside
Git. Android 17's AIDL Wi-Fi service uses a legacy function-pointer table, but
its generic fallback returns `WIFI_ERROR_NOT_SUPPORTED`. Static analysis in
`audit_ack_wifi_legacy_hal.py` matched 58 identifiable stores from the pinned
Huawei binary against the current Android header: 36 land at differently named
slots, beginning at offset 0xd8. Calling the old initializer directly with the
Android 17 table would therefore be unsafe. This is a static partial comparison,
not a complete ABI audit; a typed compatibility layer or a suitable HI1103 HAL
is still needed, along with dependency and runtime checks. The older binary has
not been added to an Android image or executed.

An experimental AIDL legacy-HAL bridge is staged under
`device/huawei/lya/ack/wifi/hal/`. It resolves nine named operations from a
separately named private reference library into Android 17's table; it never
passes that table to the older initializer, and leaves the AIDL service's
preinstalled unsupported stubs for the other entries. The nine declarations
match the locally available VNDK 30 header, which is useful but does not prove
ABI compatibility with the phone's Android 9 binary. A host smoke test with a
fake library verifies required symbol lookup and table population only.

The bridge and descriptor are not included in the product. The old library's
SONAME, dependency resolution, symbol interposition, actual function signatures,
HAL behavior, init/service configuration and supplicant integration must be
resolved and tested before use. A successful host smoke test is not evidence
that Android or Wi-Fi works.

`stage_ack_wifi_hal_bridge.py` prepares an opt-in Android vendor build directory
from the two SHA-256-pinned reference HAL libraries and bridge sources. It gives
the old `libwifi-hal.so` copy a distinct SONAME and installs it under the
bridge's expected `vendor/lib64/lya-wifi` path; its Huawei helper retains its
original dependency name. The generated product fragment is not included in any
product. The SONAME and declared dependencies were checked, but neither Soong
ELF validation nor an Android build or runtime loader test has been performed.
A distinct SONAME does not by itself rule out symbol interposition or prove
compatibility with Android 17's libraries and SELinux policy.

A targeted Android build of the bridge initially stopped during Soong graph
analysis because the generated prebuilt declarations referred to a license kind
as if it were a license module. The staging generator now creates an explicit
proprietary license module instead. A second build was started with 24 jobs;
its final result is pending in `work/wifi-hal-bridge-build-v2.log`. This is a
targeted bridge build, not a vendor image or device test.

A host-side dynamic-symbol name comparison of the two copied Huawei HAL
libraries against nine locally staged Android vendor/system/runtime libraries
found no unmatched symbol names (including weak definitions). This is only a
name inventory: it ignores symbol versions, ELF namespaces, interposition,
function signatures and runtime behavior, and does not replace Soong's ELF
validation or a loader test. Runtime APEX libraries were taken from the staged
`lya_ack/apex/com.android.runtime` tree rather than following absolute symlinks
on the host. The targeted Soong build is still pending.

A read-only inspection of the running EMUI reference while `wlan0` was UP
found all eight board/wake/SSI pinmux registers set to function zero. The six
power/wake pins were claimed by the expected GPIO controllers; both SSI pins
were unclaimed. Boot identity, addresses and observations are recorded in
`reports/hi1103-pinctrl-reference.json`. The disabled draft now describes the
observed mux settings and controller default states; it compiles with stub
external phandles. Pad electrical settings, ownership conflicts and ACK device
behavior remain untested.

The second targeted Android HAL build finished graph generation but failed
because the requested namespace-qualified name was not a recognized Make
ninja target. It did not build the bridge or a vendor image. The generated
namespace is not in the current product's `PRODUCT_SOONG_NAMESPACES`; product
integration or another valid targeted build route is still needed.

`scripts/build_ack_wifi_hal_bridge.sh` temporarily exposes the bridge's Soong
namespace in the generated ACK product, builds the unqualified bridge target
with 24 jobs, then restores the original product file if it was not changed
concurrently. It uses the existing build lock and checks free disk space. The
third targeted build succeeded; its log is at
`work/wifi-hal-bridge-build-v3.log`. The temporary product edit was restored
and its original SHA256 verified. This builds the bridge only, not a complete
vendor image, and does not establish that the Huawei binary loads or works.

The targeted build script now also requests the two Huawei prebuilt library
targets, so their Android build and ELF checks are exercised separately from
the bridge. The first attempt could not create Soong's local socket in the
sandbox; a second attempt outside it succeeded, including Soong ELF checks for
both reference prebuilts, as recorded in `work/wifi-hal-prebuilts-build-v2.log`.
The original product file was restored and its SHA256 verified. These checks
do not establish Android runtime loading, ABI correctness or device operation.

The Android 17 AIDL factory first looks for a linked vendor initializer and
only reads `/vendor/etc/wifi/vendor_hals` if that initializer is absent or
returns an error. The generic `libwifi-hal-fallback` returns
`WIFI_ERROR_NOT_SUPPORTED`, so the opt-in descriptor can then be considered.
If a different linked HAL initializes successfully it takes precedence over
the descriptor. This is source analysis, not a device-side loader test.

The staged board compatibility transformation rejects error pointers returned
by `devm_clk_get()` instead of treating them as valid clock handles. The
resulting `board/board.o` compiled against ACK; this does not validate the
hardware sequence. The staged port also replaces the original global-clock
state checks with a mutex-protected driver-owned enable reference; the changed
board object compiles, but concurrent subsystem power sequencing and device
behavior remain untested. The staged HI1103 chip-power operation now aborts on
a clock-enable error and reports it to board power-on, reset and factory-test
callers. The affected board and factory-test objects compile under the diagnostic
profile with missing-prototype errors demoted to warnings; hardware sequencing
and the alternative Kunpeng configuration remain untested.

After the clock and power-error changes, both current platform and Wi-Fi
composites were rebuilt in that exploratory profile. A preliminary symbol-name
comparison against the generic ACK `kernel_aarch64/Module.symvers`, both
composites, the staged PCIe/NVE objects and Secure-C found 29 unmatched names
for the platform and eight for Wi-Fi. Most are cfg80211 symbols, whose actual
availability depends on the target configuration. The unmatched set also
includes `filp_open`, `tty_lock`, `tty_name` and the separately staged CPU
topology helpers; the generic symbol list and provider object definitions are
not proof of final target exports or valid module namespaces. In this ACK
source `filp_open` is exported in a filesystem-specific namespace. Resolve
the final built-in/module arrangement and target-specific symbol availability
before treating either composite as loadable.

The built-in alternative was explored with the same diagnostic flags. Huawei's
configuration enables a private CPU-frequency request API in built-in mode,
whose headers are absent from ACK. The staging script now accepts the explicit
`CONFIG_LYA_DISABLE_WIFI_CPUFREQ_LOCK=y` build setting to omit that optional
feature. With it, both platform and Wi-Fi `built-in.a` archives compile; a
strong-global symbol inventory found no duplicates across those archives. This
is not a kernel link or boot test, and does not establish CPU policy, initcall
ordering, provider integration, runtime behavior or acceptable performance.

As a preliminary integration check, `ld.lld -r --whole-archive` combined the
two built-in archives with the staged PCIe host/core, NVE, CPU-topology and
Secure-C objects without duplicate-definition errors. Some provider objects
were compiled in the earlier module-oriented profile, so this mixed object is
not a valid final built-in kernel image. Comparing its unresolved names with
the global names in the existing keymint-test `System.map` found 79 names not
present there, principally PCI/DesignWare, cfg80211 and optional MMC/SDIO.
That comparison does not model symbol versions, configuration changes or the
full final link.

`lya-wifi-diagnostic.fragment` stages those subsystem prerequisites without
enabling a device or driver. Applied to the extracted keymint-test config
(SHA256 `b7ee05967a7d5425c02c1382e203dbe1dc457d37c2d506966c330cc7a6c84b14`),
`olddefconfig` retained the requested options and selected `PCIE_DW_HOST` and
`PCIE_DW`. It currently selects the generic DesignWare platform host only to
obtain the hidden core; a dedicated LYA Kconfig entry should select the core
for the eventual integrated build. No kernel with this fragment was built or
booted, and the host, IRQ/MSI and DMA setup remain unverified.

In the built-in diagnostic profile Huawei's initcalls only create
`/sys/hisys/boot/plat` and `/sys/hisys/boot/wifi`; they do not start the full
drivers. Writing `init` starts each half, and the sysfs readback reports
`running` or a boot error. `lya-wifi-start.sh` is an uninstalled diagnostic
helper that starts the platform first, checks its readback, then does the same
for Wi-Fi. The vendor records a failed first attempt and does not retry it;
readback `running` only reports the corresponding initializer's result, not a
working WLAN interface. Firmware/NVE availability, SELinux, ordering with the
PCIe provider and actual Android init integration are still unverified. Do not
automatically invoke this helper before the hardware and recovery path are ready.
The helper now checks for the private NVE snapshot, matching INI, the three
mandatory HI1103 config files and their referenced binaries before triggering
either one-shot initializer. It must run in the Android init mount namespace
after the vendor image and private firmware overlay are mounted. Readability
from the helper is a preliminary check, not proof that the kernel firmware
loader can access the file under its own credentials and namespace; neither
this check nor the startup has yet been exercised on the phone.
The ACK firmware loader calls `kernel_read_file_from_path_initns()`, which
opens the file relative to `init_task.fs`'s root. Android's PID1 switches root,
so a file visible to the helper after the handoff is not by itself evidence
that the firmware loader sees the same path. The private NVE placement must be
verified across that handoff before triggering the board probe.
As an explicit alternative for this private phone, the kernel build script
accepts `LYA_WIFI_EMBED_PRIVATE_NVE=1`: it checks the mode-0600 snapshot against
the captured reference, sets `CONFIG_EXTRA_FIRMWARE` to its exact firmware name,
and restricts the output directory to mode 0700. The firmware loader checks
built-in firmware before filesystem lookup, independently of the root switch.
The resulting image and build outputs contain device-specific calibration data:
keep them private and out of Git. A private image built successfully and a
host byte check found the input exactly once; no device-side load is proven.
The uninstalled startup helper accepts `LYA_WIFI_NVE_BUILTIN=1` to skip its
filesystem check, but the caller must first verify the running private kernel
identity; that environment flag alone proves nothing about the image.
Because the Huawei vendor code may find disabled device-tree nodes, the helper
also requires explicit `ok`/`okay` status on the HI1103, PCIe, clock, GPIO and
pinmux nodes before writing either init endpoint. This guard does not prove that
the devices probed successfully or that their resources are safe to use.
The staged non-`CONFIG_HWCONNECTIVITY` chip selector now also requires the
`hisilicon,hi110x` node to be available before invoking the vendor's board
identification, preventing the built-in sysfs initializers from treating the
disabled draft as active. The affected object compiles; this does not change
other vendor compatible-node lookups or prove a safe hardware boot. Existing
staged kernel builds predate this change.

An experimental in-tree Kbuild layout and dedicated Kconfig selector are now
staged with `stage_ack_wifi_kbuild.py`. It assembles the previously prepared
vendor and Secure-C sources, local providers and hash-verified PCIe PHY
firmware into `work/lya-hi1103-kbuild` without modifying the ACK tree. This
layout is not wired into ACK's parent Kconfig/Makefile. An attempt to request
its top-level `built-in.a` as an external Kbuild target failed because the
child built-in archives had not been created. The staging script now includes
the vendor's shared and BFGX headers. `build_ack_wifi_kbuild_check.sh`
temporarily connects the staged tree to ACK, sets the dedicated Kconfig option,
builds, and restores the parent files; the recursive driver build succeeded in
`work/lya-wifi-kbuild-check-v4.log`. It still emits the noted missing-prototype
warnings. A complete `Image` build with 24 jobs then succeeded, recorded in
`work/lya-wifi-image-build-v1.log`. Its `System.map` includes the HI1103
platform and Wi-Fi initcalls, PCIe probe and NVE adapter. The uncompressed
image SHA256 is `83fb7f25f4580fb7e6063eddf3ca25abd010038df147dd8f6f69ffab6497c0f6`.
This is not a prepared boot image or phone test; device-tree integration,
firmware access and hardware remain unverified. The staging script must be
rerun after changing inputs; it refuses to overwrite its output.

`extract_ack_wifi_pcie_reference.py` extracts PCIe host register apertures,
interrupts, address ranges and eye parameters from the hash-pinned reference
tree into `reports/hi1103-pcie-reference.json`. These properties describe the
vendor binding and need translation to the ACK DesignWare host binding; they
do not demonstrate MSI, DMA or shared-register ownership.

The staged vendor transport defaults to INTx (`g_hipci_msi_enable = 0`), and
the captured root node names four INTx lines and link-down but no MSI line.
ACK DesignWare otherwise falls back to the first platform IRQ for its internal
MSI controller. The staged LYA host now supplies an INTx-only MSI callback,
requests the PCI core's no-domain handling, and rejects an unreviewed external
MSI map. Its host object compiles against ACK. PCI-core behavior, endpoint
interrupt delivery, DMA and actual hardware operation still need device tests;
this does not establish MSI support. The prior successful image predates this
change and must be rebuilt before any future candidate is prepared.

The reference DT gives DBI `0xf4000000`/16 MiB and config
`0xf4000000`/8 KiB, so the two windows overlap. ACK DesignWare normally
reserves config and DBI independently, which would conflict for this layout.
The staged LYA host now verifies these exact bounds, reserves the DBI tail,
and supplies a DBI mapping while the core reserves the first 8 KiB as config.
The host object compiles. This is an untested resource-ownership translation;
config cycles, iATU behavior, competing resource owners and device enumeration
remain unverified. The staged Kbuild copy and previous kernel image predate it.

`kirin980-lya-pcie-draft.dtsi` translates the reference apertures, INTx and
link-down IRQs, bus range, reset GPIO33 line 4, I/O-drive and PHY-eye data to
the staged ACK host's property names. Its PCIe and clock-provider nodes remain
disabled. It compiles with the existing UFS/USB/display trees and a placeholder
touch APB clock; that placeholder is only for this syntax check. The draft has
not established GPIO33 ownership, shared MMC1 clock/reset ownership, DMA
addressing, PCI enumeration or interrupt delivery and is not included in an
image. In particular, compiling the tree is not permission to enable it.

The captured EMUI 9 tree specifies `huawei,pmu_clk32b = "clk_pmu32kb"` on
the HI1103 node. Its clock description names a 32764 Hz oscillator and gate
register 0x46 bit 0. A fresh read-only reference check on the completed 9.1.0.358
boot (`4.9.148-lya-diag-20261108+`, boot UUID
`7f5fc371-5e1e-4032-b01c-d4c17829ed10`) showed the oscillator and `clk_pmu32kb`
enabled at 32764 Hz. The reference `hisi_pmic_spmi.c` implementation routes
`hisi_pmic_reg_read()` through its main PMIC, whose captured DT `slave_id` is
9; this matches the existing ACK SPMI PMIC node. The staged
`lya-wifi-32k-clock.c` provider checks that the parent is 32764 Hz and reads
SID 9 register 0x46 bit 0 on preparation. It fails if the gate is off and never
writes the PMIC. The disabled DT draft connects it to the observed oscillator
and HI1103 clock name. The object and a combined draft DT compile, with the
previously described placeholder touch clock. Neither the SID/register mapping
nor gate retention has been checked on an ACK boot; a successful reference
readout does not prove the gate stays on. The provider cannot turn it on if the
boot firmware leaves it off, and the existing staged kernel image predates it.

A fresh staged source build subsequently linked a complete kernel image with
the alias-safe PCIe mapping, INTx-only callback and read-only 32 kHz provider;
the corresponding functions are present in `System.map`. The uncompressed
image SHA256 is `a2a05a01c9fba23d99d7baaa3312407314d71a830f32ba980f95562a29d46fc0`
and the build log is `work/lya-wifi-image-build-v2.log`. It has not been
packaged or booted; the separate PCIe/WLAN DT draft remains disabled.

The captured tree identifies PCIe reset as GPIO33 line 4 (GPIO268), and its
`gpio268_pmx_func` selects function zero at `0xfff11114`. The disabled draft
now gives PCIe a separate pinctrl state for that mux and extends the existing
pinmux window to include it. The combined draft DT compiles with the same
placeholder touch clock. The pad electrical state, ownership and actual reset
behavior are not established by this syntax check.

A subsequent combined-DT syntax check used the actual existing touch DTSI
instead of a placeholder; its 20 MHz touch APB clock resolved and the PCIe
node remained disabled. On the current reference Android boot, a read-only
pinmux debugfs check reported `fff11114` value zero and GPIO ownership
`fff02000.gpio:268`, consistent with the draft reset mux and GPIO mapping.
This observation does not establish pin pad electrical settings, ACK ownership
or that the reset sequence works under the new kernel.

On the running reference boot, the HI1103 PCI endpoint is bound to
`hi110x_pci`, reports `dma_mask_bits` 64 and IRQ 102; no `iommu_group` symlink
was exposed there. These are reference-kernel observations only: the reported
mask is not proof of the endpoint's usable physical address range, and the
missing symlink does not prove that DMA bypasses all hardware translation.
The ACK PCIe DMA windows and coherency therefore remain to be established.
The staged host now refuses to probe without a nonempty explicit `dma-ranges`
property: ACK DesignWare derives inbound iATU programming from that property.
This only prevents proceeding without any range; it does not validate its
contents. The current disabled draft intentionally provides none, so it cannot
yet probe. The updated host object compiled; the earlier image predates it.
The older reference source's normal root-complex setup programs outbound
windows but does not visibly program an inbound iATU window; its captured
PCIe node also has no `dma-ranges` or `iommu-map`. The HI1103 EDMA driver
passes `dma_map_single()` results to the device and checks mapping errors.
This suggests that firmware or the platform may provide an implicit DMA path,
but the source and missing sysfs IOMMU-group link do not establish the actual
translation or safe address bounds. No suitable live read-only iATU interface
was found in the reference PCIe sysfs/debugfs nodes; retain the guard until
the mapping can be evidenced or a verified explicit window is implemented.
The reference kernel has IOMMU-map and SWIOTLB-bounce tracepoints. A short
isolated trace during two successful gateway pings captured its control marker
but no events from either tracepoint; the temporary trace instance was removed
and the global tracer remained off. This shows no such events were observed
during that sample, not that WLAN bypasses the IOMMU or never uses existing
mappings, and it does not reveal the root-complex inbound window.
In the HI1103 EDMA receive refill path, a failed `dma_map_single()` freed the
buffer but left the worker's error out-parameter at success. The staging
transformation now sets an error so the existing refill worker can schedule
its failure handling. The changed object compiles in the diagnostic profile;
its runtime retry behavior and the underlying DMA mapping remain untested.
The previously built kernel does not contain this change. The regenerated
in-tree staging directory now contains it and the explicit DMA-range guard;
the next private image was queued behind the Android build using the same lock.
It subsequently linked successfully (`work/lya-wifi-private-image-build-v2.log`);
a host check found the exact NVE snapshot once in the image and confirmed the
output directory remains mode 0700. The parent source files were restored. This
is not a prepared boot image or a device test; the disabled DT and unverified
DMA window still prevent WLAN operation.

`build_ack_wifi_vendorimage.sh` temporarily opts the existing Android 17 Mali
product into the staged reference firmware and experimental HAL bridge, then
builds `vendorimage` and restores the product file. The generated opt-in
fragment also copies the diagnostic startup helper; it does not start it.
The first 24-job build succeeded (`work/lya-wifi-vendorimage-build-v1.log`),
and the image inspection verified 15 firmware files and five HAL/helper files
(`reports/hi1103-vendorimage-check.json`). This image predates the Wi-Fi
service additions and does not include the private NVE snapshot.
Inspection of the staged product found no installed Android Wi-Fi AIDL service
or supplicant. The staging generator now adds `android.hardware.wifi-service`,
`wpa_supplicant`, the AOSP supplicant init service and template, and the wlan0
vendor property. The already-running v1 build predates those additions; a
second build succeeded (`work/lya-wifi-vendorimage-build-v2.log`); direct image
inspection found the Wi-Fi service, supplicant, supplicant init file and its
template in addition to the previously checked firmware and HAL files.
`check_ack_wifi_vendorimage.py --require-services`
can require the service files as well as the firmware and HAL inputs. A build
and file presence will not establish HAL ABI, SELinux, network configuration or
working WLAN.
The previously staged product also lacked the Android `android.hardware.wifi`
feature declaration; its handheld core file explicitly expects devices to add
it. The staging generator now includes the AOSP feature XML in vendor
permissions, and the optional service image checker validates its feature name.
The v3 vendor build succeeded (`work/lya-wifi-vendorimage-build-v3.log`), and
image inspection confirmed this feature declaration and the firmware/HAL
inputs. It predates the symbolic-lookup change described below.

The existing Android product did not create `/data/vendor/wifi/wpa/sockets`,
which the AOSP supplicant service requires. The staged `init.lya-wifi.rc` now
creates the vendor Wi-Fi, WPA and socket directories with the same ownership
and modes as the generic Android device configuration. It does not start the
experimental kernel driver. A v4 vendor build, including that init file and
the symbolic HAL correction, succeeded (`work/lya-wifi-vendorimage-build-v4.log`).
Image inspection checked the service binaries, VINTF declarations, wlan0
property, feature XML, init files, reference firmware and symbolic ELF flag.
The image had the preceding helper version; an explicit checker option recorded
that difference. The v5 build with the current helper then succeeded
(`work/lya-wifi-vendorimage-build-v5.log`), and the strict service/feature,
firmware, symbolic-HAL and current-helper image checks passed
(`reports/hi1103-vendorimage-check.json`). Runtime ownership, SELinux and
supplicant startup remain untested.

The captured HI1103 DT has no `buck_mode` property, and the captured LYA INI
contains no `buck_mode` entry. In the staged vendor source the missing setting
leaves `buck_param` at zero, selecting its internal-buck case rather than the
external host-controlled branch. This explains the reference configuration
path but does not prove the relevant supply is active on ACK, or that the
newer driver and older firmware use identical power sequences.
The Android 17 AIDL implementation explicitly handles an unsupported legacy
virtual-interface-create operation by looking up the requested interface with
`if_nametoindex()` and then refreshing legacy interface handles. Thus the
bridge's unsupported stub can only support that path if the driver has already
created the expected interface and Huawei's `wifi_get_ifaces` reports it; the
fallback is not proof of driver readiness or HAL compatibility.
Disassembly of the pinned Huawei `wifi_wait_for_driver_ready` shows it polls
`/sys/class/net/wlan0` and times out if that path never appears. The staged
startup helper now also waits briefly for `wlan0` after both init endpoints
report success; an absent interface is reported explicitly. This checks only
interface presence and does not establish association or packet delivery.
The running v4 vendor build predates this helper change and must be restaged.

An ELF symbol inventory against Android 17's built `libwifi-hal.so` found 18
definitions shared with Huawei's older library; ten are also referenced by
relocations inside that Huawei library, including its table initializer and
driver-load functions. Its original ELF has no symbolic lookup flag, so global
symbol interposition is a concrete risk. The staging generator now sets
`DF_SYMBOLIC` on the renamed, verified Huawei copy after checking its ELF
layout and existing flags. Android 17 Bionic recognizes this flag and searches
the library itself before the global group for its internal references. A
host `readelf` check confirms the patched flag and SONAME; ABI compatibility,
other dependency interposition and actual Android loading remain unverified.
The running v3 build predates this change and needs a later restage/build.

The staged HI1103 chip-detection fallback now checks that its device-tree node
is enabled before selecting the chip. The private-NVE standalone kernel image
build v3 completed (`work/lya-wifi-private-image-build-v3.log`). This is build
evidence only: the disabled PCIe/HI1103 device tree and the firmware DMA mapping
are not validated on the device, and Wi-Fi association has not been tested.
The private calibration data and generated image remain outside Git.
The v3 image contains exactly one copy of the private calibration blob; its
build directory is mode 0700. `System.map` includes the PCIe probe, NVE loader
and updated enabled-node check, and the temporary in-tree driver link was
removed after the build. These checks do not validate PCIe DMA or a device boot.

A further source check of the staged newer Huawei 4.14 tree found the generic
`kirin_pcie_inbound_atu()` helper, but its callers under `drivers/` are PCIe
test and SLT paths, not the normal HI1103 bring-up. The test's root-complex
example maps a temporary test allocation to a test bus offset; those values
are not evidence of the production WLAN DMA aperture. This strengthens the
case for retaining the explicit-range guard, but does not rule out firmware
initialization or other translation in the real device.

The explicit startup helper now also requires the `hisi_cust_cfg` node to be
enabled before starting either one-shot initializer. Huawei's HI1103 INI-path
lookup uses `of_find_compatible_node()`, which can otherwise read the disabled
node. The maintained helper passes a shell syntax check; the existing v5 vendor
image predates this helper change and must be rebuilt before use. The check
is a prerequisite guard, not validation of the calibration or hardware path.
The subsequent v6 vendor build completed with the current helper; the strict
image inspection passed (`reports/hi1103-vendorimage-check.json`). The product
file was restored after the build. This remains image evidence, not a device or
network test.

On the reference 4.9.148 diagnostic boot, read-only inspection found
`/dev/watchdog`, `/dev/watchdog0`, a `watchdog0` sysfs class entry and a GIC
interrupt named `watchdog`. This reference kernel exposes no identity, state or
timeout attributes in that class entry. These observations do not prove which
hardware backs the character device, that it survives a kernel handoff, or
that it can recover a failed ACK boot; no watchdog was opened or armed.
The live reference device tree also has an enabled `/amba/watchdog0` node
compatible with `arm,sp805` and `arm,primecell`, naming clocks `pclk_wd0` and
`apb_pclk`. A separate enabled IOMCU watchdog is present. This corroborates
SP805 hardware description on this device, but not clock ownership in ACK or a
working reset across the boot chain. The device-tree inspection was read-only.
The reference SP805 node reports MMIO `0xe8a06000` (size `0x1000`), SPI 44,
and the live clock summary reports `pclk_wd0` at 32764 Hz with an enabled
reference. These observations identify candidate resources only: their clock
register ownership and reset behavior under ACK have not been established.
In the older Kirin980 clock source, `pclk_wd0` is fed by `clk_wd0_mux`,
whose parents are the reference input and a high-speed peripheral clock;
the mux is described at CRG offset `0x140`, mask `0x20000`. The live
32764 Hz report is consistent with the low-frequency branch, but neither
that report nor the source proves the ACK clock state after handoff. ACK 6.18
contains an SP805 driver, currently disabled. Its availability does not by
itself establish reset coverage before driver probe or across firmware stages.

The temporary v3 private build output was no longer available. A v4 private
kernel image was rebuilt successfully in mode-0700 `work/lya-wifi-private-build`
from the v149 kernel configuration and the Wi-Fi diagnostic fragment. The host
lacked `bc`; for `HZ=250` the build reused the existing generated time constants
from a pinned ACK build with the same HZ. The embedded private NVE occurs once,
and the temporary driver link was removed after the build. The selected built-in
DT is still `kirin980-lya-ufs-native`; it does not enable the Wi-Fi draft.
This image has not been packaged or tested on the device.

The private v5 build optionally includes the staged HI1103 and PCIe DT drafts
in the embedded native UFS tree (`LYA_WIFI_INCLUDE_DISABLED_DT=1`). The image
build succeeded, and inspection confirmed that the generated DT is embedded
and the HI1103 and PCIe nodes remain disabled. The temporary source-tree DT
files were removed after the build. This image does not enable or test WLAN,
and the missing validated PCIe DMA range remains a prerequisite.

A signed, temporary reference-kernel module used the existing Huawei DBI read
function while holding the PCIe PM lock, with `wlan0` up on reference boot
`7f5fc371-5e1e-4032-b01c-d4c17829ed10`. Root-complex ID read `368019e5`, the
viewport read `ffffffff` (consistent with unrolled iATU), and outbound window
0 and 1 control registers had their enable bit set. The first four inbound
window control registers read zero; their other values were also zero except
for the limit register `0000ffff`. The module was unloaded and WLAN remained
up. The source is `device/huawei/lya/ack/wifi/lya-reference-pcie-readback.c`.
This is stronger evidence that those four inbound windows were not used on the
reference boot; it does not prove the total number of windows, the implicit
translation/bypass route, coherency or safe address limits under ACK. The
module is tied to the exact matching reference kernel layout and must not be
loaded on other builds without verification.

The reference readback module was extended to inspect the actual PCI endpoint
`0000:01:00.0` (Huawei `19e5:1103`). On the same reference boot with WLAN up,
its DMA ops matched `swiotlb_dma_ops`, not `iommu_dma_ops`; no IOMMU domain was
attached. The device reported non-coherent DMA, `dma_pfn_offset=0`, and a
64-bit DMA mask. The module was unloaded and `wlan0` stayed up. In this kernel
`phys_to_dma()` subtracts the PFN offset, so zero means an identity conversion
in that helper. SWIOTLB ops may still bounce individual buffers; this result
does not prove the hardware's inbound aperture, all mappings, or ACK behavior.

The staged PCIe host now has a separate, explicitly opt-in
`huawei,experimental-reference-dma` path for a later diagnostic DT. It accepts
no `dma-ranges`, no `iommu-map` and no coherent DMA declaration, matching the
observed reference setup as far as currently established. In ACK the DWC host
clears inbound windows and programs new ones only for parsed DMA ranges; the
opt-in therefore requests no new inbound window. The code emits a warning and
compiled successfully (`work/lya-wifi-pcie-host-check-v1.log`); the property
is absent from the maintained disabled draft and no updated image or device
run contains this change. This is a test hypothesis, not proof that ACK has the
same DMA routing, safe address limits, or correct cache maintenance.

A private v6 diagnostic kernel was built with all Wi-Fi draft nodes enabled
and `huawei,experimental-reference-dma` set. Host inspection checked the 14
expected enabled nodes, the absence of `dma-ranges`, and the embedded DT; the
kernel payload was packaged using the existing stock-image format checks. It
contains private device calibration and remains under mode-0700
`work/lya-wifi-private-build`. This is an experimental image, not a successful
boot or DMA test. The current reference boot reported root and boot completion,
100% battery, and matching reference kernel and ramdisk hashes before testing.

The v6 test image was written to the reference kernel partition after checking
root, battery, boot ID, reference kernel and ramdisk hashes; full test-image
readback and unchanged ramdisk were confirmed. Following reboot, USB ADB was
not observed and the camera showed the unlocked-device boot message
(`work/lya-wifi-private-build/boot-v6.jpg`). This is an interrupted trial,
not evidence that PCIe probe or the WLAN initializer ran. Recovery to the
reference kernel is pending manual Fastboot entry; do not start another trial
until the reference boot and required hashes are verified again.

A comparison image was packaged from the preserved v5 build with the WLAN and
PCIe nodes disabled (`work/lya-wifi-private-build/kernel-wifi-disabled-v5.img`,
private mode). It has not been flashed. Unlike v6 it also predates the opt-in
PCIe host change, so a difference between the two boots would not by itself
isolate the DT as the only cause. Recovery of the current trial remains first.
The v7 disabled-node comparison was rebuilt after v6 with the same staged
current PCIe driver and kernel configuration, then packaged privately as
`work/lya-wifi-private-build/kernel-wifi-disabled-v7.img`. The generated DT
was inspected for disabled HI1103, Wi-Fi, BFGX, customization and PCIe nodes,
and the reference-DMA opt-in is absent. It is untested and recovery of the
v6 trial remains mandatory before considering it.

Recovery from v6 required Fastboot. The first reference-kernel transfer ended
with a protocol error at the write-status step, so its outcome was uncertain;
a second transfer and write returned OKAY. The subsequently booted reference
system confirmed root, boot completion, kernel and ramdisk hashes, and battery
100% / 32.0 C. A 4084-byte `console-ramoops-0` was saved to
`work/lya-wifi-private-build/v6-console-ramoops.txt`; its Huawei initcall log
cannot be attributed to the ACK trial and does not explain the v6 hang.

The v7 disabled-node comparison booted into native ACK ADB as kernel
`6.18.32-lya-early+`; its initcall log is saved in
`work/lya-wifi-private-build/v7-dmesg.txt`. PCIe/Wi-Fi driver registration
completed, while their DT nodes remained disabled. The reference kernel was
then restored from the native environment with full kernel and ramdisk
readback. Reference Android subsequently completed boot with root, battery
100% / 31.0 C and both hashes matching. This comparison points toward the
v6 enabled-node path, but does not identify which node or initialization step
caused its hang; the exact v6 and v7 linked images are not byte-identical apart
from the DT.

A v8 resource-only diagnostic image was built from the same staged kernel and
configuration. Its DT enables the Wi-Fi 32 kHz provider, two pinctrl blocks,
four GPIO banks, their clock provider and the PCIe clock provider; the HI1103,
Wi-Fi, BFGX, customization and PCIe host nodes remain disabled. Host checks
verified those statuses and the embedded DT. It is packaged privately as
`work/lya-wifi-private-build/kernel-wifi-resources-v8.img`; no device result is
claimed yet.

The v8 resource-only image booted to native ACK ADB. The PCIe clock provider
initially deferred and later probed successfully, but the GPIO clock provider
failed with `-ENOTSUPP`: the configuration does not enable `CONFIG_MFD_SYSCON`.
The provider now maps the verified shared SCTRL aperture in the same manner as
the existing LYA touch provider and uses its W1-set and status registers. A
v9 resource-only image compiled and was packaged after DT inspection; it has
not yet been device-tested. The v8 reference-kernel and ramdisk readbacks
passed before requesting the return reboot; reference Android verification is
still pending.

The v9 resource-only image booted to native ACK ADB. Its captured log
`work/lya-wifi-private-build/v9-dmesg.txt` shows that the corrected GPIO clock
provider initialized without the earlier `-ENOTSUPP`, all four PL061 GPIO
banks registered, and the PCIe clock provider succeeded after an initial
probe defer. This establishes registration in that boot, not PCIe link, WLAN
power sequencing or data transfer. The reference kernel and ramdisk were
restored and both partition hashes were checked in native and reference
Android; reference Android had reappeared over ADB but boot completion was
still pending at the first check.
Reference Android subsequently completed boot after v9, with root, battery
100% / 32.0 C, and both return hashes matching.

A v10 comparison image additionally enables the HI1103, Wi-Fi, BFGX and
customization identity nodes while leaving the PCIe host disabled. Its DT was
inspected and the private image packaged; it has not yet been device-tested.

The v10 identity-node trial was written and read back, but did not reach ADB.
The saved display capture (`work/lya-wifi-private-build/boot-v10.jpg`) shows a
kernel panic with a call trace through `oal_mem_init_pool_hi1105` and
`plat_sysfs_init_hi1105`. Inspection of the v10 object found that Secure-C
`memset_s` called the ARM64 assembly `memset` indirectly through a volatile
function pointer, generating a KCFI check and trap before the call. This is a
concrete candidate for the observed panic, not yet confirmed by a device boot.
The Secure-C staging script now uses a direct kernel memset call followed by
`barrier_data` to retain the anti-elision intent. The v11 kernel builds and its
object shows a direct call without that indirect-call check; the private
identity-only image is packaged but not device-tested. Reference recovery from
the v10 trial remains pending Fastboot entry.

The v11 identity-node image booted to native ACK ADB. The captured
`work/lya-wifi-private-build/v11-dmesg.txt` reports successful Huawei memory
pool and calibration-buffer initialization and `plat`/`wifi` sysfs endpoints
both at `uninit`. This confirms the direct Secure-C memset change bypasses the
v10 early panic for this path; it does not yet test WLAN hardware. The reference
kernel was restored and both partition readbacks passed in native ACK. A v12
image with the corrected GPIO and Secure-C code plus the experimental PCIe
node was built and host-checked, but has not yet been started.

The v12 full-node trial reached native ADB and bound the PCIe host. After
reference kernel and ramdisk readback, verified firmware was copied into
volatile RAM and the platform initializer was triggered once. It failed with
`-ERANGE` before enumeration, and the vendor error-dump path issued a WARN;
`wifi` remained uninitialized. The saved log is
`work/lya-wifi-private-build/v12-wifi-init-dmesg.txt`. Read-only CRG register
checks returned CLKDIV3 (`0xb4`) `0x4c6`: PCIe AXI mux bit 5 was clear.
The original provider rejected that state and also required exact 207500000 Hz,
although the measured PPLL0 is 1659999998 Hz and its divide-by-eight rate
rounds to 207499999 Hz. This is a source-backed candidate for the failure,
not a proven exact failing call. The clock provider now implements the Huawei
PCIe mux/divider setting with a hiword-mask write, validates PLL health and
allows 1 kHz rate tolerance. The v13 image builds and was packaged after DT
inspection; no device test yet. Reference partition hashes were rechecked after
the v12 attempt before requesting the return reboot.

The v13 kernel booted and its one-shot platform initialization progressed
beyond the previous `-ERANGE`; CLKDIV3 read back `0x4e7`, including the
requested PCIe mux/divider bits. It then failed `-EBUSY` because the DesignWare
core tried to reserve the already claimed ELBI resource. The host now passes
the existing ELBI mapping to the core. The log also showed the WLAN 32 kHz
clock was unavailable during power-on; the provider had only adopted an
already-enabled gate. It now follows the Huawei reference register/bit to
set and read back the gate, retaining other bits and leaving it enabled. The
vendor PCIe power-on callback also now propagates the board power failure
instead of returning success unconditionally. These three changes compile in
v14 and the private image has been packaged, but remain device-untested.
The v13 log is `work/lya-wifi-private-build/v13-wifi-init-dmesg.txt`; the
reference kernel and ramdisk hashes were checked before the return reboot.

The v14 WLAN initialization enabled the 32 kHz clock and toggled the board
power GPIOs, but stopped with vendor status 8 before link enumeration. In the
first-enumeration path the HCC bus does not yet exist: Huawei's power-control
registration directly executes the GPIO callback, then `hi1103_wifi_enable()`
called a bus action anyway and returned its no-device error. The staged
HI1103 board transformation now returns the already executed callback result
when no bus exists, for both power-up and power-down; bus-present behavior is
unchanged. V15 compiles and its private image is packaged, but is not yet
hardware-tested. The captured v14 log is
`work/lya-wifi-private-build/v14-wifi-init-dmesg.txt`; the reference kernel and
ramdisk were verified before the return reboot.

In the v15 diagnostic boot the reference kernel and ramdisk were restored and
read back before triggering WLAN initialization. The ADB shell disconnected
during initialization without returning a status. A camera image was saved at
`work/lya-wifi-private-build/boot-v15.jpg`; its visible output does not
identify the failing operation. The phone subsequently returned automatically
to reference Android, which completed boot with root, battery 100% / 34.0 C and
both partition hashes matching. The saved reference `console-ramoops-0` does
not contain the ACK failure, so its cause remains unknown. No WLAN link or
network association was verified.

A repeated v15 diagnostic boot streamed kernel messages to
`work/lya-wifi-private-build/v15-live-dmesg.txt` before the ADB connection was
lost. It reported a Gen2 x1 PCIe link but then enumerated the root-port ID
`19e5:3680` repeatedly on successive buses; the HI1103 endpoint was not
established. The phone subsequently needs reference-boot verification. This
indicates configuration-space accesses are seeing the local DBI aperture;
the exact hardware mechanism is not yet proven. The LYA host now explicitly
uses gated local DBI accesses for root-bus PCI operations and leaves DBI
sideband disabled for downstream accesses, following the Huawei access
pattern. Its draft bus range is bounded to 0..1 for the single expected direct
endpoint to prevent recursive phantom-bridge scans. V16 builds and the
private test image's DT was inspected, but the fix is not device-verified.

V16 reached a Gen2 x1 PCIe link and enumerated the real Huawei `19e5:1103`
endpoint. The platform initializer completed and the WLAN initializer created
`wlan0`, but device calibration timed out; creation of the interface is not a
working network connection. In the running diagnostic kernel, the link-down
interrupt had counted 165817 events and was configured level-high, while the
Huawei reference driver requests that interrupt rising-edge. The draft now
uses rising-edge for that interrupt; the four PCI INTx lines remain level.
V17 was built and its embedded interrupt flags checked, but has not yet been
tested. The storm is a plausible contributor to the timeout, not a proven sole
cause. The PCIe IRQ had five recorded events at the time of inspection. The
v16 live log contains device calibration material and is retained only in the
private build directory; it is not committed.

V17 again linked at PCIe Gen2 x1, enumerated `19e5:1103`, loaded firmware and
created `wlan0`. The link-down interrupt was rising-edge and counted one event
instead of the 165817 observed in v16. Calibration still timed out, so the
interrupt storm was not the sole cause. Driver counters during the failure
reported six host-to-device FIFO completions, 41 TX completions and one RX
completion; these counters are useful evidence of activity but do not prove
correct end-to-end DMA data or firmware compatibility. The interface remained
down and no connection was attempted. The full log contains device-specific
calibration data and stays in the private build directory. The reference
kernel and ramdisk hashes were verified before the return reboot; reference
Android verification is pending.
### Receive worker priority and calibration format follow-up

The v17 diagnostic log records `pci_rx_normal_task` failing scheduler setup
with `-EINVAL`: the Huawei driver supplies `MIN_NICE` as the priority for a
`SCHED_NORMAL` thread, although `sched_setscheduler` requires zero scheduler
priority for that policy. The staging script now sets scheduler priority to
zero and applies the requested value with `set_user_nice`; real-time policies
retain the vendor priority. The ACK kernel with this change builds, but has
not yet been tested on the phone. This correction alone is not established as
the cause of the calibration timeout.

The older HI1103 source conditionally includes DPD and dynamic-calibration
fields in `mac_cus_dts_cali_stru`; its default HI1103 configuration enables both
features, matching their presence in the newer source. This is evidence against
assuming a simple missing-field mismatch, not proof that the full firmware ABI
or calibration payload is compatible. Continue investigating the missing
second device-ready notification and the firmware/transport path.

### Legacy firmware customization IDs

The older HI1103 source's `custom_cfgid_h2d_ini_enum` differs from the newer
source: inserted identifiers shift existing fields, including calibration
and thermal configuration. The v17 firmware reports a 2017 HI1103 build, so
this is a concrete compatibility hypothesis, although the exact source-to-
firmware correspondence has not been proved. The staged driver now translates
only its serialized HI1103 INI TLVs to the older enum and omits newer unknown
fields; recognized values, including thermal thresholds, are retained. This
does not establish compatibility of the payload structures or other messages.
Bounds and terminator handling were exercised in a host test, and the v19
kernel was built and its device tree checked. Hardware verification is pending.

V19 booted and its reference kernel and ramdisk were restored and verified
before WLAN initialization. The firmware sent the second device-ready event,
and `wlan_pm_open` reported success: unlike v17, it passed the previous
calibration wait. Shortly afterwards KCFI trapped a legacy timer callback
cast to the modern `struct timer_list *` signature. No WLAN association was
tested. The device returned to reference Android, with both partition hashes
verified and battery at 100% / 29 C. A wrapper preserving the callback and
original argument is being built; it has not yet been tested on the phone.

V20 includes the timer wrapper. In a native diagnostic boot the HI1103
reported device-ready after calibration, `wlan_pm_open` and `host_module_init`
completed, and both `plat` and `wifi` reported `running`; `wlan0` existed but
was still down. No scan or network association was performed. After the test,
the regular reboot hit a synchronous abort in the PCIe root-port PME shutdown:
the endpoint shutdown had already powered off the root DBI. Both reference
partition hashes and read-only flags were rechecked; a physical Power-key
restart was requested. The PCIe host now defers root power-off during system
shutdown so the kernel can finish port-service teardown; this change builds
as v21 but is not yet device-tested. The endpoint shutdown still disables its
interrupts and proceeds with WLAN device power-off.

The reference Android boot was subsequently confirmed and the checked WLAN
vendor image was selected as a plaintext diagnostic file; the previous vendor
image remains available for rollback. The v149 Android supervisor has been
rebuilt for that image: seven changed existing vendor file hashes were updated
and 28 Wi-Fi firmware, service and HAL files were added to its checks. The
remaining handoff safeguards and archive entries are unchanged. The v22 kernel
was built with that exact initramfs and packaged; no v22 phone boot or Android
Wi-Fi connection has yet been verified.

V22 reached Android 17 with the WLAN driver, AIDL Wi-Fi HAL and `wificond`
running. The HAL began opening the interface, but its binder thread blocked
in `wiphy_apply_custom_regulatory` while the network open path already held
RTNL; Android had not completed boot, so no connection was attempted. A
separate kernel warning identified direct writes to `netdev->dev_addr`.
The v23 diagnostic build uses `eth_hw_addr_set` at those call sites and keeps
the initial calibrated WLAN power-on instead of immediately closing it, which
avoids the observed second calibration from `ndo_open`. This is a temporary
bring-up simplification: subsequent Wi-Fi power cycles and country changes
still need a proper RTNL-safe regulatory update. V23 has not been tested.

The follow-up v24 build replaces that workaround with cfg80211's asynchronous
`regulatory_set_wiphy_regd` for post-registration updates and marks the wiphy
self-managed after applying Huawei's initial domain. It removes the vendor's
pre-update channel-flag clearing and saving: doing those before an asynchronous
update could temporarily remove restrictions. The original initial WLAN
power-down is retained. This builds but has not been tested on the phone;
country updates, channel restrictions, WLAN power cycles and association all
remain unverified.

The cfg80211 self-managed API validates each rule more strictly than the old
custom-domain helper. The local Huawei tables include rules whose declared
maximum bandwidth exceeds the enclosing frequency interval, including the
default domain. V25 copies each domain and clips only such bandwidths to the
interval before submitting it; frequencies, power and flags are unchanged.
The build succeeds. Neither acceptance of these domains on the device nor any
subsequent radio operation has been tested yet.

V25 started Android and passed the former RTNL deadlock; the Wi-Fi HAL and
supplicant ran, but repeated device-ready messages and a PCIe link failure
occurred when Android reopened the radio after the initial calibration close.
The interface fell back down, so no network connection was established. A
v26 diagnostic candidate keeps the initially calibrated instance powered to
test association while the power-cycle failure is investigated separately.
It is not a fix for radio power cycles and has not been tested yet.

V26 reached Android with the initial calibrated radio left powered. Android
opened `wlan0`, but its supplicant failed to initialize the nl80211 interface;
the interface was subsequently torn down, so no association occurred. The
kernel config lacked `CONFIG_PACKET`; the Android nl80211 implementation opens
a `PF_PACKET` socket during initialization unless control-port TX status is
available. The Wi-Fi build now enables and verifies `CONFIG_PACKET`. This is
a concrete missing prerequisite but the precise failing supplicant syscall
has not yet been captured, and the correction has not yet been tested on the
phone. The reference kernel and ramdisk were verified after the return boot.

V27 included packet sockets. The supplicant progressed to management-frame
registration, where CPU 2 stalled inside cfg80211's wiphy device-list walk and
blocked an RCU grace period. The kernel also reported a duplicate `p2p0`
`phy80211` sysfs link. The Huawei virtual-interface callback returns the
already registered netdev-backed P2P device; current nl80211 then registers
the same P2P-device wdev again. V28 stops advertising P2P modes and rejects
non-netdev P2P/NAN/PD creation during STA bring-up. This avoids the identified
duplicate-registration path but is untested on hardware and does not provide
Wi-Fi Direct. A proper P2P port and radio power-cycle fix remain necessary.

V29 additionally validates the device-to-host PCIe message ring's dimensions
and occupancy before consuming messages, including after refreshing the write
pointer. Impossible positions fail with a diagnostic instead of repeatedly
reading stale ring entries. The build and short host checks for valid, wrapped
and impossible positions passed; the source of the earlier repeated-ready
storm is still unproven, and V29 has not been run on the device.

V29 reached Android with Wi-Fi enabled, `wlan0` configured as the primary
client and the supplicant running without a kernel warning. The requested
network was configured, but scans returned zero results and timed out; the
firmware scan-completion events carried a different VAP ID and cookie from the
active scan, so no association occurred. Source comparison found that the
newer HI1103 host sends a `mac_scan_req_h2d_stru` wrapper containing a 32-bit
scan flag ahead of `mac_scan_req_stru`, while the older HI1103 host sends the
scan structure directly. V30 sends the older ACS-disabled wire layout,
translates the scan flag positions and clears the unused callback pointer.
The build succeeds; firmware compatibility and scan results remain untested.

V30 device test: the corrected scan request returns nearby networks, including
the requested SSID. Association and the WPA four-way handshake completed, but
Android immediately disconnected because both DHCP clients received
`ENOPROTOOPT` on `SO_BINDTODEVICE`. ACK's `sock_setbindtodevice()` returns
that error when `CONFIG_NETDEVICES` is disabled; V30's config indeed disabled
it. V31 enables and asserts `CONFIG_NETDEVICES` in the build and diagnostic
fragment. This is a source-backed correction; DHCP and data traffic still need
device confirmation. Diagnostic Wi-Fi power handling and P2P remain incomplete.

V31 completed WPA authentication and DHCP; the router's DHCP ACK and ARP reply
were received. After several seconds, the HI1103 PCIe transport reported invalid
ring read positions and declared linkdown; the error-dump path raised WARN and
subsequent router pings failed. Android briefly retained stale connected status.
Earlier sleep requests and Android enabling station power saving make sleep/wake
a plausible, unproven contributor. V32 experimentally keeps the host transport
awake and requests station power saving off; increased power use is intentional
for this diagnostic. A working association and DHCP do not establish stable
network connectivity or working power management.

V32 repeated association and DHCP with host and station sleep disabled, but the
PCIe fault and WARN still occurred, followed by failed router pings. A simple
sleep-mode explanation is therefore insufficient. Before linkdown, ring reads
returned `0xffffffff`; the RX/TX update code may accept that value if a separate
link check still reports up, and several callers ignore its error return. The
next investigation is the PCIe register access and ring-update error handling;
this observation does not establish why the hardware returned all ones. The
reference kernel was restored and read back before Android handoff.

The V32 log also reports PCIe ASPM enabled; disabling WLAN firmware sleep did
not disable PCIe link power management. Source review found that the port's
`kirin_pcie_lp_ctrl()` passed the root port to `pci_disable_link_state()`, but
ACK's `pcie_aspm_get_link()` looks up the passed device's upstream bridge: for
the root port that lookup has no PCIe parent and returns `-EINVAL`. The caller
ignored that return. The port now obtains the HI1103 endpoint on the root's
subordinate bus and passes it to the PCI core. V33 additionally defaults Huawei's
ASPM switch off for diagnosis. This is a distinct PCIe power-saving experiment;
the ring-read failure's root cause and the effect of the fix remain unverified.

V33 reached the diagnostic PCIe endpoint with ASPM configured off, but WLAN
calibration timed out, so Android was not started. The reference image was
already restored and read back, and the phone returned to reference Android.
The result does not establish why the calibration failed. V34 restores the
previous ASPM default while retaining the corrected endpoint selection. Its
EDMA paths reject an all-ones read rather than storing it as a ring pointer,
and propagate synchronization failure as no space or not idle. This prevents
using that invalid sample; it does not prove or repair the underlying PCIe read
failure. V34 is built and remains to be tested.

V34 device evidence: the firmware initialized and Android connected to the
requested WLAN using WPA2, received its DHCP lease and successfully exchanged
five of five router ICMP packets over two short checks. Two of two external IP
pings and one DNS-resolved hostname ping also succeeded. After disabling and
re-enabling WLAN in Android, it reconnected and another router ping succeeded.
The kernel taint value remained zero during these checks. This tests working
station traffic in the volatile diagnostic Android boot; it is not a persistent
product installation or a long-duration stability result. Wi-Fi Direct remains
unavailable, the first calibrated chip instance is deliberately kept powered,
and the diagnostic host/station sleep bypass remains in effect. The relative
contributions of the endpoint ASPM fix and ring-read guard have not been
isolated, and the underlying all-ones read has not been explained.

The diagnostic vendor init configuration now defines a one-shot WLAN startup
service at `post-fs-data`, before Android starts the HAL class. It runs the
existing checked helper with the private NVE snapshot built into the matching
kernel and uses the userdebug `su` SELinux domain. This is a diagnostic
integration: it assumes the private NVE kernel, retains the power-management
simplifications described above, and is not suitable as a production SELinux
policy. The changed vendor image and automatic startup require device testing.

V35 verified automatic startup: Android init ran the service during
`post-fs-data`, the firmware opened successfully, and the service returned zero
before the HAL used `wlan0`. WPA2 and DHCP succeeded. The PCIe BAR then again
returned all ones and the link was declared down; DNS failed and the kernel
recorded warnings. The earlier V34 connectivity result therefore does not prove
reliable operation. The firmware had calibrated with ASPM enabled, and PCI
configuration space remained readable when the BAR failed. A follow-up vendor
image tests disabling PCIe L0s/L1 *after* calibration via the endpoint's PCI
core sysfs controls, with readback; the earlier V33 attempt disabled them
before calibration and timed out. This experiment is not a production power
management solution and has not yet been tested.

V36's helper read back L0s and L1 disabled after its initial run, but the
subsequent log contains a calibration timeout and a second PCIe initialization
before DHCP and the later BAR/link failure. The PCIe state at failure therefore
was not established, and V36 is inconclusive about post-calibration ASPM.
The opt-in control remains available in the helper but is not enabled by the
maintained init configuration. The automatic-init approach itself was verified
in V35; dependable PCIe traffic remains the active blocker.

A controlled V36 retest first confirmed `wlan_pm_open SUCC` with ASPM enabled,
then explicitly disabled and read back endpoint L0s and L1 as zero before the
Android handoff. Android's init service returned zero; L0s/L1 still read zero
before connection and after the failure. WPA2 and DHCP again completed, but
PCIe BAR accesses failed and the link was declared down shortly afterwards;
an Internet ping received no replies and kernel taint became 512. No second
`g_pcie_aspm_enable` initialization was logged before this first failure.
Thus disabling PCIe ASPM after successful calibration is not sufficient to
prevent the observed failure. The full private log is retained locally as
`work/lya-wifi-private-build/v36-postcali-aspm-off-dmesg.txt`.

The V36 failure-time GPIO-SSI report says the WCPU is running; the host wake
state was `DISALLOW_TO_SLEEP` (numeric zero), and PCI configuration reads
still returned the expected endpoint ID. These observations narrow the
failure but do not establish which part of the PCIe memory path stopped.
V37 adds a best-effort read-only snapshot of endpoint/root PCI command and
link status, root ELBI and outbound iATU window 1 at initialization and before
the vendor driver tears down an inaccessible BAR. The snapshot avoids IRQ and
lock contention contexts and may therefore be absent. It is built, not yet
tested on hardware.

V37 was stopped before Android handoff: WLAN calibration succeeded and its
initial PCI config/link snapshot was captured, but the raw outbound-iATU reads
were all ones even before any traffic failure. On this controller the DWC
accessors call the platform `read_dbi` hook to open the DBI read gate; the
initial snapshot incorrectly bypassed that hook. The diagnostic now uses the
same `read_dbi` operation as the DWC core. Those V37 iATU values are invalid
measurement data, not evidence that the hardware window was broken. The
corrected snapshot is being built for a subsequent test.

V38 obtained valid snapshots through the DBI gate. At the first inaccessible
BAR read, root outbound window 1 remained enabled with the same base, limit,
target and control values as at initialization; endpoint BAR0 and PCI command
were also unchanged, and both PCIe link-status registers still indicated Gen2
x1. This does not prove endpoint address translation or every root window is
healthy. The failing shared-memory address is in HI1103 inbound region 1; a
follow-up diagnostic adds its seven endpoint iATU words at `0x40104300` to the
existing GPIO-SSI error dump. The read is only attempted by the existing
PCIe-error diagnostic when WCPU is reported running, and must be checked on
hardware before drawing conclusions.

V39's GPIO-SSI dump successfully read HI1103 inbound window 1 after the
PCIe BAR failure. The seven words were `00000000 80000000 f60a8000
00000000 f610ffff 20018000 00000000`, matching the enabled region mapping
logged at initialization for the shared-memory address. The root outbound
window, endpoint BAR and PCI command were also unchanged in the failure
snapshot. These checks exclude those particular mapping registers being lost;
they do not rule out other windows, bus errors, clock gating or endpoint
firmware effects. The Wi-Fi connection again lost traffic and the kernel
reported WARN. Evidence is in the private `v39-android-dmesg.txt`.

The V39 SSI dump also contains the endpoint PCIe controller's low-power,
status, configuration and FIFO registers. A follow-up build logs those same
registers through the normal BAR during initial setup, so a single later fault
can be compared with its own working baseline. These are diagnostic reads;
they do not by themselves identify or fix the loss of BAR access.

V40 captured HI1103 endpoint controller values both during startup and after
the BAR failure. At initialization `LOW_POWER_CFG=0x08`, `STATUS0=0x2008a226`,
`CFG=0x05`, `STATUS2=0x200` and message FIFO `0xaaaa`. The later SSI dump
reported `0x88`, `0x2000a226`, `0x0f`, `0x200` and `0x3aaa0`, respectively;
endpoint inbound window 1 and the root outbound window remained programmed.
These snapshots are separated by connection setup and the driver's failure
handling, so their differences cannot yet be attributed to the cause. The
failed router ping and kernel warning were reproduced. The private log is
`work/lya-wifi-private-build/v40-android-dmesg.txt`.

Comparison of the newer official HI1103 host with the EMUI 9 HI1103 source
found a concrete transmit ABI mismatch: `hmac_adjust_netbuf_data()` copies the
19-byte `mac_tx_ctl` prefix to the firmware, but byte 12 repurposes the legacy
large-AMSDU and Ethernet-header bits, bytes 13–16 changed from a 32-bit
microsecond timestamp to a shorter timestamp plus flags, and byte 19 moved
alignment and TCP-ACK bits. The host now translates only the copied on-wire
prefix to the old layout, preserving the live host control block. The 1103
encoder's nonzero large-AMSDU level determines whether it includes the Ethernet
header. A compile-time offset assertion and a small host encoding check pass;
this is a source-backed compatibility fix, but whether it causes the observed
PCIe failure remains unproven until the device test.

V41 device test of the translated TX prefix: Android associated with the
requested network and obtained DHCP; two router pings, two DNS-resolved external
pings and an HTTPS request (HTTP 200, 577 bytes) succeeded. After disabling and
re-enabling Wi-Fi, Android reconnected and another HTTPS request succeeded.
The saved kernel log contained no PCIe linkdown or CPU warning and the taint
value remained zero during these focused checks. This is encouraging but is a
single diagnostic boot; V34 had also worked once before later failures. It does
not establish reliable normal boots, restored Wi-Fi power management, Wi-Fi
Direct, or persistent Android data. Test logs are private under
`work/lya-wifi-private-build/v41-android-{dmesg,log}.txt`.

In a second V41 boot, the diagnostic init service started HI1103 automatically
and reported successful calibration, with no kernel taint at that point. The
Android scan did not produce a framework connection; wpa_supplicant did receive
nearby scan results, while the framework became blocked. A system-server
thread dump shows the UI thread waiting for SurfaceFlinger `captureLayersSync`
while holding the WindowManager lock; the ActivityManager lock then blocked
other services. Restarting SurfaceFlinger did not restore the Wi-Fi framework
service in that boot. This repeat test is inconclusive for the TX fix and
separately exposes a graphics/system-server hang; it must not be counted as a
successful automatic-connect test. The private thread and service logs are in
`work/lya-wifi-private-build/v41-auto-*`.

The automatic initialization service has an additional reporting limitation:
`host_rf_cali_init()` ignores the return value of `wlan_pm_open()` and merely
logs a calibration-completion timeout. `host_module_init()` can consequently
report success, and the helper can find `wlan0`, even when calibration failed.
This was observed in the V33 native log: `wlan_pm_open::cali fail!` precedes
`hi110x_host_main_init finish!`. Therefore neither the sysfs `running` state,
the interface's existence, nor the service exit code alone proves a usable
radio. V41's separate `wlan_pm_open SUCC` log is stronger evidence for that
boot, but does not address the erroneous failure reporting. Propagating the
error needs to account for the driver's calibration waiters and initialized
WAL/HMAC resources; a premature return without their cleanup is unsafe.

The staged post-V41 source now records the initial `wlan_pm_open()` result
and completion timeout and reflects a failure in the existing one-shot sysfs
status read by the Android service. It deliberately leaves the existing
calibration control flow, waiter wakeup, and resource ownership unchanged;
it does not retry or clean up a failed initialization. The affected Kbuild
target compiled successfully with 24 jobs. This reporting correction was
subsequently packaged as V42 and tested on the phone. The successful
initialization path reported `running` after `wlan_pm_open SUCC`; the failure
and timeout paths have not been exercised on hardware. This change does not
resolve the separate intermittent PCIe failure.

In V42, automatic initialization completed, Android associated with the user's
network and obtained DHCP. Android initially marked the network validated, but
a later two-packet external ping got no response and kernel taint became 512.
At 244 seconds into this boot the host's shared-memory BAR read returned all
ones even though PCI configuration reads and link-status checks still worked.
At nearly the same instant another driver path reported a TX completion count
mismatch; concurrent logging does not establish which happened first. The
driver marked the link down and issued its existing warning. This is a second
observed PCIe failure after
the V41 TX-control translation, so that translation is not sufficient to fix
the underlying problem. The precise sequence causing the inaccessible BAR is
still unknown. Logs are retained privately in `v42-android-{dmesg,log}.txt`.
The reference kernel was restored and its full readback verified before the
Android handoff. A mistakenly staged different reference image was rejected by
the hash gate before any write, then replaced with the hash-matching artifact.

For the next combined hardware test, the existing best-effort PCIe snapshot
also reads the endpoint and root PCIe device status and, when present, AER
uncorrectable status, correctable status and severity. The snapshot does not
clear error bits; baseline bits must be compared with failure-time bits. The
kernel currently has `CONFIG_PCIEAER` disabled, so capability presence and
actual register values are not assumed. V43 successfully read both AER
capabilities at offset 0x100: the endpoint and root uncorrectable and
correctable status registers were zero at initialization. Device Status was
0x0000 at the endpoint and 0x0010 at the root already at that baseline; this
pre-existing root status must not be attributed to a later failure.

V43 did not produce a comparable failure snapshot. The system server aborted
twice when its render thread could not create an EGL context
(`EGL_NOT_INITIALIZED`); the restarted Wi-Fi service rejected shell commands
because its own boot was incomplete. Kernel taint remained zero and the test
did not establish WLAN association. This is an inconclusive graphics/system
startup interruption, not evidence that the PCIe issue is fixed. Logs are
private in `work/lya-wifi-private-build/v43-android-*`.

The V43 log also records enforcing SELinux denials of `system_server` reading
the GPU and display sysfs uevent files immediately before the EGL failure.
Mesa/libdrm uses these files for DRM-device discovery, and the existing Mali
policy allowed other renderer domains but omitted `system_server`. The
maintained policy now grants that domain the same read access to those two
specifically labelled files. This is a source-backed candidate for the graphics
startup failure, not yet proof of its cause or a device-tested correction.
The policy build and neverallow checks succeeded. A private derivative of the
tested Wi-Fi vendor image now contains the updated vendor CIL and precompiled
policy; system-policy fingerprints, file contents, modes, SELinux labels and
the ext4 filesystem were checked. Its matching handoff initramfs and mount
checks were regenerated, with only the supervisor executable changed in the
archive.

V44 booted with that policy and its matching checked vendor image. Android's
Wi-Fi service became ready, associated and obtained DHCP; the saved log has no
matching system-server sysfs-uevent denial or `EGL_NOT_INITIALIZED` abort.
This is a successful focused boot, not proof that all graphics startup races
are solved. The PCIe all-ones failure nevertheless recurred and an external
ping failed. At both initialization and failure the endpoint and root AER
correctable and uncorrectable status were zero; endpoint Device Status was 0,
and root Device Status remained at its baseline 0x10. Thus no newly latched
AER or Device Status bit explains this particular failure. Logs are private in
`work/lya-wifi-private-build/v44-android-{dmesg,log}.txt`. Reference kernel
and ramdisk were restored and verified before Android handoff.

The newer host's default PCIe memory transfer uses volatile 64-bit operations
where possible; the older host's default uses kernel `memcpy`. V44 has an
existing selectable 32-bit transfer mode (`g_pcie_memcopy_type=3`). A focused
comparison attempted to select it before initialization, but Huawei's board
initialization reset the parameter to zero. After association and two
successful external pings in default mode, mode 3 was selected and read back.
In mode 3 one of three external pings succeeded, an HTTPS HEAD request returned
HTTP 200, two router pings succeeded with 0.8–1.5 s latency, and one of two
further external pings succeeded. Kernel taint remained zero and no PCIe BAR
failure was captured in that short interval. This mixed-mode, short and lossy
sample neither demonstrates a PCIe fix nor establishes that 32-bit transfers
are suitable from initial power-on. Private evidence is in
`work/lya-wifi-private-build/v44-32bit-android-{dmesg,log}.txt`.

V45 changes the diagnostic board initialization to preserve an explicitly
selected mode 2 or 3; normal modes 0 and 1 retain Huawei's CCI selection.
The kernel compiled and V45 confirmed mode 3 was retained before calibration
and afterwards. WLAN associated and obtained DHCP, but the PCIe shared-memory
read again returned all ones and the driver marked the link down; the short
router check lost one of two packets and the external ping got no response.
AER status again did not change from baseline. Thus selecting 32-bit transfer
operations from initial power-on is insufficient to prevent this failure.
The private logs are `work/lya-wifi-private-build/v45-android-{dmesg,log}.txt`.
The checked reference kernel was restored before Android handoff.

In V45 the TX-completion handler reported a count of 2147483647 immediately
before the other thread's BAR-failure snapshot. The handler derives this value
by shifting a 32-bit FIFO count right by one, so this count is consistent with
an all-ones read from the endpoint's PCIe-control aperture as well as the
all-ones shared-memory read seen separately. These paths execute concurrently,
so their exact causal order remains unknown. Unlike the guarded ring-index
reads, the vendor FIFO reader currently shifts the value before checking it;
rejecting partial two-channel FIFO reads requires care because the first
channel may already have been consumed. No recovery change is claimed yet.

An ARM64 compiler comparison of the old and newer source layouts checked 26
sizes and offsets covering the shared ring descriptors, DMA buffer items,
ring-resource block and shared-memory header. They match with
`PCIE_DEVICE_STAT` enabled and `PCIE_EDMA_ORI` disabled, as in the current
host build; the older source's platform defconfig also enables DEVICE_STAT. The
reproducible check is `scripts/audit_ack_wifi_pcie_abi.py`; it does not verify
every protocol field or prove that firmware and host agree at runtime.

The older HI1103 host has an additional `pcie_rc_bar_bypass` branch for PCIe
revision 2, enabled by default, which is absent from the newer host. A signed,
read-only reference-kernel module read the working root-port config dwords
0x10–0x2c as `0000000c 00000000 00000000 00000000 00000000 00000000
00000000 00000000`; the endpoint is revision 2. Reference Android remained
booted with wlan0 up after unloading the module. ACK's PCI enumeration log
instead reports a root BAR assigned at 0xf5000000 and a bridge memory window
at 0xf6000000; the actual ACK config values still need device readback.
Because offsets 0x18 onward are standard bridge configuration registers in
ACK, copying all of Huawei's writes without that comparison could break bus
and memory routing. The ACK diagnostic snapshot now includes a read-only
comparison of these dwords and compiled successfully; it is not yet tested on
the phone. The V46 kernel containing this readback has been packaged with the
previously checked handoff and vendor image. In its first device boot the
WLAN one-shot initialization reported `boot failed ret=30801` before any
root-config snapshot appeared; no WLAN connection or ACK config comparison
was obtained. The kernel and Android logs were saved after a delayed reconnect,
by which time the early initialization messages had rolled out of the ring
buffer, so the cause of that failure cannot be reconstructed from them. The
reference kernel had already been restored and verified before the handoff.
This difference remains a lead, not an established cause of link loss.

A repeat V46 boot captured the early initialization before log rollover. The
ACK root-port config dwords 0x10–0x2c were `f5000000 00000000 00ff0100
000000f0 f680f600 0000fff0 00000000 00000000`, confirming both a different
BAR0 readback and live bridge bus/window fields compared with the reference.
The values also differ in the BAR attribute bits, so the two layouts must not
be assumed identical. No root configuration was changed in this test.
Both the archived 4.9 and ACK 6.18 DesignWare host setup sources initially
write BAR0 as 0x4 and later write zero; the runtime difference therefore cannot
be attributed solely to that common setup sequence. Further investigation must
account for enumeration, BAR masks and the different bridge layouts before
testing a targeted write.

The reference sysfs PCI resources still list root BAR0 at
`0xf5000000–0xf5ffffff`, despite its zero address readback, and identify the
root as PCI class 060400. An opt-in V47 comparison therefore clears only ACK's
root BAR0 after checking the bridge header, assigned range, 32-bit memory BAR
and initial config value; it leaves the type-1 bus/window registers untouched.
The parameter defaults off and the code restores the original value on a
failed write/readback. This is a diagnostic experiment, not a completed fix.
The built kernel and image are private in `work/lya-wifi-private-build`.

In one V47 boot with `lya_pcie_host.root_bar_bypass=Y`, root BAR0 read back
as zero and the recorded bus and memory-window registers remained unchanged.
WLAN calibration completed; Android associated and obtained DHCP. An initial
three-packet router ping received no replies. Later, two router pings succeeded
at about 1.1 ms; one of two external IP pings succeeded, and an HTTPS request
timed out resolving DNS. No invalid D2H ring or BAR-failure message appeared
in the captured log, and kernel taint was zero. The initial failed test and
later mixed results do not prove that the BAR change fixes PCIe or provides
reliable connectivity. Private logs are `v47-init-dmesg.txt`,
`v47-network.txt`, `v47-network-dmesg.txt`, `v47-network-retry.txt` and
`v47-network-retry-dmesg.txt` under `work/lya-wifi-private-build/`.

Review of that V47 log found two firmware-originated link-loss events followed
by disassociation and reconnection, preceded by vendor roaming scans. In both
the old and new host sources event reason 0 is `DMAC_DISASOC_MISC_LINKLOSS`.
This is evidence of reported WLAN link loss, not proof of which radio, scan or
firmware condition caused it. The same boot also repeatedly aborted Android's
Bluetooth process because its HCI HAL was missing; an effect on Wi-Fi has not
been established.

V48 repeated the opt-in root BAR test. Calibration and association succeeded,
but the shared-memory BAR became inaccessible and the host reported linkdown
with root BAR0 still zero. The kernel then recorded warnings and taint 512.
Thus clearing BAR0 alone is insufficient. A separate opt-in no-roaming
diagnostic in this image was placed in a customization function whose expected
confirmation was absent from the captured boot, so that comparison is invalid.
It has been moved to the actual `hmac_roam_init` assignment and a new kernel
compiled; its runtime effect has not yet been observed. V48 logs are private
at `work/lya-wifi-private-build/v48-{init,connect}-dmesg.txt`.

V49 booted the revised switch with both diagnostic parameters selected and
confirmed the root BAR write. WLAN calibration failed before an interface
could be initialized: the D2H ring again returned an all-ones write index and
the one-shot initializer returned generic `OAL_FAIL`. Consequently the
roaming-init confirmation did not occur, and this run cannot assess roaming.
It independently confirms that the root BAR change does not prevent the early
PCIe failure. The early log is private at
`work/lya-wifi-private-build/v49-init-dmesg.txt`; the reference kernel was
restored and verified before Android handoff.

V50 adds read-only status snapshots for the existing host-owned PMCTRL NoC
idle register and MMC1 PCIe clock-gate status. In the focused test root BAR
bypass was off and the revised diagnostic no-roaming switch was on. Calibration
succeeded, `hmac_roam_init` logged `enabled=0`, and Android reported association
and a DHCP address. Shortly after interface initialization the PCIe BAR failed
and the kernel was tainted by the existing warning. At initialization and at
the failure snapshot NoC status was `0x00000004` (PCIe idle bit 0 clear) and
MMC1 clock status was `0x0000015e` (the three PCIe gate bits 1–3 set). These
observations rule out a change in those specific status bits in this sample;
they do not establish the state of every clock, power domain or endpoint.
The initially disabled host-roaming setting did not prevent this PCIe failure;
the sample does not establish whether another component later changed roaming.
Private logs are `work/lya-wifi-private-build/v50-{init,connect,after-connect}-dmesg.txt`.

V51 added 16 read-only samples of the same shared-memory word, 10 microseconds
apart, after the first all-ones sample and before the existing teardown. Android
associated, and a short router ping received one of two replies. At the failure,
all 16 follow-up reads were valid (`0x2002c5c0` for the first); the original
code nevertheless marked the link down and tainted the kernel. This shows the
shared-memory failure was transient in this occurrence, not that the separate
ring/FIFO reads or the whole PCIe path were valid throughout. The test retained
the original teardown and logs are private at
`work/lya-wifi-private-build/v51-{init,network}-dmesg.txt` and `v51-network.txt`.

Source review found three additional ring-position readers that could cache an
all-ones value if their separate link check succeeded. The staging transformation
now returns `-EAGAIN` instead, retaining the previous ring positions; the H2D
message sender also stops if its free-space refresh fails. The transformed
sources and kernel build passed, but this change has not been tested on device.
Do not simply ignore an all-ones link check: the EDMA interrupt and FIFO readers
also need error handling, including partially consumed FIFO data, before a
retry can safely keep the link up.

V53 adds opt-in `retry_transient`, default off: only for PCI ID `19e5:1103`,
the first all-ones shared-memory sample is tolerated if all 16 subsequent
10-microsecond-spaced reads are valid and identical. Ring pointer readers
reject all-ones without updating their cached positions, an unreadable D2H
message is not consumed, and invalid EDMA FIFO counts or address halves now
propagate to the existing interrupt failure/recovery path, including the case
where a previous channel may already have been consumed. An all-ones interrupt
or FIFO status is never reused even if a separate link check recovers. These
guards do not prove that all other PCIe reads or writes are reliable.

In one V53 Android boot with `retry_transient=Y`, WLAN associated and obtained
DHCP. Three of three router pings, two of two Internet IP pings and an HTTPS
HEAD request succeeded. The new link check logged two recovered transient
shared-memory reads; taint remained zero. After explicitly toggling Wi-Fi off
and on, Android reconnected, two of two router pings and a further HTTPS HEAD
request succeeded, and taint was zero. The logged linkdown between tests was
the expected explicit WLAN power-off sequence, confirmed by surrounding log
messages. No invalid EDMA FIFO diagnostic was seen during this short sample.
This is encouraging evidence for the opt-in workaround, not proof of reliable
normal boots, radio quality, correct full DMA behavior, persistent installation
or restored Wi-Fi power management. Private evidence is in
`work/lya-wifi-private-build/v53-{init,network,reconnect}-dmesg.txt` and the
corresponding `v53-{network,reconnect}.txt`. The reference kernel was restored
and read back before the Android handoff.

V54 enables that retry by default, still restricted to the `19e5:1103` PCI
device. If a D2H message word itself reads all ones, the host now retries that
word briefly before refusing to consume it; it never advances the message
position on a persistently unreadable value. The source transformations and
kernel compiled successfully. In a fresh V54 Android diagnostic boot, without
setting the retry parameter, the HI1103 initialized, associated and obtained
DHCP. Three of three router pings, two of two Internet IP pings and HTTPS HEAD
returned successfully. After toggling Wi-Fi off and on, it reconnected, two of
two router pings and another HTTPS HEAD succeeded. Several transient link checks
recovered and taint remained zero; no invalid FIFO or kernel warning was seen
in the captured log. This is a second focused device boot and evidence for the
default diagnostic behavior, not a persistent product installation or proof of
complete DMA recovery and sleep/wake support. Private evidence is in
`work/lya-wifi-private-build/v54-{init,network,reconnect}-dmesg.txt` and the
corresponding `v54-{network,reconnect}.txt`.

V55 adds independent diagnostic `host_pm` and `station_pm` switches, both
defaulting off, while retaining the HI1103 transient-read retry. With only
`host_pm=Y` set before Android handoff, the vendor transport power manager
enabled successfully; logs show several sleep commands, host-wakeup GPIO
transitions and acknowledged wakeups. The phone associated, three router
pings and an HTTPS HEAD succeeded, and taint was zero at that sample. Shortly
afterwards the shared-memory retry returned 15 valid matching samples out of
16; the conservative all-16 policy therefore marked the PCIe link down and
the existing error dump raised warnings. A subsequent station-power-save
request showed `iw` reporting power save on, but network traffic failed with
the link already down; it does not establish functioning station power save
or the cause of the preceding link failure. Neither power-saving option is
enabled by default. Evidence is private in `v55-{init,network,station-pm}-dmesg.txt`
and `v55-{network,station-pm}.txt` under `work/lya-wifi-private-build/`.

V56 changes the HI1103 shared-memory retry criterion from all 16 samples
matching to eight consecutive valid identical samples, with a maximum of 24
reads spaced 10 microseconds apart. An invalid or changed value resets the
streak. The pure state-update helper was checked for invalid and changed
samples, and the kernel built. In one Android diagnostic boot with `host_pm=Y`
and station power saving initially disabled, the firmware reported multiple
sleep requests and acknowledged wakeups. WLAN connected, three router pings,
two Internet IP pings and HTTPS HEAD succeeded. Three link checks recovered
after eight stable reads; taint remained zero. A firmware-reported radio link
loss then disconnected WLAN without a logged PCIe linkdown; the station
power-save request made while it was disconnected did not yield traffic.
Android subsequently reconnected, and with `station_pm=Y` and `iw` reporting
power save on, three router pings and HTTPS HEAD succeeded; taint was zero.
This short single-boot sample does not establish that either sleep mode is
reliable, that station power-save hardware actually entered its low-power
state, or that the radio link-loss cause is resolved. Both PM switches remain
off by default. Private logs are `work/lya-wifi-private-build/v56-{init,network,station-pm,station-retry}-dmesg.txt`
and the corresponding network and station text files.

The reference Android selected the 5180 MHz access point for the requested
network, while V56 initially connected at 2437 MHz. Both access points were
visible to a targeted scan, but both scan results incorrectly reported
`+2 dBm`. The archived EMUI 9 HI1103 default build uses a packed 15-byte
scan-result trailer; the newer host's M2S structure is 19 bytes. V57 logged
RSSI candidates at both offsets and showed plausible legacy values such as
`-82` and `-73`, while the newer offset read unrelated data. This supports
the legacy-format interpretation for the installed firmware.

V58 decodes the 15-byte HI1103 trailer into the current host structure and
uses the correct trailer length in scan, 11r and 11ax frame parsing. A host
field-mapping check and kernel build succeeded. On the device the requested
network's scan results changed from the implausible +2 dBm to approximately
`-68 dBm` at 2437 MHz and `-59 dBm` at 5180 MHz. Android connected on 2.4 GHz,
with three router pings and HTTPS HEAD successful. A separately selected 5180
MHz BSSID then connected as 802.11ac; three router pings and HTTPS HEAD also
succeeded, with taint zero. Selection of the 5 GHz BSSID was explicit, so this
does not demonstrate automatic band preference. The sample does not establish
long-term RF stability or completion of other firmware ABI mappings. Private
evidence is in `work/lya-wifi-private-build/v57-scan-dmesg.txt` and
`work/lya-wifi-private-build/v58-{network,5g-scan,5g-connect}*`.

V59 additionally validates the original scan event's reported length against
the actual netbuf and a minimum frame-plus-trailer length before the optional
multi-BSSID parser runs. The 15-byte decoder now requires the M2S build layout
at compile time. The kernel built, and one Android diagnostic boot found the
requested network with a plausible `-70 dBm` scan result, associated, passed
two router pings and HTTPS HEAD, and retained taint zero. This checks normal
scan acceptance, not fault injection of malformed firmware frames. Private
evidence is in `work/lya-wifi-private-build/v59-{init,network}-dmesg.txt` and
`v59-network.txt`.

The staged vendor tree was checked against a fresh regeneration from the
hash-pinned Huawei archive and project transformations. Two staged files
initially differed: the used EDMA file lacked three forward declarations, and
an alternative Kunpeng board file had different no-bus guards. The target
build selects `board_hi1103.o`, not the Kunpeng board. After aligning both
files with the generator, all 565 copied vendor files matched and the kernel
rebuilt with 24 jobs. The regenerated EDMA object and raw Image have different
hashes from V59, so source equivalence and the V59 device test must not be
misrepresented as a test of the new image.

`python3 scripts/audit_ack_wifi_staging.py` repeats the clean regeneration in
a temporary directory and compares the staged sources while holding the build
lock. After a successful private Image build,
`python3 scripts/package_ack_wifi_image.py <new-label>` checks staging,
configuration, expected symbols, private calibration input and the Android
image wrapper before creating a mode-0600 image and manifest under the private
build directory. It refuses to overwrite existing artifacts. Packaging the
same current Image twice produced the same image hash; this is not a claim
that separate kernel compilations are bit-for-bit reproducible. Input hashes
in the manifest are observed at packaging time, not proof of the inputs used
when the kernel was compiled. The resulting `v60-repro` image was then
flashed and read back on the phone. In a single diagnostic Android boot both
platform and WLAN initialization reported `running`, the requested network
connected, three router pings and two Internet IP pings succeeded, and an
HTTPS HEAD returned 200. Kernel taint remained zero. Several transient PCIe
link checks recovered; their underlying cause is still not established. This
short test does not establish power-management reliability or persistent
product integration. Private evidence is in
`work/lya-wifi-private-build/v60-network.txt` and `v60-network-dmesg.txt`.

The maintained `lineage_lya_ack_mali_wifi_gapps` product now declares the
private firmware and HAL integration directly rather than relying on a temporary
edit to the Mali product. It fails product configuration when either staged
private input is missing. A product-configuration check selected `lya_ack`,
the Mali vendor partition configuration, the WLAN service, supplicant, helper,
init file and board firmware. This is configuration evidence only: the new
product has not been built or booted. It still uses the diagnostic `su` init
service, embedded per-device NVE data and volatile diagnostic Android data;
it is not a persistent or release-ready installation. Stage the private inputs
with `stage_ack_wifi_vendor_firmware.py` and `stage_ack_wifi_hal_bridge.py`,
then stage maintained device files with `bash scripts/stage_device.sh` before
building this product. Existing staged inputs should be verified rather than
overwritten; the staging scripts intentionally refuse to replace them.
The vendor-only build command is
`bash scripts/build_ack_wifi_product_vendorimage.sh`; it uses 24 jobs by
default and the shared `work/android/out/gapps` output tree, and does not
flash the phone. A vendor image built for this distinct product must be
checked for compatibility with its matching system image before booting it;
the earlier diagnostic product's successful boot does not establish that.

The same boot failed before association: after the calibration command was
sent, the D2H message ring returned an all-ones write index, and calibration
timed out on both attempts. The one-shot initializer returned 30801, which is
the vendor enum's generic `OAL_FAIL`, not a radar-specific error. This links
the previously unexplained V46 initialization failure to an observed PCIe
read failure, but does not establish its underlying cause. The early and
initialization logs are private at `work/lya-wifi-private-build/v46-retry-early-dmesg.txt`
and `work/lya-wifi-private-build/v46-retry-init-dmesg.txt`. The reference
kernel was restored and read back before the Android handoff.

The older firmware's receive-control byte 2 also differs from the newer host:
the old layout contains a two-bit TID where the new layout has a one-bit TID
and a NAN flag. The newer host's extended `rx_tid` belongs to fields described
by Huawei as HI1106-only. This is a potential ABI mismatch, not yet evidence
that the HI1103 receive path uses those fields: establish its runtime dispatch
before changing received metadata or attributing the PCIe failures to it.
The normal `RX_DATA` handler calls `hmac_ba_filter_serv()`, which extracts
the TID from the 802.11 header for aggregation, rather than from the HI1106
extended `rx_tid` field. That narrows the suspected impact for ordinary
traffic; the separate WOW and host-ring paths need their own analysis.

In the no-Bluetooth v2 Android boot, setup completed but the associated
2.4 GHz station reported -103 dBm, 52,753 retries and 2,462 failures against
10,020 transmitted packets at one snapshot. The most recent cached scan for
the same BSSID reported -75 dBm, with an age of roughly 22 seconds; scan and
station observations have different sampling and are not simultaneous.
The firmware response's `c_signal` remains byte 1 in both archived EMUI 9
HI1103 and HarmonyOS 4 host layouts, and the early packet/retry counter fields
also retain their order. The current host copies that byte directly into
cfg80211's station signal; thus the previously fixed scan trailer offset does
not explain the station value by itself. Both `lya_pcie_host` host/station PM
switches read N in this boot, despite cfg80211 reporting power save on. That
report alone does not prove the firmware was asked to enable station PM,
because the compatibility path gates that request. The cause of poor link
quality and high RTT is still unproven; do not replace the station value with
the stronger scan estimate. A targeted 5 GHz connection request did not switch
the existing association during the observed interval.

A subsequent explicit framework scan in the same v2 setup boot returned no
scan results. The connected station still reported -103 dBm and, at a later
snapshot, 98,435 retries and 3,895 failures against 15,126 transmitted packets.
A 5 GHz BSSID request returned success from the command process but the device
remained on the 2.4 GHz BSSID, so it cannot be counted as a successful band
switch. During a subsequent `cmd wifi set-wifi-enabled disabled` / enable
comparison, the ADB command ended with transport exit 255 and the phone returned
to reference Android. Both recovery hashes and reference boot were verified;
the available reference pstore console does not establish the restart reason.
Do not attribute the return to the Wi-Fi toggle or claim the toggle completed.

A further source comparison found a distinct RF customization wire-layout
mismatch in `WLAN_CFGID_SET_CUS_RF`: the archived EMUI 9 HI1103 host's FEM
entry is 12 bytes, whereas the newer HarmonyOS host adds FEM fields and padding;
the newer top-level structure also inserts RSSI-amend arrays before later
fields. Sending the newer structure unchanged therefore shifts the legacy
firmware's expected FEM, delta, capability, CCA and RF-register fields. The
maintained port now constructs the 348-byte old-layout payload explicitly,
copying common fields by name and omitting fields absent from that ABI. The
layout assumptions have compile-time offset/size assertions, and a focused
host mapping test passes. The unified ACK kernel built with 24 jobs and the
staging audit matched 567 files. Image `kernel-wifi-full-legacy-rf-v1.img` has
SHA-256 `0d546a2014c2cea742c23d22bb22f93f29258920764833b751956c446ae58c58`.
This is source-backed compatibility work; the exact installed firmware ABI and
its effect on WLAN signal, traffic and stability remain unverified on device.

### Legacy join-register event

The official newer host sends `dmac_ctx_join_req_set_reg_stru` directly to
firmware. The archived EMUI 9 HI1103 declaration ends after the four-byte rate
structure; the newer declaration reuses its reserved byte for HE/VHT flags and
appends multi-BSSID and other fields. The maintained port now serializes the
60-byte older layout for this event, zeroing the old reserved byte and mapping
the four channel bytes explicitly. A focused host check compares field order
with the old declaration and exercises the mapping; the ACK kernel build and
clean staging audit passed. The installed firmware's exact private ABI remains
unverified, and the length difference alone does not establish the cause of
authentication failures.

On boot `1b81ff7d-990f-4a7d-8f2c-39ad73910466`, the new kernel automatically
connected to the reference network on 2.4 GHz. One Internet ping succeeded,
and the short kernel-log capture contained no authentication failure. The same network has
also connected on older kernels, so one start cannot establish that the change
fixes intermittent no-ACK or that reconnect, 5 GHz or suspend work. The Android
country remained unresolved, with framework null and wiphy CN. See
`reports/ack-legacy-join-v1-device.json`.

Further comparison found that the newer join-rate array contains an OFDM index
0–7, whereas the EMUI 9 HI1103 event uses hardware rate codes: for 6, 9, 12,
18, 24, 36, 48 and 54 Mbps these are respectively 11, 15, 10, 14, 9, 13, 8 and
12. The legacy join serializer now maps these values and rejects invalid
indices. The newer host's HT/VHT capability check also compared its split
array index against the old combined-table index 8, which was unreachable;
it now recognizes the OFDM 24-Mbps entry in the split table. Source-table and
mapping host checks, clean staging and the 24-job kernel build passed.

On Android boot `71c88dbb-0085-48e0-adb8-56b5843e9ca9`, the phone connected
automatically to the reference network on 2.4 GHz and an Internet ping passed. Android's
framework and driver both reported DE without an override; the framework dump
recorded DE from scan-based inference, with no telephony or override country.
The reference network's 5180 MHz BSSID appeared in a fresh scan, but the targeted connection
attempt later reached channel 36 and still failed with repeated status 5251.
The saved network was recreated without a fixed BSSID; it remained disconnected
at the last observation after another 5-GHz attempt. Thus the legacy rate
correction is source-backed but did not resolve the observed 5-GHz error, and
the successful automatic country result is a single observation, not proof of
reliable detection. See `reports/ack-legacy-rate-v2-device.json`.

A subsequent source comparison traced authentication management frames through
`hmac_proc_tx_host_tx_adapt` and `hmac_hcc_tx_data` to the existing legacy TX
control-block serializer. The serializer therefore also applies to these frames;
an entirely bypassed TX translation is not an explanation for status 5251. The
old and new frame-type values and the first eleven control-block bytes have the
same declared layout. For 2.4/5 GHz, the old four-byte channel descriptor and
the newer descriptor's band field also have compatible positions when the newer
6-GHz and reserved bits are zero. These are source-level observations, not a
capture of what the radio transmitted. The reference Android has connected to the
same 5180-MHz AP at 240 Mbps, so the AP is reachable with the original stack;
the non-simultaneous comparison does not establish why ACK misses the ACK.

The V58 5-GHz success was a driver-initiated roam from an existing 2.4-GHz
connection, not a fresh initial join: the log records `ROAMING`, selects the
5-GHz candidate, and reports `wal_roam_comp_proc_sta` before the successful
traffic checks. The later `legacy-rate-v2` failure is an initial channel-36
join followed by status 5251. Both logged bandwidth value 1. Source tracing
shows that both paths call `hmac_sta_update_join_req_params` and send the
`JOIN_DTIM_TSF_REG` event, while the roam authentication path reuses the
existing user and explicitly sets `MAC_GET_CB_NETBUF_NUM` to 1. The ordinary
path does not set that bit, matching the archived EMUI 9 initial-auth path.
The boots used different kernel revisions and initial radio state, so this is
a diagnostic lead, not evidence that roaming fixes initial authentication or
that changing the buffer-count bit is correct.

In a later single boot of the same unified source with refreshed battery
calibration, direct 5-GHz association again failed with status 5251, while an
explicit 2.4-GHz connection succeeded. Requesting 5 GHz immediately afterward
disconnected the station but did not produce an observed roam or new channel-36
join during the captured interval, so it cannot compare the two paths. The
saved network was then updated without a fixed BSSID and reconnected at 2.4 GHz;
Android reported validated Internet and one Internet ping passed. Roaming mode
was restored to normal. This is a short diagnostic observation, not a 5-GHz
fix or proof of automatic fallback. See `reports/ack-roam-audit-v1-device.json`.

The host has an Intel wireless adapter which was down during inspection, while
its Internet route used wired Ethernet. A filtered monitor-mode capture of
authentication frames on channel 36 could distinguish an absent phone request
from an unanswered request or an AP response not processed by the driver. The
prepared `scripts/capture_ack_wifi_auth.sh` requires root, refuses an adapter
that is not down, verifies channel 36 (5180 MHz), and records adapter state. It
filters authentication, association and disconnect management frames by AP BSSID
and includes that AP's beacons as a reception control. It limits capture duration
and restores managed/down mode and the prior RF-kill state. Shell syntax and
packet-filter compilation pass. The user installed a scoped passwordless sudo
rule for this capture script. ACK control frames are not captured, so this
cannot itself prove whether a MAC ACK was received. Device evidence is below.

### Country-code source audit

The extracted HI1103 device INI contains `country_code=CN`, and the device
tree and Huawei customization code identify that file and key as the input.
The Huawei vendor country operation calls the DFS update before the general
regulatory update; its validator accepts two uppercase letters or `99`, but
rejects Android's world code `00`. The Huawei `99` rules are not equivalent to
ACK's built-in `00` world rules.

In addition, the Huawei host-to-firmware regulatory serializer maps DFS and
indoor/outdoor restrictions but has no mapping for Linux's `NO_IR` flag; its
documented firmware behavior bitmap has no passive-scan flag. Therefore simply
renaming the default domain to `00` would not establish that the firmware obeys
the world-domain restrictions. This is a source audit, not proof of private
firmware behavior. No regulatory rules or power limits were changed. The
reproducible checks and source hashes are in
`reports/ack-wifi-country-source-audit.json`.

The country update also had a separate failure-path defect: it updated the
cached country before validating it, and after a failed RF-parameter refresh
it restored the cached country but continued installing the new domain. The
ACK adaptation validates first and returns an error after a failed refresh.
A clean staging comparison and 24-job kernel build passed; the failure path has
not been injected on the device. The outer operation sends its DFS update
first, and RF refresh may partially change firmware state before failing, so
this does not make the entire operation transactional. It also does not add
world `00` support or a firmware representation for `NO_IR`.

The same path previously freed its synchronous WAL response without checking
the HMAC result. The staged adaptation now rejects a missing response and uses
`wal_check_and_release_msg_resp`, stopping before the cfg80211 update if the
handler reports an error. This checks the host-side response; it is not proof
that private firmware applied the country. The combined changes passed the
source ordering check, a clean staging audit and a 24-job unified kernel build.
The response-error branch has not been injected on the phone.

The cfg80211 adapter previously logged allocation, rule-validation and
`regulatory_set_wiphy_regd` submission errors but returned no status to the
normal station country update. The maintained adaptation now propagates these
errors through that path. A 24-job unified build and clean staging audit
passed. `scripts/test_ack_wifi_regdomain_submit.py` compiles the generated
helper with a stubbed cfg80211 call and exercises invalid rules, allocation
failure, rejected and accepted submission, and the bandwidth clipping. These
error branches have not been fault-injected on the phone. A
successful submission is asynchronous and is not itself proof that the new
domain was later applied. The separate self-study/hostapd caller still ignores
the helper's return value, and neither path is a transactional rollback.

### Signed user country updates

The earlier signed WLAN trials used the original supplicant and omitted the
Wi-Fi resource overlay. Both signed products now stage the HI1103
country-code fallback and use `LyaWifiVendorOverlay` for dynamic station
country changes, scan-based inference and software PNO. Android's
`WifiCustomization` policy permits these resources from the vendor partition.
The compact trials reuse the supplicant measured in the rooted country trial.
Both passed AVB and EXT4 checks, and the Wi-Fi overlay certificate matches
each signed system. VINTF checks used reference kernel `50d84aa5`.
Android still selects the country through its normal inputs. Verify the
framework and wiphy country, association and traffic on both bands, and
reassociation after suspend on each signed build.
[Rooted country trial](../reports/ack-country-integrated-v1-device.json) ·
[Vanilla trial](../work/ack-fingerprint/release-integration/vanilla-r18-wifi-country-test/verified-package.json) ·
[GApps trial](../work/ack-fingerprint/release-integration/gapps-r18-wifi-country-test/verified-package.json)

### Legacy passive scan policy

The newer Huawei cfg80211 adapter previously set every scan to active,
including requests with no SSIDs. The legacy HI1103 request used by this port
has one scan type for the entire request, so the maintained adapter now requests
passive mode when cfg80211 supplies no SSIDs or any channel has `NO_IR`.
Otherwise it keeps active mode. A mixed request is consequently all passive;
discovery of hidden SSIDs can be slower or fail in that scan. The decision
logic passed a targeted host check and the unified kernel compiled with the
clean source staging audit.

On boot `fdcd0b30-4979-4faa-a0e5-98bae4062d11`, scan results included the reference network.
The initial association encountered status 5251; a subsequent explicit
connection succeeded on 2.4 GHz and one Internet ping passed. An `iw` passive
scan on 2437 MHz returned successfully with a fresh result for the reference network. The host
mapping and scan result do not prove that the closed firmware sent no probe
frames; that would require independent radio capture. The country remained CN
in the earlier automatic-country trial and this scan change does not implement
world-domain regulatory handling. See `reports/ack-scan-policy-v1-device.json`.

### NVRAM power-customization ABI requires further review

The locally archived EMUI 9 HI1103 host sends `wlan_cust_nvram_params` directly
with `WLAN_CFGID_SET_CUS_NVRAM_PARAM` in the non-HI1151 branch of
`work/kernel/source/drivers/connectivity/hi11xx/hi1103/wifi/1103/wal/wal_linux_ioctl.c`.
Its packed layout in `common/customize/hisi_customize_wifi_hi110x.h` contains
one set of 5-GHz and 2.4-GHz FCC/CE limit arrays followed by the optional TAS
fields, high-band limit and 20-by-8 single-byte SAR table. The newer HarmonyOS 4
HI1103 sender also copies its packed structure directly, but
`wifi/customize/hisi_customize_wifi.h` inserts per-chain/per-band base-power
deltas before the FCC/CE data, uses two per-chain FCC/CE structures with their
own padding, and stores SAR separately from the transmitted `wlan_cust_nvram`
structure. Therefore the two source layouts are not byte-for-byte identical;
even if preceding array dimensions matched, the older firmware would see
different bytes beginning at the inserted deltas. This is a source-level ABI
finding, not proof of which firmware build is installed, which optional fields
it expects, or what effect the difference has on the observed no-ACK failure.

Do not construct a replacement by guessing regulatory limits or choosing one
chain arbitrarily. The newer source fills separate per-chain limits and SAR
values; first establish the matching legacy values and the actual sender and
feature configuration, including TAS/SAR handling, then verify a field-by-field
mapping and payload size before any device test. The reference Android has since
associated with the same 5180 MHz BSSID on which ACK reported no authentication
ACK; the non-simultaneous comparison is documented in
`reports/ack-persistent-setup-20261116.md`.

The two Huawei source tables contain the same 80 original FCC/CE and SAR key
names; the newer table adds separate `_c1` names. The old FCC/CE initializer and
the new channel-zero initializer use those same names and unpack the values in
the same order. Both provide all-ones fallback for these limit keys. Their SAR
initializers likewise consume the original names in the same level/band order;
the new one stores them in `auc_sar_ctrl_params_c0`. The maintained staging
generator now serializes a legacy-layout payload from those channel-zero values,
preserving the per-chain base powers, optional TAS fields, high-band limit and
the 20-by-8 original-key SAR table. It does not increase or invent a limit.

`scripts/test_ack_hi1103_legacy_nvram.py` compares the generated structure with
the archived old C declaration, including optional TAS, checks the original key
names and exercises channel-zero field mapping. Compile-time assertions pin the
expected dimensions and byte offsets; the clean staging audit and a 24-job
targeted Wi-Fi build passed. The unified image
`work/lya-wifi-private-build/kernel-wifi-full-legacy-nvram-v1.img` was built
(SHA-256 `77eef2b22c9d680f41eafc35ea2536b609f6e28c95ba6f99660460a015558112`).
The layout and key checks use source references, not the installed firmware's
private implementation; this image has not yet been tested on the phone and does
not establish a fix for connection failures or for system suspend.

Device follow-up: build ID `73a1317a5cc3a275e71ca6fc76a7158229107ce3`
booted the persistent Android profile with the reference kernel restored on
storage. At first start the saved network connected at 2437 MHz and two router
and two Internet IP pings succeeded. A 5-GHz request while still associated did
not switch the BSSID. After a Wi-Fi disable/enable cycle with a held partial
wake lock, 5-GHz authentication still failed with Huawei status 5251; a forced
2.4-GHz attempt then failed with status 5201 (authentication response timeout).
The original no-ACK issue is therefore not fixed by this layout correction.
The short initial successful connection cannot establish a causal improvement
or stability. Android remained responsive through the cycle, but holding the
wake lock is a temporary diagnostic workaround, not a suspend fix.
Private logs are `work/ack-wifi-legacy-nvram-v1/wifi-before.txt`,
`wifi-after-cycle-5g.txt`, and `wifi-after-2g-diagnostics.txt`.

### HI1103 calibration stream layout

The archived EMUI 9 default HI1103 build enables NEW_IQ, 1103_PILOT and
ONLINE_DPD. Its calibration stream length is `0x4a00`; the newer host uses
`0x4bb0` and appends an ADC calibration structure to each channel. That ADC
structure is 216 bytes, exactly half the difference between the two stream
lengths. The maintained staging generator now uses the older length and removes
the appended ADC field for this HI1103 port; it retains extra allocation space
for the host-side prefix. The former `en_need_close_fem_cali` byte is reserved
in the old structure and is no longer written on the HI1103 send path. With the
active ACK feature flags the compiler confirms the adjusted channel structure
is 9472 bytes and the omitted ADC structure 216 bytes. This is a source-backed
candidate, not proof of the private firmware's format.

The unified candidate `kernel-wifi-full-legacy-cali-v1.img` (SHA-256
`cb2be4a6b58cca3688253137aa3320df24c71409455b7d4a7c371a84ed716aa2`,
build ID `cd56cf0e7a490e50961b0530a352473bc7e5a0e7`) passed the staging audit
and 24-job build. On the phone the persistent Android boot initially connected
to the reference network on 2.4 GHz and two router and Internet IP pings succeeded. With a
partial wake lock held, WLAN was disabled and enabled; the subsequent forced
2.4-GHz association failed five times with status 5201 (auth response timeout).
The prior 5-GHz no-ACK status 5251 also occurred before the initial successful
2.4-GHz association. The change does not fix the observed reconnect failure.
Channel-one diagnostic `dog_tag` changed from the earlier candidate's nonzero
value to zero; the expected value and its significance are unverified. Private
logs: `work/ack-wifi-legacy-cali-v1/initial-dmesg.txt` SHA-256
`1699c506a80297f154dc5427b597f5e19ec9aa5a005d208249fc4dd4014baf21`;
`after-cycle.txt` SHA-256
`54d646616cd96639bcd502405c1e133b0933185a9eb17c3d3a291b0e0c66a538`.

### Refresh calibration on WLAN reopen

The Huawei host's `hwifi_custom_cali_ini_param()` normally clears the refresh
bit on some opens according to a configured interval; its factory self-calibration
control already supports disabling that interval. The maintained LYA port now
uses that existing setting to keep the configured refresh request on each open.
It neither replaces radio calibration values nor changes transmit limits.

The unified `refresh-cali-v1` kernel (image SHA-256
`f7a77a91c035ceeaff6a91928f3991321db48627f2bd9268f60ce5a76b9f06ca`,
build ID `e597528454a56f88aa79b5e7e2eeefad97434ebb`) passed the 24-job build
and staging audit. In one persistent Android boot it connected to the reference network on
2.4 GHz and answered two router and two Internet IP pings. With a partial wake
lock held, Wi-Fi was disabled and enabled; an explicit request to reconnect to
the previously connected BSSID succeeded, as did two further router and Internet
IP pings. The driver logged `priv_cali_data_up_down=0x67` for both first and
second opens, compared with `0x66` on the earlier second open. The network was
then requested again without a fixed BSSID and remained connected. This is a
promising short comparison, not proof of automatic reconnection, long-term
stability, 5-GHz operation, or a fix for suspend. Initial association attempts
also produced authentication timeouts before the eventual connection.
See `reports/ack-wifi-refresh-cali-v1-device.json` for private capture hashes.

### Correlated 5-GHz radio capture and automatic reconnection

Unified build `user-261117110302628649`, build ID
`6be2e9dc109094521505acc0cec1aef8ee4b762f`, passed the 24-job build and clean
572-file staging audit with fresh matching battery captures. In Android boot
`a3d5f351-7caf-436c-adc4-9d47a986d558`, one WLAN disable/enable cycle reconnected
automatically on 2437 MHz without an explicit connection request. IPv4 and
validated Internet returned; two router and two Internet IP pings passed. A
partial wake lock was held. This adds one automatic-reconnection observation;
it does not establish reliability or suspend support.

A 60-second channel-36 capture received 576 beacons from the selected 5180-MHz
AP and no other filtered management frames, with zero kernel capture drops.
During that interval, driver joins at uptime 223.986 and 226.598 seconds each
reported five authentication failures with status 5251. Phone wall time and
uptime were captured together to correlate the intervals. AP reception is
established; absence of captured phone authentication alone does not prove no
transmission or locate a transport/firmware fault. The network was saved again
without BSSID pinning and later returned to 2.4 GHz.

A reference-phone TX reception control remains unfinished: after returning,
root and both reference partition hashes matched, with battery 100% / 31 C,
but USB disappeared before boot completion or a controlled reconnect could be
observed. Neither ADB nor fastboot was then enumerated; physical status was
requested. The second radio file contains AP reception only and must not be
counted as a reference authentication comparison. Capture hashes and limitations
are in `reports/ack-wifi-goal-radio-v1-device.json`.

The next staged diagnostic records the serialized management TX control prefix,
frame-control bytes and raw HCC enqueue result before error masking. It logs no
frame body and never dereferences the skb after HCC takes ownership. Python
syntax and clean 572-file regeneration pass; this diagnostic has not yet been
kernel-built or booted. It does not change TX semantics or fix 5 GHz.

Management trace device follow-up: unified build ID
`9b7e2b51533d13af8ea72cbca7f0604677b4a974` records serialized authentication
frames (`fc=b000`, 61-byte skb, HCC reservation 55) and raw HCC enqueue success.
Direct 5-GHz authentication still fails with 5251. The coordinated radio capture
contains 869 AP beacons and no authentication; a separate reference reconnect
control captures successful authentication/association and passes router/Internet
pings. HCC enqueue success does not establish PCIe submission or firmware receipt.
Trace those remaining boundaries next. The first test stopped on an early
framework command error; the retry completed in the same boot with a partial
wake lock and restored the unpinned network. Evidence hashes are in
`reports/ack-wifi-mgmt-trace-v1-device.json`.

### PCIe management TX boundaries

Unified build `user-261117120120841518`, build ID
`1b89b73944fb8072ffdaec813e2d06f151172106`, passed the 24-job build and clean
573-file staging audit. The diagnostic reads management HCC metadata only while
CPU-owned, before DMA mapping and after unmapping; it logs no frame body.
At uptime 189.192051 an authentication frame was serialized, at 189.192102 its
70-byte HCC buffer was mapped, at 189.192108 its queue was published, and at
189.192199 the buffer was reclaimed. The same channel-36 attempt still produced
five status-5251 failures. HCC sequence remained zero; correlate VAP, length and
time instead. Reclamation also has cleanup callers and does not alone prove a
successful TX completion or radio transmission.

The simultaneous capture again has 869 AP beacons and no other filtered
management frames, with zero kernel drops. Automatic 2.4-GHz reconnection passed
router/Internet pings, with a partial wake lock. The unpinned network was restored.
The coordinator's readiness shell invocation was fixed before the successful
same-boot trial. Next inspect firmware channel/TX setup and the origin/wire layout
of TX/authentication status. Hashes: `reports/ack-wifi-pcie-trace-v1-device.json`.

### Authentication status origin

Both Huawei hosts use CFG-ID 2021 and a four-byte status structure (auth,
association, two reserved bytes). The host authentication timer starts with
response timeout 5201 and substitutes `5250 + cached_auth` when the cached byte
is nonzero. It is not a direct firmware-provided 16-bit 5251 status.

Unified build ID `735669beab6b8282e99b6b70e71d4d8a636efe19` passed the 24-job
build and 573-file source audit. Each of five channel-36 retries received a fresh
`len=4 raw=01000000` update before the host timer reported `cached_auth=1` and
5251. A merely stale cache does not explain those retries. The serialized join
was `channel=36 band=1 bw=1 idx=0 rate=0e000b00`; the OFDM hardware code is 6 Mbps.
The simultaneous capture has 869 AP beacons and no other filtered management
frames. Initial, automatic-reconnect and final snapshots were disconnected;
2.4-GHz attempts also encountered 5201. Earlier successful reconnects do not
establish reliability. The network was restored without BSSID pinning.

The callback now rejects short status payloads before reading them, and logs
only the four-byte status, join scalars/rates and timeout cache. Capture hashes
and remaining limits: `reports/ack-wifi-status-trace-v1-device.json`. Next compare
an effective 20-MHz join using the existing Huawei control with restored settings,
and inspect remaining channel/RF ABI assumptions. No fix is established.

### 20-MHz runtime control is not a completed join test

`wal_hipriv_sys_write` unconditionally replaces its last input byte with NUL;
commands to `/sys/hisys/hipriv` require a trailing newline. With correct input,
`wlan0 mode 11ac20` logs protocol 6 / band 1 / bandwidth 0. The automatic
channel-36 join had already serialized bandwidth 1 before that setter executed,
so its authentication failure cannot evaluate a 20-MHz join. Removing the saved
network first avoided that race, but produced no new join during observation;
the framework subsequently reported no scan results. No 20-MHz success or
failure is established. A future control must verify `bw=0` at the join boundary.

The mode was restored to `11ac80plusplus` (bandwidth 3 accepted), WLAN cycled,
and the original SSID recreated without a pinned BSSID. The partial wake lock
was released. Initial unterminated commands and a local capture-function error
are preserved as incomplete attempts, not functional evidence; later cleanup
completed. See `reports/ack-wifi-20mhz-control-v1-device.json` for capture hashes.

### Verified 20-MHz join comparison

The default-off `wifi_1105.lya_join20` diagnostic reduces only the private 5-GHz
join request's bandwidth fields before MIB/channel programming. The scan cache,
regulatory rules and RF power limits are untouched. Changing it requires WLAN
VAP recreation. Unified build ID `c50c22ec722a7f8417c1e9bfdcf8f8e9928a1627`
passed the 24-job build and clean 574-file staging audit with fresh matching
battery captures. The first preflight had aborted before build/flash; all guards
were checked before the successful retry.

On boot `adc9fbcd-3997-4eb8-8838-89aae038a3e5`, control logs reduced channel 36
from bw=1 to bw=0, and the serialized join confirmed band 1 / bw=0 /
rate `0e000b00`. Five 5251 authentication failures followed. The coordinated
capture has 868 AP beacons and no other filtered management frames, with zero
kernel drops. Thus 40 MHz alone does not explain the failure; channel/RF setup
and private calibration ABI remain candidates. 2.4 GHz also failed in this boot.

The control was switched off, WLAN recreated and the saved network restored
without BSSID pinning. A final check reports `lya_join20=N`, partial wake lock
`held=false`, and disconnected WLAN. Do not leave the diagnostic enabled as an
unproven fix. Hashes: `reports/ack-wifi-join20-v1-device.json`. Next audit remaining
dynamic calibration/customization layouts against the matching older host.

### Legacy dynamic-calibration serializer: 5-GHz association and reconnect

CFG-605 carries `mac_cus_dy_cali_param_stru` directly in both Huawei hosts. The
EMUI 9 declaration has five 5-GHz DPN rows; the newer host has seven, moving the
extreme points and RF ID. Without DPINIT, sizes are 264 versus 272 bytes; old
extreme/RF offsets are 252/262. No DPINIT definition was found in the compared
old tree; the new mapper explicitly rejects that optional variant rather than
fabricating inputs. It translates only the final HMAC-to-DMAC payload and keeps
the newer host structure unchanged. Ratios, PPA, 2-GHz DPN, the first five 5-GHz
rows, calculated extreme points and RF ID are preserved by name; padding is zero.
The old initializer itself writes seven rows into its five-row member and thus
overlaps extreme points. The mapper does not reproduce that overwrite.

`scripts/test_ack_hi1103_legacy_dyn_cali.py` compiles both original declarations,
compares all wire offsets and size, and checks field mapping, RF IDs, canaries
and unchanged input. The 24-job unified build and clean 575-file staging audit
pass. Build ID `ec486ad788d21b670b48c3be771f7b4f9df6e256`, boot
`7f13ab3b-2ea0-41f0-91c2-20a9725d06fc`, logs `host=272 wire=264` for both RF
chains. Android automatically joins 5180 MHz with DHCP and validated Internet;
one automatic WLAN off/on cycle and another explicit 5-GHz cycle also pass
router/Internet pings. The coordinated capture contains successful auth and
association exchanges. This is a promising candidate, not complete reliability.

A frequency-only 2437-MHz control with BSSID any still produces 5201. Its
channel-6 capture contains 283 AP beacons and 17 phone open-auth requests but no
AP auth response within the BSSID filter. The AP advertises WPA2-PSK.
The requests decode as algorithm 0 / sequence 1 at 1 Mbps. Compare the reference
2.4-GHz exchange before attributing the missing response to host, radio or AP.
The capture helper now accepts optional channel 6 or 36; the default remains 36.

The libc-free `scripts/ack_wpa_ctrl_request.c` provides a UID0-only AF_UNIX
control request to the existing Android wlan0 socket. Direct supplicant control
can desynchronize Android's L3 state; native COMPLETED was not counted as traffic
success. Framework WLAN recreation recovered validated 5-GHz Internet and 2/2
router/Internet pings. Frequency controls were cleared; the saved BSSID is null,
partial wake lock held=false, join20=N. Source/capture hashes and limits:
`reports/ack-wifi-legacy-dyn-cali-v1-device.json`.

### Reference 2.4-GHz control and MAC ACK comparison

The rooted reference stack connects to the same 2437-MHz AP with BSSID any,
receives successful auth/association responses and passes router/Internet pings.
Its control-socket reply initially hits an SELinux sendto denial. Global
setenforce/policy-load attempts fail; Enforcing remains active. The reference
build of `ack_wpa_ctrl_request.c` instead labels only its own socket as wpa_hisi,
which permits replies without global policy or process-domain changes.

A matching short ACK trial on the unchanged dynamic-calibration candidate again
starts with working 5-GHz Internet. All four captured 2.4-GHz auth requests have
valid independently computed CRC32, followed by MAC ACKs 472/475/473/480 us later.
The reference auth request is followed by an ACK at 472 us and successful auth.
One complete request, including FCS, is byte-identical between the two captures;
both use 1-Mbps CCK with long preamble. ACK still receives no auth response within
the expanded phone-address capture. ACK also fails a 2.4-GHz first join after
full WLAN off/on; its prior 5-GHz disassociation is captured with an ACK 79 us
later. These results do not identify the AP's reason for withholding auth or
prove a faulty RF payload. Avoid speculative calibration changes.

The optional phone-MAC capture argument enables control-frame reception and
phone management/data headers at snaplen 96. Ordinary AP management-only captures
retain snaplen 512. The temporary BSSID pin was removed; a delayed persistent
store update outlasted the initial guard. Final saved BSSID=null and validated
5-GHz Internet/pings were verified with the wake lock released and join20=N.
Later USB errors were descriptor-read timeouts/re-enumeration; the current log
is not proof of another fatal host controller crash. ACK's gadget uses VID 18d1.
Evidence: `reports/ack-wifi-reference-2g-compare-v1-device.json`.

### Independent PC hotspot

The user identifies the home AP as UniFi AP-AC-Pro and authorizes a PC hotspot.
NetworkManager supplies protected `LYA-ACK-Test-24` on channel 6 / 10.42.17.1/24,
using enp4s0 as uplink. The random PSK remains in private ignored state and
NetworkManager's secret store. ACK joins at 2437 MHz/11n and obtains 10.42.17.21.
The host FORWARD policy is DROP. The installed root-owned scoped helper adds
three tagged fixed-interface/subnet forwarding/NAT rules without changing the
policy. Its mock ownership, idempotence and failure-rollback checks pass.

On boot `5d81e4ec-5671-41eb-b2ee-2d14186589b2`, build
`5a92faaba73438cc3e2aa968dc8278c6d72d4632`, three connections, including two
automatic WLAN off/on reconnects, pass DHCP, Android Internet validation and
2/2 pings each to gateway, Internet IP and DNS name. Home-network autojoin was
temporarily disabled to isolate this test, then restored. Both saved networks
are verified AutoJoinEnabled=true and BSSID=null. With both eligible, Android
selects the validated 5-GHz home network after off/on; those cycles do not test
2.4-GHz reconnection. This demonstrates working 2.4-GHz traffic/reconnection
against an independent AP. A subsequent framework join from this working
2.4-GHz PC link to the UniFi AP succeeds with DHCP and 2/2
router/Internet pings. Repeated framework cross-band targets do not consistently
reach the requested band: one target-5180 observation remains on 2437, a later
5180 connection succeeds, and the final target-2437 observation remains on
5180 with working traffic. These observations do not prove every requested
authentication reached the air. The isolated framework tests below resolve
that selection ambiguity and verify reconnection on both UniFi bands.
See `reports/ack-host-hotspot-v1.json`.

### Framework reconnection and test isolation

On boot `5d81e4ec-5671-41eb-b2ee-2d14186589b2` with the CFG-605 candidate,
two WLAN off/on connections to each UniFi band pass actual BSSID/frequency,
DHCP, Android Internet validation and 2/2 router/Internet-IP/DNS pings.
The test saves a temporary BSSID selection before cycling WLAN and disables
autojoin of the stronger PC hotspot. Both saved networks are then verified
BSSID=null and autojoin=true; two normal unpinned off/on cycles select UniFi
5180 MHz and pass the same checks. The PC's independent unpinned 2437-MHz
reconnection evidence is retained above.

This corrects the earlier apparent framework cross-band failures: changing the
requested BSSID on an already connected SSID did not always trigger a join;
without isolation, off/on could instead choose the PC hotspot. Kernel events
and actual connected BSSID, rather than command return status, distinguish
these cases. Earlier direct-supplicant authentication failures remain real
historical observations with an unproven cause. The following first-boot test
closes the remaining Android cold-start check.
See `reports/ack-wifi-framework-reconnect-v1-device.json`.

### Unpinned 2.4-GHz first join after reboot

Boot `c74bd8af-ad88-46d0-acd7-7ae0f7395694`, build
`0a1e24a81c5e758c8929f46318ada66e943b6e9d`, starts with the PC AP at 2437 MHz;
the first recorded join is channel 6. Initial association and two off/on
reconnects pass DHCP and 2/2 gateway, Internet-IP and DNS pings. Home autojoin
was temporarily disabled and its persisted XML value checked before reboot;
both saved networks afterward have autojoin=true and BSSID=null. The earlier
attempt selected 5 GHz because persistence of the isolation was not verified;
it does not establish a 2.4-GHz failure.

The matched handoff contains the existing 2400-second watchdog, SHA-256
`e7cdc027fe3dcbda8aeeb98cc140518896ba985dd0cf9c1c478d9565e1c5c5a0`.
The launcher incorrectly described three minutes; its status now states the
actual 40-minute deadline from GPU gate arming, without changing the watchdog.
See `reports/ack-wifi-cold-2g-v1-device.json`.

### Acceptance scope

Android association, reconnection, DHCP and traffic exercise the same native
kernel driver and firmware. A separate standalone userspace trial is not an
additional WLAN acceptance gate without a specific open fault hypothesis.
The user questioned that extra scope; no native supervisor hook or native test
boot was added. Standalone-tool experiments are retained only under ignored
`work/`. The Android evidence above remains the basis for this milestone.

The final cleanup removes the phone's test network and the PC hotspot profile
and tagged forwarding rules, restoring the original disabled host Wi-Fi radio.
The phone's remaining home profile has autojoin=true and BSSID=null; Android
is validated on UniFi 5180 MHz with 2/2 router, Internet-IP and DNS pings.
An intermittent USB transport failure interrupted cleanup; one authorized fixed
xHCI reset restored access and cleanup completed. This is recorded separately
from Wi-Fi behavior. See `reports/ack-wifi-final-acceptance-v1-device.json`.
