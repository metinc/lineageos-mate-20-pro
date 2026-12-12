#!/usr/bin/env python3
"""Add the verified EMUI 12 radio service to a copy of the thermal v4 vendor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from check_image import Ext4, debug_quote
from prepare_ack_persistent_data import replace, sha
from prepare_ack_radio_runtime import RILD, RUNTIME_LIBS, SYSTEM_LIBS, VNDK_LIBS, linker_config

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/ack-thermal-hal-integration-v4/vendor-thermal-v4.img"
BASE_SHA = "466cee1b0dde4457e6ed2ae76a90705416fe61c0403fe55cbc92bfe4d6f1509e"
RUNTIME_SHA = "0fe55aba588a3796c8dc910c0055581b72ac32fd0b9298fcd7d57c081ff08e88"
VENDOR_NAME = "vendor-radio-v29-v2.img"
PRIVATE_LIBS = "/lib64/lya-radio"
RADIO_RC = "/etc/init/rild.rc"
LINKER_CONFIG = "/etc/ld.config.lya-radio.txt"
VINTF = "/etc/vintf/manifest/radio-lya.xml"
UEVENTD = "/etc/ueventd.rc"
BALONG_LIBS = ("libbalong-ril.so", "libbalong-ril-1.so", "libbalong-ril-2.so")
COMMAND_PORTS = ("appvcom", "appvcom1", "appvcom5", "appvcom6", "appvcom10", "appvcom13",
                 "appvcom14", "appvcom15", "appvcom20", "appvcom21", "appvcom25", "appvcom26")
RILD_PATH = "/" + RILD.removeprefix("vendor/")
REPLACED_PATHS = (RADIO_RC, RILD_PATH, UEVENTD)
HOST_TOOLS = ROOT / "work/out-gapps/host/linux-x86/bin"


def verified_radio_vendor(manifest):
    image = manifest.with_name(VENDOR_NAME)
    report = json.loads(manifest.read_text())
    if (report["base_vendor_sha256"] != BASE_SHA or report["runtime_sha256"] != RUNTIME_SHA
            or report["vendor_name"] != VENDOR_NAME or report["vendor_bytes"] != 1115684864
            or image.stat().st_size != report["vendor_bytes"] or sha(image) != report["vendor_sha256"]
            or any(not re.fullmatch(r"/(?:bin/hw|etc(?:/init|/vintf/manifest)?|lib64/lya-radio)/[A-Za-z0-9_@.-]+", path)
                   or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
                   for path, entry in report["files"].items())):
        raise SystemExit("Invalid matched radio vendor manifest or image")
    return report


def logged(command, log):
    with log.open("wb") as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, check=True)


def read_label(filesystem, path, target):
    filesystem.command(f"ea_get -f {debug_quote(str(target))} {path} security.selinux")
    return target.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path, help="verified archived radio runtime")
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output directory must be under work/")
    if sha(runtime / "manifest.json") != RUNTIME_SHA or sha(BASE) != BASE_SHA:
        raise SystemExit("Radio runtime or thermal vendor does not match the verified input")
    if shutil.disk_usage(ROOT).free < 2 * BASE.stat().st_size:
        raise SystemExit("Insufficient host space for the vendor copy")
    report = json.loads((runtime / "manifest.json").read_text())
    vintf = runtime / "radio-vintf.xml"
    if sha(vintf) != report["radio_vintf_sha256"]:
        raise SystemExit("Radio VINTF input changed")

    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=False)
    base = Ext4(BASE, out)
    rc = out / "rild.rc"
    original_service = f"service vendor.ril-daemon /vendor{RILD_PATH}\n"
    service = original_service.rstrip() + f" -l /vendor{PRIVATE_LIBS}/libcommril.so\n"
    # Keep Android's existing UID, groups, capabilities and rild_exec context.
    # Start explicitly on the diagnostic boot after checking its safeguards.
    rc.write_text(replace(base.read(RADIO_RC).decode(), original_service,
                          service + "    disabled\n    oneshot\n"
                          f"    setenv LD_CONFIG_FILE /vendor{LINKER_CONFIG}\n"))
    logged([HOST_TOOLS / "host_init_verifier", rc], out / "init-verifier.log")
    config = out / "ld.config.lya-radio.txt"
    config.write_text(linker_config(["/vendor/bin/hw"], [
        "/vendor" + PRIVATE_LIBS, "/" + VNDK_LIBS, "/" + RUNTIME_LIBS, "/" + SYSTEM_LIBS]))
    ueventd = out / "ueventd.rc"
    ueventd.write_text(base.read(UEVENTD).decode().rstrip() + "\n\n"
                       "# EMUI 12 command ports used by the Huawei RIL.\n" + "".join(
                           f"/dev/{port} 0660 radio radio\n" for port in COMMAND_PORTS))

    manifests = [base.dump("/etc/vintf/manifest.xml", out / "base-device.xml")]
    for entry in base.listdir("/etc/vintf/manifest"):
        if entry["name"].endswith(".xml"):
            manifests.append(base.dump(entry["path"], out / entry["name"]))
    logged([HOST_TOOLS / "assemble_vintf", "-i", ":".join(map(str, [*manifests, vintf])),
            "-o", out / "merged-device.xml"], out / "assemble-vintf.log")

    files = {RADIO_RC: (rc, 0o644, "vendor_configs_file"),
             LINKER_CONFIG: (config, 0o644, "vendor_configs_file"),
             UEVENTD: (ueventd, 0o644, "vendor_configs_file"),
             VINTF: (vintf, 0o644, "vendor_configs_file")}
    for path, digest in report["files"].items():
        source = runtime / path.lstrip("/")
        if sha(source) != digest:
            raise SystemExit(f"Removed or changed archived radio file {path}")
        if path == "/" + RILD:
            files[RILD_PATH] = (source, 0o755, "rild_exec")
        else:
            files[f"{PRIVATE_LIBS}/{source.name}"] = (source, 0o644, "vendor_file")

    aliases = {f"/lib64/{name}": f"{PRIVATE_LIBS.removeprefix('/lib64/')}/{name}"
               for name in BALONG_LIBS}
    # Android 17's liblog and libcgroup runtime need their matching C++ and base ABIs.
    aliases.update({f"{PRIVATE_LIBS}/{name}": f"/system/lib64/{name}"
                    for name in ("libc++.so", "libbase.so")})
    replace_paths = set(REPLACED_PATHS)
    if base.stat(PRIVATE_LIBS) or any(base.stat(path) for path in (files.keys() | aliases.keys()) - replace_paths):
        raise SystemExit("Radio installation would overwrite existing vendor files")

    labels = {}
    for kind in {kind for _, _, kind in files.values()}:
        labels[kind] = out / (kind + ".label")
        labels[kind].write_bytes(f"u:object_r:{kind}:s0\0".encode())
    readback = out / "label-readback"
    for path in replace_paths:
        if read_label(base, path, readback) != labels[files[path][2]].read_bytes():
            raise SystemExit(f"Existing vendor label differs at {path}")
        readback.unlink()

    # Use relative links for the absolute /vendor/lib64 paths in libcommril.
    vendor_label = debug_quote(str(labels["vendor_file"]))
    commands = [f"mkdir {PRIVATE_LIBS}", f"set_inode_field {PRIVATE_LIBS} mode 040755",
                f"ea_set -f {vendor_label} {PRIVATE_LIBS} security.selinux"]
    commands.extend(f"rm {path}" for path in sorted(replace_paths))
    metadata = {}
    for path, (source, mode, kind) in sorted(files.items()):
        label = debug_quote(str(labels[kind]))
        commands.extend([f"write {debug_quote(str(source))} {path}",
                         f"set_inode_field {path} mode {0o100000 | mode:07o}",
                         f"ea_set -f {label} {path} security.selinux"])
        metadata[path] = {"sha256": sha(source), "mode": mode, "label": kind}
    for path, target in aliases.items():
        commands.extend([f"symlink {path} {target}", f"ea_set -f {vendor_label} {path} security.selinux"])
    batch = out / "vendor-debugfs.cmd"
    batch.write_text("\n".join(commands) + "\n")
    image = out / VENDOR_NAME
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", BASE, image], check=True)
    logged(["debugfs", "-w", "-f", batch, image], out / "vendor-debugfs.log")
    logged(["e2fsck", "-fn", image], out / "vendor-e2fsck.log")

    candidate = Ext4(image, out)
    for path, info in metadata.items():
        actual = candidate.stat(path)
        if (not actual or actual["type"] != "regular" or actual["mode"] != info["mode"]
                or hashlib.sha256(candidate.read(path)).hexdigest() != info["sha256"]
                or read_label(candidate, path, readback) != labels[info["label"]].read_bytes()):
            raise SystemExit(f"Radio vendor readback mismatch at {path}")
        readback.unlink()
    for path, target in aliases.items():
        if candidate.stat(path)["link"] != target:
            raise SystemExit(f"Radio vendor symlink mismatch at {path}")
    if image.stat().st_size != BASE.stat().st_size:
        raise SystemExit("Unexpected change in the vendor image size")

    (out / "manifest.json").write_text(json.dumps({
        "base_vendor_sha256": BASE_SHA, "vendor_name": VENDOR_NAME,
        "vendor_sha256": sha(image), "vendor_bytes": image.stat().st_size,
        "runtime_sha256": RUNTIME_SHA, "files": metadata, "aliases": aliases,
    }, indent=2) + "\n")
    print(f"Verified Huawei radio vendor image {image}")


if __name__ == "__main__":
    main()
