#!/usr/bin/env python3
"""Join scanout producer-fence children to matching GPU scheduler jobs."""
import argparse
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from analyze_ack_dss_fence_timeline import FENCE, LINE
from analyze_ack_fence_children import analyze as analyze_fences

ROOT = Path(__file__).resolve().parents[1]
JOB = re.compile(r'drm_sched_job_(queue|run|done): .*?fence=(\d+):(\d+)(?:[ ,]|$)')
DEP = re.compile(r'drm_sched_job_(add_dep|unschedulable): fence=(\d+):(\d+) depends on (?:unsignalled )?fence=(\d+):(\d+)')


def stats(values):
    values = sorted(values)
    if not values:
        return {'count': 0}
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values)-1)*.9)], 3)}


def analyze(raw, clock, max_arm_gap_ms=5):
    fences = analyze_fences(raw, clock, include_joins=True, max_arm_gap_ms=max_arm_gap_ms)
    jobs, dependencies = {}, {}
    signals = defaultdict(list)
    for line in raw.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        timestamp, text = float(m[3]), m[4]
        fence_event = FENCE.match(text)
        if fence_event and fence_event[1] == 'signaled':
            signals[(int(fence_event[4]), int(fence_event[5]))].append(
                (timestamp, fence_event[2], fence_event[3]))
        event = JOB.match(text)
        if event:
            kind, context, sequence = event.groups()
            key = (int(context), int(sequence))
            if kind in jobs.setdefault(key, {}):
                raise ValueError('duplicate scheduler event for job')
            jobs[key][kind] = timestamp
            continue
        event = DEP.match(text)
        if event:
            kind, context, sequence, dep_context, dep_sequence = event.groups()
            dependencies.setdefault((int(context), int(sequence)), []).append(
                (kind, int(dep_context), int(dep_sequence), timestamp))
    def dep_signals(key, job):
        result = []
        for kind, context, sequence, dep_ts in dependencies.get(key, []):
            if kind != 'add_dep':
                continue
            candidates = [s for s in signals[(context, sequence)]
                          if job['queue'] <= s[0] <= job['run']]
            if candidates:
                signal = candidates[-1]
                result.append({'context': context, 'seqno': sequence,
                               'driver': signal[1], 'timeline': signal[2],
                               'queue_to_signal_ms': round((signal[0]-job['queue'])*1000, 3),
                               'signal_to_run_ms': round((job['run']-signal[0])*1000, 3)})
        return result

    rows = []
    for fence in fences['joins']:
        children = [x for x in fence['children'] if x.get('observed_signal')]
        if not children:
            continue
        late = max(children, key=lambda x: x['signal_s'])
        key = (late['context'], late['seqno'])
        job = jobs.get(key, {})
        if not all(k in job for k in ('queue', 'run', 'done')):
            continue
        if not job['queue'] <= job['run'] <= job['done'] <= late['signal_s'] <= fence['wait_end_s']:
            raise ValueError('inconsistent scheduler/fence event ordering')
        observed_dependencies = dep_signals(key, job)
        predecessors = []
        for dep in observed_dependencies:
            pred_key = (dep['context'], dep['seqno'])
            pred = jobs.get(pred_key, {})
            if all(k in pred for k in ('queue', 'run', 'done')) and pred['queue'] <= pred['run'] <= pred['done'] <= job['run']:
                predecessors.append({'context': pred_key[0], 'seqno': pred_key[1],
                                     'queue_to_run_ms': round((pred['run']-pred['queue'])*1000, 3),
                                     'run_to_done_ms': round((pred['done']-pred['run'])*1000, 3),
                                     'observed_dependency_signals': dep_signals(pred_key, pred)})
        rows.append({'context': key[0], 'seqno': key[1],
                     'queue_to_run_ms': round((job['run']-job['queue'])*1000, 3),
                     'run_to_done_ms': round((job['done']-job['run'])*1000, 3),
                     'queue_to_done_ms': round((job['done']-job['queue'])*1000, 3),
                     'wait_ms': fence['wait_ms'], 'observed_dependency_signals': observed_dependencies,
                     'gpu_predecessors': predecessors,
                     'unschedulable_events': sum(d[0] == 'unschedulable' for d in dependencies.get(key, []))})
    if len(rows) < 2:
        raise ValueError('not enough complete scheduler and fence joins')
    return {'matched_wait_parents': len(fences['joins']), 'matched_late_child_jobs': len(rows),
            'contexts': dict(Counter(str(r['context']) for r in rows)),
            'queue_to_run': stats([r['queue_to_run_ms'] for r in rows]),
            'run_to_done': stats([r['run_to_done_ms'] for r in rows]),
            'queue_to_done': stats([r['queue_to_done_ms'] for r in rows]),
            'wait': stats([r['wait_ms'] for r in rows]),
            'jobs_with_unschedulable_event': sum(r['unschedulable_events'] > 0 for r in rows),
            'jobs_with_gpu_predecessor': sum(bool(r['gpu_predecessors']) for r in rows),
            'gpu_predecessor_queue_to_run': stats([x['queue_to_run_ms'] for r in rows for x in r['gpu_predecessors']]),
            'gpu_predecessor_run_to_done': stats([x['run_to_done_ms'] for r in rows for x in r['gpu_predecessors']]),
            'jobs_with_predecessor_crtc_signal': sum(any(d['driver']=='lya-boot-display' for x in r['gpu_predecessors'] for d in x['observed_dependency_signals']) for r in rows),
            'predecessor_crtc_signal_to_run': stats([d['signal_to_run_ms'] for r in rows for x in r['gpu_predecessors'] for d in x['observed_dependency_signals'] if d['driver']=='lya-boot-display']),
            'jobs_with_lya_dss_signal_during_queue': sum(any(d['driver']=='lya-dss' for d in r['observed_dependency_signals']) for r in rows),
            'lya_dss_queue_to_signal': stats([d['queue_to_signal_ms'] for r in rows for d in r['observed_dependency_signals'] if d['driver']=='lya-dss']),
            'lya_dss_signal_to_job_run': stats([d['signal_to_run_ms'] for r in rows for d in r['observed_dependency_signals'] if d['driver']=='lya-dss']),
            'first_three_jobs': rows[:3],
            'limits': ['Run-to-done includes scheduler, driver and interrupt handling, not only physical GPU execution.',
                       'The last observed child is selected from captured signals; earlier unobserved events are possible.',
                       'Same-worker wait-to-arm association is temporal and lacks a shared DRM atomic-state ID.',
                       'The display trace uses truncated 32-bit fence IDs; wraparound could cause collisions.',
                       'Dependency signals seen during the queue interval do not prove which dependency is critical or when omitted dependencies were signaled.',
                       'One short synthetic scroll with tracing overhead; no DMA-retirement proof.']}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--clock', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--max-arm-gap-ms', type=float, default=5)
    a=p.parse_args()
    src, clk, dst=a.input.resolve(), a.clock.resolve(), a.report.resolve()
    if not src.is_relative_to(ROOT/'work') or not clk.is_relative_to(ROOT/'work') or not dst.is_relative_to(ROOT/'reports'):
        raise ValueError('invalid evidence path')
    raw=src.read_bytes()
    if not 0 < a.max_arm_gap_ms <= 20:
        raise ValueError('max arm gap must be in (0, 20] ms')
    result=analyze(raw.decode(errors='replace'), clk.read_text(), max_arm_gap_ms=a.max_arm_gap_ms)
    result['max_arm_gap_ms'] = a.max_arm_gap_ms
    result.update(source=str(src.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest(),
                  clock_source=str(clk.relative_to(ROOT)), clock_sha256=hashlib.sha256(clk.read_bytes()).hexdigest())
    dst.write_text(json.dumps(result, indent=2)+'\n')
    print('GPU_SCHEDULER_JOBS_ANALYZED', result['matched_late_child_jobs'])

if __name__=='__main__':
    main()
