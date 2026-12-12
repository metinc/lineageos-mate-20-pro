#!/usr/bin/env python3
"""Read six known clock configuration/status registers; never supplies write data."""
from lya_local import NATIVE_SERIAL
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# These are the same read-safe PLL registers used by the USB clock driver and
# the documented SCTRL UFS mux/divider plus gate latch/status (not IRQ status).
REGISTERS = {
    'mux_div': (0xfff0a274, 0x13f),
    'gate_latch': (0xfff0a1b8, 1 << 14),
    'gate_status': (0xfff0a1bc, 1 << 14),
    'ppll0_ctrl0': (0xfff0a100, 0x03ffffff),
    'ppll0_ctrl1': (0xfff0a104, 0x05ffffff),
    'ppll0_status': (0xfff0a10c, 15),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    assert re.fullmatch(r'[a-z0-9-]+', args.label)
    out = ROOT / 'work/kernel-ack-6.18/ufs-port/live-clock-snapshot' / args.label
    assert not out.exists()
    trial = json.loads((ROOT / 'reports/kernel-ack-ufs-resources-dt-fix-device.json').read_text())
    expected_boot = trial['runtime_verifications'][-1]['boot_id']
    adb = ['adb', '-s', NATIVE_SERIAL, 'shell']

    def command(*args):
        r = subprocess.run([*adb, *args], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    assert command('cat', '/proc/sys/kernel/random/boot_id') == expected_boot
    out.mkdir(parents=True)
    samples = []
    for _ in range(2):
        row = {}
        for name, (address, mask) in REGISTERS.items():
            # No DATA argument: devmem performs a single aligned 32-bit read.
            value = command('/system/bin/toybox', 'devmem', hex(address), '4')
            assert re.fullmatch(r'0x[0-9a-fA-F]{8}', value), value
            row[name] = int(value, 16)
        samples.append(row)
    for name, (_, mask) in REGISTERS.items():
        assert (samples[0][name] & mask) == (samples[1][name] & mask), name + ' unstable'
    v = samples[0]
    c0, c1, status = v['ppll0_ctrl0'], v['ppll0_ctrl1'], v['ppll0_status']
    ref, fb, post1, post2 = (c0 >> 2) & 63, (c0 >> 8) & 4095, (c0 >> 20) & 7, (c0 >> 23) & 7
    assert ref and fb and post1 and post2 and c0 & 3 == 1 and c1 & (1 << 26) and status & 15 == 7
    multiplier = (fb << 24) + (0 if c1 & (1 << 24) else c1 & 0xffffff)
    pll = 38400000 * multiplier // ((ref * post1 * post2) << 24)
    parent = 'ppll0' if v['mux_div'] & 0x100 else 'sys_ini'
    divider = (v['mux_div'] & 63) + 1
    rate = (pll if parent == 'ppll0' else 19200000) // divider
    latch = bool(v['gate_latch'] & (1 << 14))
    status_on = bool(v['gate_status'] & (1 << 14))
    assert latch == status_on, 'Gate latch/status disagree'
    assert command('cat', '/proc/sys/kernel/random/boot_id') == expected_boot
    report = dict(status='live_read_only_ufs_clock_configuration_verified',
                  observed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), boot_id=expected_boot,
                  registers={name: dict(address=hex(address), stable_mask=hex(mask))
                             for name, (address, mask) in REGISTERS.items()}, samples=samples,
                  derived=dict(oscillator_hz=38400000, ppll0_hz=pll, selected_parent=parent,
                               divider=divider, subsystem_hz=rate, gate_latch_enabled=latch,
                               gate_status_enabled=status_on),
                  writes_performed=False, clock_ownership_acquired=False,
                  collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  limits=['Derived register configuration, not an electrical frequency measurement.',
                          'Oscillator frequency is the captured board input; no mux/PLL/gate is changed.',
                          'Live clock-state evidence does not implement the required CCF provider or resource lifecycle.'])
    text = json.dumps(report, indent=2) + '\n'
    (out / 'snapshot.json').write_text(text)
    (ROOT / 'reports/kernel-ack-ufs-live-clocks.json').write_text(text)
    print('ACK_UFS_LIVE_CLOCKS', report['derived'])


if __name__ == '__main__':
    main()
