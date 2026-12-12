#!/usr/bin/env python3
"""Check traced DRM presentation versus separate DSS read-fence retirement."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics


def stats(values):
    values = sorted(values)
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'max_ms': round(max(values), 3)} if values else {'count': 0}


def analyze(raw):
    text = raw.decode()
    frames, frame, prefix = [], None, 0
    for line in text.splitlines():
        match = re.search(r'\s(\d+\.\d+): (\w+): (.*)$', line)
        if not match:
            continue
        timestamp, event, message = float(match[1]), match[2], match[3]
        latch = re.search(r'lya_pacing latch addr=([0-9a-f]+)', message)
        if latch:
            assert frame is None or 'retire' in frame, 'new latch before preceding retirement'
            frame = {'address': latch[1], 'latch': timestamp, 'drm': [], 'read': []}
            frames.append(frame)
        if frame is None:
            if event == 'dma_fence_signaled' and message.startswith('driver=lya'):
                prefix += 1
            continue
        if message == 'lya_latched_present send':
            assert 'present' not in frame and 'retire' not in frame
            frame['present'] = timestamp
        if 'lya_frame_observe complete addr=' in message:
            assert message.rsplit('=', 1)[1] == frame['address']
            frame['end'] = timestamp
        if message == 'lya_dss_bus_drain complete':
            assert 'end' in frame and frame['end'] <= timestamp
            frame['drain'] = timestamp
        if event == 'dma_fence_signaled':
            if message.startswith('driver=lya-boot-display '):
                assert 'present' in frame and frame['present'] <= timestamp
                frame['drm'].append(timestamp)
            if message.startswith('driver=lya-dss '):
                assert 'end' in frame and 'drain' in frame and frame['drain'] <= timestamp, \
                    'DSS read signal without preceding completed frame and drain'
                frame['read'].append(timestamp)
        if 'lya_pacing retire_after addr=' in message:
            assert message.rsplit('=', 1)[1] == frame['address']
            assert 'drain' in frame and frame['drain'] <= timestamp
            frame['retire'] = timestamp
    assert frames, 'no captured latch'
    complete = [f for f in frames if 'retire' in f]
    paired = [f for f in complete if f['drm'] and f['read']]
    for f in paired:
        assert len(f['drm']) == 1
        assert f['latch'] <= f['present'] <= f['drm'][0]
        assert f['drm'][0] < f['end'] <= f['drain'] <= min(f['read']) <= f['retire']
    count = re.search(r'entries-in-buffer/entries-written: (\d+)/(\d+)', text)
    return {
        'sha256': hashlib.sha256(raw).hexdigest(),
        'retained_written': list(map(int, count.groups())) if count else None,
        'captured_latches': len(frames), 'complete_retirements': len(complete),
        'present_and_read_signal_pairs': len(paired),
        'drm_signals': sum(len(f['drm']) for f in frames),
        'dss_read_signals': sum(len(f['read']) for f in frames),
        'prefix_display_signals_before_first_latch': prefix,
        'latch_to_present_signal': stats([(f['drm'][0] - f['latch']) * 1000 for f in paired]),
        'present_to_read_signal': stats([(min(f['read']) - f['drm'][0]) * 1000 for f in paired]),
        'unpaired_complete_frames': len(complete) - len(paired),
        'limits': ['Observed trace order; no independent optical scanout or DMA-idle proof.',
                   'DSS signals retire predecessors; the newly current buffer remains pinned.',
                   'Capture boundaries and commits without both signal types are counted separately.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    args = parser.parse_args()
    print(json.dumps({'trace': str(args.trace), **analyze(args.trace.read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
