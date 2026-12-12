#!/usr/bin/env python3
"""Recover the public module-signing certificate from the captured stock kernel.

Validate detached CMS signatures on local, unchanged vendor modules. This skips
external certificate-chain validation, not CMS content or signature validation.
Reads firmware/module inputs; writes only the selected local output directory.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
STOCK_SHA256 = "d560582da6d299e3d1445b0a9b3ea58aefef6745a951bbb77a05de2077ecaeed"
CERT_SHA256 = "b1d52b69a8ef294813fe361121d26754755954c78bcfb3924df7916a6d3a90df"
EXPECTED_MODULES = {
    "hisi_dummy_ko.ko": "4652e7b8f687b48ac0c194b59d69de1ccbc9ab7e8ac281b98a733f7b23cd262f",
    "sw.ko": "ed74ba00b649fe255bbdc0bbfedb8139d3eb96a618d582238eb5f4f14491f9e3",
    "balong_modem.ko": "8a0c8ff94045c5356a9378a8708bcfa3eab443a5c17c7d156cd8760a442f88bd",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--modules", type=Path, default=ROOT / "work/vendor-modules")
    parser.add_argument("--out", type=Path, default=ROOT / "work/kernel/recovered-trust")
    args = parser.parse_args()
    image = args.image.read_bytes()
    if sha(image) != STOCK_SHA256:
        raise SystemExit("Image does not match the recorded EMUI9.1.0.358 stock image hash")
    gzip_offset = image.find(b"\x1f\x8b\x08")
    decompressor = zlib.decompressobj(31)
    raw = decompressor.decompress(image[gzip_offset:], 128 * 1024 * 1024)
    if gzip_offset < 0 or not decompressor.eof:
        raise SystemExit("No complete bounded gzip kernel payload")
    args.out.mkdir(parents=True, exist_ok=True)
    offsets = set()
    certificate = None
    # Search nearby ASN.1 sequence starts, then authenticate the known public DER.
    for match in re.finditer(b"Kernel Signing Key", raw):
        for offset in range(max(0, match.start() - 1024), match.start()):
            if raw[offset:offset + 2] != b"\x30\x82":
                continue
            size = int.from_bytes(raw[offset + 2:offset + 4], "big") + 4
            candidate = raw[offset:offset + size]
            if 300 <= size <= 8192 and sha(candidate) == CERT_SHA256:
                offsets.add(offset)
                certificate = candidate
    if certificate is None:
        raise SystemExit("Expected public Huawei certificate not found")
    der = args.out / "huawei-stock-module-signing.der"
    pem = args.out / "huawei-stock-module-signing.pem"
    der.write_bytes(certificate)
    subprocess.run(["openssl", "x509", "-inform", "DER", "-in", str(der), "-out", str(pem)], check=True)
    details = subprocess.check_output(["openssl", "x509", "-in", str(pem), "-noout", "-subject", "-issuer", "-serial", "-fingerprint", "-sha256"], text=True)
    report = {"archive_image": str(args.image.resolve()), "archive_image_sha256": sha(image),
              "gzip_offset": gzip_offset, "decompressed_image_bytes": len(raw),
              "decompressed_image_sha256": sha(raw), "certificate_offsets": sorted(offsets),
              "certificate_bytes": len(certificate), "certificate_sha256": sha(certificate),
              "openssl_certificate": details, "external_chain_validated": False,
              "verification_method": "openssl cms -verify -binary -noverify with certificate from captured stock kernel",
              "module_signature_checks": {}}
    with tempfile.TemporaryDirectory(prefix="verify-modules-", dir=args.out) as temporary:
        temporary = Path(temporary)
        for name, expected in EXPECTED_MODULES.items():
            module = (args.modules / name).read_bytes()
            if sha(module) != expected or not module.endswith(b"~Module signature appended~\n"):
                raise SystemExit(f"Module changed or no signature trailer: {name}")
            metadata = struct.unpack(">BBBBB3sI", module[-40:-28])
            if metadata[2] != 2 or metadata[3] or metadata[4]:
                raise SystemExit(f"Unexpected signature format: {name}")
            siglen = metadata[6]
            unsigned_size = len(module) - 40 - siglen
            if unsigned_size <= 0:
                raise SystemExit(f"Invalid signature length: {name}")
            content, signature = temporary / "content", temporary / "signature.der"
            content.write_bytes(module[:unsigned_size])
            signature.write_bytes(module[unsigned_size:-40])
            command = ["openssl", "cms", "-verify", "-binary", "-inform", "DER", "-in", str(signature),
                       "-content", str(content), "-certfile", str(pem), "-noverify", "-out", "/dev/null"]
            result = subprocess.run(command, capture_output=True, text=True)
            report["module_signature_checks"][name] = {"sha256": expected, "unsigned_bytes": unsigned_size,
                "signature_bytes": siglen, "exit_code": result.returncode, "message": result.stderr.strip()}
    (args.out / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if any(result["exit_code"] for result in report["module_signature_checks"].values()):
        raise SystemExit("One or more module signatures failed verification")


if __name__ == "__main__":
    main()
