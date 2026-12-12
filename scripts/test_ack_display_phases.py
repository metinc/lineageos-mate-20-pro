#!/usr/bin/env python3
"""Exercise phase correlation against missing, coalesced and mismatched events."""
import unittest
from analyze_ack_display_phases import analyze


def line(t, event):
    return f'worker-1 [000] ..... {t:.6f}: x: {event}\n'


class PhaseTest(unittest.TestCase):
    def test_separate_events_and_irq_without_matching_address(self):
        trace = ''.join([
            line(1, 'lya_ldi_window irq_ctrl=00000001 stopped=1'),
            line(1.001, 'lya_frame_observe arm addr=1000'),
            line(1.010, 'lya_dss_irq events=00001000 rdma=2000'),
            line(1.020, 'lya_dss_irq events=00000080 rdma=2000'),
            line(1.030, 'lya_dss_irq events=00001080 rdma=1000'),
            line(1.031, 'lya_pacing latch addr=1000 stride=00000001'),
            line(1.040, 'lya_dss_irq events=00000102 rdma=1000'),
            line(1.0401, 'lya_frame_observe complete addr=1000'),
        ])
        r = analyze(trace.encode())
        self.assertEqual(r['complete_transactions'], 1)
        self.assertEqual(r['event_counts']['first_active_start_old_address'], 1)
        self.assertEqual(r['event_counts']['te_irqs_strictly_before_matching_start_1'], 1)
        self.assertEqual(r['arm_to_first_matching_active_start_median_ms'], 29.0)
        self.assertEqual(r['latch_readback_to_complete_median_ms'], 9.1)

    def test_partial_replaced_and_coalesced(self):
        trace = ''.join([
            line(1, 'lya_frame_observe complete addr=3000'),
            line(2, 'lya_frame_observe arm addr=1000'),
            line(3, 'lya_frame_observe arm addr=2000'),
            line(3.1, 'lya_dss_irq events=00000082 rdma=2000'),
            line(3.2, 'lya_frame_observe complete addr=2000'),
            line(4, 'lya_frame_observe arm addr=3000'),
        ])
        r = analyze(trace.encode())
        self.assertEqual(r['unmatched_completions'], 1)
        self.assertEqual(r['overwritten_arms'], 1)
        self.assertTrue(r['pending_at_end'])
        self.assertEqual(r['matching_active_start_samples'], 0)
        self.assertIsNone(r['arm_to_first_matching_active_start_median_ms'])


if __name__ == '__main__':
    unittest.main()
