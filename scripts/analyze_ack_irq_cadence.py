#!/usr/bin/env python3
"""Summarize observed DSS IRQ cadence; IRQs are not presentation timestamps."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import statistics

IRQ = re.compile(r'\s(\d+\.\d+):.*lya_dss_irq events=([0-9a-f]+) rdma=([0-9a-f]+)')
BITS = {'te': 1 << 12, 'frame_end': 1 << 1,
        'active_start': 1 << 7, 'active_end': 1 << 8}


def analyze(data):
    events = []
    for line in data.decode(errors='replace').splitlines():
        match = IRQ.search(line)
        if match:
            events.append((int(round(float(match[1]) * 1_000_000)), int(match[2], 16),
                           int(match[3], 16)))
    if any(a[0] > b[0] for a, b in zip(events, events[1:])):
        raise ValueError('IRQ trace timestamps are not ordered')
    by_type = {name: [t for t, bits, _ in events if bits & bit] for name, bit in BITS.items()}
    metrics = {}
    for name, times in by_type.items():
        delta = [(b-a)/1000 for a,b in zip(times, times[1:])]
        metrics[name] = {'count': len(times), 'intervals': len(delta),
                         'median_interval_ms': round(statistics.median(delta), 3) if delta else None,
                         'min_interval_ms': round(min(delta), 3) if delta else None,
                         'max_interval_ms': round(max(delta), 3) if delta else None}
    te, ends = by_type['te'], by_type['frame_end']
    j = 0
    counts = Counter()
    for start, end in zip(ends, ends[1:]):
        while j < len(te) and te[j] <= start:
            j += 1
        k = j
        while k < len(te) and te[k] <= end:
            k += 1
        counts[k-j] += 1
        j = k
    # Conservative association: a later separate end must carry the same
    # observed address, without a second start in between. Coalesced status
    # does not prove ordering and is excluded.
    pending = None
    pairs, overwritten, mismatched, coalesced = [], 0, 0, 0
    for time, bits, address in events:
        if bits & BITS['active_start'] and bits & BITS['frame_end']:
            coalesced += 1
            pending = None
            continue
        if bits & BITS['active_start']:
            overwritten += pending is not None
            pending = [time, address, []]
            continue
        if pending is not None and bits & BITS['te'] and time > pending[0]:
            pending[2].append(time)
        if pending is not None and bits & BITS['frame_end']:
            if address == pending[1] and time > pending[0]:
                pairs.append((pending[0], time, pending[2]))
            else:
                mismatched += 1
            pending = None
    def median_ms(values):
        return round(statistics.median(values) / 1000, 3) if values else None
    inside = [t for start, end, tes in pairs for t in tes if start < t < end]
    counts_inside = Counter(sum(start < t < end for t in tes) for start, end, tes in pairs)
    first_te_offsets = [next((t-start for t in tes if start < t < end), None)
                        for start, end, tes in pairs]
    return {'irq_count': len(events),
            'event_combinations': dict(sorted(Counter(f'{bits:08x}' for _, bits, _ in events).items())),
            'cadence': metrics,
            'te_events_between_consecutive_frame_ends': {str(k): v for k,v in sorted(counts.items())},
            'separate_start_to_end_same_address': {
                'pairs': len(pairs), 'overwritten_starts': overwritten,
                'mismatched_ends': mismatched, 'coalesced_start_end_irqs': coalesced,
                'pending_at_end': pending is not None,
                'te_strictly_inside_counts': {str(k): v for k,v in sorted(counts_inside.items())},
                'median_start_to_end_ms': median_ms([end-start for start, end, _ in pairs]),
                'median_start_to_first_inside_te_ms': median_ms([x for x in first_te_offsets if x is not None]),
                'inside_te_count': len(inside)},
            'limitations': ['IRQ cadence is not physical presentation rate or proof of DMA retirement.',
                            'Trace gating, lost events, and workload influence observed intervals.',
                            'An IRQ status bit can be reported together with another bit.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    data = args.trace.read_bytes()
    result = {'trace': str(args.trace), 'trace_sha256': hashlib.sha256(data).hexdigest(), **analyze(data)}
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
