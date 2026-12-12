"""Wrapper boundary tests; synthetic fixtures/mock tools do NOT validate VINTF."""
import gzip
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("vintf_wrapper", ROOT / "scripts/check_vendor_compatibility.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
PROFILE = json.loads((ROOT / "config/device.json").read_text())


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return path


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lya-vintf-wrapper-")
        self.root = Path(self.temp.name)
        self.capture = self.root / "capture"
        (self.capture / "odm").mkdir(parents=True)
        files = {
            "vendor/etc/vintf/manifest.xml": "<manifest/>",
            "vendor/etc/vintf/compatibility_matrix.xml": "<compatibility-matrix/>",
            "kernel-release.txt": "4.9.148\n",
            "kernel-policy-version.txt": "30",
            "kernel-config.txt": "CONFIG_ARM64=y\n",
            "kernel-config.gz": gzip.compress(b"CONFIG_ARM64=y\n"),
        }
        self.metadata = {
            "complete": True,
            "properties": {
                "ro.product.model": PROFILE["model"], "ro.build.display.id": PROFILE["stock_build"],
                "ro.product.first_api_level": "28", "ro.boot.product.hardware.sku": "LYA-L29",
                "ro.boot.product.vendor.sku": "", "ro.vndk.version": "28",
                "ro.boot.vbmeta.avb_version": "0.0",
            },
            "files": {name: M.digest(write(self.capture, name, data).read_bytes()) for name, data in files.items()},
            "optional_missing": sorted(M.LEGACY),
        }
        self.save_capture()
        self.output = self.root / "out"
        self.dirmap = M.installed_paths(self.output)
        for directory in self.dirmap.values():
            directory.mkdir(parents=True, exist_ok=True)
        system = self.dirmap["/system"]
        for name in ("build.prop", "etc/vintf/manifest.xml", "etc/vintf/compatibility_matrix.3.xml",
                     "etc/vintf/compatibility_matrix.device.xml", "apex/fixture.apex"):
            write(system, name, "synthetic wrapper fixture, not Android")
        write(self.output, "target/product/lya/system.img", "synthetic fixture, not a filesystem")
        for name in ("checkvintf", "apexd_host", "deapexer", "debugfs_static", "fsck.erofs"):
            # Never execute these: every tool launch in tests is mocked below.
            write(self.output, "host/linux-x86/bin/" + name, b"\x7fELFfixture").chmod(0o755)

    def tearDown(self):
        self.temp.cleanup()

    def save_capture(self):
        (self.capture / "capture.json").write_text(json.dumps(self.metadata))

    def report(self):
        return {"commands": [], "native_check_ran": False, "status": "not_run"}

    def tool(self, command, name, work, report, timeout):
        report["commands"].append({"name": name, "argv": command})
        if name == "apexd_host":
            apex = Path(command[command.index("--apex_path") + 1])
            (apex / "fixture.module").mkdir()
            write(apex, "apex-info-list.xml", '<apex-info-list><apex-info moduleName="fixture.module" '
                  'modulePath="/system/apex/fixture.apex" isActive="true"/></apex-info-list>')
            return 0, ""
        if name == "checkvintf-system":
            return 0, "native system metadata checks (mock)\n"
        return 0, "COMPATIBLE\n"

    def inspect(self, report):
        return M.inspect(self.output, self.capture, PROFILE, self.root / "work", report)

    def test_valid_capture_and_empty_vendor_sku(self):
        metadata, files = M.load_capture(self.capture, PROFILE)
        self.assertEqual(metadata["properties"]["ro.boot.product.vendor.sku"], "")
        self.assertIn("kernel-config.txt", files)

    def test_incomplete_capture_rejected(self):
        self.metadata["complete"] = False
        self.save_capture()
        with self.assertRaisesRegex(M.InputError, "incomplete"):
            M.load_capture(self.capture, PROFILE)

    def test_hash_mismatch_rejected(self):
        write(self.capture, "vendor/etc/vintf/manifest.xml", "tampered")
        with self.assertRaisesRegex(M.InputError, "hash"):
            M.load_capture(self.capture, PROFILE)

    def test_unhashed_extra_file_rejected(self):
        write(self.capture, "odm/etc/vintf/manifest_LYA-L29.xml", "unhashed")
        with self.assertRaisesRegex(M.InputError, "Unhashed"):
            M.load_capture(self.capture, PROFILE)

    def test_wrong_build_and_missing_sku_rejected(self):
        for key, replacement in (("ro.build.display.id", "other"), ("ro.boot.product.hardware.sku", None)):
            original = self.metadata["properties"][key]
            self.metadata["properties"][key] = replacement
            self.save_capture()
            with self.assertRaises(M.InputError):
                M.load_capture(self.capture, PROFILE)
            self.metadata["properties"][key] = original

    def test_inconsistent_decoded_config_rejected_even_with_new_hash(self):
        data = b"CONFIG_ARM64=n\n"
        write(self.capture, "kernel-config.txt", data)
        self.metadata["files"]["kernel-config.txt"] = M.digest(data)
        self.save_capture()
        with self.assertRaisesRegex(M.InputError, "configs differ"):
            M.load_capture(self.capture, PROFILE)

    def test_missing_tools_never_invoked(self):
        (self.output / "host/linux-x86/bin/checkvintf").unlink()
        report = self.report()
        with patch.object(M, "run_tool") as tool:
            self.assertEqual(self.inspect(report), 2)
        tool.assert_not_called()
        self.assertEqual(report["status"], "not_run")
        self.assertFalse(report["native_check_ran"])

    def test_flattened_apex_cannot_be_silently_ignored(self):
        (self.dirmap["/system"] / "apex/flattened.module").mkdir()
        report = self.report()
        with patch.object(M, "run_tool") as tool:
            self.assertEqual(self.inspect(report), 2)
        tool.assert_not_called()
        self.assertTrue(any("Flattened APEX" in x for x in report["missing_prerequisites"]))

    def test_command_uses_kernel_skus_nested_partitions_and_isolated_capture(self):
        report = self.report()
        with patch.object(M, "run_tool", side_effect=self.tool):
            self.assertEqual(self.inspect(report), 0)
        self.assertEqual(report["status"], "compatible")
        apex, system, vintf = [x["argv"] for x in report["commands"]]
        self.assertEqual(apex[apex.index("--product_path") + 1], str(self.dirmap["/product"]))
        self.assertIn("--check-one", system)
        self.assertFalse(any(x.startswith("/vendor:") or x.startswith("/odm:") for x in system))
        self.assertTrue(report["system_metadata_check"]["passed"])
        self.assertIn("--check-compat", vintf)
        self.assertIn("ro.boot.product.hardware.sku=LYA-L29", vintf)
        self.assertIn("ro.boot.product.vendor.sku=", vintf)
        self.assertIn("ro.product.first_api_level=28", vintf)
        kernel = vintf[vintf.index("--kernel") + 1]
        self.assertTrue(kernel.startswith("4.9.148:"))
        self.assertNotIn(str(self.capture), kernel)
        self.assertTrue(Path(kernel.split(":", 1)[1]).is_file())
        self.assertIn("SIZE_MAX", report["kernel_policy_version"]["native_validation"])

    def test_apex_failure_prevents_vintf_launch(self):
        report = self.report()
        with patch.object(M, "run_tool", return_value=(1, "extract failed")) as tool:
            self.assertEqual(self.inspect(report), 2)
        self.assertEqual(tool.call_count, 1)
        self.assertEqual(report["status"], "tool_error")
        self.assertFalse(report["native_check_ran"])

    def test_omitted_multi_apex_rejected(self):
        write(self.dirmap["/system"], "apex/other.apex", "synthetic duplicate module")
        with patch.object(M, "run_tool", side_effect=self.tool) as tool:
            with self.assertRaisesRegex(M.InputError, "omitted"):
                self.inspect(self.report())
        self.assertEqual(tool.call_count, 1)

    def test_native_result_cannot_be_fabricated_from_zero_exit(self):
        for return_value, expected_status, expected_code in (
            ((0, "usage: checkvintf"), "tool_error", 2),
            ((65, "INCOMPATIBLE\n"), "incompatible", 1),
            ((70, "could not load XML"), "tool_error", 2),
        ):
            def tool(command, name, work, report, timeout):
                return self.tool(command, name, work, report, timeout) if name != "checkvintf" else return_value
            report = self.report()
            with patch.object(M, "run_tool", side_effect=tool):
                self.assertEqual(self.inspect(report), expected_code)
            self.assertEqual(report["status"], expected_status)

    def test_tool_runner_confines_temporary_files_and_records_logs(self):
        work = self.root / "runner"
        (work / "tmp").mkdir(parents=True)
        report = self.report()

        def launch(command, **kwargs):
            self.assertEqual(kwargs["env"]["TMPDIR"], str(work / "tmp"))
            self.assertEqual(kwargs["env"]["PYTHONDONTWRITEBYTECODE"], "1")
            self.assertEqual(kwargs["cwd"], work)
            self.assertEqual(kwargs["timeout"], 20)
            kwargs["stdout"].write(b"COMPATIBLE\n")
            kwargs["stderr"].write(b"mock diagnostic\n")
            return subprocess.CompletedProcess(command, 0)

        with patch.object(M.subprocess, "run", side_effect=launch):
            self.assertEqual(M.run_tool(["synthetic-not-executed"], "checkvintf", work, report, 20),
                             (0, "COMPATIBLE\n"))
        self.assertEqual(Path(report["commands"][0]["stderr"]).read_text(), "mock diagnostic\n")

    def test_system_metadata_failure_stops_before_full_compatibility(self):
        def tool(command, name, work, report, timeout):
            return self.tool(command, name, work, report, timeout) if name == "apexd_host" else (70, "missing HAL definition")
        report = self.report()
        with patch.object(M, "run_tool", side_effect=tool) as native:
            self.assertEqual(self.inspect(report), 1)
        self.assertEqual(native.call_count, 2)
        self.assertFalse(report["native_check_ran"])
        self.assertEqual(report["status"], "metadata_check_failed")

    def test_report_cannot_overwrite_or_alias_inputs(self):
        reports = self.root / "reports"
        reports.mkdir()
        symlink = reports / "symlink.json"
        symlink.symlink_to(self.capture / "capture.json")
        hardlink = reports / "hardlink.json"
        hardlink.hardlink_to(self.capture / "capture.json")
        with patch.object(M, "ROOT", self.root):
            for path in (self.capture / "capture.json", self.output / "report.json", symlink, hardlink):
                with self.assertRaises(M.InputError):
                    M.report_destination(path, self.output, self.capture)
            self.assertEqual(M.report_destination(reports / "safe.json", self.output, self.capture),
                             reports / "safe.json")


if __name__ == "__main__":
    unittest.main()
