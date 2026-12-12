#!/usr/bin/env python3
"""Summarize observed DSS IRQ spacing; this does not establish DMA safety."""
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / 'work/kernel-ack-6.18/keymint-test-v84-device/display-irq-trace.txt'
REPORT = ROOT / 'reports/ack-dss-frame-timing-v84.json'


def main():
    raw = TRACE.read_bytes()
    events = []
    markers = {}
    for line in raw.decode().splitlines():
        m = re.search(r'\s(\d+\.\d+):.*GPU_RECYCLE_(BEGIN|END status=0)', line)
        if m:
            markers[m[2]] = float(m[1])
        m = re.search(r'\s(\d+\.\d+):.*lya_dss_irq events=([0-9a-f]{8}) rdma=([0-9a-f]{8})', line)
        if m:
            events.append((float(m[1]), int(m[2], 16), int(m[3], 16)))
    assert set(markers) == {'BEGIN', 'END status=0'}
    events = [e for e in events if markers['BEGIN'] <= e[0] <= markers['END status=0']]
    changes = [e for i, e in enumerate(events) if i == 0 or e[2] != events[i-1][2]]
    assert [e[2] for e in changes] == [0x37623800] + [0x90a00000, 0x91c00000] * 4
    frames = []
    for i, (start, bits, address) in enumerate(changes[1:], 1):
        assert bits & 0x80
        stop = changes[i + 1][0] if i + 1 < len(changes) else markers['END status=0']
        subsequent = [e for e in events if start < e[0] < stop and e[2] == address]
        end = next(e for e in subsequent if e[1] & 0x2)
        frames.append({'address': f'0x{address:08x}', 'start_s': start,
                       'first_end_s': end[0], 'active_to_end_ms': round((end[0] - start) * 1000, 3)})
    intervals = [round((b['start_s'] - a['start_s']) * 1000, 3)
                 for a, b in zip(frames, frames[1:])]
    event_periods = {}
    for name, mask in [('te', 0x1000), ('active_start', 0x80), ('frame_end', 0x2)]:
        times = [event[0] for event in events if event[1] & mask]
        # Exclude gaps longer than 100 ms; these can include intentional idle.
        periods = [(b - a) * 1000 for a, b in zip(times, times[1:]) if 0 < b - a < 0.1]
        assert periods
        event_periods[name] = {'count': len(times), 'short_interval_count': len(periods),
                               'short_interval_median_ms': round(statistics.median(periods), 3)}
    result = {'trace': str(TRACE.relative_to(ROOT)), 'trace_sha256': hashlib.sha256(raw).hexdigest(),
              'frames': frames, 'active_to_end_median_ms': statistics.median(f['active_to_end_ms'] for f in frames),
              'event_periods': event_periods,
              'address_change_intervals_ms': intervals,
              'simultaneous_active_start_and_frame_end_count': sum(bool(e[1] & 0x80 and e[1] & 0x2) for e in events),
              'limits': ['Diagnostic trace is not Android frame timing.',
                         'IRQ/address observations alone do not prove previous DMA reads have retired.',
                         'Test deliberately retains the extra refresh before releasing the previous buffer.']}
    REPORT.write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_FRAME_TIMING_TRACE_ANALYZED')


if __name__ == '__main__':
    main()
