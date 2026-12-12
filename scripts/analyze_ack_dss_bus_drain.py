#!/usr/bin/env python3
"""Correlate DSS fence signals with completed drain groups in a full trace."""
import argparse
import hashlib
import json
from pathlib import Path
import re

EVENT = re.compile(r'\s*(.*?)\s+\[(\d+)\].*?\s(\d+\.\d+):\s(.*)')


def analyze(trace):
    text = trace.read_text()
    header = re.search(r'entries-in-buffer/entries-written: (\d+)/(\d+)', text)
    if not header or header[1] != header[2] or 'LOST EVENTS' in text:
        raise ValueError('Need a complete, non-overwritten trace with its header')
    pending, completed, signals = {}, [], []
    for line in text.splitlines():
        match = EVENT.match(line)
        if not match:
            continue
        task, cpu, timestamp, message = match.groups()
        time = float(timestamp)
        if 'lya_dss_bus_drain complete' in message:
            if task in pending:
                raise ValueError('Drain group has no retirement marker')
            pending[task] = {'task': task, 'cpu': int(cpu), 'drain_seconds': time,
                             'signals': []}
        elif 'dma_fence_signaled:' in message and 'driver=lya-dss ' in message:
            group = pending.get(task)
            if group is None or time < group['drain_seconds']:
                raise ValueError('DSS signal outside a completed drain group')
            record = {'signal_seconds': time,
                      'fence': message.split('dma_fence_signaled: ', 1)[1]}
            group['signals'].append(record)
            signals.append(record)
        elif 'lya_pacing retire_after ' in message and task in pending:
            group = pending.pop(task)
            group['retire_marker_seconds'] = time
            completed.append(group)
    if pending or not completed or not signals:
        raise ValueError('Incomplete drain groups or no DSS fence signals')
    return {'status': 'captured_display_fence_signals_follow_completed_bus_drain',
            'trace': {'path': str(trace), 'sha256': hashlib.sha256(trace.read_bytes()).hexdigest()},
            'entries_in_buffer': int(header[1]), 'drain_count': len(completed),
            'display_fence_signal_count': len(signals), 'groups': completed,
            'limitations': [
                'The trace reports equal in-buffer/written counts and no lost-event marker; uncaptured intervals are not characterized.',
                'Ordering corroborates the implemented protocol, not complete panel, resubmission or UI acceptance.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = analyze(args.trace)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('BUS_DRAIN_TRACE_PASS', result['drain_count'], result['display_fence_signal_count'])


if __name__ == '__main__':
    main()
