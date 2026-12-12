# Android 17 setup attempt, 2026-11-16

The V60 Wi-Fi diagnostic kernel booted Android 17 with the previously tested
system and vendor images. The reference kernel and ramdisk were restored and
read back before the Android handoff. Diagnostic userdata is RAM-backed; neither
setup progress nor Wi-Fi configuration survives reboot. The return watchdog was
retained.

The device connected to the requested WLAN and Android reported a validated
Internet connection. Mobile-network setup and data transfer were skipped.
Setup reached the Google account flow, but its WebView area remained black and
its visible Skip button did not advance after repeated taps. The focused
activity was Google Play services `MinuteMaidActivity`, containing a
`CustomWebView`; the underlying reason for the blank content is unconfirmed.
A brief offline attempt returned a no-network error, and WLAN was re-enabled and
reconnected. `user_setup_complete` and `device_provisioned` both remained 0;
setup was not completed. A screenshot and focused activity dump are in
`work/lya-setup-current/`.

The setup initially refused to proceed due to a low-battery warning while the
reference Android immediately before the test reported 100% and USB power.
The diagnostic Android reported the battery as absent; to continue the UI test,
its battery service was temporarily overridden to level 100, charging, USB
powered. This is simulated framework state, not proof of real charging or
working battery telemetry. `uiautomator dump` aborted. A crash log also records
Bluetooth service aborting because its HCI backend is absent; causation for
the Google page was not established. Captured crash details are in
`work/lya-setup-current/setup-crashes.txt`.

Separately, the new `lineage_lya_ack_mali_wifi_gapps` vendor build failed in
Kati because `libwifi-hal-lya-reference-bridge` was defined both in
`device/huawei/lya/ack/wifi/hal` and `vendor/huawei/lya_wifi_hal_bridge`.
This failed build was not used for the boot. The first attempt to prepare the
boot used the older handoff script and correctly stopped at a policy hash
mismatch; the matching `policy-v44` preparation script passed instead.

Follow-up: this is an integration regression in the selected Wi-Fi test base,
not evidence that the battery driver was never developed. The live V60 boot
has a `coul-observer` device but an empty `/sys/class/power_supply`; its
handoff input manifest records `battery_power_supply_enabled: false` even
though the battery, temperature and charger observers are enabled. Therefore
Health has no published battery to read. The earlier V41 paired kernel and
vendor image did publish real data through Health and BatteryService (see
`ack-touch-battery.md`). The observations do not establish why the V60 base
omitted that consumer. The simulated BatteryService override must not be
mistaken for restored telemetry; a future Wi-Fi kernel needs the battery
power-supply consumer and its matching device-specific calibration inputs,
then a combined device check.
