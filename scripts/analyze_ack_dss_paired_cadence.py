#!/usr/bin/env python3
"""Summarize opt-in DSS arm/completion trace without inferring buffer safety."""
import argparse
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def stats(values):
    values = sorted(values)
    assert values
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values) - 1) * .9)], 3)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--clock', type=Path, help='Trace clock listing captured during recording')
    args = parser.parse_args()
    source, dest = args.input.resolve(), args.report.resolve()
    assert source.is_relative_to(ROOT / 'work') and dest.is_relative_to(ROOT / 'reports')
    clock = args.clock.resolve() if args.clock else None
    if clock and not clock.is_relative_to(ROOT / 'work'):
        raise ValueError('Clock evidence must remain in work/')
    clock_text = clock.read_text() if clock else ''
    match = re.search(r'\[([^]]+)\]', clock_text)
    clock_name = match[1] if match else 'unknown'
    raw = source.read_bytes()
    pattern = re.compile(r'\s(\d+\.\d+):.*lya_frame_observe (arm|complete) addr=([0-9a-f]+)')
    pending = None
    arms, durations = [], []
    for line in raw.decode(errors='replace').splitlines():
        match = pattern.search(line)
        if not match:
            continue
        timestamp, kind, address = float(match[1]), match[2], match[3]
        if kind == 'arm':
            assert pending is None, 'unmatched arm or lost trace event'
            pending = (timestamp, address)
            arms.append(timestamp)
        else:
            assert pending and pending[1] == address and timestamp >= pending[0], 'unmatched completion'
            durations.append((timestamp - pending[0]) * 1000)
            pending = None
    assert pending is None and len(arms) == len(durations) >= 2
    gaps = [(b - a) * 1000 for a, b in zip(arms, arms[1:]) if 0 < b - a < .2]
    result = {'source': str(source.relative_to(ROOT)), 'sha256': hashlib.sha256(raw).hexdigest(),
              'trace_clock': clock_name,
              'arms': len(arms), 'completions': len(durations), 'arm_to_complete': stats(durations),
              'arm_intervals_under_200ms': stats(gaps),
              'limits': ['Trace-clock intervals are not joined to Android timestamps; unknown/local clocks may not be comparable across CPUs.',
                         'Intervals exclude idle gaps of 200 ms or longer.',
                         'A matching frame-end observation does not prove old DMA has retired.']}
    dest.write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_PAIRED_CADENCE_ANALYZED', len(arms))

if __name__ == '__main__':
    main()
