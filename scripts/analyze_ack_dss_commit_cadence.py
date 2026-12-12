#!/usr/bin/env python3
"""Summarize direct-address log cadence, not Android presented-frame times."""
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / 'work/kernel-ack-6.18/keymint-test-v90-device/dmesg-photo-page.txt'
REPORT = ROOT / 'reports/ack-dss-commit-cadence-v90.json'


def main():
    raw = LOG.read_bytes()
    pattern = re.compile(r'\[\s*(\d+\.\d+)\] lya-dss: direct diagnostic programmed '
                         r'addr=([0-9a-f]+) stride=(\d+) active_seq=(\d+)')
    records = [(float(m[1]), int(m[2], 16), int(m[3]), int(m[4]))
               for line in raw.decode(errors='replace').splitlines() if (m := pattern.search(line))]
    assert len(records) > 1 and all(a[0] < b[0] for a, b in zip(records, records[1:]))
    gaps = [(b[0] - a[0]) * 1000 for a, b in zip(records, records[1:])]
    bursts, current = [], [records[0]]
    for a, b in zip(records, records[1:]):
        if b[0] - a[0] >= 0.2:
            bursts.append(current)
            current = []
        current.append(b)
    bursts.append(current)
    longest = max(bursts, key=len)
    burst_gaps = [(b[0] - a[0]) * 1000 for a, b in zip(longest, longest[1:])]
    def percentile(values, q):
        ordered = sorted(values)
        return round(ordered[round((len(ordered) - 1) * q)], 3)
    assert burst_gaps
    report = {
        'source': {'path': str(LOG.relative_to(ROOT)), 'sha256': hashlib.sha256(raw).hexdigest()},
        'records': len(records), 'all_intervals': len(gaps),
        'all_interval_median_ms': round(statistics.median(gaps), 3),
        'all_interval_p90_ms': percentile(gaps, 0.9),
        'burst_definition': 'consecutive log records separated by less than 200 ms',
        'longest_burst_records': len(longest),
        'longest_burst_start_s': longest[0][0], 'longest_burst_end_s': longest[-1][0],
        'longest_burst_median_ms': round(statistics.median(burst_gaps), 3),
        'longest_burst_p90_ms': percentile(burst_gaps, 0.9),
        'longest_burst_active_seq_steps': sorted({b[3] - a[3] for a, b in zip(longest, longest[1:])}),
        'limits': ['Programming-log intervals are not display presentation or Android frame times.',
                   'Filtered bursts exclude idle gaps and do not represent the complete user experience.',
                   'IRQ count does not prove safety of buffer retirement.']}
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print('DSS_COMMIT_CADENCE_ANALYZED')


if __name__ == '__main__':
    main()
