#!/usr/bin/env python3
"""Explain observed porch predicates without changing the programming policy."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import statistics


def analyze(raw, allow_vbp_vsw=False):
    text = raw.decode()
    pattern = re.compile(
        r'lya_porch sample gated=(\d+) age_ns=(-?\d+) '
        r'end=(\d+)/(\d+) active=(\d+)/(\d+) drain=(\d+)/(\d+) '
        r'addr=([0-9a-f]+)/([0-9a-f]+) state=([0-9a-f]+) '
        r'enabled=(\d+) available=(\d+) pending=([0-9a-f]+)')
    stages, reasons, states, examples, ages = Counter(), Counter(), Counter(), [], []
    phase = None
    reasons_by_stage = {}
    blanking_states = (2, 4, 0x40) if allow_vbp_vsw else (0x40,)
    for match in pattern.finditer(text):
        v = match.groups()
        gated, age, end, token_end, active, token_active, drain, token_drain = map(int, v[:8])
        address, token_address, state = (int(x, 16) for x in v[8:11])
        enabled, available = map(int, v[11:13])
        pending = int(v[13], 16)
        phase = 0 if not gated else None if phase is None else phase + 1
        stage = ('before_gate', 'before_stop', 'after_stop')[phase] if phase in (0, 1, 2) else 'unknown'
        stages[stage] += 1
        failed = []
        if not token_address or not token_end or not token_drain:
            failed.append('missing_token')
        if not available:
            failed.append('unavailable')
        if end != token_end:
            failed.append('end_changed')
        if active != token_active:
            failed.append('active_changed')
        if drain != token_drain:
            failed.append('drain_changed')
        if address != token_address:
            failed.append('address_changed')
        if age < 0:
            failed.append('future_token')
        elif age > 500000:
            failed.append('expired')
        if pending & 0x1086:
            failed.append('pending_event')
        if phase is not None and ((phase == 2 and enabled) or
                                  (phase < 2 and (not enabled or state not in blanking_states))):
            failed.append('hardware_state')
        if phase == 0:
            reasons.update(failed or ['matched'])
            states[f'{state:08x}'] += 1
            if token_address and token_end and token_drain:
                ages.append(age)
            if len(examples) < 5:
                examples.append({'age_ns': age, 'state': f'{state:08x}',
                                 'enabled': enabled, 'reasons': failed,
                                 'sequences': {'end': [end, token_end],
                                               'active': [active, token_active],
                                               'drain': [drain, token_drain]}})
        reasons_by_stage.setdefault(stage, Counter()).update(failed or ['matched'])
    assert stages, 'No porch samples in trace'
    overflow = re.search(r'entries-in-buffer/entries-written: (\d+)/(\d+)', text)
    return {
        'sha256': hashlib.sha256(raw).hexdigest(),
        'allowed_blanking_states': [f'{state:08x}' for state in blanking_states],
        'retained_written': list(map(int, overflow.groups())) if overflow else None,
        'samples_by_stage': dict(stages), 'first_sample_reasons': dict(reasons),
        'reasons_by_stage': {key: dict(value) for key, value in reasons_by_stage.items()},
        'first_sample_vstates': dict(states), 'accepted': text.count('lya_porch accepted'),
        'recorded_token_age_ns': {'count': len(ages), 'min': min(ages),
                                  'median': statistics.median(ages), 'max': max(ages)} if ages else {'count': 0},
        'first_examples': examples,
        'limits': ['Reasons can overlap; these are observed predicates, not independent causes.',
                   'Trace overhead can affect a short programming opportunity.',
                   'Unknown stages can occur at a capture boundary; no hardware-state predicate is inferred for them.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--allow-vbp-vsw', action='store_true')
    args = parser.parse_args()
    print(json.dumps({'trace': str(args.trace), **analyze(args.trace.read_bytes(), args.allow_vbp_vsw)}, indent=2))


if __name__ == '__main__':
    main()
