#!/usr/bin/env python3
"""Summarize complete DRM scheduler jobs in a lossless global-clock trace."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics

ROOT = Path(__file__).resolve().parents[1]
HEADER = re.compile(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)')
EVENT = re.compile(r'\s(\d+\.\d+):\s+drm_sched_job_(queue|run|done):.*?fence=(\d+):(\d+)(?:[ ,]|$)')


def summary(values):
    values = sorted(values)
    if not values:
        return {'count': 0}
    return {'count': len(values), 'median_ms': round(statistics.median(values), 3),
            'p90_ms': round(values[round((len(values) - 1) * .9)], 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--clock', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    source, clock, report = (p.resolve() for p in (args.input, args.clock, args.report))
    assert source.is_relative_to(ROOT / 'work') and clock.is_relative_to(ROOT / 'work')
    assert report.is_relative_to(ROOT / 'reports')
    raw, clk = source.read_bytes(), clock.read_bytes()
    assert b'[global]' in clk
    text = raw.decode(errors='replace')
    header = HEADER.search(text)
    assert header and header[1] == header[2], 'trace missing or lost entries'
    jobs = defaultdict(dict)
    for line in text.splitlines():
        event = EVENT.search(line)
        if event:
            timestamp, kind, context, sequence = event.groups()
            key = (context, sequence)
            assert kind not in jobs[key], f'duplicate scheduler event {key} {kind}'
            jobs[key][kind] = float(timestamp)
    complete = [j for j in jobs.values() if all(k in j for k in ('queue', 'run', 'done'))
                and j['queue'] <= j['run'] <= j['done']]
    assert complete, 'no complete jobs'
    result = {'source': str(source.relative_to(ROOT)), 'trace_sha256': hashlib.sha256(raw).hexdigest(),
              'clock': str(clock.relative_to(ROOT)), 'clock_sha256': hashlib.sha256(clk).hexdigest(),
              'complete_job_count': len(complete),
              'queue_to_run': summary([(j['run'] - j['queue']) * 1000 for j in complete]),
              'run_to_done': summary([(j['done'] - j['run']) * 1000 for j in complete]),
              'limitations': ['Jobs from all traced GPU clients are aggregated and not matched to specific application frames.',
                              'Queue and execution times alone do not identify the cause of buffer dequeue waits.',
                              'The short synthetic scroll and tracing overhead limit generalization.']}
    report.write_text(json.dumps(result, indent=2) + '\n')
    print('GPU_SCHEDULER_TRACE_ANALYZED', len(complete))


if __name__ == '__main__':
    main()
