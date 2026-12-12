#!/usr/bin/env python3
"""Analyze observed DSS IRQ bits and RDMA address around two diagnostic frames."""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVENT = re.compile(r'\s(\d+\.\d+):.*lya_dss_irq events=([0-9a-f]{8}) rdma=([0-9a-f]{8})')
MARKER = re.compile(r'\s(\d+\.\d+):.*GPU_TWO_FRAME_(BEGIN|END status=0)')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--trace', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    trace = args.trace.resolve()
    report = args.report.resolve()
    assert trace.is_relative_to(ROOT / 'work') and report.is_relative_to(ROOT / 'reports')
    data = trace.read_bytes()
    markers, events = {}, []
    for line in data.decode().splitlines():
        if match := MARKER.search(line):
            assert match[2] not in markers
            markers[match[2]] = float(match[1])
        if match := EVENT.search(line):
            events.append((float(match[1]), int(match[2], 16), int(match[3], 16)))
    assert set(markers) == {'BEGIN', 'END status=0'} and markers['BEGIN'] < markers['END status=0']
    selected = [x for x in events if markers['BEGIN'] <= x[0] <= markers['END status=0']]
    transitions = []
    last = None
    for when, bits, address in selected:
        if address != last:
            transitions.append((when, bits, address))
            last = address
    # This analyzes the pinned two-buffer diagnostic, not arbitrary future runs.
    assert [x[2] for x in transitions] == [0x37623800, 0x90a00000, 0x91c00000]
    evidence = []
    for index, (when, bits, address) in enumerate(transitions[1:], 1):
        assert bits & 0x80, 'The first observed new address lacks ACTIVE_START'
        end_time = transitions[index + 1][0] if index + 1 < len(transitions) else markers['END status=0']
        ends = [x for x in selected if when < x[0] < end_time and x[2] == address and x[1] & 0x2]
        assert ends, 'No subsequent FRAME_END with the same address'
        end = ends[0]
        evidence.append({'address': f'0x{address:08x}', 'first_active_start_s': when,
                         'active_start_bits': f'0x{bits:08x}', 'frame_end_s': end[0],
                         'frame_end_bits': f'0x{end[1]:08x}'})
    result = {'status': 'two_frame_irq_order_observed_not_buffer_reuse_proof',
              'trace': {'path': str(trace.relative_to(ROOT)), 'sha256': hashlib.sha256(data).hexdigest()},
              'test_window_s': markers, 'events_in_window': len(selected), 'frames': evidence,
              'limits': ['Address/IRQ order does not itself prove all prior DMA reads have retired.',
                         'The submitted buffers were not reused and remain held until reboot.']}
    report.write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_TWO_FRAME_IRQ_ORDER_RECORDED')


if __name__ == '__main__':
    main()
