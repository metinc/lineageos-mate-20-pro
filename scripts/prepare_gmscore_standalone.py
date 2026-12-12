#!/usr/bin/env python3
"""Extract unchanged LYA Google inputs from verified MTG repository splits.

No network, signing or flashing. Writes only generated inputs to the staged
Android device tree. Run after stage_device.sh, before lunch, for BOTH variants.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

REVISION = "822ff6a805533792ae43a9c3f2a159222da22a6f"
EROFS_REVISION = "abbde14092ad3abd8908b864fa9b04685820577b"
PROJECT = Path(__file__).resolve().parents[1]
APEX_SHA256 = "fd56d1e45eb46c9a56253129242231c0d47555e568870ae39c1317ca818efa4c"
APEX_SIZE = 146501632
SPLITS = [
    ("com.google.android.gmssystem.prodvic.apex.00", 103809024,
     "8a5845057adef8ffd76e316ec2f001e277cbdbb63cf503f64dff7a09420660e1"),
    ("com.google.android.gmssystem.prodvic.apex.01", 42692608,
     "11eade1ff66f7b11124402b16146808935813ada184026e0479cbe954bd1e7b3"),
]
PRODUCTS = {
    "arm64/arm64-vendor.mk": "702220003cbe6ee3366626d376771de9e375ffb4ee0eaaeb7b5a985963e24e54",
    "common/common-vendor.mk": "e0e238319851cc844658dfe454a7cd3edd07eafee68abaf28bae38e20eac8805",
}
FILES = [
    ("priv-app/PrebuiltGmsCoreVic@361800000/PrebuiltGmsCoreVic.apk", 217107692,
     "35f23040de6362a77103edb4b23825cfed7310ab6efe4d59310f817d79e6c1c2"),
    ("etc/permissions/privapp_allowlist_com.google.android.gmssystem.xml", 10069,
     "2bca05d3f803a362ebf95354e299654bb25ea65c4083fa516b6dd95b26b56a7f"),
    ("etc/sysconfig/preinstalled_packages_com.google.android.gmssystem.xml", 490,
     "f1fcd4d27845c367743ece1c5ba2252158c7c1e0a9657c78037e926c0d6113c3"),
]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected, size=None):
    if size is not None and path.stat().st_size != size:
        raise ValueError(f"Unexpected size (or Git LFS pointer): {path}")
    if digest(path) != expected:
        raise ValueError(f"SHA256 mismatch: {path}")


def overlaps(left, right):
    return left == right or left in right.parents or right in left.parents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--android-source", type=Path, required=True)
    parser.add_argument("--gapps-dir", type=Path, required=True)
    parser.add_argument("--scratch-dir", type=Path, required=True)
    parser.add_argument("--fsck-erofs", type=Path, required=True)
    parser.add_argument("--tool-provenance", type=Path, required=True,
                        help="provenance.json produced by bootstrap_erofs_tools.py")
    parser.add_argument("--extract-timeout", type=int, default=120)
    args = parser.parse_args()
    android = args.android_source.resolve(strict=True)
    source = args.gapps_dir.resolve(strict=True)
    tool = args.fsck_erofs.resolve(strict=True)
    device = android / "device/huawei/lya/gapps"
    output = (device / "proprietary").resolve()
    scratch_root = args.scratch_dir.resolve()
    work_root = (PROJECT / "work").resolve()
    if not (android / "build/envsetup.sh").is_file() or not (device / "Android.bp").is_file():
        parser.error("stage the LYA device tree into an Android source checkout first")
    if not output.is_relative_to(android) or output.is_relative_to(PROJECT / "device"):
        parser.error("generated output must stay inside the staged Android checkout")
    if scratch_root == work_root or not scratch_root.is_relative_to(work_root):
        parser.error("scratch directory must be a dedicated directory below project/work")
    if any(overlaps(a, b) for a, b in [(source, output), (source, scratch_root),
                                      (output, scratch_root)]):
        parser.error("input, generated output and scratch directory must not overlap")
    if overlaps(tool, output) or overlaps(tool, scratch_root):
        parser.error("extraction tool must be outside output and scratch directories")
    if not 1 <= args.extract_timeout <= 600:
        parser.error("extract-timeout must be between 1 and 600 seconds")
    tool_report = json.loads(args.tool_provenance.read_text())
    if tool_report.get("revision") != EROFS_REVISION:
        parser.error("unexpected erofs-utils source revision")
    verify(tool, tool_report["tools"]["fsck.erofs"]["sha256"])
    for path, expected in PRODUCTS.items():
        verify(source / path, expected)
    scratch_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lya-gms-", dir=scratch_root) as tmp:
        scratch = Path(tmp)
        apex = scratch / "gms.apex"
        with apex.open("wb") as target:
            for name, size, expected in SPLITS:
                part = source / "arm64/proprietary/product/apex" / name
                verify(part, expected, size)
                with part.open("rb") as stream:
                    shutil.copyfileobj(stream, target)
        verify(apex, APEX_SHA256, APEX_SIZE)
        payload = scratch / "apex_payload.img"
        with zipfile.ZipFile(apex) as archive:
            info = archive.getinfo("apex_payload.img")
            if info.file_size != 146423808 or info.compress_type != zipfile.ZIP_STORED:
                raise ValueError("Unexpected APEX payload entry")
            with archive.open(info) as stream, payload.open("wb") as target:
                shutil.copyfileobj(stream, target)
        extracted = scratch / "extracted"
        result = subprocess.run([str(tool), f"--extract={extracted}", str(payload)],
                                capture_output=True, text=True, timeout=args.extract_timeout)
        if result.returncode:
            raise RuntimeError(f"EROFS validation/extraction failed: {result.stderr}")
        for path, size, expected in FILES:
            verify(extracted / path, expected, size)
        # Verify everything before creating/replacing any generated inputs.
        output.mkdir(parents=True, exist_ok=True)
        for path, size, expected in FILES:
            name = Path(path).name
            with tempfile.NamedTemporaryFile(prefix=name + ".", dir=output, delete=False) as file:
                pending = Path(file.name)
            try:
                shutil.copyfile(extracted / path, pending)
                pending.chmod(0o644)
                verify(pending, expected, size)
                pending.replace(output / name)
            finally:
                pending.unlink(missing_ok=True)
        report = {
            "source": "https://github.com/MindTheGapps/vendor_gapps",
            "revision": REVISION, "apex_sha256": APEX_SHA256,
            "apex_bytes": APEX_SIZE,
            "product_makefiles": PRODUCTS,
            "splits": [{"name": p, "bytes": n, "sha256": h} for p, n, h in SPLITS],
            "payload_sha256": digest(payload),
            "fsck_erofs_sha256": digest(tool), "fsck_exit_code": result.returncode,
            "tool_provenance_sha256": digest(args.tool_provenance),
            "extract_timeout_seconds": args.extract_timeout,
            "preparer_sha256": digest(Path(__file__)),
            "output_directory": str(output),
            "files": [{"payload_path": p, "output": Path(p).name,
                       "bytes": n, "sha256": h} for p, n, h in FILES],
            "apk_changed_or_resigned": False,
            "runtime_verified": False,
        }
        (output / "provenance.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"Google input preparation failed: {error}") from error
