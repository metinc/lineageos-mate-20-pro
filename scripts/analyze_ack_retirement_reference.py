#!/usr/bin/env python3
"""Compare pinned Huawei synchronization paths with the existing ACK trace.

This records source facts and observed IRQ order; it does not infer DMA idle.
"""
import collections
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARMONY = ROOT / 'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel/drivers/video/fbdev/hisi/dss'
OLD = ROOT / 'work/kernel/source/drivers/video/fbdev/hisi/dss'
TRACE = ROOT / 'work/kernel-ack-6.18/keymint-test-v127-device/four-buffer-trace.txt'
OUT = ROOT / 'reports/ack-dss-retirement-reference-v127.json'
FILES = [HARMONY / 'hisi_fb_buf_sync.c', HARMONY / 'hisi_fb_isr.c',
         HARMONY / 'hisi_overlay_online.c', OLD / 'hisi_fb_buf_sync.c',
         OLD / 'hisi_fb_isr.c', ROOT / 'device/huawei/lya/ack/display/lya-dss-hold.inc',
         ROOT / 'device/huawei/lya/ack/display/lya-dss-frame-observe.h',
         ROOT / 'device/huawei/lya/ack/display/lya-dss-irq.h', TRACE, Path(__file__).resolve()]


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require(path, *patterns):
    text = path.read_text()
    for pattern in patterns:
        if not re.search(pattern, text, re.S):
            raise ValueError(f'{path}: missing {pattern}')


require(FILES[0], r'if \(node->timeline >= 2\)', r'if \(buf_sync_ctrl->layerbuf_flushed\)\s*node->timeline\+\+',
        r'buf_sync_ctrl->threshold = 0;', r'buf_sync_ctrl->retire_threshold = 0;',
        r'value = buf_sync_ctrl->timeline_max \+ buf_sync_ctrl->threshold \+ 1;')
require(FILES[1], r'dss_te_vsync_isr_handle_base.*?buf_sync_signal\(dpufd\)',
        r'is_mipi_cmd_panel\(dpufd\).*?isr_te_vsync = BIT_LCD_TE0_PIN;.*?isr_te_vsync = BIT_VSYNC;.*?dss_te_vsync_isr_handle\(dpufd\)')
require(FILES[2], r'dpufb_buf_sync_create_fence\(.*?refresh\+\+.*?hisi_online_play_cmdlist_start\(',
        r'dpufb_layerbuf_flush\(dpufd, &lock_list\)')
require(FILES[3], r'node->timeline >= 2', r'layerbuf_flushed.*?node->timeline\+\+')
require(FILES[4], r'is_mipi_cmd_panel\(hisifd\).*?BIT_LCD_TE0_PIN.*?BIT_VSYNC', r'buf_sync_signal\(hisifd\)')
require(FILES[5], r'new_slot->completed_epoch - slot->completed_epoch < 2')
require(FILES[6], r'coalesced start/end does not encode their ordering')
require(FILES[7], r'LYA_DSS_IRQ_TE BIT\(12\)')

stamp = re.compile(r'\s(\d+\.\d+):')
transaction = re.compile(r'lya_frame_observe (arm|complete) addr=([0-9a-f]+)')
irq = re.compile(r'lya_dss_irq events=([0-9a-f]+) rdma=([0-9a-f]+)')
pending = None
rows = []
overwritten = unmatched = 0
for line in TRACE.read_text(errors='replace').splitlines():
    time = stamp.search(line)
    if not time:
        continue
    event = transaction.search(line)
    if event and event[1] == 'arm':
        overwritten += pending is not None
        pending = {'address': event[2], 'te': 0, 'te_start': 0, 'te_end': 0}
        continue
    if pending is not None:
        match = irq.search(line)
        if match:
            bits = int(match[1], 16)
            if bits & (1 << 12):
                pending['te'] += 1
                pending['te_start'] += bool(bits & (1 << 7))
                pending['te_end'] += bool(bits & (1 << 1))
    if event and event[1] == 'complete':
        if pending is not None and event[2] == pending['address']:
            rows.append(pending)
            pending = None
        else:
            unmatched += 1

if not rows:
    raise ValueError('No matched transactions; do not report an empty analysis')
result = {
    'status': 'source_and_saved_trace_compared_not_physical_dma_retirement_proof',
    'inputs': {str(p.relative_to(ROOT)): digest(p) for p in FILES},
    'reference_observations': [
        'Both local HarmonyOS 4 and older Huawei source retain layer-buffer references until the per-node timeline reaches two.',
        'On command-mode panels the Huawei TE handler calls buffer sync; the flushed flag allows at most one per-node increment at that handler before the next flush.',
        'Huawei release and retire fences use separate timelines from layer-buffer reference lifetime. The visible default thresholds are zero; this is not proof of a physical DMA idle indication.',
        'The ACK experiment instead counts two later completed, distinct submissions; it is not an exact implementation of the Huawei TE/flush protocol.'
    ],
    'saved_v127_trace': {
        'matched_arm_complete_transactions': len(rows),
        'overwritten_arms': overwritten, 'unmatched_completions': unmatched,
        'pending_at_end': pending is not None,
        'te_events_between_arm_and_completion': dict(sorted(collections.Counter(str(x['te']) for x in rows).items())),
        'coalesced_te_and_active_start_irqs': sum(x['te_start'] for x in rows),
        'coalesced_te_and_frame_end_irqs': sum(x['te_end'] for x in rows),
    },
    'limitations': [
        'IRQ status can coalesce and trace entries can be lost; relative order within one status word is unknown.',
        'RDMA address readback is a register observation, not a current bus transaction address.',
        'Neither reference code nor this trace independently verifies physical DMA quiescence or justifies weakening retention.'
    ]
}
OUT.write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result['saved_v127_trace'], indent=2))
