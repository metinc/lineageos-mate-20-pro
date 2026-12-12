#!/usr/bin/env python3
"""Correlate diagnostic DSS arm, IRQ and completion observations by address.

Trace order and register snapshots are observations, not proof of physical DMA
quiescence, a pageflip presentation timestamp or a measured display frame rate.
"""
import argparse
import collections
import hashlib
import json
import re
import statistics
from pathlib import Path

STAMP = re.compile(r'\s(\d+\.\d+):')
ARM = re.compile(r'lya_frame_observe (arm|complete) addr=([0-9a-f]+)')
IRQ = re.compile(r'lya_dss_irq events=([0-9a-f]+) rdma=([0-9a-f]+)')
STOP = re.compile(r'lya_ldi_window irq_ctrl=[0-9a-f]+ stopped=([01])')
LATCH = re.compile(r'lya_pacing latch addr=([0-9a-f]+)')
ACTIVE_START, FRAME_END, TE = 1 << 7, 1 << 1, 1 << 12


def analyze(data):
    rows = []
    pending = None
    last_stop = None
    unmatched_completion = overwritten = 0
    for line in data.decode(errors='replace').splitlines():
        stamp = STAMP.search(line)
        if not stamp:
            continue
        time = float(stamp[1])
        stop = STOP.search(line)
        if stop and stop[1] == '1':
            last_stop = time
        arm = ARM.search(line)
        if arm and arm[1] == 'arm':
            if pending is not None:
                overwritten += 1
            pending = {'address': int(arm[2], 16), 'arm': time,
                       'stop': last_stop, 'starts': [], 'ends': [], 'tes': [], 'latch': None}
            continue
        if not pending:
            if arm and arm[1] == 'complete':
                unmatched_completion += 1
            continue
        irq = IRQ.search(line)
        if irq:
            events, address = int(irq[1], 16), int(irq[2], 16)
            if events & TE:
                pending['tes'].append(time)
            if events & ACTIVE_START:
                pending['starts'].append((time, address == pending['address'],
                                          bool(events & FRAME_END)))
            if events & FRAME_END:
                pending['ends'].append((time, address == pending['address'],
                                        bool(events & ACTIVE_START)))
        latch = LATCH.search(line)
        if latch and int(latch[1], 16) == pending['address'] and pending['latch'] is None:
            pending['latch'] = time
        if arm and arm[1] == 'complete':
            if int(arm[2], 16) == pending['address']:
                pending['complete'] = time
                rows.append(pending)
                pending = None
            else:
                unmatched_completion += 1
    def median(values):
        return round(statistics.median(values), 3) if values else None
    def ms(a, b):
        return (b - a) * 1000
    def first_match(row):
        return next((x for x in row['starts'] if x[1] and not x[2]), None)
    known_stops = [r for r in rows if r['stop'] is not None and 0 <= r['arm'] - r['stop'] < 1]
    matches = [(r, first_match(r)) for r in rows]
    matches = [(r, m) for r, m in matches if m]
    latches = [r for r in rows if r['latch'] is not None]
    consecutive = [ms(a['arm'], b['arm']) for a, b in zip(rows, rows[1:])
                   if 0 <= b['arm'] - a['arm'] < .2]
    counts = collections.Counter()
    for r in rows:
        starts = r['starts']
        counts['first_active_start_old_address' if starts and not starts[0][1]
               else 'first_active_start_new_address' if starts else 'no_active_start'] += 1
        counts['active_starts_before_complete_' + str(len(starts))] += 1
        match = first_match(r)
        if match:
            counts['te_irqs_strictly_before_matching_start_' +
                   str(sum(t < match[0] for t in r['tes']))] += 1
    return {
        'complete_transactions': len(rows), 'pending_at_end': pending is not None,
        'overwritten_arms': overwritten, 'unmatched_completions': unmatched_completion,
        'completed_by_address': dict(sorted(collections.Counter(f"{r['address']:08x}" for r in rows).items())),
        'event_counts': dict(sorted(counts.items())),
        'stop_to_arm_median_ms': median([ms(r['stop'], r['arm']) for r in known_stops]),
        'arm_to_first_matching_active_start_median_ms': median([ms(r['arm'], m[0]) for r, m in matches]),
        'first_matching_active_start_to_complete_median_ms': median([ms(m[0], r['complete']) for r, m in matches]),
        'arm_to_latch_readback_median_ms': median([ms(r['arm'], r['latch']) for r in latches]),
        'latch_readback_to_complete_median_ms': median([ms(r['latch'], r['complete']) for r in latches]),
        'consecutive_complete_arm_interval_median_ms': median(consecutive),
        'consecutive_complete_arm_interval_samples': len(consecutive),
        'matching_active_start_samples': len(matches), 'latch_samples': len(latches),
        'limitations': ['Trace order and RDMA readback do not prove DMA retirement or actual physical frame rate.',
                        'Incomplete and overwritten transactions are excluded from latency medians.',
                        'The captured interval may include setup and idle activity.']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('trace', type=Path)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    data = a.trace.read_bytes()
    result = {'trace': str(a.trace), 'trace_sha256': hashlib.sha256(data).hexdigest(), **analyze(data)}
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
