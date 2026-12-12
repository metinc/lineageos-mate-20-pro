#!/usr/bin/env python3
"""Summarize Android gfxinfo framestats; phases can overlap and are not causal proof."""
import argparse
import csv
import hashlib
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def summary(values):
    values = sorted(values)
    if not values:
        return {'count': 0}
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values) - 1) * 0.9)], 3),
            'max_ms': round(values[-1], 3)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    source, dest = args.input.resolve(), args.report.resolve()
    assert source.is_relative_to(ROOT / 'work') and dest.is_relative_to(ROOT / 'reports')
    raw = source.read_bytes()
    sections = raw.decode().split('---PROFILEDATA---')
    frames = []
    for section in sections[1::2]:
        lines = [x for x in section.splitlines() if x.strip()]
        if len(lines) < 2 or not lines[0].startswith('Flags,'):
            continue
        for row in csv.DictReader(lines):
            try:
                values = {k: int(v) for k, v in row.items() if k and v and v.lstrip('-').isdigit()}
            except (ValueError, TypeError):
                continue
            if values.get('Flags') == 0 and values.get('IntendedVsync', 0) > 0:
                frames.append(values)
    assert frames, 'no valid unflagged frame records'
    phases = {
        'ui_to_sync_queued': ('IntendedVsync', 'SyncQueued'),
        'render_thread_queue': ('SyncQueued', 'SyncStart'),
        'sync_to_draw_commands': ('SyncStart', 'IssueDrawCommandsStart'),
        'draw_commands_to_swap': ('IssueDrawCommandsStart', 'SwapBuffers'),
        'swap_to_frame_complete': ('SwapBuffers', 'FrameCompleted'),
        'total_intended_to_complete': ('IntendedVsync', 'FrameCompleted'),
    }
    out = {}
    for name, (start, end) in phases.items():
        out[name] = summary([(f[end] - f[start]) / 1e6 for f in frames
                             if start in f and end in f and 0 <= f[end] - f[start] < 5_000_000_000])
    for field in ('DequeueBufferDuration', 'QueueBufferDuration'):
        out[field] = summary([f[field] / 1e6 for f in frames if 0 <= f.get(field, -1) < 5_000_000_000])
    result = {'source': str(source.relative_to(ROOT)), 'sha256': hashlib.sha256(raw).hexdigest(),
              'unflagged_frames': len(frames), 'phases': out,
              'limits': ['Frames cover the captured session and are not automatically attributable to a specific gesture.',
                         'DequeueBufferDuration overlaps the draw-commands phase and must not be added to it.',
                         'CPU and GPU work can overlap; these timestamps do not prove the cause of waiting.',
                         'Frame completion is not independent proof of display scanout or safe buffer retirement.']}
    dest.write_text(json.dumps(result, indent=2) + '\n')
    print('ANDROID_FRAMESTATS_ANALYZED', len(frames))

if __name__ == '__main__':
    main()
