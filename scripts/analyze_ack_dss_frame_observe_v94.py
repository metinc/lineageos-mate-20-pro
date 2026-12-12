#!/usr/bin/env python3
"""Compare the first ordered frame observation with the existing retirement log."""
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/kernel-ack-6.18/keymint-test-v94-device'


def identity(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    trace, log, output = (WORK / n for n in
                          ('frame-observe-trace.txt', 'gpu-diagnostic-dmesg.txt', 'gpu-recycle-test.txt'))
    observed = [(float(m[1]), m[2], m[3]) for line in trace.read_text().splitlines()
                if (m := re.search(r'\s(\d+\.\d+):.*lya_frame_observe (arm|complete) addr=([0-9a-f]{8})', line))]
    commits = [(float(m[1]), m[2]) for line in log.read_text().splitlines()
               if (m := re.search(r'\[\s*(\d+\.\d+)\] lya-dss: direct diagnostic programmed addr=([0-9a-f]{8})', line))]
    assert len(observed) == 16 and len(commits) == 8
    assert 'GPU_KMS_RECYCLE_FENCE_AND_RENDER_PASSED' in output.read_text()
    rows = []
    for i, (commit_t, address) in enumerate(commits):
        arm, done = observed[2*i:2*i+2]
        assert arm[1:] == ('arm', address) and done[1:] == ('complete', address)
        assert arm[0] < done[0] <= commit_t < done[0] + .01
        rows.append({'address': '0x' + address, 'arm_s': arm[0], 'observed_complete_s': done[0],
                     'programmed_log_s': commit_t, 'arm_to_complete_ms': round((done[0]-arm[0])*1000, 3),
                     'complete_to_log_ms': round((commit_t-done[0])*1000, 3)})
    result = {'status': 'ordered_frame_observation_coincides_with_existing_completion',
              'trace': identity(trace), 'kernel_log': identity(log), 'gpu_test': identity(output),
              'frames': rows, 'median_arm_to_complete_ms': statistics.median(r['arm_to_complete_ms'] for r in rows),
              'median_complete_to_log_ms': statistics.median(r['complete_to_log_ms'] for r in rows),
              'limits': ['Eight frames are a small native diagnostic sample.',
                         'The programmed log follows the existing predecessor-retirement call.',
                         'Event and register observations alone do not prove previous DMA reads have retired.',
                         'No Android scrolling or optimized release path is tested.']}
    (ROOT / 'reports/ack-dss-frame-observe-v94-device.json').write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_FRAME_OBSERVATION_V94_ANALYZED')


if __name__ == '__main__':
    main()
