#!/usr/bin/env python3
"""Correlate Android ATRACE slices with DSS events on the same global clock."""
import argparse
import bisect
import hashlib
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = re.compile(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)')
LINE = re.compile(r'^\s*.*-(\d+)\s+\(\s*(\d+|-------)\)\s+\[\d+\].*?\s(\d+\.\d+):\s+(.*)$')
MARK = re.compile(r'tracing_mark_write: ([BE])\|(\d+)(?:\|(.*))?$')
IRQ = re.compile(r'lya_dss_irq_handle: lya_dss_irq events=([0-9a-f]+)')
ARM = re.compile(r'lya_kms_direct_update_locked: lya_frame_observe arm addr=([0-9a-f]+)')


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return {'count': 0}
    return {'count': len(xs), 'median_ms': round(statistics.median(xs), 3),
            'p90_ms': round(xs[round((len(xs)-1)*.9)], 3)}


def preceding(values, t, after):
    i = bisect.bisect_right(values, t) - 1
    return values[i] if i >= 0 and values[i] >= after else None


def analyze(raw, clock, sf_pid, composer_pid):
    if '[global]' not in clock:
        raise ValueError('global trace clock required')
    m = HEADER.search(raw)
    if not m or m[1] != m[2]:
        raise ValueError('missing header or ring buffer lost events')
    entries = int(m[1])
    stack = defaultdict(list)
    slices = []
    te, arms, commits = [], [], []
    last_ts = -1.
    for line in raw.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        tid, tgid, ts, msg = int(m[1]), m[2], float(m[3]), m[4]
        if ts < last_ts:
            raise ValueError('nonmonotonic trace')
        last_ts = ts
        irq = IRQ.match(msg)
        if irq and int(irq[1], 16) & 0x1000:
            te.append(ts)
        if ARM.match(msg):
            arms.append(ts)
        m = MARK.match(msg)
        if not m:
            continue
        action, pid, name = m[1], int(m[2]), m[3]
        if not tgid or tgid == '-------' or int(tgid) != pid:
            continue
        if action == 'B' and name is not None:
            stack[tid].append((pid, name, ts))
            if pid == composer_pid and name == 'Commit_nonblock':
                commits.append(ts)
        elif action == 'E' and stack[tid]:
            start_pid, start_name, start = stack[tid].pop()
            if start_pid == pid:
                slices.append((pid, start_name, start, ts))
    gpu_wait_ends = sorted(end for pid, name, start, end in slices
                           if pid == sf_pid and name.startswith('waiting for GPU completion '))
    wait_slices = [end-start for pid, name, start, end in slices
                   if pid == composer_pid and name == 'WaitPriorFramePresented']
    results = defaultdict(list)
    rows = []
    for previous, arm in zip(arms, arms[1:]):
        if not 0 < arm - previous < .2:
            continue
        edge = preceding(te, arm, previous)
        commit = preceding(commits, arm, previous)
        if edge is None or commit is None or not edge <= commit <= arm:
            continue
        gpu_end = preceding(gpu_wait_ends, arm, commit)
        results['te_to_composer_commit'].append((commit-edge)*1000)
        results['composer_commit_to_dss_arm'].append((arm-commit)*1000)
        row = {'te': edge, 'commit': commit, 'arm': arm}
        if gpu_end is not None:
            results['composer_commit_to_gpu_wait_end'].append((gpu_end-commit)*1000)
            results['gpu_wait_end_to_dss_arm'].append((arm-gpu_end)*1000)
            row['gpu_wait_end'] = gpu_end
        rows.append(row)
    if len(rows) < 2:
        raise ValueError('not enough paired TE/commit/arm sequences')
    results['wait_prior_frame_presented'] = [v*1000 for v in wait_slices]
    return {'trace_entries': entries,
            'surfaceflinger_pid': sf_pid, 'composer_pid': composer_pid, 'dss_arms': len(arms),
            'matched_te_commit_arm': len(rows),
            'matched_gpu_wait_end': sum('gpu_wait_end' in r for r in rows),
            'durations': {k: stats(v) for k, v in results.items()},
            'first_three_pairs': rows[:3],
            'limits': ['Nearest temporal matches do not establish a shared frame ID or fence identity.',
                       'GPU wait completion is a SurfaceFlinger observer, not proof which fence unblocked DRM.',
                       'This is one short synthetic scroll with tracing overhead.',
                       'No event here proves prior-buffer DMA is retired.']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--clock', type=Path, required=True)
    p.add_argument('--surfaceflinger-pid', type=int, required=True)
    p.add_argument('--composer-pid', type=int, required=True)
    p.add_argument('--report', type=Path, required=True)
    a = p.parse_args()
    source, clock, dest = a.input.resolve(), a.clock.resolve(), a.report.resolve()
    if not source.is_relative_to(ROOT/'work') or not clock.is_relative_to(ROOT/'work') or not dest.is_relative_to(ROOT/'reports'):
        raise ValueError('invalid evidence location')
    raw = source.read_bytes()
    result = analyze(raw.decode(errors='replace'), clock.read_text(), a.surfaceflinger_pid, a.composer_pid)
    result.update(source=str(source.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest(),
                  clock_source=str(clock.relative_to(ROOT)), clock_sha256=hashlib.sha256(clock.read_bytes()).hexdigest())
    dest.write_text(json.dumps(result, indent=2)+'\n')
    print('COMPOSER_TIMELINE_ANALYZED', result['matched_te_commit_arm'], result['matched_gpu_wait_end'])

if __name__ == '__main__':
    main()
