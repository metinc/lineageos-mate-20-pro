#!/usr/bin/env python3
"""Correlate retained display fences with Panfrost scheduler dependencies.

Only recorded fence identities and scheduler events are compared. This does
not establish which physical pages a GPU job accesses or when DSS stops DMA.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from analyze_ack_dss_fence_timeline import FENCE, HEADER, LINE
from analyze_ack_gpu_jobs import DEP, JOB

ROOT = Path(__file__).resolve().parents[1]


def identity(path):
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    return {'path': str(path.relative_to(ROOT)), 'sha256': digest}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--clock', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    a = p.parse_args()
    trace, clock, report = a.input.resolve(), a.clock.resolve(), a.report.resolve()
    if not trace.is_relative_to(ROOT / 'work') or not clock.is_relative_to(ROOT / 'work') or not report.is_relative_to(ROOT / 'reports'):
        raise ValueError('paths outside the workspace evidence directories')
    raw = trace.read_text(errors='replace')
    header = HEADER.search(raw)
    if '[global]' not in clock.read_text() or not header or header[1] != header[2]:
        raise ValueError('global clock and a trace without ring-buffer loss are required')
    signals, deps, jobs = defaultdict(list), [], defaultdict(dict)
    last = -1.0
    for line in raw.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        ts, msg = float(m[3]), m[4]
        if ts < last:
            raise ValueError('nonmonotonic trace')
        last = ts
        f = FENCE.match(msg)
        if f and f[1] == 'signaled' and f[2] == 'lya-dss':
            signals[(int(f[4]), int(f[5]))].append(ts)
        dep = DEP.match(msg)
        if dep and dep[1] == 'add_dep':
            deps.append(((int(dep[2]), int(dep[3])), (int(dep[4]), int(dep[5])), ts))
        job = JOB.match(msg)
        if job:
            kind, context, seq = job.groups()
            key = (int(context), int(seq))
            if kind in jobs[key]:
                raise ValueError('duplicate scheduler identity')
            jobs[key][kind] = ts

    counts = Counter()
    examples = []
    for job_id, fence_id, observed in deps:
        times = signals.get(fence_id, [])
        if not times:
            continue
        if len(times) != 1:
            counts['ambiguous_signal_identity'] += 1
            continue
        signal = times[0]
        job = jobs.get(job_id, {})
        if 'run' not in job:
            counts['no_recorded_run'] += 1
            continue
        run = job['run']
        if run < observed:
            raise ValueError('scheduler run precedes the dependency snapshot')
        if signal <= observed:
            state = 'signal_before_dependency_observed'
        elif signal <= run:
            state = 'dependency_observed_before_signal_before_run'
        else:
            state = 'run_before_recorded_signal'
        counts[state] += 1
        if len(examples) < 5 or state == 'run_before_recorded_signal':
            examples.append({'job': list(job_id), 'display_fence': list(fence_id),
                             'dependency_observed_s': observed, 'signal_s': signal,
                             'job_run_s': run, 'ordering': state})
    if not counts:
        raise ValueError('no recorded GPU dependencies matched a display fence signal')
    inputs = [trace, clock, Path(__file__).resolve(),
              ROOT / 'scripts/analyze_ack_dss_fence_timeline.py',
              ROOT / 'scripts/analyze_ack_gpu_jobs.py',
              ROOT / 'work/kernel-ack-6.18/common/drivers/gpu/drm/scheduler/sched_entity.c',
              ROOT / 'work/kernel-ack-6.18/common/drivers/gpu/drm/panfrost/panfrost_job.c']
    result = {'status': 'recorded_display_fence_gpu_dependencies_analyzed',
              'inputs': [identity(path) for path in inputs],
              'matched_dependencies': dict(sorted(counts.items())), 'examples': examples,
              'limitations': [
                  'Only jobs and fence signals visible in this trace can be joined; missing matches do not prove absence of a dependency.',
                  'The scheduler dependency trace is emitted at job push, not necessarily when the dependency was originally added.',
                  'Trace fence IDs are truncated to 32 bits and might collide; duplicate signal identities are excluded.',
                  'A dependency match does not identify the physical buffer or prove a physical DMA retirement point.',
                  'This short trace covers one synthetic workload, not every Android producer or CPU write path.'
              ]}
    report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result['matched_dependencies'], sort_keys=True))


if __name__ == '__main__':
    main()
