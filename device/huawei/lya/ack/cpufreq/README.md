# Kirin 980 frequency-vote bring-up

This is a reference contract, not an enabled CPUfreq driver. Android ACK V45
has CPUs 0-7 online but `CONFIG_CPU_FREQ` and Linux thermal disabled.

The captured LYA reference FDT's `/cpus` nodes name three Huawei hardware-vote
channels: little CPUs 0-3, middle CPUs 4-5, big CPUs 6-7. The `hw_vote` node
maps 0xfff31000/0x1000 and identifies vote-src-1 registers 0x280, 0x260,
0x270 respectively. Each uses read mask 0xff and write mask 0xff0000. A
shared result register at 0x2dc has little mask 0xff00, middle 0xff000000,
big 0xff; the FDT ratio is 16. The HarmonyOS 4 source `hw_vote.c` converts
kHz by `freq_khz / 1000 / ratio` for a request and multiplies the selected
result field by `1000 * ratio` when reporting kHz. These are voting values,
not a separately measured physical frequency.

A read-only V45 Android snapshot returned 0x68286490 at 0xfff312dc and
0x0000ff64 / 0x0000ff68 / 0x0000ff90 at the three vote registers. Huawei's
calculation yields 1600 / 1664 / 2304 MHz from the result; no write was made.

The captured live reference tree has three distinct `operating-points-v2`
tables. Do not simply expose every value: their `opp-supported-hw` bits must
be resolved using the matching targetcpu version. In particular the big table
contains 2.7 GHz while the observed reference policy maximum was 2.6 GHz.
The frequency-vote driver also has other voters, which must be preserved with
the documented write masks; the meaning and operation of the independent
firmware/thermal voters on this ACK configuration have not been established.

Huawei's reference config enables CPU thermal and multiple HiSilicon thermal
providers. Its newer `drivers/thermal/hisi/tsens.c` reads sensor values via a
secure-monitor service and FDT-provided calibration. No equivalent SoC sensor
or thermal governor has yet been enabled or demonstrated under ACK. Battery
temperature is not a substitute for a CPU junction sensor. Before increasing
or dynamically changing votes, port the appropriate frequency/thermal
interfaces and establish policy limits and temperature protection from the
actual board. Preserve the existing eight-core/HS boot profile while doing so.

Sources: `work/touch-battery-reference/live.dtb`; HarmonyOS 4 selected source
under `work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/`,
particularly `drivers/cpufreq/hisi/lpcpu_cpufreq_dt.c`,
`drivers/hisi/hw_vote/hw_vote.c` and `drivers/thermal/hisi/tsens.c`.
See also `reports/kernel-ack-keymint-test-v45-device.json` and
`docs/ack-touch-battery.md` for the hardware test and its limits.

The reference `/tsens@0` exposes sensor IDs 0 (`cluster0`) and 1 (`cluster1`),
both using the standard sensor conversion: ADC code 109 maps to -40 C and
907 maps to 125 C. Huawei reads each ID with SMC function `0xc5009900`.
The reference driver returns zero on an out-of-range conversion; an ACK port
must instead propagate an error so a sensor failure cannot look like a cool
CPU. The newer source also provides a shutdown trip of 105 C; this alone does
not define a complete operating policy. The service's behavior under the
current boot firmware and its relationship to the three CPU frequency domains
still require investigation. Do not infer protection from a successful SMC.

The V46 experimental observer returned 40 C for both sensor IDs under ACK
while all CPUs and UFS HS were running. After returning to Huawei Android,
the zones named cluster0/cluster1 reported 57/64 C during boot and 50/53 C
later. These are different boots and loads, so they corroborate naming and
plausibility, not calibration accuracy or a functioning cooling policy.
The observer only reads on demand and has no thermal governor. See
`reports/kernel-ack-keymint-test-v46-device.json`.

The proposed `lya-cpu-vote.h` encodes only the frequency tables observed on
this reference phone, preserving the other hardware vote source using the
hardware write mask. `scripts/ack_cpu_vote_hardware.py` prepares an opt-in
API inside the existing PMCTRL owner, avoiding a second mapping of its already
claimed MMIO region. `lya-cpu-vote-clock.c` sketches three CCF clock providers
for the upstream CPUfreq/OPP framework. The initial clock and PMCTRL translation units were compiled separately; V47
later linked and exercised them with a custom thermal guard as described below.
That guard and its failure handling remain experimental.

V47 linked these providers with cpufreq-dt and schedutil, keeping all eight
CPUs and UFS HS G3. The real device showed three policies (0-3, 4-5, 6-7);
a short performance-governor trial produced hardware-vote results of
1792/1920/2592 MHz, before restoring schedutil. Android boot completed and
the setup interface was visible. The custom guard polls both sensors and
uses the lower reference OPPs when either sensor fails or reaches 75 C; it
releases below 70 C and invokes shutdown at the reference 105 C trip. The
75/70 C thresholds are a conservative prototype, not Huawei calibration.
A separate host test exercised the actual sampling and error paths. During
Android boot, readings reached 75 C and low voting values appeared; however,
V47 could leave hardware votes low after temperatures fell while CPUfreq
reported an older higher requested value. V48 prepares a fix restoring the
last valid requested OPP after the guard clears. Until that candidate is
physically evaluated, neither its restoration path nor full thermal safety
is proven. This guard does not implement Android thermal HAL integration or
prove voltage and frequency behavior under sustained load.

V48 records the latest successful requested OPP per domain, seeds it from
the nearest valid OPP at probe, and restores those requests when the guard
clears. The actual guard function passed host cases covering hot, hysteresis,
failed sensors, shutdown, vote errors, and restore targets. The device booted
Android 17 with all eight CPUs, UFS HS Gear3 and all three schedutil policies.
During ordinary Android startup a 75 C reading was followed by low result
votes and then higher votes after cooling; these sysfs and MMIO reads were
sequential rather than atomic. A single host-driven tap on “Display size &
text” produced a visibly changed screenshot after 1.944 seconds, including
command and screenshot overhead; this is not a controlled benchmark against
the user's earlier manual ten-second observation.

The thermal guard is a prototype, not Android's thermal HAL, and its 75/70 C
thresholds are conservative design choices. Sensor failures were mocked in
the host test rather than physically injected. Independent CPU clock-rate
measurement, repeated long-load tests, suspend/resume, UFS error recovery,
and persistent `/data` are outside this experiment. The Android test boots
from RAM-backed user data with a return watchdog; the reference kernel was
restored and verified before handoff. See
`reports/kernel-ack-keymint-test-v48-device.json`.
