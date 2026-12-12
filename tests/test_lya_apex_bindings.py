"""Exercise the isolated LYA hook on temporary files with mount replaced by a log stub."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest
from collections import deque

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/android/device/phh/treble/rw-system.sh"


@unittest.skipUnless(SOURCE.exists(), "Requires prepared PHH source")
class ApexBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        text = SOURCE.read_text()
        self.fragment = text.split("# LYA_APEX_BINDINGS_BEGIN\n", 1)[1].split(
            "# LYA_APEX_BINDINGS_END", 1)[0]
        self.fragment = self.fragment.replace('"/apex/', f'"{self.root}/apex/')
        self.fragment = self.fragment.replace('"/vendor/', f'"{self.root}/vendor/')

    def file(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")

    def apex(self):
        for lib in ("lib", "lib64"):
            for name in ("libminijail.so", "libstagefright_foundation.so"):
                self.file(f"apex/com.android.vndk.v28/{lib}/{name}")

    def run_hook(self, device="true", version="28", mount_exit="0", persist_version=None):
        prelude = '''
phh_lya_vendor="$TEST_DEVICE"
getprop() {
    case "$1" in
        ro.vndk.version) printf '%s\\n' "$TEST_VERSION" ;;
        persist.sys.vndk) printf '%s\\n' "$TEST_PERSIST_VERSION" ;;
    esac
}
mount() { printf 'mount:%s\\n' "$*"; return "$TEST_MOUNT_EXIT"; }
log() { printf 'android-log:%s\\n' "$*" >&2; }
'''
        return subprocess.run(["bash", "-c", prelude + self.fragment,
                               "hook-test", "--lya-vndk-bindings"],
                              env={**os.environ, "TEST_DEVICE": device,
                                   "TEST_VERSION": version, "TEST_MOUNT_EXIT": mount_exit,
                                   "TEST_PERSIST_VERSION": version if persist_version is None else persist_version},
                              capture_output=True, text=True)

    def test_missing_apex_reports_failure_without_mounting(self):
        self.file("vendor/lib64/libminijail.so")
        result = self.run_hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("android-log:-p e -t lya-vndk Required VNDK28", result.stderr)

    def test_only_present_vendor_copies_are_bound_with_matching_abi(self):
        self.apex()
        self.file("vendor/lib/libminijail_vendor.so")
        self.file("vendor/lib64/libstagefright_foundation.so")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        mounts = result.stdout.splitlines()
        self.assertEqual(len(mounts), 2)
        self.assertIn("/lib/libminijail.so", mounts[0])
        self.assertIn("/vendor/lib/libminijail_vendor.so", mounts[0])
        self.assertIn("/vendor/lib64/libstagefright_foundation.so", mounts[1])
        self.assertIn("/apex/com.android.vndk.v28/lib64/libstagefright_foundation.so", mounts[1])
        self.assertNotIn("/system/", result.stdout)

    def test_other_device_or_vendor_version_is_untouched(self):
        for device, version in (("false", "28"), ("true", "29"), ("true", "")):
            result = self.run_hook(device, version)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout + result.stderr, "")

    def test_mount_failure_is_not_hidden(self):
        self.apex()
        self.file("vendor/lib64/libminijail.so")
        result = self.run_hook(mount_exit="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("android-log:-p e -t lya-vndk Bind failed:", result.stderr)
        self.assertIn("/vendor/lib64/libminijail.so", result.stderr)

    def test_vendor_ro_version_wins_over_stale_persistent_value(self):
        self.apex()
        self.file("vendor/lib64/libminijail.so")
        result = self.run_hook(version="28", persist_version="29")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertIn("/vendor/lib64/libminijail.so", result.stdout)

    def test_empty_vendor_ro_version_falls_back_to_persistent_value(self):
        self.apex()
        self.file("vendor/lib/libminijail.so")
        result = self.run_hook(version="", persist_version="28")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)

    def test_other_vendor_ro_version_is_not_overridden_by_persistent_28(self):
        self.apex()
        self.file("vendor/lib/libminijail.so")
        result = self.run_hook(version="29", persist_version="28")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout + result.stderr, "")

    def test_absent_stagefright_destination_is_not_created(self):
        self.apex()
        (self.root / "apex/com.android.vndk.v28/lib64/libstagefright_foundation.so").unlink()
        self.file("vendor/lib64/libstagefright_foundation.so")
        result = self.run_hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("stagefright target missing", result.stderr)


CORE_INIT = ROOT / "work/android/system/core/init"


def init_actions(text):
    """Parse on-blocks only; service definitions are not actions."""
    actions = []
    current = None
    for line in text.splitlines():
        words = shlex.split(line, comments=True)
        if not words:
            continue
        if not line[0].isspace():
            current = (words[1:], []) if words[0] == "on" else None
            if current:
                actions.append(current)
        elif current:
            current[1].append(words)
    return actions


def simulate_init_actions(platform, device):
    """Trace the real rc actions with init's FIFO trigger/event scheduling.

    Only event/property scheduling and APEX snapshot completion are modeled.
    No commands execute. This does not emulate init or test actual mounts.
    """
    actions = init_actions(platform) + init_actions(device)
    queue = deque([("event", "late-init", "")])
    properties = {"ro.mate20pro.legacy_vendor": "1"}
    trace = []
    while queue:
        kind, name, value = queue.popleft()
        for triggers, commands in actions:
            events = [token for token in triggers if token != "&&" and not token.startswith("property:")]
            conditions = [token.removeprefix("property:").split("=", 1)
                          for token in triggers if token.startswith("property:")]
            if kind == "event" and events != [name]:
                continue
            if kind == "property" and (events or [name, value] not in conditions):
                continue
            if not all(properties.get(key) == expected or expected == "*" and key in properties
                       for key, expected in conditions):
                continue
            for command in commands:
                trace.append(" ".join(command))
                if command[0] == "trigger":
                    queue.append(("event", command[1], ""))
                elif command == ["exec_start", "apexd-snapshotde"]:
                    # Exact Android17 apexd OnAllPackagesReady() producer.
                    properties["apex.all.ready"] = "true"
                    queue.append(("property", "apex.all.ready", "true"))
    return trace


@unittest.skipUnless((CORE_INIT / "init.cpp").exists() and SOURCE.exists(), "Requires platform sources")
class ApexTriggerOrderTests(unittest.TestCase):
    def setUp(self):
        self.platform = (CORE_INIT.parent / "rootdir/init.rc").read_text()
        self.device = (SOURCE.parent / "vndk.rc").read_text()
        self.hook = "exec - root -- /system/bin/rw-system.sh --lya-vndk-bindings"
        # Verify the registration order used by the simulation against the
        # actual default LoadBootScripts path, plus the product install path.
        init = (CORE_INIT / "init.cpp").read_text().split("static void LoadBootScripts(", 1)[1]
        paths = re.findall(r'parser.ParseConfig\("([^\"]+)"\)', init)
        self.assertLess(paths.index("/system/etc/init/hw/init.rc"), paths.index("/system/etc/init"))
        self.assertIn("device/phh/treble/vndk.rc:system/etc/init/vndk.rc",
                      (SOURCE.parent / "base.mk").read_text())

    def test_hook_runs_after_apex_config_before_zygote_and_hal_classes(self):
        trace = simulate_init_actions(self.platform, self.device)
        sequence = ["enter_default_mount_ns", "perform_apex_config", "exec_start apexd-snapshotde",
                    self.hook, "start zygote", "class_start hal", "class_start core"]
        positions = [trace.index(command) for command in sequence]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(trace.count(self.hook), 1)

    def test_property_trigger_regression_would_run_after_boot_classes(self):
        old = self.device.replace("on post-fs-data && property:ro.mate20pro.legacy_vendor=1",
                                  "on property:apex.all.ready=true && property:ro.mate20pro.legacy_vendor=1")
        self.assertNotEqual(old, self.device)
        trace = simulate_init_actions(self.platform, old)
        self.assertGreater(trace.index(self.hook), trace.index("class_start hal"))
        self.assertGreater(trace.index(self.hook), trace.index("start zygote"))


if __name__ == "__main__":
    unittest.main()
