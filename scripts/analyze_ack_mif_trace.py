#!/usr/bin/env python3
"""Summarize read-only MIF snapshots; do not infer buffer retirement."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

PATTERN = re.compile(r'lya_mif phase=(before|active|retire) row0=([0-9a-f]{8}(?:,[0-9a-f]{8}){3}) row6=([0-9a-f]{8}(?:,[0-9a-f]{8}){3})')


def summarize(source):
    groups = defaultdict(lambda: {'rows': Counter(), 'mask_nonzero': [0, 0]})
    count = 0
    for match in PATTERN.finditer(source):
        phase, row0, row6 = match.groups()
        values = [[int(v, 16) for v in row.split(',')] for row in (row0, row6)]
        entry = groups[phase]
        entry['rows'][row0 + ' / ' + row6] += 1
        for index, row in enumerate(values):
            if any(value & 0x1f for value in row):
                entry['mask_nonzero'][index] += 1
        count += 1
    if not count:
        raise ValueError('no MIF diagnostic records')
    return {'snapshots': count, 'phases': {key: {'count': sum(value['rows'].values()),
            'row0_or_mask_0x1f_nonzero': value['mask_nonzero'][0],
            'row6_or_mask_0x1f_nonzero': value['mask_nonzero'][1],
            'distinct_register_sets': dict(sorted(value['rows'].items()))}
            for key, value in sorted(groups.items())},
            'limits': ['These are sparse software-timed samples, not continuous bus monitoring.',
                       'The Huawei mask was used in a channel reset sequence, not proven for live scanout.',
                       'A zero snapshot does not prove completion of old-buffer DMA or justify fence signalling.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    data = args.input.read_bytes()
    report = {'source': str(args.input), 'sha256': hashlib.sha256(data).hexdigest(),
              **summarize(data.decode())}
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print('MIF_TRACE_ANALYZED', report['snapshots'], ','.join(report['phases']))


if __name__ == '__main__':
    main()
