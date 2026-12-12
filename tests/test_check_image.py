"""Small synthetic EXT4 fixtures exercise offline preflight failure boundaries.

The fixtures contain minimal ELF/DEX identification bytes, not working Android
binaries. No fixture or passing static report is a bootable system image.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_image", ROOT / "scripts/check_image.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
CONFIG = json.loads((ROOT / "config/device.json").read_text())


def elf(bits, machine):
    header = bytearray(64)
    header[:7] = b"\x7fELF" + bytes([1 if bits == 32 else 2, 1, 1])
    struct.pack_into("<H", header, 18, machine)
    return header


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes | bytearray) else content.encode())
    return path


def filesystem(root, target, size=16 * 1024**2):
    with target.open("wb") as stream:
        stream.truncate(size)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(root), str(target)],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return target


class ManifestTests(unittest.TestCase):
    def test_binary_manifest_package(self):
        strings = ["manifest", "package", "com.google.android.gms"]
        encoded = bytearray()
        offsets = []
        for value in strings:
            offsets.append(len(encoded))
            encoded += bytes([len(value), len(value)]) + value.encode() + b"\x00"
        while len(encoded) % 4:
            encoded += b"\x00"
        pool_size = 28 + 4 * len(strings) + len(encoded)
        pool = struct.pack("<HHIIIIII", 1, 28, pool_size, len(strings), 0, 0x100,
                           28 + 4 * len(strings), 0)
        pool += struct.pack("<III", *offsets) + encoded
        node = struct.pack("<HHIII", 0x102, 16, 56, 1, 0xffffffff)
        node += struct.pack("<IIHHHHHH", 0xffffffff, 0, 20, 20, 1, 0, 0, 0)
        node += struct.pack("<IIIHBBI", 0xffffffff, 1, 0xffffffff, 8, 0, 3, 2)
        xml = struct.pack("<HHI", 3, 8, 8 + len(pool) + len(node)) + pool + node
        self.assertEqual(MODULE.binary_xml_package(xml), "com.google.android.gms")

    def test_malformed_binary_manifest_rejected(self):
        with self.assertRaises(MODULE.InspectionError):
            MODULE.binary_xml_package(struct.pack("<HHI", 3, 8, 100000))


@unittest.skipUnless(shutil.which("debugfs") and shutil.which("mkfs.ext4"), "native ext4 tools required")
class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mate20-preflight-test-")
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        self.work.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, *, mapping=True, identity="com.android.vndk.v28", arm64_machine=183,
                capex=False, gapps=False, wrong_apk_identity=False, legacy=False):
        system = self.root / "fixture with spaces"
        system.mkdir()
        init = write(system, "system/bin/init", elf(64, 183)); init.chmod(0o755)
        (system / "init").symlink_to("/system/bin/init")
        write(system, "system/build.prop", "ro.build.version.release=17\n"
              "ro.system.product.cpu.abilist32=armeabi-v7a,armeabi\n")
        write(system, "system/product/etc/build.prop", "ro.lineage.build.version=24.0\n")
        if mapping:
            write(system, "system/etc/selinux/mapping/28.0.cil", "(typeattributeset sample_28_0 (sample))\n")
        if legacy:
            for directory, bits, machine in (("lib", 32, 40), ("lib64", 64, arm64_machine)):
                for name in ("libbase.so", "libc++.so", "libutils.so", "libhidlbase.so"):
                    write(system, f"system/{directory}/vndk-28/{name}", elf(bits, machine))
        else:
            apexroot = self.root / "apexroot"; apexroot.mkdir()
            write(apexroot, "apex_manifest.json", json.dumps({"name": identity, "version": 1}))
            for directory, bits, machine in (("lib", 32, 40), ("lib64", 64, arm64_machine)):
                for name in ("libbase.so", "libc++.so", "libutils.so", "libhidlbase.so"):
                    write(apexroot, f"{directory}/{name}", elf(bits, machine))
            payload = filesystem(apexroot, self.root / "payload.img", 8 * 1024**2)
            apex = self.root / "package.apex"
            with zipfile.ZipFile(apex, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(payload, "apex_payload.img")
            dest = system / "system/apex"; dest.mkdir(parents=True)
            if capex:
                with zipfile.ZipFile(dest / "arbitrary name.capex", "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    zf.write(apex, "original_apex")
            else:
                shutil.copyfile(apex, dest / "arbitrary name.apex")
        if gapps:
            for index, package in enumerate(MODULE.GAPPS_PACKAGES):
                apk = system / f"system/product/priv-app/Unrelated name {index}/base.apk"
                apk.parent.mkdir(parents=True)
                with zipfile.ZipFile(apk, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    if wrong_apk_identity:
                        package = "org.example.fake"
                    zf.writestr("AndroidManifest.xml", f'<manifest package="{package}"/>')
                    zf.writestr("classes.dex", b"dex\n039\x00" + b"\x00" * 112)
        return filesystem(system, self.root / "system image.img")

    def inspect(self, **kwargs):
        required = kwargs.pop("require_gapps", False)
        return MODULE.inspect(self.fixture(**kwargs), CONFIG, self.work, required)

    def test_positive_stays_not_flash_ready(self):
        report = self.inspect()
        self.assertTrue(report["static_pass"], report)
        self.assertFalse(report["boot_verified"])
        self.assertFalse(report["flash_ready"])
        self.assertFalse(report["kernel_compatibility_verified"])

    def test_missing_mapping_rejected(self):
        report = self.inspect(mapping=False)
        self.assertFalse(report["static_pass"])
        self.assertFalse(next(c["passed"] for c in report["checks"] if c["name"] == "selinux_vendor_mapping"))

    def test_apex_filename_does_not_establish_identity(self):
        report = self.inspect(identity="com.android.vndk.v34")
        self.assertFalse(report["static_pass"])
        self.assertEqual(report["vndk_candidates"], [])

    def test_x86_library_in_lib64_rejected(self):
        report = self.inspect(arm64_machine=62)
        self.assertFalse(report["static_pass"])
        self.assertEqual(report["vndk_candidates"][0]["libraries"]["lib64"], [])

    def test_capex_and_apk_content(self):
        report = self.inspect(capex=True, gapps=True, require_gapps=True)
        self.assertTrue(report["static_pass"], report)
        self.assertEqual(set(report["gapps_packages"]), set(MODULE.GAPPS_PACKAGES))

    def test_fake_google_apks_rejected(self):
        report = self.inspect(gapps=True, wrong_apk_identity=True, require_gapps=True)
        self.assertFalse(report["static_pass"])
        self.assertEqual(report["gapps_packages"], {})

    def test_legacy_vndk_layout(self):
        report = self.inspect(legacy=True)
        self.assertTrue(report["static_pass"], report)

    @unittest.skipUnless(shutil.which("img2simg") and shutil.which("simg2img"), "sparse tools required")
    def test_sparse_conversion(self):
        image = self.fixture()
        sparse = self.root / "sparse.img"
        subprocess.run(["img2simg", str(image), str(sparse)], check=True)
        report = MODULE.inspect(sparse, CONFIG, self.work, False)
        self.assertTrue(report["static_pass"], report)
        self.assertEqual(report["image_info"]["expanded_bytes"], image.stat().st_size)

    def test_oversized_sparse_stops_before_expansion(self):
        sparse = self.root / "too-big.img"
        sparse.write_bytes(struct.pack("<IHHHHIIII", MODULE.SPARSE_MAGIC, 1, 0, 28, 12,
                                       4096, 100000000, 1, 0))
        report = MODULE.inspect(sparse, CONFIG, self.work, False)
        self.assertFalse(report["static_pass"])
        self.assertEqual(list(self.work.iterdir()), [])

    def test_output_cannot_replace_input(self):
        image = self.fixture()
        before = image.read_bytes()
        result = subprocess.run(["python3", str(ROOT / "scripts/check_image.py"), str(image),
                                 "--work-dir", str(self.work), "--output", str(image)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(before, image.read_bytes())

    def test_output_cannot_replace_hardlinked_input(self):
        image = self.fixture()
        alias = self.root / "result.json"
        os.link(image, alias)
        result = subprocess.run(["python3", str(ROOT / "scripts/check_image.py"), str(image),
                                 "--work-dir", str(self.work), "--output", str(alias)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(MODULE.image_info(image)["format"], "raw_ext4")


if __name__ == "__main__":
    unittest.main()
