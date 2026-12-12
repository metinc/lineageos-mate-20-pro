# Mate 20 Pro vibrator under Android 17

EMUI 9 binds `hisi-pmic-vibrator` on the HI6421v700 at SPMI SID 9 and
`rt5112` at I2C4 address `0x20`. The board sets a 1400 mV drive level and
selects the camera PMIC's shared 5 V boost. The captured EMUI 9 boot log shows
the RT5112 probe succeeding and the alternative FAN53880 probe failing.
The archived EMUI 12 tree disables both its PMIC vibrator and
TFA9874 sensor-hub vibrator nodes. That tree does not establish a replacement
actuator for the installed EMUI 9 firmware.

HarmonyOS 4's `linear_vibrator_enable` and `linear_vibrator_power_on_off`
retain the EMUI 9 sequence of boost enable, 2 ms settling, drive setup,
standby and RTP mode, then brake and status polling before removing boost.
Use the LYA voltage and fixed register layout from EMUI 9. Both RT5112 driver
revisions select the boost with register `0x08` bit 0. The ACK driver updates
only that bit and keeps the RT5112's other outputs intact.

- HarmonyOS 4 `drivers/input/misc/linear_vibrator.c` SHA-256
  `d945dd3f06547b9d17c74e60c70e5518d73231dacf1f5e7263ff180919b230d8`.
- HarmonyOS 4 and EMUI 9 `drivers/media/huawei/camera/pmic/rt5112.c` SHA-256
  `fa81cdfd10654fb148d1f39cc12bbe71c948755443345107dca107ebf17a73bc`
  and `78be355b11f54100f507300a454917af46b58187410f3aa13e5dea6ef55524ee`.
- EMUI 9 `drivers/input/misc/hisi_pmic_vibrator.c` SHA-256
  `dc99ae6aed56507de6d3f133bbb2a36f38985ce91f2e36a927ace3ba00ba888a`.
- EMUI 9 `drivers/i2c/busses/i2c-designware-core.c` SHA-256
  `af2925322f3e089537a4e8b60c72a7b47c9f854025a4c4dfa20184d9fff2851c`.
  Its secure I2C read takes the register value from x1.

The unified build enables the diagnostic driver with `LYA_PMIC_VIBRATOR=1`.
The driver exposes a root-owned `pulse_ms` control, rejects pulses beyond the
board's 10-second limit, and brakes on timeout, cancellation, suspend and
shutdown.

## Verified on the phone

On 2026-11-20, the unified ACK kernel
`00d924e8bc3354da5cfafb40d26692a47f9b9d84` booted Android 17 with the matched
MTP image set. The launcher verified both stock partition readbacks before
handoff. The secure I2C4 read returned the expected DesignWare ID in x1
with nonzero x0, and the RT5112 probe read revision `0x02`, voltage selector
`0x51` and boost disabled. This explains why treating x0 as an errno caused
the first trial to fail before probing the actuator.

After boot completion, the root control accepted 750, 750 and 1250 ms
pulses. The trace showed the 5 V boost turn on, the PMIC enter RTP mode,
the brake return the PMIC status to idle, and the boost turn off for each
pulse. The user felt all three pulses. Android's vibrator manager still
reported no vibrator because the test used the kernel control directly.

[Boot report](../reports/user-android17-261120153200162667.json) ·
[Pulse trace](../work/ack-vibrator-trial-v2/pulse.log)

## Signed user builds

Vanilla and GApps select the same AIDL `IVibrator/default` service under
the standard enforcing vibrator HAL domain. The signed handoff enables the
HI6421v700/RT5112 driver. The kernel exposes the existing pulse and brake
operations through Android's standard timed-output attribute. Ueventd
applies `system:system` ownership when the I2C controller finishes probing.
Timed pulses and cancellation use the board's 10-second limit. Android
schedules completion and substitutes its fallback waveforms for eligible
predefined haptics.

Verify timed vibration, cancellation, touch haptics and notification patterns
through Android's vibrator manager on both signed products. Check that the
motor stops during shutdown and that vibration works again after resume.
