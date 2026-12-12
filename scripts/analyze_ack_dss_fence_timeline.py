#!/usr/bin/env python3
"""Pair a display worker's fence waits and signals using kernel fence IDs."""
import argparse
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = re.compile(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)')
# record-tgid is optional in ftrace; retain an empty second capture when it is
# disabled, rather than silently dropping otherwise valid fence events.
LINE = re.compile(r'^\s*.*-(\d+)\s+(?:\(\s*(\d+|-------)\)\s+)?\[\d+\].*?\s(\d+\.\d+):\s+(.*)$')
FENCE = re.compile(r'dma_fence_(wait_start|wait_end|signaled): driver=(\S+) timeline=(\S+) context=(\d+) seqno=(\d+)')
ARM = re.compile(r'lya_kms_direct_update_locked: lya_frame_observe arm addr=([0-9a-f]+)')


def stats(values):
    values = sorted(values)
    if not values:
        return {'count': 0}
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values)-1)*.9)], 3)}


def analyze(raw, clock):
    if '[global]' not in clock:
        raise ValueError('global trace clock required')
    h = HEADER.search(raw)
    if not h or h[1] != h[2]:
        raise ValueError('missing header or ring buffer lost events')
    signals, pending, waits, arms = defaultdict(list), {}, defaultdict(list), []
    last = -1.
    for line in raw.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        tid, ts, msg = int(m[1]), float(m[3]), m[4]
        if ts < last:
            raise ValueError('nonmonotonic trace')
        last = ts
        a = ARM.match(msg)
        if a:
            arms.append((ts, tid, a[1]))
        f = FENCE.match(msg)
        if not f:
            continue
        kind, driver, timeline, context, seqno = f.groups()
        identity = (int(context), int(seqno))
        if kind == 'signaled':
            signals[identity].append((ts, driver, timeline))
        elif kind == 'wait_start':
            pending[(tid, identity)] = (ts, driver, timeline)
        else:
            start = pending.pop((tid, identity), None)
            if start is not None:
                waits[tid].append((ts, start[0], identity, start[1], start[2]))
    pairs = []
    used = set()
    for arm_ts, tid, address in arms:
        eligible = [w for w in waits[tid] if 0 <= arm_ts - w[0] < .005 and (tid, w[0]) not in used]
        if not eligible:
            continue
        end, start, identity, driver, timeline = eligible[-1]
        used.add((tid, end))
        matches = [x for x in signals[identity] if start <= x[0] <= end]
        row = {'arm_s': arm_ts, 'tid': tid, 'address': address, 'context': identity[0],
               'seqno': identity[1], 'driver': driver, 'timeline': timeline,
               'wait_ms': round((end-start)*1000, 3),
               'wait_end_to_arm_ms': round((arm_ts-end)*1000, 3)}
        if matches:
            row['signal_to_wait_end_ms'] = round((end-matches[-1][0])*1000, 3)
            row['signaling_driver'] = matches[-1][1]
        pairs.append(row)
    if len(pairs) < 2:
        raise ValueError('not enough worker wait/arm pairs')
    return {'trace_entries': int(h[1]), 'arms': len(arms), 'matched_waits': len(pairs),
            'matched_signals': sum('signaling_driver' in p for p in pairs),
            'wait_drivers': dict(Counter(p['driver'] for p in pairs)),
            'wait_ms': stats([p['wait_ms'] for p in pairs]),
            'wait_end_to_arm_ms': stats([p['wait_end_to_arm_ms'] for p in pairs]),
            'signal_to_wait_end_ms': stats([p['signal_to_wait_end_ms'] for p in pairs if 'signal_to_wait_end_ms' in p]),
            'first_three_pairs': pairs[:3],
            'limits': ['Same-thread timing does not by itself prove the wait belongs to the following atomic commit.',
                       'Fence arrays can contain multiple dependencies; this trace does not identify their children.',
                       'Fence IDs pair events within this trace, not GPU rendering and display buffers across runs.',
                       'This short synthetic sample does not prove old scanout DMA has retired.']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--clock', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    a = p.parse_args()
    src, clk, dst = a.input.resolve(), a.clock.resolve(), a.report.resolve()
    if not src.is_relative_to(ROOT/'work') or not clk.is_relative_to(ROOT/'work') or not dst.is_relative_to(ROOT/'reports'):
        raise ValueError('invalid evidence path')
    raw = src.read_bytes()
    result = analyze(raw.decode(errors='replace'), clk.read_text())
    result.update(source=str(src.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest(),
                  clock_source=str(clk.relative_to(ROOT)), clock_sha256=hashlib.sha256(clk.read_bytes()).hexdigest())
    dst.write_text(json.dumps(result, indent=2)+'\n')
    print('DSS_FENCE_TIMELINE_ANALYZED', result['matched_waits'], result['matched_signals'])

if __name__ == '__main__':
    main()
