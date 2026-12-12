#!/usr/bin/env python3
"""Build the private modem storage handoff from the matched thermal v4 profile."""
import argparse
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

import prepare_ack_usb_initramfs as runtime
from ack_modem_first_stage import build_first_stage
from check_image import Ext4
from prepare_ack_persistent_data import replace, sha
from prepare_ack_radio_extension import TELEPHONY_EXTENSION_PATH, TELEPHONY_JAR_PATH, extension_filename
from prepare_ack_radio_system import RADIO_SYSTEM_FILES, SYSTEM_NAME
from prepare_ack_radio_vendor import REPLACED_PATHS, VENDOR_NAME, verified_radio_vendor
from prepare_ack_recovery_runtime import elf_info
from prepare_ack_usb_startup_initramfs import read_archive

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/ack-thermal-hal-integration-v4"
STAGED = ROOT / "reports/ack-thermal-hal-staged-v4.json"
HOOK = ROOT / "device/huawei/lya/ack/android-init/modem-nv-handoff.h"
FIRST_STAGE = ROOT / "reports/kernel-ack-android-first-stage-build.json"
FIRMWARE = ROOT / "reports/ack-modem-firmware-reference-v1.json"


def extension_mount_script(text, size, filename):
    anchor = '[ ! -e /sys/class/block/loop2/loop/backing_file ]\n'
    text = replace(text, anchor, anchor + '''radio=/mnt/lya-a17-radio
short_stage=/mnt/lya-stage
[ ! -e "$radio" ] && [ ! -e "$short_stage" ]
[ "$(tb cat /sys/class/block/loop3/dev)" = 7:3 ]
[ ! -e /sys/class/block/loop3/loop/backing_file ]
if [ ! -e /dev/loop3 ]; then tb mknod /dev/loop3 b 7 3; fi
[ "$(tb stat -c '%t:%T' /dev/loop3)" = 7:3 ]
tb mkdir "$radio"
mounted_radio=0
''')
    text = replace(text, 'tb mkdir -p "$stage" "$system" "$vendor"', '''final_stage="$stage"
stage="$short_stage"
tb mkdir -p "$stage" "$final_stage" "$system" "$vendor"''')
    text = replace(text, " for loop in loop2 loop0 loop1; do", ''' if [ "$mounted_radio" = 1 ]; then tb umount "$radio" || true; fi
 tb rmdir "$radio" 2>/dev/null || true
 for loop in loop3 loop2 loop0 loop1; do''')
    text = replace(text, 'tb rmdir "$vendor" "$system" "$stage"',
                   'tb rmdir "$vendor" "$system" "$short_stage" "$final_stage"')
    anchor = "mounted_stage=1\n"
    return replace(text, anchor, anchor + f'''file="$stage/unencrypted/lya-ack/{filename}"
[ -f "$file" ] && [ ! -L "$file" ]
[ "$(tb stat -c '%u:%a:%h:%s' "$file")" = 0:600:1:{size} ]
# Native toybox stores the canonical backing path in a 64-byte field.
tb losetup -r /dev/loop3 "$file"
tb mount -o move "$stage" "$final_stage"
stage="$final_stage"
tb rmdir "$short_stage"
[ "$(tb cat /sys/class/block/loop3/loop/backing_file)" = "$stage/unencrypted/lya-ack/{filename}" ]
[ "$(tb blockdev --getro /dev/loop3)" = 1 ]
[ "$(tb blockdev --getsize64 /dev/loop3)" = {size} ]
tb mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/loop3 "$radio"
mounted_radio=1
''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--radio-system", type=Path, help="verified VNDK 29 system manifest")
    profile.add_argument("--radio-extension", type=Path, help="verified compact radio extension manifest")
    parser.add_argument("--radio-vendor", type=Path, help="verified radio vendor manifest with the compact extension")
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output directory must be under work/")
    if args.radio_vendor and (not args.radio_extension or not args.radio_vendor.resolve().is_relative_to(ROOT / "work")):
        parser.error("--radio-vendor requires --radio-extension and a manifest under work/")

    manifest_path = BASE / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    staged = json.loads(STAGED.read_text())
    if sha(manifest_path) != staged["manifest_sha256"]:
        raise SystemExit("Thermal v4 staging manifest mismatch")
    for name in ("handoff", "mounts", "vendor"):
        if sha(ROOT / manifest[f"{name}_path"]) != manifest[f"{name}_sha256"]:
            raise SystemExit(f"Thermal v4 {name} input changed")
    radio_vendor = verified_radio_vendor(args.radio_vendor.resolve()) if args.radio_vendor else None

    radio = None
    if args.radio_system:
        radio_manifest = args.radio_system.resolve()
        if not radio_manifest.is_relative_to(ROOT / "work"):
            parser.error("radio system manifest must be under work/")
        radio = json.loads(radio_manifest.read_text())
        if (radio["base_system_sha256"] != manifest["system_sha256"]
                or radio["system_name"] != SYSTEM_NAME
                or radio.get("files") != RADIO_SYSTEM_FILES
                or sha(radio_manifest.with_name(SYSTEM_NAME)) != radio["system_sha256"]):
            raise SystemExit("Radio system does not match the verified thermal v4 base and radio files")
    extension = None
    telephony_overlay = False
    if args.radio_extension:
        extension_manifest = args.radio_extension.resolve()
        if not extension_manifest.is_relative_to(ROOT / "work"):
            parser.error("radio extension manifest must be under work/")
        extension = json.loads(extension_manifest.read_text())
        extension_name = extension_filename(extension["files"])
        image = extension_manifest.with_name(extension_name)
        size = image.stat().st_size
        file_hashes = {item["system_path"]: item["sha256"] for item in extension["files"].values()}
        if (extension["base_system_sha256"] != manifest["system_sha256"]
                or extension["extension_name"] != extension_name
                or extension["extension_bytes"] != size or not 0 < size <= 384 * 1024**2
                or size % 4096 or sha(image) != extension["extension_sha256"]
                or any(file_hashes.get(path) != digest for path, digest in RADIO_SYSTEM_FILES.items())):
            raise SystemExit("Radio extension does not match the verified thermal v4 base and radio files")
        telephony_overlay = TELEPHONY_EXTENSION_PATH in extension["files"]
        if telephony_overlay:
            record = extension["files"][TELEPHONY_EXTENSION_PATH]
            if (record["system_path"] != TELEPHONY_JAR_PATH
                    or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])):
                raise SystemExit("Invalid telephony overlay record")

    os.umask(0o077)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    before = read_archive((ROOT / manifest["handoff_path"]).read_bytes())
    first_stage_name = "sbin/lya-android-first-stage"
    first_spec = json.loads(FIRST_STAGE.read_text())
    original_first = before[first_stage_name][1]
    first, first_commands, first_inputs = build_first_stage(
        ROOT / "work/android", out / "first-stage", HOOK.parent, first_spec, original_first,
        radio_extension=extension is not None, telephony_overlay=telephony_overlay)
    if elf_info(first)["interpreter"]:
        raise SystemExit("Android first stage must be statically linked")

    source = out / "runtime"
    shutil.copytree(BASE / "runtime", source)
    hooks = (HOOK, *(HOOK.with_name(name) for name in (
        "modem-tree-mounts.h", "modem-firmware-mount.h", "lya-modem-mount-paths.h")))
    if extension:
        hooks += tuple(HOOK.with_name(name) for name in (
            "radio-extension-mounts.h", "radio-extension-handoff.h"))
        overlay_flag = "#define LYA_RADIO_TELEPHONY_OVERLAY\n" if telephony_overlay else ""
        (source / "radio-extension-id.h").write_text(
            f'#define LYA_RADIO_EXTENSION_SHA "{extension["extension_sha256"]}"\n'
            f'#define LYA_RADIO_EXTENSION_SECTORS "{extension["extension_bytes"] // 512}"\n'
            f'#define LYA_RADIO_EXTENSION_BACKING "/mnt/lya-a17-stage/unencrypted/lya-ack/{extension_name}"\n'
            + overlay_flag)
    for path in hooks:
        shutil.copyfile(path, source / path.name)
    firmware = json.loads(FIRMWARE.read_text())
    firmware_digest = firmware["partition_sha256"]
    firmware_bytes = firmware["partition_bytes"]
    if (firmware["partition_node"] != "/dev/block/sdd47" or
            not firmware["reference_mount_read_only"] or
            firmware["reference_filesystem"] != "ext4" or
            not re.fullmatch(r"[0-9a-f]{64}", firmware_digest) or firmware_bytes != 56 * 1024**2):
        raise SystemExit("Unexpected reference modem firmware identity")
    (source / "modem-firmware-id.h").write_text(
        f'#define LYA_MODEM_FIRMWARE_SHA "{firmware_digest}"\n'
        f"#define LYA_MODEM_FIRMWARE_BYTES {firmware_bytes}ULL\n")
    ids = source / "android-handoff-ids.h"
    old = first_spec["binary"]
    header_ids = replace(ids.read_text(), old["sha256"], sha(first))
    ids.write_text(replace(header_ids, f"LYA_FIRST_STAGE_BYTES {old['bytes']}",
                           f"LYA_FIRST_STAGE_BYTES {first.stat().st_size}"))
    header = source / "android-handoff.h"
    body = replace(header.read_text(), '#include "persistent-data.h"\n',
                   '#include "persistent-data.h"\n#include "modem-nv-handoff.h"\n'
                   '#include "modem-firmware-mount.h"\n')
    if radio_vendor:
        base_vendor = Ext4(ROOT / manifest["vendor_path"], out)
        vendor_replacements = {path: base_vendor.read(path) for path in REPLACED_PATHS}
        old_vendor = "/unencrypted/lya-ack/" + manifest["vendor_name"]
        if body.count(old_vendor) != 2:
            raise SystemExit("Unexpected vendor backing paths in the thermal v4 supervisor")
        body = body.replace(old_vendor, f"/unencrypted/lya-ack/{VENDOR_NAME}")
        mounts_text = (ROOT / manifest["mounts_path"]).read_text()
        mounts_text = replace(mounts_text, old_vendor, f"/unencrypted/lya-ack/{VENDOR_NAME}")
        extra_checks = []
        for path, entry in sorted(radio_vendor["files"].items()):
            mounted = "/mnt/lya-a17-vendor" + path
            digest = entry["sha256"]
            if path in vendor_replacements:
                old_digest = hashlib.sha256(vendor_replacements[path]).hexdigest()
                body = replace(body, f'{{"{mounted}", "{old_digest}"}}', f'{{"{mounted}", "{digest}"}}')
                mounts_text = replace(mounts_text, f'"{old_digest}  {mounted}"', f'"{digest}  {mounted}"')
            else:
                extra_checks.append((mounted, digest))
        anchor = "static bool handoff_graphics_images() {\n    const struct { const char *path, *sha; } checks[] = {\n"
        body = replace(body, anchor, anchor + "".join(f'        {{"{path}", "{digest}"}},\n'
                                                     for path, digest in extra_checks))
        anchor = 'file="$stage/unencrypted/lya-ack/userdata.img"'
        mounts_text = replace(mounts_text, anchor, "".join(
            f'[ "$(tb sha256sum "{path}")" = "{digest}  {path}" ]\n' for path, digest in extra_checks) + anchor)
    if radio:
        old_system = "/unencrypted/lya-ack/system.img"
        if body.count(old_system) != 4:
            raise SystemExit("Unexpected system backing paths in the thermal v4 supervisor")
        body = body.replace(old_system, f"/unencrypted/lya-ack/{SYSTEM_NAME}")
        mounted_files = {"/mnt/lya-a17-system" + path: digest
                         for path, digest in RADIO_SYSTEM_FILES.items()}
        checks = ("static bool handoff_graphics_images() {\n"
                  "    const struct { const char *path, *sha; } checks[] = {\n")
        checks_addition = "".join(f'        {{"{path}", "{digest}"}},\n'
                                  for path, digest in mounted_files.items())
        body = replace(body, checks, checks + checks_addition)
    marker = '    if (gadget_write("UDC", "\\n")) {'
    check = (
        "    // Keep authenticated native ADB available if modem storage fails.\n"
        "    if (!lya_persistent_data_ready(false)) {\n"
        '        log_message("Android handoff rejected: persistent modem staging mount");\n'
        "        return;\n"
        "    }\n"
        "    if (!lya_prepare_modem_firmware()) {\n"
        '        log_message("Android handoff rejected: read-only modem firmware preparation");\n'
        "        return;\n"
        "    }\n"
        "    if (!lya_prepare_modem_trees()) {\n"
        "        close(lya_modem::firmware_fd);\n"
        '        log_message("Android handoff rejected: modem working tree preparation");\n'
        "        return;\n"
        "    }\n"
        "    if (!lya_modem_nv_bind()) {\n"
        '        log_message("Android handoff rejected: modem NV bind");\n'
        "        close(lya_modem::firmware_fd);\n"
        "        for (const auto& tree : lya_modem::trees) close(tree.fd);\n"
        "        return;\n"
        "    }\n"
        '    log_message("Android handoff private modem storage prepared");\n'
    )
    body = replace(body, marker, check + marker)
    body = replace(body, "    for (int fd = 3; fd < 1024; ++fd) close(fd);\n"
                   '    execl("/sbin/lya-android-first-stage", "/init", static_cast<char*>(nullptr));',
                   "    for (int fd = 3; fd < 1024; ++fd) {\n"
                   "        bool keep = fd == lya_modem::firmware_fd;\n"
                   "        for (const auto& tree : lya_modem::trees) keep |= fd == tree.fd;\n"
                   "        if (!keep) close(fd);\n"
                   "    }\n"
                   '    execl("/sbin/lya-android-first-stage", "/init", lya_modem::first_stage_arg,\n'
                   "          static_cast<char*>(nullptr));")
    if extension:
        include = '#include "modem-firmware-mount.h"\n'
        body = replace(body, include, include + '#include "radio-extension-handoff.h"\n')
        body = replace(body, marker, '''    if (!lya_prepare_radio_extension()) {
        log_message("Android handoff rejected: read-only radio extension preparation");
        close(lya_modem::firmware_fd);
        for (const auto& tree : lya_modem::trees) close(tree.fd);
        return;
    }
''' + marker)
        keep = "        if (!keep) close(fd);\n"
        body = replace(body, keep,
                       "        for (const auto& item : lya_radio::mounts) keep |= fd == item.fd;\n" + keep)
    header.write_text(body)
    runtime.RUNTIME = source
    runtime.WORKDIR = out / "runtime-build"
    init, _, commands, inputs = runtime.compile_runtime()
    inputs.update(first_inputs)
    for path in (Path(__file__).resolve(), *hooks, STAGED, manifest_path, FIRST_STAGE, FIRMWARE):
        inputs[str(path.relative_to(ROOT))] = sha(path)
    for path in source.rglob("*"):
        if path.is_file():
            inputs[str(path.relative_to(ROOT))] = sha(path)

    after = dict(before)
    mode, _, major, minor = before["sbin/lya-usb-init"]
    after["sbin/lya-usb-init"] = mode, init.read_bytes(), major, minor
    mode, _, major, minor = before[first_stage_name]
    after[first_stage_name] = mode, first.read_bytes(), major, minor
    payload = runtime.archive([(name, *record) for name, record in after.items()])
    if read_archive(payload) != after or after == before:
        raise SystemExit("Unexpected handoff archive verification result")
    handoff = out / "modem-nv-handoff.cpio"
    handoff.write_bytes(payload)
    report = {key: manifest[key] for key in (
        "vendor_name", "vendor_path", "vendor_sha256", "system_sha256", "mounts_path", "mounts_sha256")}
    report.update({
        "status": "private_modem_storage_matched_handoff_host_prepared",
        "thermal_manifest_sha256": sha(manifest_path),
        "base_handoff_sha256": manifest["handoff_sha256"],
        "modem_firmware_partition_sha256": firmware_digest,
        "handoff_path": str(handoff.relative_to(ROOT)),
        "handoff_sha256": sha(handoff),
        "cpio_changed_files": [name for name in before if before[name] != after[name]],
        "compile_commands": {"supervisor": commands, "first_stage": first_commands},
        "inputs": inputs,
    })
    if radio:
        text = (ROOT / manifest["mounts_path"]).read_text()
        text = replace(text, 'file="$stage/unencrypted/lya-ack/system.img"',
                       f'file="$stage/unencrypted/lya-ack/{SYSTEM_NAME}"')
        anchor = "mounted_system=1\n"
        checks = "".join(f'[ "$(tb sha256sum "{path}")" = "{digest}  {path}" ]\n'
                         for path, digest in mounted_files.items())
        text = replace(text, anchor, anchor + checks)
        mounts = out / "prepare-mounts-radio.sh"
        mounts.write_text(text)
        report.update({
            "base_system_sha256": manifest["system_sha256"],
            "system_name": SYSTEM_NAME,
            "system_sha256": radio["system_sha256"],
            "radio_system_manifest_sha256": sha(radio_manifest),
            "mounts_path": str(mounts.relative_to(ROOT)),
            "mounts_sha256": sha(mounts),
        })
    if extension:
        mounts = out / "prepare-mounts-radio-extension.sh"
        if not radio_vendor:
            mounts_text = (ROOT / manifest["mounts_path"]).read_text()
        mounts.write_text(extension_mount_script(mounts_text, extension["extension_bytes"], extension_name))
        report.update({
            "radio_extension_manifest_sha256": sha(extension_manifest),
            "extension_name": extension_name,
            "extension_sha256": extension["extension_sha256"],
            "mounts_path": str(mounts.relative_to(ROOT)),
            "mounts_sha256": sha(mounts),
        })
        if radio_vendor:
            report.update({
                "base_vendor_sha256": manifest["vendor_sha256"],
                "vendor_name": VENDOR_NAME,
                "vendor_sha256": radio_vendor["vendor_sha256"],
                "vendor_path": str(args.radio_vendor.resolve().with_name(VENDOR_NAME).relative_to(ROOT)),
                "radio_vendor_manifest_sha256": sha(args.radio_vendor.resolve()),
            })
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("MODEM_NV_HANDOFF_PREPARED", report["handoff_sha256"])


if __name__ == "__main__":
    main()
