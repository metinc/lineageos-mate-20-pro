#!/usr/bin/env python3
"""Summarize LDI window observations; a trace cannot prove DMA retirement."""
import argparse
from collections import Counter
import hashlib
import json
import re
import statistics
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('trace', type=Path)
p.add_argument('--after', type=float, default=0)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
data = a.trace.read_bytes()
counts = Counter()
ages = []
arms = []
latencies = []
pending = None
for line in data.decode(errors='replace').splitlines():
    m = re.search(r'\s(\d+\.\d+):', line)
    if not m or (timestamp := float(m[1])) < a.after:
        continue
    m = re.search(r'lya_vactive_token check .*age_ns=(-?\d+) claimed=(\d+) vstate=([\da-f]+)', line)
    if m:
        counts[f'token_{m[2]}_state_{m[3]}'] += 1
        if m[2] == '0' and int(m[1]) >= 0:
            ages.append(int(m[1]) / 1e6)
    m = re.search(r'lya_vstate phase=(\w+) state=([\da-f]+)', line)
    if m:
        counts[f'{m[1]}_state_{m[2]}'] += 1
    m = re.search(r'lya_frame_observe (arm|complete) addr=([\da-f]+)', line)
    if m and m[1] == 'arm':
        arms.append(timestamp)
        pending = (m[2], timestamp)
    elif m and pending and m[2] == pending[0]:
        latencies.append((timestamp - pending[1]) * 1000)
        pending = None

def median(xs):
    return round(statistics.median(xs), 3) if xs else None

result = {'trace': str(a.trace), 'trace_sha256': hashlib.sha256(data).hexdigest(),
          'after_uptime_s': a.after, 'counts': dict(sorted(counts.items())),
          'rejected_token_age_median_ms': median(ages), 'arm_count': len(arms),
          'arm_interval_median_ms': median([(b-a)*1000 for a,b in zip(arms, arms[1:])]),
          'matching_arm_complete_count': len(latencies), 'arm_to_complete_median_ms': median(latencies),
          'limitations': ['Temporal matches and LDI snapshots do not prove DMA retirement or physical frame rate.',
                          'The selected interval can include setup and idle activity.']}
a.output.write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
