#!/usr/bin/env python3
"""Check the observed IRQ/address sequence in the two-buffer reuse trial."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/kernel-ack-6.18/keymint-test-v84-device'


def identity(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    trace = WORK / 'display-irq-trace.txt'
    output = WORK / 'gpu-recycle-test.txt'
    log = WORK / 'gpu-recycle-dmesg.txt'
    text = trace.read_text()
    markers = {}
    events = []
    for line in text.splitlines():
        if match := re.search(r'\s(\d+\.\d+):.*GPU_RECYCLE_(BEGIN|END status=0)', line):
            assert match[2] not in markers
            markers[match[2]] = float(match[1])
        if match := re.search(r'\s(\d+\.\d+):.*lya_dss_irq events=([0-9a-f]{8}) rdma=([0-9a-f]{8})', line):
            events.append((float(match[1]), int(match[2], 16), int(match[3], 16)))
    assert set(markers) == {'BEGIN', 'END status=0'} and markers['BEGIN'] < markers['END status=0']
    selected = [event for event in events if markers['BEGIN'] <= event[0] <= markers['END status=0']]
    changes = []
    for event in selected:
        if not changes or changes[-1][2] != event[2]:
            changes.append(event)
    assert [x[2] for x in changes] == [0x37623800] + [0x90a00000, 0x91c00000] * 4
    frames = []
    for i, (when, bits, address) in enumerate(changes[1:], 1):
        assert bits & 0x80
        next_time = changes[i + 1][0] if i + 1 < len(changes) else markers['END status=0']
        ends = [e for e in selected if when < e[0] < next_time and e[2] == address and e[1] & 2]
        assert ends, f'No distinct FRAME_END for frame {i}'
        frames.append({'address': f'0x{address:08x}', 'active_start_s': when,
                       'frame_end_s': ends[0][0], 'frame_end_bits': f'0x{ends[0][1]:08x}'})
    result_text = output.read_text()
    assert 'GPU_KMS_RENDERER Mali-G76 MC10 (Panfrost)' in result_text
    assert len(re.findall(r'^GPU_KMS_RECYCLE_FRAME \d+ ', result_text, re.M)) == 6
    assert 'GPU_KMS_RECYCLE_FENCE_AND_RENDER_PASSED' in result_text
    assert len(re.findall(r'^GPU_KMS_FLIP_EVENT ', result_text, re.M)) == 7
    kernel = log.read_text()
    assert len(re.findall(r'lya-dss: direct diagnostic programmed addr=', kernel)) == 8
    assert 'direct diagnostic update failed' not in kernel and 'WARNING: CPU:' not in kernel
    report = {'status': 'two_buffers_reused_six_times_with_irq_and_fence_checks',
              'test_window_s': markers, 'irq_events_in_window': len(selected), 'frames': frames,
              'trace': identity(trace), 'test_output': identity(output), 'kernel_log': identity(log),
              'limits': ['Six reuses do not prove safety or performance under all workloads.',
                         'Android SurfaceFlinger has not yet exercised this path.']}
    (ROOT / 'reports/ack-dss-recycle-v84-device.json').write_text(json.dumps(report, indent=2) + '\n')
    print('DSS_RECYCLE_DEVICE_TRACE_VERIFIED')


if __name__ == '__main__':
    main()
