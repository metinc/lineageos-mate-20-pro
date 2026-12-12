#!/usr/bin/env python3
"""Capture selected LDI configuration on a verified native ACK boot, read-only.

The allowlist contains only configuration registers used by Huawei's V501
init_ldi, not IRQ status, FIFO, update-trigger, or DSI command registers.
No timing or DMA-retirement conclusion follows from a static snapshot.
"""
from lya_local import NATIVE_SERIAL
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = NATIVE_SERIAL
BASE = 0xe867d000
REGISTERS = {
    'dpi0_hrz_ctrl0': 0x00, 'dpi0_hrz_ctrl1': 0x04, 'dpi0_hrz_ctrl2': 0x08,
    'vrt_ctrl0': 0x0c, 'vrt_ctrl1': 0x10, 'vrt_ctrl2': 0x14, 'plr_ctrl': 0x18,
    'ctrl': 0x24, 'work_mode': 0x28, 'dsi_cmd_mod_ctrl': 0x30,
    'dsi_te_ctrl': 0x34, 'dsi_te_hs_num': 0x38, 'dsi_te_hs_wd': 0x3c,
    'dsi_te_vs_wd': 0x40, 'frm_msk': 0x44, 'vinact_msk_len': 0x50,
    'cmd_event_sel': 0x60,
}
# Captured Huawei reference DT: media1_crgctrl @ 0xe87ff000, LDI0 mux and
# divider share offset 0x60. This is configuration, not a measured clock.
MEDIA1_LDI0_CONFIG = 0xe87ff060
# Reference DT PPLL2 enable/gate/bypass configuration, lock/status register,
# and the media output gate status (+8 from its enable register). Reads only.
PPLL2_STATE = {
    'ppll2_enable': 0xfff35954, 'ppll2_gate': 0xfff35958,
    'ppll2_bypass': 0xfff3595c, 'ppll2_ctrl0': 0xfff31508,
    'ppll2_ctrl1': 0xfff3150c,
    'ppll2_media_gate_status': 0xfff35418,
}


def run(*command):
    return subprocess.run(['adb', '-s', SERIAL, 'exec-out', *command],
                          check=True, capture_output=True, timeout=15).stdout


def read_identity():
    raw = run('sh', '-c', 'id -u; cat /proc/sys/kernel/random/boot_id')
    lines = raw.decode('ascii').splitlines()
    if len(lines) != 2 or lines[0] != '0' or not re.fullmatch(r'[0-9a-f-]{36}', lines[1]):
        raise ValueError('native root/boot identity invalid')
    return lines[1], build_id(run('cat', '/sys/kernel/notes'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--include-ldi-clock', action='store_true',
                        help='Also read the reference-DT LDI0 mux/divider configuration')
    parser.add_argument('--include-ppll2-state', action='store_true',
                        help='Also read reference-DT PLL2 and media-gate state')
    args = parser.parse_args()
    report = args.device_report.resolve()
    output = args.output.resolve()
    if not report.is_relative_to(ROOT / 'reports') or not output.is_relative_to(ROOT / 'work'):
        raise ValueError('report must be in reports/, output must be in work/')
    if output.exists():
        raise FileExistsError(output)
    trial = json.loads(report.read_text())
    expected = trial['boot_id'], trial['kernel_build_id']
    if read_identity() != expected:
        raise ValueError('native boot ID or build ID differs from trial')
    registers = {name: BASE + offset for name, offset in REGISTERS.items()}
    if args.include_ldi_clock:
        registers['media1_ldi0_mux_div'] = MEDIA1_LDI0_CONFIG
    if args.include_ppll2_state:
        registers.update(PPLL2_STATE)
    samples = []
    for _ in range(2):
        row = {}
        for name, address in registers.items():
            # No DATA operand: exactly one aligned 32-bit read, never a write.
            raw = run('/system/bin/toybox', 'devmem', hex(address), '4').decode('ascii').strip()
            if not re.fullmatch(r'0x[0-9a-fA-F]{8}', raw):
                raise ValueError(f'{name}: malformed devmem result {raw!r}')
            row[name] = int(raw, 16)
        samples.append(row)
    if read_identity() != expected:
        raise ValueError('boot identity changed during snapshot')
    result = {
        'status': 'read_only_ldi_configuration_captured',
        'observed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'boot_id': expected[0], 'kernel_build_id': expected[1],
        'device_report_sha256': hashlib.sha256(report.read_bytes()).hexdigest(),
        'collector_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'registers': {name: {'address': hex(address)} for name, address in registers.items()},
        'samples': samples,
        'changed_between_samples': [name for name in registers if samples[0][name] != samples[1][name]],
        'limitations': ['Sequential samples are not an atomic register snapshot.',
                        'Configuration readback does not establish clock rate, physical frame rate, or DMA retirement.',
                        'No display, clock, interrupt, or panel register was written.'],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(f'ACK_LDI_CONFIG_SNAPSHOT {output}')


if __name__ == '__main__':
    main()
