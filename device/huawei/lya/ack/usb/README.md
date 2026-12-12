# Kirin980 USB dependency observation

These sources are copied into the pinned ACK tree by the device patch-series
manifest. `lya_usb` is a separate observation build; `lya_screen` remains the
hardware-proven early-boot target. Integration and known limitations are in
[the USB bring-up document](../../../../../docs/kernel-ack-usb.md).

- `hisi-spmi-secure.c` and its ABI header implement the normal SPMI callbacks
  through the measured firmware service. Writes are denied by default.
- `hi6421v700-usb-regulator.c` covers only LYA SID9/LDO23. The observation DT
  returns before regulator registration. See [the contract](secure-spmi-contract.txt)
  for future write ownership and synchronization requirements.
- `lya-usb-clocks.c` is a read-only state observer, not a clock/PHY provider.
  It requires the four exact DT windows described in `kirin980-lya-usb.dts`;
  the USB-MISC window is optional. No functional ownership is acquired.
- The two test scripts compile production C/helper code against mocks; they
  do not execute SMCs or touch device MMIO.

The observation target does not instantiate DWC3, alter USB power/clock/reset
state or provide ADB. Its diagnostic reads have run successfully on the phone;
see the USB
document for its pinned artifact and optical register evidence. The new
`lya_usb_power` target additionally compiles `lya-usb-voltage*` and
`lya-usb-active-abb*`. Their transaction tests cover voltage/mailbox rollback
and shared AP/LPM3 ownership. This separate target has no voltage consumer,
keeps the ABB node disabled and leaves secure-SPMI writes denied; its new
layout and active operations have not been tested on hardware.
