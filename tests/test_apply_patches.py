"""Exercise patch staging, partial application and failure isolation."""

import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/apply_patches.py"


class PatchApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mate20pro-patch-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "source/example"
        self.repo.mkdir(parents=True)
        self.original = "one\ntwo\nthree\n"
        self.target = self.repo / "config.txt"
        self.target.write_text(self.original)
        self.git("init", "-q")
        self.git("add", "config.txt")
        self.git("-c", "user.name=Patch Test", "-c", "user.email=test@invalid", "commit", "-qm", "fixture")
        self.head = self.git("rev-parse", "HEAD").stdout.strip()
        self.patches = self.root / "patches"
        self.patches.mkdir()
        self.series = {"schema_version": 1, "patches": []}
        previous = self.original
        for index, addition in enumerate(("four\n", "five\n"), 1):
            updated = previous + addition
            diff = "diff --git a/config.txt b/config.txt\n" + "".join(difflib.unified_diff(
                previous.splitlines(True), updated.splitlines(True),
                fromfile="a/config.txt", tofile="b/config.txt",
            ))
            name = f"{index:03}.patch"
            (self.patches / name).write_text(diff)
            self.series["patches"].append({
                "file": name, "project": "example",
                "sha256": hashlib.sha256(diff.encode()).hexdigest(),
                "validation": {"source_tree": {"upstream_head": self.head}},
            })
            previous = updated
        self.expected = previous
        self.write_series()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True)

    def write_series(self):
        (self.patches / "series.json").write_text(json.dumps(self.series))

    def run_script(self, *args):
        return subprocess.run([
            sys.executable, str(SCRIPT), "--source-dir", str(self.root / "source"),
            "--series", str(self.patches / "series.json"),
            "--report", str(self.root / "report.json"), *args,
        ], capture_output=True, text=True)

    def test_check_does_not_change_sources(self):
        result = self.run_script("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_text(), self.original)

    def test_apply_is_idempotent_with_overlapping_context(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_text(), self.expected)
        again = self.run_script()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(again.stdout.count("already-applied:"), 2)
        self.assertEqual(self.target.read_text(), self.expected)

    def test_partial_series_can_resume(self):
        self.git("apply", str(self.patches / "001.patch"))
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_text(), self.expected)

    def test_hash_mismatch_changes_nothing(self):
        self.series["patches"][1]["sha256"] = "0" * 64
        self.write_series()
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.target.read_text(), self.original)

    def test_later_conflict_does_not_apply_first_patch(self):
        patch = self.patches / "002.patch"
        patch.write_text(patch.read_text().replace(" four\n", " absent\n"))
        self.series["patches"][1]["sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()
        self.write_series()
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.target.read_text(), self.original)

    def test_wrong_head_is_rejected(self):
        for entry in self.series["patches"]:
            entry["validation"]["source_tree"]["upstream_head"] = "0" * 40
        self.write_series()
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.target.read_text(), self.original)

    def test_unrelated_dirty_files_require_explicit_override(self):
        unrelated = self.repo / "notes.txt"
        unrelated.write_text("preserve me\n")
        self.assertNotEqual(self.run_script().returncode, 0)
        result = self.run_script("--allow-unrelated-dirty")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(unrelated.read_text(), "preserve me\n")


if __name__ == "__main__":
    unittest.main()
