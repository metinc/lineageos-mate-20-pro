"""Check the proposed definition patch in a temporary source overlay only."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parents[1]
PROJECT = HERE.parents[1]
HARDWARE = PROJECT / "work/android/hardware/interfaces"


class DefinitionRestorationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((HERE / "interface-restoration.json").read_text())
        cls.temporary = tempfile.TemporaryDirectory(prefix="lya-fcm-definitions-")
        cls.overlay = Path(cls.temporary.name)
        subprocess.run(["git", "-C", str(cls.overlay), "init", "-q"], check=True)
        # Start from the pinned base current.txt, independent of later application.
        original = subprocess.check_output(
            ["git", "-C", str(HARDWARE), "show", cls.record["upstream_head"] + ":current.txt"])
        (cls.overlay / "current.txt").write_bytes(original)
        subprocess.run(["git", "-C", str(cls.overlay), "apply", str(HERE / cls.record["file"])], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def source_file(self, path):
        overlay = self.overlay / path
        return overlay if overlay.exists() else HARDWARE / path

    def test_all_matrix_interfaces_have_source_and_build_modules(self):
        matrix = ET.parse(HERE / "payload/fcm/compatibility_matrix.3.xml")
        checked = set()
        for hal in matrix.findall("hal"):
            package = hal.findtext("name")
            prefix = package.removeprefix("android.hardware.").replace(".", "/")
            for version in hal.findall("version"):
                major, minor = version.text.split(".")
                low, *high = minor.split("-")
                for number in range(int(low), int(high[0] if high else low) + 1):
                    directory = prefix + "/" + major + "." + str(number)
                    for interface in hal.findall("interface"):
                        path = directory + "/" + interface.findtext("name") + ".hal"
                        self.assertTrue(self.source_file(path).is_file(), path)
                        bp = self.source_file(directory + "/Android.bp").read_text()
                        self.assertIn('name: "' + package + "@" + major + "." + str(number) + '"', bp)
                        self.assertIn('"' + interface.findtext("name") + '.hal"', bp)
                        checked.add(path)
        self.assertEqual(len(checked), 82)

    def test_new_hal_sources_unchanged_and_frozen_hashes_present(self):
        current = (self.overlay / "current.txt").read_text()
        for record in self.record["source_files"]:
            path = self.overlay / record["path"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), record["candidate_sha256"])
            if path.suffix != ".hal":
                continue
            self.assertEqual(record["upstream_sha256"], record["candidate_sha256"])
            package = re.search(r"^package ([^;]+);", path.read_text(), re.M)[1]
            self.assertIn(" " + package + "::" + path.stem + "\n", current)
        self.assertIn(" android.hardware.vibrator@1.0::IVibrator\n", current)

    def test_only_interface_modules_and_resolved_imports(self):
        for record in self.record["source_files"]:
            path = self.overlay / record["path"]
            if path.name != "Android.bp":
                continue
            text = path.read_text()
            self.assertNotIn("vndk:", text)
            self.assertNotIn("apex_available:", text)
            self.assertNotIn("cc_binary", text)
            dependencies = re.search(r"interfaces:\s*\[(.*?)\]", text, re.S)[1]
            for name in re.findall(r'"([^"]+)"', dependencies):
                if name == "android.hidl.base@1.0":
                    continue
                package, version = name.split("@")
                dep = package.removeprefix("android.hardware.").replace(".", "/") + "/" + version
                self.assertTrue(self.source_file(dep + "/Android.bp").exists(), name)


if __name__ == "__main__":
    unittest.main()
