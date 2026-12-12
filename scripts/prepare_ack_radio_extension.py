#!/usr/bin/env python3
"""Pack the verified radio system files into a compact ext4 extension."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from check_image import Ext4, debug_quote
from prepare_ack_persistent_data import sha
from prepare_ack_radio_system import APEX_DIR, BASE, BASE_SHA, HIDL_PATH, RADIO_SYSTEM_FILES, SYSTEM_NAME

ROOT = Path(__file__).resolve().parents[1]
EXTENSION_NAME = "system-radio-extension.img"
REGISTRATION_FIX_SHA = "89ec21a5d0acea4343445983f175675d972edf53231f170e6e2341e54e59ace0"
TELEPHONY_JAR_PATH = "/system/framework/telephony-common.jar"
TELEPHONY_EXTENSION_PATH = "/telephony-common.jar"


def extension_filename(files):
    overlay = files.get(TELEPHONY_EXTENSION_PATH)
    if overlay is None:
        return EXTENSION_NAME
    digest = overlay["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise SystemExit("Invalid telephony overlay SHA-256")
    if digest == REGISTRATION_FIX_SHA:
        return "system-radio-regfix.img"
    # Keep the full staging path within toybox losetup's 64-byte field.
    return f"radio-t-{digest[:16]}.img"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system_manifest", type=Path, help="verified VNDK 29 system manifest")
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    parser.add_argument("--telephony-jar", type=Path, help="rebuilt telephony-common boot classpath jar")
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output directory must be under work/")
    manifest = json.loads(args.system_manifest.read_text())
    system = args.system_manifest.with_name(SYSTEM_NAME)
    if (manifest["base_system_sha256"] != BASE_SHA or manifest["system_name"] != SYSTEM_NAME
            or manifest["files"] != RADIO_SYSTEM_FILES or sha(system) != manifest["system_sha256"]
            or sha(BASE) != BASE_SHA):
        raise SystemExit("Radio system manifest or image does not match the verified base")

    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=False)
    baseline = Ext4(BASE, out)
    original = Ext4(system, out)
    apexes = baseline.listdir(APEX_DIR)
    expected_apexes = {"com.android.compos.apex", "com.android.vndk.v28.apex"}
    if {entry["name"] for entry in apexes} != expected_apexes:
        raise SystemExit("Unexpected APEX directory in the verified base")
    sources = {entry["path"]: (baseline, "/apex/" + entry["name"]) for entry in apexes}
    for path in RADIO_SYSTEM_FILES:
        sources[path] = (original, "/framework-manifest.xml" if path == HIDL_PATH
                         else "/apex/" + Path(path).name)

    files = {}
    size = 16 * 1024**2
    label = out / "system-file-label"
    label.write_bytes(b"u:object_r:system_file:s0\0")
    batch = ["mkdir /apex", "set_inode_field /apex mode 040755",
             f"ea_set -f {debug_quote(str(label))} /apex security.selinux"]
    def add_file(source, target, local):
        nonlocal size
        digest = sha(local)
        if source in RADIO_SYSTEM_FILES and digest != RADIO_SYSTEM_FILES[source]:
            raise SystemExit(f"Radio system file hash mismatch at {source}")
        size += local.stat().st_size
        files[target] = {"system_path": source, "sha256": digest}
        batch.extend([
            f"write {debug_quote(str(local))} {target}",
            f"set_inode_field {target} mode 0100644",
            f"set_inode_field {target} uid 0",
            f"set_inode_field {target} gid 0",
            f"ea_set -f {debug_quote(str(label))} {target} security.selinux",
        ])

    for source, (filesystem, target) in sources.items():
        local = filesystem.dump(source, out / Path(target).name)
        add_file(source, target, local)
    if args.telephony_jar:
        jar = args.telephony_jar.resolve()
        if not baseline.stat(TELEPHONY_JAR_PATH):
            raise SystemExit("The matched base is missing telephony-common.jar")
        with zipfile.ZipFile(jar) as stream:
            if "classes.dex" not in stream.namelist() or stream.testzip() is not None:
                raise SystemExit("Expected a valid dex jar for the telephony overlay")
        add_file(TELEPHONY_JAR_PATH, TELEPHONY_EXTENSION_PATH, jar)

    image = out / extension_filename(files)
    with image.open("xb") as stream:
        alignment = 1024**2
        stream.truncate((size + alignment - 1) // alignment * alignment)
    batch_path = out / "extension-debugfs.cmd"
    batch_path.write_text("\n".join(batch) + "\n")
    steps = {
        "format": ["mke2fs", "-q", "-F", "-t", "ext4", "-b", "4096", "-m", "0",
                   "-N", "64", "-O", "^has_journal", image],
        "install": ["debugfs", "-w", "-f", batch_path, image],
        "e2fsck": ["e2fsck", "-fn", image],
    }
    for name, command in steps.items():
        with (out / f"extension-{name}.log").open("wb") as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)

    extension = Ext4(image, out)
    for path, record in files.items():
        readback = extension.dump(path, out / "file-readback")
        if sha(readback) != record["sha256"] or extension.stat(path)["mode"] != 0o644:
            raise SystemExit(f"Invalid image readback at {path}")
        readback.unlink()
    for path in ("/apex", *files):
        readback_label = out / "label-readback"
        extension.command(f"ea_get -f {debug_quote(str(readback_label))} {path} security.selinux")
        if readback_label.read_bytes() != label.read_bytes():
            raise SystemExit(f"Invalid SELinux context at {path}")
        readback_label.unlink()

    report = {
        "base_system_sha256": BASE_SHA,
        "extension_name": image.name,
        "extension_bytes": image.stat().st_size,
        "extension_sha256": sha(image),
        "files": files,
    }
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Prepared radio extension {image} ({report['extension_bytes']} bytes)")


if __name__ == "__main__":
    main()
