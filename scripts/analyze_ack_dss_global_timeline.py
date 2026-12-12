#!/usr/bin/env python3
"""Correlate diagnostic DSS events using a single cross-CPU trace clock."""
import argparse
import bisect
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINE = re.compile(r'\s(\d+\.\d+):\s+\w+:\s+(lya_(?:frame_observe|dss_irq|pacing)\s+.*)')
ARM = re.compile(r'lya_frame_observe arm addr=([0-9a-f]+)')
COMPLETE = re.compile(r'lya_frame_observe complete addr=([0-9a-f]+)')
LATCH = re.compile(r'lya_pacing latch addr=([0-9a-f]+)')
RETIRE = re.compile(r'lya_pacing retire_after addr=([0-9a-f]+)')
IRQ = re.compile(r'lya_dss_irq events=([0-9a-f]+) rdma=([0-9a-f]+)')
COUNTS = re.compile(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)')


def stats(values):
    values = sorted(values)
    if not values:
        return {'count': 0}
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values) - 1) * .9)], 3)}


def analyze(raw, clock):
    if '[global]' not in clock:
        raise ValueError('Cross-CPU event ordering requires the global trace clock')
    header = COUNTS.search(raw)
    if not header or header[1] != header[2]:
        raise ValueError('Trace header missing or ring buffer lost events')
    events = []
    for line in raw.splitlines():
        match = LINE.search(line)
        if match:
            events.append((float(match[1]), match[2]))
    if any(a[0] > b[0] for a, b in zip(events, events[1:])):
        raise ValueError('Trace timestamps are not monotonic')
    frames = []
    pending = None
    irq_counts = {'te': 0, 'active_start': 0, 'frame_end': 0}
    te_events = []
    for timestamp, message in events:
        irq = IRQ.match(message)
        if irq:
            mask = int(irq[1], 16)
            if mask & 0x1000:
                te_events.append(timestamp)
            for key, bit in [('te', 0x1000), ('active_start', 0x80), ('frame_end', 0x2)]:
                irq_counts[key] += bool(mask & bit)
        arm = ARM.match(message)
        if arm:
            if pending:
                raise ValueError('New frame while previous frame remains pending')
            pending = {'address': arm[1], 'arm': timestamp}
            continue
        for regex, name in [(LATCH, 'latch'), (COMPLETE, 'complete'), (RETIRE, 'retire')]:
            m = regex.match(message)
            if m:
                if not pending or pending['address'] != m[1] or name in pending:
                    raise ValueError(f'Unmatched or duplicate {name}')
                pending[name] = timestamp
                break
        else:
            if message.startswith('lya_pacing flip_armed') and pending and 'retire' in pending:
                pending['flip_armed'] = timestamp
                frames.append(pending)
                pending = None
    # The buffer can start or end mid-commit. Never fabricate a missing event.
    complete_frames = [f for f in frames if all(k in f for k in ('latch', 'complete', 'retire', 'flip_armed'))]
    if len(complete_frames) < 2:
        raise ValueError('Not enough complete frame records')
    result = {'trace_entries': int(header[1]), 'irq_counts': irq_counts,
              'completed_frame_records': len(complete_frames),
              'trailing_pending_frame': pending is not None,
              'durations': {}}
    for name, start, end in [('arm_to_latch', 'arm', 'latch'),
                             ('latch_to_complete', 'latch', 'complete'),
                             ('complete_to_retire', 'complete', 'retire'),
                             ('retire_to_flip_armed', 'retire', 'flip_armed'),
                             ('arm_to_flip_armed', 'arm', 'flip_armed')]:
        values = [(f[end] - f[start]) * 1000 for f in complete_frames if f[end] >= f[start]]
        result['durations'][name] = stats(values)
        result['durations'][name]['nonmonotonic_excluded'] = len(complete_frames) - len(values)
    result['durations']['flip_armed_to_next_arm'] = stats([
        (b['arm'] - a['flip_armed']) * 1000 for a, b in zip(complete_frames, complete_frames[1:])
        if 0 <= b['arm'] - a['flip_armed'] < .2])
    flip_to_te, te_to_next_arm = [], []
    for a, b in zip(complete_frames, complete_frames[1:]):
        index = bisect.bisect_right(te_events, a['flip_armed'])
        if index < len(te_events) and te_events[index] <= b['arm'] and b['arm'] - a['flip_armed'] < .2:
            flip_to_te.append((te_events[index] - a['flip_armed']) * 1000)
            te_to_next_arm.append((b['arm'] - te_events[index]) * 1000)
    result['durations']['flip_armed_to_next_te'] = stats(flip_to_te)
    result['durations']['next_te_to_next_arm'] = stats(te_to_next_arm)
    result['limits'] = ['Trace events add overhead; this is one short synthetic sample.',
                        'TE and register readback do not establish old-buffer DMA completion.',
                        'The trace does not observe producer-fence or Android scheduling waits.']
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--clock', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    a = p.parse_args()
    source, clock, report = a.input.resolve(), a.clock.resolve(), a.report.resolve()
    if not source.is_relative_to(ROOT / 'work') or not clock.is_relative_to(ROOT / 'work') or not report.is_relative_to(ROOT / 'reports'):
        raise ValueError('Evidence must remain in work/ and reports/')
    raw = source.read_bytes()
    result = analyze(raw.decode(errors='replace'), clock.read_text())
    result['source'] = str(source.relative_to(ROOT))
    result['sha256'] = hashlib.sha256(raw).hexdigest()
    result['clock_source'] = str(clock.relative_to(ROOT))
    result['clock_sha256'] = hashlib.sha256(clock.read_bytes()).hexdigest()
    report.write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_GLOBAL_TIMELINE_ANALYZED', result['completed_frame_records'])

if __name__ == '__main__':
    main()
