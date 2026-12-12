#!/usr/bin/env python3
"""Join selected fence containers, child IDs and matching wait/signal events."""
import argparse
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from analyze_ack_dss_fence_timeline import HEADER, LINE, FENCE

ROOT = Path(__file__).resolve().parents[1]
LEAF = re.compile(r'lya_diag_trace_fence: lya_fence_leaf origin=selected parent=(\d+):(\d+) child=(\d+):(\d+) driver=(\S+) timeline=(\S+)')
TRUNCATED = re.compile(r'lya_diag_trace_fence: lya_fence_leaf truncated origin=selected parent=(\d+):(\d+)')
ARM = re.compile(r'lya_kms_direct_update_locked: lya_frame_observe arm addr=([0-9a-f]+)')


def analyze(raw, clock, include_joins=False, max_arm_gap_ms=5):
    if '[global]' not in clock:
        raise ValueError('global trace clock required')
    h = HEADER.search(raw)
    if not h or h[1] != h[2]:
        raise ValueError('missing header or lost trace entries')
    children, truncated = defaultdict(list), set()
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
        m = LEAF.match(msg)
        if m:
            parent = (int(m[1]), int(m[2]))
            child = (int(m[3]), int(m[4]))
            children[parent].append((ts, child, m[5], m[6]))
            continue
        m = TRUNCATED.match(msg)
        if m:
            truncated.add((int(m[1]), int(m[2])))
            continue
        if ARM.match(msg):
            arms.append((ts, tid))
        m = FENCE.match(msg)
        if not m:
            continue
        kind, driver, timeline, context, seq = m.groups()
        identity = (int(context), int(seq))
        if kind == 'signaled':
            signals[identity].append((ts, driver, timeline))
        elif kind == 'wait_start':
            pending[(tid, identity)] = (ts, driver, timeline)
        else:
            begin = pending.pop((tid, identity), None)
            if begin:
                waits[tid].append((ts, begin[0], identity, begin[1], begin[2]))
    joined, used = [], set()
    for arm_ts, tid in arms:
        candidates = [w for w in waits[tid] if 0 <= arm_ts-w[0] < max_arm_gap_ms / 1000 and (tid, w[0]) not in used]
        if not candidates:
            continue
        end, start, parent, driver, timeline = candidates[-1]
        used.add((tid, end))
        leaves = [c for c in children[parent] if c[0] <= start]
        if not leaves:
            continue
        if parent in truncated:
            raise ValueError('selected fence child list was truncated')
        child_rows = []
        for trace_ts, ident, leaf_driver, leaf_timeline in leaves:
            # Already-signalled children may have signalled before tracing began.
            sig = [s for s in signals[ident] if trace_ts <= s[0] <= end]
            child_rows.append({'context': ident[0], 'seqno': ident[1],
                               'driver_at_prepare': leaf_driver, 'timeline_at_prepare': leaf_timeline,
                               'observed_signal': bool(sig),
                               **({'signal_s': sig[-1][0]} if sig else {}),
                               **({'signal_driver': sig[-1][1],
                                   'signal_relative_to_wait_start_ms': round((sig[-1][0]-start)*1000, 3)} if sig else {})})
        joined.append({'arm_s': arm_ts, 'wait_start_s': start, 'wait_end_s': end,
                       'parent_context': parent[0], 'parent_seqno': parent[1],
                       'parent_driver': driver, 'wait_ms': round((end-start)*1000, 3),
                       'wait_end_to_arm_ms': round((arm_ts-end)*1000, 3), 'children': child_rows})
    if len(joined) < 2:
        raise ValueError('not enough complete child/wait/arm joins')
    last_drivers = Counter()
    last_contexts = Counter()
    child_counts = Counter()
    last_signal_times = []
    all_drivers = Counter()
    for row in joined:
        child_counts[len(row['children'])] += 1
        for child in row['children']:
            all_drivers[child['driver_at_prepare']] += 1
        signaled = [x for x in row['children'] if x.get('observed_signal')]
        if signaled:
            last_child = max(signaled, key=lambda x: x['signal_relative_to_wait_start_ms'])
            last_drivers[last_child['signal_driver']] += 1
            last_contexts[str(last_child['context'])] += 1
            last_signal_times.append(last_child['signal_relative_to_wait_start_ms'])
    result = {'trace_entries': int(h[1]), 'arms': len(arms), 'joined_parents': len(joined),
            'max_arm_gap_ms': max_arm_gap_ms,
            'child_count_per_parent': dict(child_counts),
            'observed_child_drivers_at_prepare': dict(all_drivers),
            'last_observed_child_signal_drivers': dict(last_drivers),
            'last_observed_child_contexts': dict(last_contexts),
            'last_observed_child_signal_median_ms_after_wait_start': round(statistics.median(last_signal_times), 3) if last_signal_times else None,
            'parents_with_observed_child_signal': sum(any(c['observed_signal'] for c in r['children']) for r in joined),
            'first_three_joins': joined[:3],
            'limits': ['Child signals preceding the recording or selection may be missing.',
                       'The last observed child signal is not necessarily the last real dependency if other signals are absent.',
                       'Trace event identifiers are 32-bit fields and could collide after wraparound.',
                       'Same-worker wait and arm are joined by timing, not a DRM atomic-state identifier.',
                       'This trace does not prove prior scanout DMA has retired.']}
    if include_joins:
        result['joins'] = joined
    return result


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
    print('FENCE_CHILDREN_ANALYZED', result['joined_parents'], result['parents_with_observed_child_signal'])

if __name__ == '__main__':
    main()
