#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import collect_ack_ldi_config as collector


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'reports').mkdir()
        (self.root / 'work').mkdir()
        self.trial = self.root / 'reports/trial.json'
        self.trial.write_text(json.dumps({'boot_id': 'a' * 36, 'kernel_build_id': 'cafe'}))
        self.out = self.root / 'work/snapshot.json'
        self.args = ['collector', '--device-report', str(self.trial), '--output', str(self.out)]

    def test_only_allowlisted_reads_and_no_overwrite(self):
        calls = []
        def remote(*args):
            calls.append(args)
            self.assertEqual(args[:2], ('/system/bin/toybox', 'devmem'))
            self.assertEqual(len(args), 4)
            self.assertEqual(args[3], '4')
            self.assertIn(int(args[2], 16), {collector.BASE + x for x in collector.REGISTERS.values()})
            return b'0x12345678\n'
        with patch.object(collector, 'ROOT', self.root), patch.object(collector, 'run', side_effect=remote), \
             patch.object(collector, 'read_identity', return_value=('a' * 36, 'cafe')), \
             patch('sys.argv', self.args):
            collector.main()
            with self.assertRaises(FileExistsError):
                collector.main()
        self.assertEqual(len(calls), len(collector.REGISTERS) * 2)
        result = json.loads(self.out.read_text())
        self.assertEqual(result['changed_between_samples'], [])
        self.assertEqual(result['samples'][0]['ctrl'], 0x12345678)

    def test_identity_failure_does_not_read_registers(self):
        with patch.object(collector, 'ROOT', self.root), \
             patch.object(collector, 'read_identity', return_value=('b' * 36, 'cafe')), \
             patch.object(collector, 'run') as remote, patch('sys.argv', self.args):
            with self.assertRaises(ValueError):
                collector.main()
        remote.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_clock_register_requires_explicit_option(self):
        calls = []
        def remote(*args):
            calls.append(args)
            return b'0x00000145\n'
        with patch.object(collector, 'ROOT', self.root), patch.object(collector, 'run', side_effect=remote), \
             patch.object(collector, 'read_identity', return_value=('a' * 36, 'cafe')), \
             patch('sys.argv', self.args + ['--include-ldi-clock']):
            collector.main()
        self.assertEqual(sum(args[2] == hex(collector.MEDIA1_LDI0_CONFIG) for args in calls), 2)
        self.assertTrue(all(len(args) == 4 and args[3] == '4' for args in calls))
        self.assertEqual(json.loads(self.out.read_text())['samples'][0]['media1_ldi0_mux_div'], 0x145)

    def test_ppll2_registers_are_fixed_reads_only(self):
        # Huawei uses CRG for votes, but PMCTRL for the PLL lock register.
        self.assertEqual(collector.PPLL2_STATE['ppll2_ctrl0'], 0xfff31508)
        calls = []
        def remote(*args):
            calls.append(args)
            return b'0x00000020\n'
        with patch.object(collector, 'ROOT', self.root), patch.object(collector, 'run', side_effect=remote), \
             patch.object(collector, 'read_identity', return_value=('a' * 36, 'cafe')), \
             patch('sys.argv', self.args + ['--include-ppll2-state']):
            collector.main()
        addrs = [int(args[2], 16) for args in calls]
        for address in collector.PPLL2_STATE.values():
            self.assertEqual(addrs.count(address), 2)
        self.assertTrue(all(len(args) == 4 and args[3] == '4' for args in calls))


if __name__ == '__main__':
    unittest.main()
