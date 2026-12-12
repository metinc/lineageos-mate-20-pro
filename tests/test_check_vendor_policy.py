"""Input/argument/receipt tests only; fixtures do not validate Android policy."""
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("policy_wrapper", ROOT / "scripts/check_vendor_policy.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
PROFILE = json.loads((ROOT / "config/device.json").read_text())


def write(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lya-policy-wrapper-")
        self.root = Path(self.temp.name)
        self.base, self.extra = self.root / "capture", self.root / "supplement"
        self.output = self.root / "out"
        self.system = self.output / "target/product/lya/system"
        data = {"vendor-sepolicy.cil": b"vendor fixture", "vendor-pub-versioned.cil": b"public fixture",
                "vendor-policy-version.txt": b"28.0\n", "kernel-policy-version.txt": b"30"}
        self.metadata = {"properties": {"ro.product.model": PROFILE["model"],
                          "ro.build.display.id": PROFILE["stock_build"], "ro.vndk.version": "28"},
                         "files": {}}
        for name, content in data.items():
            self.metadata["files"][name] = {"remote": M.BASE_FILES[name], "exit_code": 0,
                                           **M.digest(write(self.base, name, content).read_bytes())}
        write(self.base, "device.json", json.dumps(self.metadata))
        self.supplement = {
            "complete": True, "base_capture_sha256": M.digest((self.base / "device.json").read_bytes())["sha256"],
            "properties": self.metadata["properties"],
            "verified_base_files": {name: M.digest(content) for name, content in data.items()},
            "optional_files": {name: {"remote": remote, "status": "absent", "exit_code": 1,
                               "error": "No such file or directory", "parent_probe": {"exit_code": 0}}
                               for name, remote in M.OPTIONAL_FILES.items()},
        }
        self.save_extra()
        write(self.system, "etc/selinux/plat_sepolicy.cil", "platform fixture")
        write(self.system, "etc/selinux/mapping/28.0.cil", "mapping fixture")

    def tearDown(self):
        self.temp.cleanup()

    def save_extra(self):
        write(self.extra, "capture.json", json.dumps(self.supplement))

    def captured(self):
        return M.load_capture(self.base, self.extra, PROFILE)[1]

    def test_verified_real_shape_capture(self):
        receipt, files = M.load_capture(self.base, self.extra, PROFILE)
        self.assertEqual(receipt["mapping_version"], "28.0")
        self.assertEqual(files["/vendor/etc/selinux/vendor_sepolicy.cil"], b"vendor fixture")

    def test_modified_vendor_rejected(self):
        write(self.base, "vendor-sepolicy.cil", "tampered fixture")
        with self.assertRaisesRegex(M.InputError, "hash/status"):
            self.captured()

    def test_mapping_version_preserves_init_first_line_semantics(self):
        name = "vendor-policy-version.txt"
        data = b"28.0\r\n"
        write(self.base, name, data)
        self.metadata["files"][name].update(M.digest(data))
        write(self.base, "device.json", json.dumps(self.metadata))
        self.supplement["base_capture_sha256"] = M.digest((self.base / "device.json").read_bytes())["sha256"]
        self.supplement["verified_base_files"][name] = M.digest(data)
        self.save_extra()
        with self.assertRaisesRegex(M.InputError, "mapping 28.0"):
            self.captured()

    def test_unreadable_optional_is_not_absence(self):
        self.supplement["optional_files"]["odm-sepolicy.cil"]["status"] = "unreadable"
        self.save_extra()
        with self.assertRaisesRegex(M.InputError, "unreadable"):
            self.captured()

    def test_optional_file_cannot_be_silently_omitted(self):
        write(self.extra, "odm-sepolicy.cil", "unexpected present fixture")
        with self.assertRaisesRegex(M.InputError, "conflicting absence"):
            self.captured()

    def test_absence_requires_recorded_probe_status(self):
        del self.supplement["optional_files"]["odm-sepolicy.cil"]["exit_code"]
        self.save_extra()
        with self.assertRaisesRegex(M.InputError, "actual exit status"):
            self.captured()

    def test_supplement_from_other_capture_rejected(self):
        self.supplement["base_capture_sha256"] = "0" * 64
        self.save_extra()
        with self.assertRaisesRegex(M.InputError, "another base"):
            self.captured()

    def test_symlinked_capture_rejected(self):
        path = self.base / "vendor-sepolicy.cil"
        content = path.read_bytes()
        path.unlink()
        source = write(self.root, "outside", content)
        path.symlink_to(source)
        with self.assertRaisesRegex(M.InputError, "Symlinked"):
            self.captured()

    def test_exact_init_argument_order_with_all_optional_inputs(self):
        optional = ["etc/selinux/mapping/28.0.compat.cil",
                    "system_ext/etc/selinux/system_ext_sepolicy.cil",
                    "system_ext/etc/selinux/mapping/28.0.cil",
                    "system_ext/etc/selinux/mapping/28.0.compat.cil",
                    "product/etc/selinux/product_sepolicy.cil",
                    "product/etc/selinux/mapping/28.0.cil"]
        for name in optional:
            write(self.system, name, "optional fixture")
        # Product .compat.cil is deliberately not used by pinned init.
        write(self.system, "product/etc/selinux/mapping/28.0.compat.cil", "must be omitted")
        write(self.system, "etc/selinux/plat_sepolicy_genfs_202404.cil", "genfs fixture")
        files = self.captured()
        files["/odm/etc/selinux/odm_sepolicy.cil"] = b"odm fixture"
        selected, selection = M.select_inputs(self.output, files, "platform")
        names = [name for name, _ in selected]
        expected = ["/system/etc/selinux/plat_sepolicy.cil", "/system/etc/selinux/mapping/28.0.cil",
                    "/system/etc/selinux/mapping/28.0.compat.cil",
                    "/system_ext/etc/selinux/system_ext_sepolicy.cil",
                    "/system_ext/etc/selinux/mapping/28.0.cil",
                    "/system_ext/etc/selinux/mapping/28.0.compat.cil",
                    "/product/etc/selinux/product_sepolicy.cil", "/product/etc/selinux/mapping/28.0.cil",
                    "/vendor/etc/selinux/plat_pub_versioned.cil", "/vendor/etc/selinux/vendor_sepolicy.cil",
                    "/odm/etc/selinux/odm_sepolicy.cil", "/system/etc/selinux/plat_sepolicy_genfs_202404.cil"]
        self.assertEqual(names, expected)
        command = M.compiler_command(Path("/host/secilc"), list(map(Path, names)), Path("/work/policy"), Path("/work/contexts"))
        self.assertEqual(command, ["/host/secilc", expected[0], "-m", "-M", "true", "-G", "-N", "-v",
                                  "-c", "30", expected[1], "-o", "/work/policy", "-f", "/work/contexts", *expected[2:]])
        self.assertFalse(selection["actual_boot_selection_verified"])

    def test_missing_required_mapping_not_run(self):
        (self.system / "etc/selinux/mapping/28.0.cil").unlink()
        with self.assertRaises(M.MissingPrerequisite):
            M.select_inputs(self.output, self.captured(), "platform")

    def test_genfs_default_and_version_gate(self):
        files = self.captured()
        selected, selection = M.select_inputs(self.output, files, "platform")
        self.assertEqual(selection["genfs_labels_version"], 202404)
        self.assertFalse(any("genfs_" in name for name, _ in selected))
        files["/vendor/etc/selinux/genfs_labels_version.txt"] = b"202504\n"
        with self.assertRaises(M.MissingPrerequisite):
            M.select_inputs(self.output, files, "platform")
        for value in (b"garbage", b"2147483648", b"202_504", b"\xff", b"\x1c202504"):
            files["/vendor/etc/selinux/genfs_labels_version.txt"] = value
            self.assertEqual(M.genfs_version(files)[0], 202404)

    def test_userdebug_presence_does_not_override_platform_scenario(self):
        write(self.system, "system_ext/etc/selinux/userdebug_plat_sepolicy.cil", "debug fixture")
        selected, _ = M.select_inputs(self.output, self.captured(), "platform")
        self.assertEqual(selected[0][0], "/system/etc/selinux/plat_sepolicy.cil")
        selected, selection = M.select_inputs(self.output, self.captured(), "system-ext-userdebug")
        self.assertEqual(selected[0][0], "/system_ext/etc/selinux/userdebug_plat_sepolicy.cil")
        self.assertIn("INIT_FORCE_DEBUGGABLE=true", selection["assumptions"])

    def test_debug_still_requires_split_policy_marker(self):
        debug = write(self.root, "debug.cil", "debug fixture")
        (self.system / "etc/selinux/plat_sepolicy.cil").unlink()
        with self.assertRaises(M.MissingPrerequisite):
            M.select_inputs(self.output, self.captured(), "debug-ramdisk-userdebug", debug)

    def test_debug_ramdisk_scenario_explicit_input(self):
        with self.assertRaises(M.MissingPrerequisite):
            M.select_inputs(self.output, self.captured(), "debug-ramdisk-userdebug")
        debug = write(self.root, "debug.cil", "debug fixture")
        selected, _ = M.select_inputs(self.output, self.captured(), "debug-ramdisk-userdebug", debug)
        self.assertEqual(selected[0], ("/debug_ramdisk/userdebug_plat_sepolicy.cil", b"debug fixture"))

    def test_native_compiler_rejects_shell_and_target_elf(self):
        compiler = write(self.root, "secilc", "#!/bin/sh\nexit 0\n")
        compiler.chmod(0o755)
        with self.assertRaises(M.InputError):
            M.native_compiler(compiler)
        elf = bytearray(64)
        elf[:6] = b"\x7fELF\x02\x01"
        struct.pack_into("<H", elf, 18, 183)
        compiler.write_bytes(elf)
        with patch.object(M.platform, "machine", return_value="x86_64"):
            with self.assertRaises(M.InputError):
                M.native_compiler(compiler)

    def test_output_header_cannot_fake_policy_version(self):
        header = struct.pack("<II", 0xF97CFF8C, 8) + b"SE Linux" + struct.pack("<IIII", 30, 1, 8, 9)
        self.assertEqual(M.policy_header(header)["binary_policy_version"], 30)
        for data in (b"garbage", header[:16], header[:16] + struct.pack("<IIII", 31, 1, 8, 9)):
            with self.assertRaises(M.InputError):
                M.policy_header(data)

    def test_report_refuses_input_symlink_hardlink_and_escape(self):
        with patch.object(M, "ROOT", self.root):
            reports = self.root / "reports"
            reports.mkdir()
            safe = reports / "result.json"
            self.assertEqual(M.report_destination(safe, [self.base]), safe)
            with self.assertRaises(M.InputError):
                M.report_destination(self.base / "device.json", [self.base])
            with self.assertRaises(M.InputError):
                M.report_destination(reports / "../device.json", [])
            safe.symlink_to(self.base / "device.json")
            with self.assertRaises(M.InputError):
                M.report_destination(safe, [self.base])
            safe.unlink()
            os.link(self.base / "device.json", safe)
            with self.assertRaises(M.InputError):
                M.report_destination(safe, [self.base])

    def test_compiler_failure_never_passes(self):
        report = {"commands": [], "compile_pass": False, "native_compile_ran": False}
        with patch.object(M, "ROOT", self.root), patch.object(M, "verify_sources", return_value={}), \
             patch.object(M, "native_compiler", return_value={}), \
             patch.object(M.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            result = M.inspect(self.output, self.base, self.extra, PROFILE, self.root / "android", "platform", None, report)
        self.assertEqual(result, 1)
        self.assertEqual(report["status"], "compile_failed")
        self.assertFalse(report["compile_pass"])
        self.assertTrue(report["native_compile_ran"])

    def test_exit_zero_without_binary_cannot_pass(self):
        report = {"commands": [], "compile_pass": False, "native_compile_ran": False}
        with patch.object(M, "ROOT", self.root), patch.object(M, "verify_sources", return_value={}), \
             patch.object(M, "native_compiler", return_value={}), \
             patch.object(M.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            with self.assertRaises(M.MissingPrerequisite):
                M.inspect(self.output, self.base, self.extra, PROFILE, self.root / "android", "platform", None, report)
        self.assertFalse(report["compile_pass"])


if __name__ == "__main__":
    unittest.main()
