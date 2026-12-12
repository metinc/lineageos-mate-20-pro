"""Host-only guard checks. Never run a complete phone script or contact a phone.

The only evaluated shell fragments are property detection and guarded excerpts;
all filesystem/service commands in those excerpts are replaced by log stubs.
"""

import os
from pathlib import Path
import subprocess
import unittest


PROJECT = Path(__file__).resolve().parents[1]
PHH = PROJECT / "work/android/device/phh/treble"


@unittest.skipUnless((PHH / "rw-system.sh").exists(), "Requires prepared PHH checkout")
class LegacyRuntimeGuardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rw = (PHH / "rw-system.sh").read_text()
        cls.boot = (PHH / "phh-on-boot.sh").read_text()
        cls.base = (PHH / "base.mk").read_text()
        cls.guard = cls.rw.split("# LYA_RUNTIME_GUARD_BEGIN\n", 1)[1].split(
            "# LYA_RUNTIME_GUARD_END", 1
        )[0]

    def shell(self, fragment, marker="1", model="Mate 20 Pro"):
        prelude = '''
getprop() {
    case "$1" in
        ro.mate20pro.legacy_vendor) printf '%s\\n' "$TEST_MARKER" ;;
        ro.product.model) printf '%s\\n' "$TEST_MODEL" ;;
        ro.vendor.build.fingerprint) printf '%s\\n' 'HUAWEI/kirin980' ;;
        '') printf '%s\\n' '[init.svc.audio]: [restarting]' ;;
    esac
}
mount() { printf 'mount:%s\\n' "$*"; }
resize2fs() { printf 'resize2fs:%s\\n' "$*"; }
mkdir() { printf 'mkdir:%s\\n' "$*"; }
chown() { printf 'chown:%s\\n' "$*"; }
chmod() { printf 'chmod:%s\\n' "$*"; }
chcon() { printf 'chcon:%s\\n' "$*"; }
setprop() { printf 'setprop:%s\\n' "$*"; }
sleep() { printf 'sleep:%s\\n' "$*"; }
'''
        result = subprocess.run(
            ["bash", "-c", prelude + self.guard + "\n" + fragment],
            env={**os.environ, "TEST_MARKER": marker, "TEST_MODEL": model},
            text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_identity_marker_and_stock_fallback(self):
        for marker, model, expected in [
            ("1", "Mate 20 Pro", "true"),
            ("", "LYA-L29", "true"),
            ("0", "LYA-L09", "true"),
            ("", "Other phone", "false"),
            ("", "CLT-L29", "false"),
        ]:
            with self.subTest(marker=marker, model=model):
                self.assertEqual(
                    self.shell('printf "%s" "$phh_lya_vendor"', marker, model), expected
                )

    def test_lya_does_not_remount_or_resize(self):
        fragment = self.rw.split("# LYA has a fixed, pre-sized ext4 image;", 1)[1]
        fragment = fragment[fragment.index("\n") + 1:].split("\nfor part in ", 1)[0]
        self.assertEqual(self.shell(fragment), "")
        self.assertIn("resize2fs:", self.shell(fragment, marker=""))

    def test_lya_does_not_relabel_or_repermission_secure_storage(self):
        start = self.rw.index('    if [ "$phh_lya_vendor" != true ]; then')
        end = self.rw.index("\n    fi\nfi\n", start) + len("\n    fi\n")
        fragment = self.rw[start:end]
        self.assertEqual(self.shell(fragment), "")
        self.assertIn("chown:", self.shell(fragment, marker=""))

    def test_lya_leaves_restarting_services_to_init(self):
        fragment = self.boot.split("# LYA bring-up needs init's retries and crash evidence, not blanket stops.\n", 1)[1]
        self.assertEqual(self.shell(fragment), "")
        self.assertIn("setprop:ctl.stop audio", self.shell(fragment, marker=""))

    def test_vndk_is_not_reused_as_library_loop_variable(self):
        self.assertNotIn("for vndk in", self.rw)
        self.assertIn('setprop ro.product.first_api_level "$vndk"', self.rw)

    def test_remote_debug_artifacts_excluded_from_both_lya_products(self):
        fragment = self.base.split("# USB-only debugging for the LYA products;", 1)[1]
        fragment = fragment[fragment.index("\n") + 1:].split("\nendif\n", 1)[0] + "\nendif\n"
        for product in ["lineage_lya", "lineage_lya_gapps", "unrelated_gsi"]:
            makefile = "TARGET_PRODUCT := " + product + "\n" + fragment
            makefile += "\n$(info FILES=$(PRODUCT_COPY_FILES))\nall:;@:\n"
            result = subprocess.run(["make", "--no-print-directory", "-f", "-"],
                                    input=makefile, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual("phh-remotectl" in result.stdout, product == "unrelated_gsi")

    def test_shell_syntax(self):
        for name in ["rw-system.sh", "phh-on-boot.sh"]:
            result = subprocess.run(["bash", "-n", str(PHH / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
