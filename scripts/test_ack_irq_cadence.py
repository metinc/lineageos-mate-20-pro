#!/usr/bin/env python3
import unittest
from analyze_ack_irq_cadence import analyze


def line(t, bits, address=1):
    return f'task {t:.6f}: lya_dss_irq events={bits:08x} rdma={address:08x}\n'.encode()


class CadenceTest(unittest.TestCase):
    def test_pair_with_intervening_te(self):
        data = (line(1, 0x1080) + line(1.016, 0x1000) + line(1.017, 0x102) +
                line(1.032, 0x1000) + line(1.049, 0x102))
        r = analyze(data)
        p = r['separate_start_to_end_same_address']
        self.assertEqual(p['pairs'], 1)
        self.assertEqual(p['te_strictly_inside_counts'], {'1': 1})
        self.assertEqual(p['median_start_to_end_ms'], 17)
        self.assertEqual(p['median_start_to_first_inside_te_ms'], 16)
        self.assertEqual(r['te_events_between_consecutive_frame_ends'], {'1': 1})

    def test_unproven_and_combined_are_excluded(self):
        data = (line(1, 0x80) + line(1.01, 0x80) + line(1.02, 0x2, 2) +
                line(1.03, 0x82) + line(1.04, 0x80))
        p = analyze(data)['separate_start_to_end_same_address']
        self.assertEqual((p['pairs'], p['overwritten_starts'], p['mismatched_ends'],
                          p['coalesced_start_end_irqs'], p['pending_at_end']), (0, 1, 1, 1, True))
        self.assertIsNone(p['median_start_to_end_ms'])

    def test_unordered_trace_rejected(self):
        with self.assertRaises(ValueError):
            analyze(line(2, 0x1000) + line(1, 0x1000))


if __name__ == '__main__':
    unittest.main()
