#!/usr/bin/env python3
"""Summarize observed DWC3 resume/rebind ordering without inferring a fix."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def analyze(path):
    data = path.read_bytes()
    text = data.decode()
    end = re.findall(r'([0-9.]+): suspend_resume: machine_suspend\[1\] end', text)
    if len(end) != 1:
        raise ValueError('Expected exactly one completed machine-suspend interval')
    resume = float(end[0])
    timeline = []
    for line in text.splitlines():
        match = re.search(r'([0-9.]+): (dwc3_.*)', line)
        if not match or float(match[1]) < resume:
            continue
        event = match[2]
        if not any(token in event for token in (
                'Start New Configuration', 'Reset [', 'Connection Done [',
                'dwc3_ctrl_req:')):
            continue
        timeline.append({'time': float(match[1]),
                         'after_resume': round(float(match[1]) - resume, 6),
                         'task': line.split('[', 1)[0].strip(), 'event': event})
    first_connection = next((x for x in timeline if 'Connection Done [' in x['event']), None)
    first_setup = next((x for x in timeline if 'dwc3_ctrl_req:' in x['event']), None)
    header = re.search(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)', text)
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(),
            'machine_resume': resume,
            'buffer_counts': list(map(int, header.groups())) if header else None,
            'first_setup_after_resume': first_setup['after_resume'] if first_setup else None,
            'init_restart_after_first_connection': bool(first_connection and any(
                x['task'].startswith('init-1') and
                'Start New Configuration' in x['event'] and
                x['time'] > first_connection['time'] for x in timeline)),
            'init_restart_before_first_setup_after_connection': bool(
                first_connection and first_setup and any(
                    x['task'].startswith('init-1') and
                    'Start New Configuration' in x['event'] and
                    first_connection['time'] < x['time'] < first_setup['time']
                    for x in timeline)),
            'timeline': timeline,
            'scope': 'Observed trace order only; no causal or hardware-success inference.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('traces', nargs='+', type=Path)
    args = parser.parse_args()
    print(json.dumps([analyze(path) for path in args.traces], indent=2))


if __name__ == '__main__':
    main()
