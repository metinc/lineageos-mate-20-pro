#!/usr/bin/env python3
"""Summarize diagnostic cached ACTIVE_START checks, not DMA safety."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

PATTERN = re.compile(r'lya_vactive_token check seq=(\d+) consumed=(\d+) age_ns=(-?\d+) claimed=([01])')


def summarize(source):
    rows = [tuple(map(int, m.groups())) for m in PATTERN.finditer(source)]
    if not rows:
        raise ValueError('no vactive check records')
    counts = Counter()
    ages = []
    for seq, consumed, age, claimed in rows:
        if seq == 0:
            reason = 'no_sequence'
        elif seq <= consumed:
            reason = 'already_consumed'
        elif age < 0:
            reason = 'invalid_timestamp'
        elif age > 25_000_000:
            reason = 'too_old'
        else:
            reason = 'claimed'
        if bool(claimed) != (reason == 'claimed'):
            raise ValueError(f'inconsistent token record: {(seq, consumed, age, claimed)}')
        counts[reason] += 1
        if age >= 0:
            ages.append(age / 1_000_000)
    return {'checks': len(rows), 'reasons': dict(sorted(counts.items())),
            'age_ms': {'count': len(ages), 'median': round(median(ages), 3) if ages else None,
                       'max': round(max(ages), 3) if ages else None},
            'limits': ['Checks do not prove hardware is idle or an old buffer is safe to reuse.',
                       'The IRQ gate can expire an initially claimed token after this check.',
                       'Short synthetic samples are not production performance measurements.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    data = args.input.read_bytes()
    result = {'source': str(args.input), 'sha256': hashlib.sha256(data).hexdigest(),
              **summarize(data.decode())}
    args.report.write_text(json.dumps(result, indent=2) + '\n')
    print('VACTIVE_CHECKS_ANALYZED', result['checks'], result['reasons'])


if __name__ == '__main__':
    main()
