#!/usr/bin/env python3
"""Capture bounded SurfaceFlinger fence diagnostics from a verified ACK boot."""
import argparse
import json
import os
import re
import selectors
import subprocess
import time
from pathlib import Path

SERIAL = 'LYA-ACK-ANDROID17'
LINE = re.compile(r'^\S+\s+\S+\s+(\d+)\s+\d+\s+[A-Z]\s+SurfaceFlinger:\s+LYA_FENCE sample=(\d+) stage=(reservation|merged) index=\d+ driver=(\S+) timeline=(\S+) status=(-?\d+)')

def adb(*args):
    return subprocess.run(['adb', '-s', SERIAL, *args], text=True, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15).stdout.strip()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boot-id', required=True)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--seconds', type=int, default=30, choices=range(1, 61))
    args = p.parse_args()
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', args.boot_id):
        p.error('invalid boot UUID')
    if adb('shell', 'cat', '/proc/sys/kernel/random/boot_id') != args.boot_id:
        raise RuntimeError('unexpected boot UUID')
    if adb('shell', 'id', '-u') != '0':
        raise RuntimeError('root ADB required')
    if adb('shell', 'getprop', 'vendor.hwc.drm.lya_release_sync') != '1':
        raise RuntimeError('client release synchronization is disabled')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Refuse to replace previous evidence. Do not filter on-device: the capture
    # must not depend on shell quoting, grep buffering or the ring buffer later.
    with args.output.open('x', encoding='utf-8') as evidence:
        proc = subprocess.Popen(['adb', '-s', SERIAL, 'logcat', '-v', 'threadtime', '-T', '1'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        sel = selectors.DefaultSelector()
        sel.register(proc.stdout, selectors.EVENT_READ)
        records, partial = {}, b''
        try:
            adb('shell', 'setprop', 'vendor.hwc.drm.lya_fence_trace', '1')
            if adb('shell', 'getprop', 'vendor.hwc.drm.lya_fence_trace') != '1':
                raise RuntimeError('fence trace property not set')
            deadline = time.monotonic() + args.seconds
            while time.monotonic() < deadline and proc.poll() is None:
                for key, _ in sel.select(timeout=min(1, max(0, deadline-time.monotonic()))):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        break
                    partial += chunk
                    lines = partial.split(b'\n')
                    partial = lines.pop()
                    for raw in lines:
                        line = raw.decode('utf-8', errors='replace')
                        match = LINE.match(line)
                        if not match:
                            continue
                        evidence.write(line + '\n')
                        evidence.flush()
                        pid, sample, stage, driver, timeline, status = match.groups()
                        records.setdefault((pid, sample), set()).add((stage, driver, timeline, status))
                if len(records) >= 16 and all(any(e[0] == 'merged' for e in r) for r in records.values()):
                    break
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            sel.close()
    pairs = sum(('reservation', 'lya-dss', 'lya-scanout', '0') in r and
                ('merged', 'lya-dss', 'lya-scanout', '0') in r for r in records.values())
    print(json.dumps({'boot_id': args.boot_id, 'output': str(args.output),
                      'samples_with_pending_display_fence_in_both': pairs,
                      'samples_observed': len(records), 'physical_dma_retirement_proven': False}))
    if not pairs:
        raise SystemExit('No paired pending display fence captured; evidence is inconclusive.')

if __name__ == '__main__':
    main()
