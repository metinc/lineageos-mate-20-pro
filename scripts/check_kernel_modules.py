#!/usr/bin/env python3
"""Check the three jointly built modules locally; never load or install them.

Uses kmod/readelf for ELF inspection and OpenSSL for detached signature checks.
Matching CRCs and signatures do not prove structure ABI or device compatibility.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

EXPECTED = {"hisi_dummy_ko.ko", "balong_modem.ko", "sw.ko"}
MAGIC = b"~Module signature appended~\n"


def run(argv):
    return subprocess.check_output(argv, text=True, stderr=subprocess.PIPE, timeout=60)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--modules-dir", type=Path, required=True)
    parser.add_argument("--certificate", type=Path)
    parser.add_argument("--unsigned", action="store_true", help="Inspect intermediate unsigned modules only")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if not args.unsigned and not args.certificate:
        parser.error("Signed inspection requires a public --certificate")
    symvers = args.build_dir / "Module.symvers"
    exports = {}
    for line in symvers.read_text().splitlines():
        crc, name, provider, *_ = line.split()
        value = (int(crc, 16), provider)
        if name in exports and exports[name] != value:
            raise ValueError(f"Conflicting export: {name}")
        exports[name] = value
    modules = sorted(args.modules_dir.rglob("*.ko"))
    if len(modules) != 3 or {p.name for p in modules} != EXPECTED:
        raise ValueError("Expected exactly the three reviewed modules")
    report = {"scope": "local symbol CRC and signature inspection", "phone_operations": 0,
              "module_load_tested": False, "structure_abi_validated": False, "flash_ready": False,
              "symvers_sha256": sha(symvers), "modules": {}, "errors": []}
    if args.certificate:
        if b"PRIVATE KEY" in args.certificate.read_bytes():
            raise ValueError("Pass a public certificate file without private key material")
        der = subprocess.check_output(["openssl", "x509", "-in", str(args.certificate), "-outform", "DER"])
        image = args.build_dir / "arch/arm64/boot/Image"
        if not 0 < image.stat().st_size <= 128 * 1024 * 1024:
            raise ValueError("Unexpected raw kernel image size")
        embedded = der in image.read_bytes()
        report.update(certificate_sha256=hashlib.sha256(der).hexdigest(), certificate_in_kernel_image=embedded,
                      image_sha256=sha(image))
        if not embedded:
            report["errors"].append("Signing certificate is absent from the built raw kernel image")
        config = (args.build_dir / ".config").read_text().splitlines()
        for option in ["CONFIG_MODULE_SIG=y", "CONFIG_MODULE_SIG_FORCE=y", "CONFIG_MODVERSIONS=y"]:
            if option not in config:
                report["errors"].append(f"Required config missing: {option}")
    magics = set()
    for module in modules:
        data = module.read_bytes()
        if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", data, 16) != (1, 183):
            raise ValueError(f"Not an ELF64 little-endian AArch64 relocatable module: {module}")
        versions = {}
        for line in run(["modprobe", "--show-modversions", str(module)]).splitlines():
            crc, name = line.split()
            if name in versions:
                raise ValueError(f"Duplicate import CRC: {module.name}: {name}")
            versions[name] = int(crc, 16)
        missing = sorted(set(versions) - set(exports))
        mismatches = sorted(name for name, crc in versions.items() if name in exports and crc != exports[name][0])
        required, weak = set(), set()
        for line in run(["readelf", "--wide", "--symbols", str(module)]).splitlines():
            fields = line.split()
            if len(fields) == 8 and fields[6] == "UND":
                if fields[4] == "GLOBAL":
                    required.add(fields[7])
                elif fields[4] == "WEAK":
                    weak.add(fields[7])
        unversioned = sorted(required - set(versions))
        vermagic = run(["modinfo", "-F", "vermagic", str(module)]).strip()
        magics.add(vermagic)
        result = {"path": str(module.resolve()), "sha256": sha(module), "bytes": len(data),
                  "vermagic": vermagic, "import_count": len(versions), "missing_exports": missing,
                  "mismatched_crcs": mismatches, "unversioned_global_imports": unversioned,
                  "weak_imports": sorted(weak), "signature_verified": False,
                  "import_crcs": {n: f"0x{v:08x}" for n, v in sorted(versions.items())}}
        if missing or mismatches or unversioned or "module_layout" not in versions:
            report["errors"].append(f"Symbol verification failed: {module.name}")
        if not args.unsigned:
            if not data.endswith(MAGIC) or len(data) < 40:
                raise ValueError(f"Missing signature trailer: {module.name}")
            algo, hash_id, ident, signer, key_id, padding, length = struct.unpack(">BBBBB3sI", data[-40:-28])
            if (algo, hash_id, ident, signer, key_id, padding) != (0, 0, 2, 0, 0, b"\0\0\0") or not 0 < length < len(data) - 40:
                raise ValueError(f"Unexpected PKCS#7 signature format: {module.name}")
            with tempfile.TemporaryDirectory(prefix="module-signature-") as temporary:
                temp = Path(temporary)
                (temp / "content").write_bytes(data[:-40-length])
                (temp / "signature").write_bytes(data[-40-length:-40])
                # -nointern forces use of the supplied embedded public certificate.
                # -noverify skips PKI chain validation, not content/signature verification.
                command = ["openssl", "cms", "-verify", "-binary", "-inform", "DER", "-in", str(temp / "signature"),
                           "-content", str(temp / "content"), "-nointern", "-certfile", str(args.certificate),
                           "-noverify", "-out", "/dev/null"]
                verify = subprocess.run(command, capture_output=True, text=True, timeout=60)
                result.update(signature_verified=verify.returncode == 0, signature_check=verify.stderr.strip())
                if verify.returncode:
                    report["errors"].append(f"Signature verification failed: {module.name}")
        report["modules"][module.name] = result
    if len(magics) != 1:
        report["errors"].append("Module vermagic values differ")
    report["status"] = "failed" if report["errors"] else ("unsigned_symbol_checks_passed" if args.unsigned else "signed_symbol_checks_passed")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "errors": report["errors"],
                      "imports": {k: v["import_count"] for k, v in report["modules"].items()}}, indent=2))
    return bool(report["errors"])


if __name__ == "__main__":
    raise SystemExit(main())
