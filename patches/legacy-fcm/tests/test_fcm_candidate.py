"""Offline checks of the candidate against captured evidence; no device access."""

import gzip
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fcm_audit", HERE / "audit_captured_vendor.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
EVIDENCE = audit.PROJECT / "evidence/device-20261107T144108Z"
PAYLOAD = HERE / "payload/fcm"


class FcmCandidateTest(unittest.TestCase):
    def setUp(self):
        self.vendor = ET.parse(EVIDENCE / "vendor-manifest.xml").getroot()
        self.matrix = ET.parse(PAYLOAD / "compatibility_matrix.3.xml").getroot()
        self.config = audit.parse_config(
            gzip.decompress((EVIDENCE / "kernel-config.gz").read_bytes()).decode())

    def test_historical_source_hashes_and_captured_contract(self):
        result = audit.audit(EVIDENCE)
        self.assertTrue(result["captured_contract_covered"])
        self.assertEqual(len(result["historically_mandatory_hal_coverage"]), 7)
        self.assertEqual(result["full_checkvintf"], "not-run")

    def test_missing_audio_factory_is_reported(self):
        for hal in list(self.vendor.findall("hal")):
            if hal.findtext("name") == "android.hardware.audio":
                self.vendor.remove(hal)
        rows = audit.declaration_coverage(self.matrix, self.vendor)
        self.assertFalse(next(r for r in rows if r["package"] == "android.hardware.audio")["covered"])

    def test_drm_fqnames_are_needed_even_with_legacy_version_tag(self):
        rows = audit.declaration_coverage(self.matrix, self.vendor)
        self.assertTrue(next(r for r in rows if r["package"] == "android.hardware.drm")["covered"])
        for hal in self.vendor.findall("hal"):
            if hal.findtext("name") == "android.hardware.drm":
                for fqname in list(hal.findall("fqname")):
                    if fqname.text.startswith("@1.1::"):
                        hal.remove(fqname)
        rows = audit.declaration_coverage(self.matrix, self.vendor)
        self.assertFalse(next(r for r in rows if r["package"] == "android.hardware.drm")["covered"])

    def test_forbidden_kernel_option_is_reported(self):
        self.config["CONFIG_DEVMEM"] = "y"
        report = audit.kernel_coverage(PAYLOAD / "kernel/p-4.9", self.config)
        self.assertFalse(report["config_covered"])
        self.assertIn("CONFIG_DEVMEM", str(report))

    def test_arm64_specific_requirement_is_reported(self):
        self.config["CONFIG_SWP_EMULATION"] = "n"
        report = audit.kernel_coverage(PAYLOAD / "kernel/p-4.9", self.config)
        row = next(r for r in report["common_and_arch"] if r["file"] == "android-base-arm64.config")
        self.assertTrue(row["active"])
        self.assertTrue(row["mismatches"])

    def test_network_accounting_alternatives_are_not_dropped(self):
        self.config["CONFIG_NETFILTER_XT_MATCH_QTAGUID"] = "n"
        self.config["CONFIG_NETFILTER_XT_MATCH_OWNER"] = "n"
        report = audit.kernel_coverage(PAYLOAD / "kernel/p-4.9", self.config)
        self.assertTrue(all(r["active"] and r["mismatches"] for r in report["conditional"]))

    def test_kernel_version_below_minimum_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            evidence = Path(temporary)
            for name in ["vendor-manifest.xml", "kernel-config.gz"]:
                shutil.copyfile(EVIDENCE / name, evidence / name)
            (evidence / "kernel-version.txt").write_text("Linux version 4.9.83 (test)\n")
            result = audit.audit(evidence)
            self.assertFalse(result["kernel"]["version_covered"])
            self.assertFalse(result["captured_contract_covered"])

    def test_current_android17_xml_schema(self):
        from lxml import etree
        schema = etree.XMLSchema(etree.parse(str(HERE / "reference/compatibility_matrix.android17.xsd")))
        schema.assertValid(etree.parse(str(PAYLOAD / "compatibility_matrix.3.xml")))


if __name__ == "__main__":
    unittest.main()
