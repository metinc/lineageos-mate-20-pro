import contextlib
import io
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prepare_ack_usb_initramfs as runtime
import start_android17 as launcher


class PreparedProfileTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        root_patch = patch.object(launcher, 'ROOT', self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.builder = Path('scripts/prepare_ack_usb_initramfs.py')
        (self.root / self.builder).parent.mkdir()
        (self.root / self.builder).write_text('recorded builder')
        self.handoff = Path('work/profile/handoff.cpio')
        (self.root / self.handoff).parent.mkdir(parents=True)
        self.supervisor = b'recorded supervisor'
        payload = runtime.archive([('sbin/lya-usb-init', stat.S_IFREG | 0o755, self.supervisor, 0, 0)])
        (self.root / self.handoff).write_bytes(payload)
        self.profile = {'inputs': {str(self.builder): launcher.sha(self.root / self.builder)},
                        'handoff_path': str(self.handoff),
                        'handoff_sha256': launcher.sha(self.root / self.handoff)}
        (self.root / self.builder).write_text('current builder')

    def rebuild(self, *, source_dir, output_dir):
        self.assertEqual(source_dir, self.root / self.handoff.parent / 'runtime')
        result = output_dir / 'init'
        result.write_bytes(self.supervisor)
        return result, None, [], {}

    def test_equivalent_supervisor_allows_prepared_handoff(self):
        with patch.object(runtime, 'compile_runtime', side_effect=self.rebuild) as compile_runtime:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                launcher.check_prepared_inputs(self.profile, 'Thermal HAL')
        compile_runtime.assert_called_once()
        self.assertIn('matches the prepared Thermal HAL handoff', output.getvalue())

    def test_different_supervisor_requires_new_profile(self):
        self.supervisor = b'different supervisor'
        with patch.object(runtime, 'compile_runtime', side_effect=self.rebuild):
            with self.assertRaisesRegex(RuntimeError, 'USB supervisor changed'):
                launcher.check_prepared_inputs(self.profile, 'cellular')

    def test_changed_handoff_stops_before_rebuild(self):
        (self.root / self.handoff).write_bytes(b'different archive')
        with patch.object(runtime, 'compile_runtime') as compile_runtime:
            with self.assertRaisesRegex(RuntimeError, 'handoff archive failed its SHA-256 check'):
                launcher.check_prepared_inputs(self.profile, 'Thermal HAL')
        compile_runtime.assert_not_called()

    def test_other_changed_input_requires_new_profile(self):
        self.profile['inputs']['work/profile/runtime/init.cpp'] = '0' * 64
        with patch.object(runtime, 'compile_runtime') as compile_runtime:
            with self.assertRaisesRegex(RuntimeError, 'preparation inputs changed'):
                launcher.check_prepared_inputs(self.profile, 'Thermal HAL')
        compile_runtime.assert_not_called()
