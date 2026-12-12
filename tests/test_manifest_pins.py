import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("manifest_pins", Path(__file__).resolve().parents[1] / "scripts/check_manifest_pins.py")
PINS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PINS)
REV = "a" * 40
PIN = f'<extend-project name="platform/core" path="system/core" revision="{REV}" />'
PROJECT = '<project name="platform/core" path="system/core" />'


class ManifestPinTests(unittest.TestCase):
    def verify(self, old, new, actual=REV, returncode=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            before, after = root / "old.xml", root / "new.xml"
            before.write_text("<manifest>" + old + "</manifest>")
            after.write_text("<manifest>" + new + "</manifest>")
            result = subprocess.CompletedProcess([], returncode, actual + "\n", "")
            with patch.object(PINS.subprocess, "run", return_value=result) as run:
                success, reason = PINS.verify(before, after, root)
                return success, reason, run.call_count

    def test_additive_matching_pin_needs_no_refetch(self):
        self.assertTrue(self.verify(PROJECT, PROJECT + PIN)[0])

    def test_new_project_requires_full_sync_even_if_pin_matches(self):
        success, _, calls = self.verify(PROJECT, PROJECT + PIN + '<project name="new" path="new" />')
        self.assertFalse(success)
        self.assertEqual(calls, 0)

    def test_missing_or_wrong_checkout_requires_sync(self):
        self.assertFalse(self.verify(PROJECT, PROJECT + PIN, actual="b" * 40)[0])
        self.assertFalse(self.verify(PROJECT, PROJECT + PIN, returncode=128)[0])

    def test_existing_pin_cannot_be_removed_or_changed(self):
        self.assertFalse(self.verify(PROJECT + PIN, PROJECT)[0])
        self.assertFalse(self.verify(PROJECT + PIN, PROJECT + PIN.replace(REV, "b" * 40), actual="b" * 40)[0])

    def test_other_extend_semantics_or_duplicate_is_not_fast_pathed(self):
        self.assertFalse(self.verify(PROJECT, PROJECT + PIN.replace("/>", ' dest-path="elsewhere" />'))[0])
        self.assertFalse(self.verify(PROJECT, PROJECT + PIN + PIN)[0])


if __name__ == "__main__":
    unittest.main()
