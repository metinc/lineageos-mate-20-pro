#!/usr/bin/env python3
"""Add the stock HI1103 receiver and Android GNSS HAL to a verified MTP profile."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from build_ack_gnss_hal import BINARY, HAL, OUT, ROOT, build_hal
from check_image import Ext4, debug_quote
import prepare_ack_usb_initramfs as runtime
from prepare_ack_mtp_system import SYSTEM_NAME, VENDOR_NAME as MTP_VENDOR, replace
from prepare_ack_persistent_data import read_archive, sha
from prepare_ack_radio_vendor import logged, read_label

VENDOR_NAME = "vendor-gnss-v2.img"
MTP_VENDOR_SHA = "7ad7eb78dd41e80b05ec5f0b41ef2b7cf9336a98b8947eec6087c6cb172fbdfe"
STOCK_FILES = (
    "bin/hignss_hisi",
    "etc/gnss/config/gnss_config_hisi.xml",
    "lib64/hw/gps.hisi.default.so",
    "lib64/libc_sec_hisi_connectivity.so",
    "lib64/libc_secshared.so",
    "lib64/libchrlog.so",
    "lib64/libgnss_higeo20_hisi.so",
    "lib64/libgnss_lss_gw_thirdparty.so",
    "lib64/libnvme.so",
    "lib64/libpf_customize_hisi.so",
    "lib64/libpf_oneimage_hisi.so",
)
PERMISSION = "etc/permissions/android.hardware.location.gps.xml"


def prepare_vendor(base, stock, binary, out):
    original = Ext4(base, out)
    ueventd_path = "/etc/ueventd.rc"
    ueventd = out / "ueventd.rc"
    ueventd.write_text(original.read(ueventd_path).decode().rstrip() +
                       "\n\n# HI1103 receiver transport\n/dev/hwgnss 0660 gps gps\n")
    files = {
        f"/bin/hw/{BINARY}": (binary, 0o755, "hal_gnss_default_exec"),
        "/bin/hignss_hisi": (stock / STOCK_FILES[0], 0o755, "hal_gnss_default_exec"),
        "/etc/init/gnss-lya.rc": (HAL / "gnss-lya.rc", 0o644, "vendor_configs_file"),
        "/etc/ld.config.lya-gnss.txt": (HAL / "ld.config.lya-gnss.txt", 0o644, "vendor_configs_file"),
        "/etc/vintf/manifest/gnss-lya.xml": (HAL / "gnss-lya.xml", 0o644, "vendor_configs_file"),
        "/" + PERMISSION: (ROOT / "work/android/frameworks/native/data/etc" / Path(PERMISSION).name,
                           0o644, "vendor_configs_file"),
        ueventd_path: (ueventd, 0o644, "vendor_configs_file"),
        "/" + STOCK_FILES[1]: (stock / STOCK_FILES[1], 0o644, "vendor_configs_file"),
        **{"/lib64/lya-gnss/" + Path(path).name: (stock / path, 0o644, "vendor_file")
           for path in STOCK_FILES[2:]},
    }
    if b"hal_gnss_default_exec" not in original.read("/etc/selinux/precompiled_sepolicy"):
        raise ValueError("Base vendor missing the GNSS HAL domain")
    tools = OUT / "host/linux-x86/bin"
    logged([tools / "host_init_verifier", HAL / "gnss-lya.rc"], out / "init-verifier.log")
    manifests = [original.dump("/etc/vintf/manifest.xml", out / "base-device.xml")]
    for entry in original.listdir("/etc/vintf/manifest"):
        if entry["name"].endswith(".xml"):
            manifests.append(original.dump(entry["path"], out / entry["name"]))
    logged([tools / "assemble_vintf", "-i", ":".join(map(str, [*manifests, HAL / "gnss-lya.xml"])),
            "-o", out / "merged-device.xml"], out / "assemble-vintf.log")

    contexts_path = "/etc/selinux/vendor_file_contexts"
    contexts = out / "vendor_file_contexts"
    original.dump(contexts_path, out / "base-contexts")
    contexts.write_bytes((out / "base-contexts").read_bytes() +
                         b"\n/vendor/bin/hw/android\\.hardware\\.gnss-service\\.lya u:object_r:hal_gnss_default_exec:s0\n"
                         b"/vendor/bin/hignss_hisi u:object_r:hal_gnss_default_exec:s0\n")
    files[contexts_path] = (contexts, 0o644, "vendor_configs_file")
    replace_paths = (ueventd_path, contexts_path)
    replaced_hashes = {sha(original.dump(path, out / ("original-" + Path(path).name))):
                       sha(files[path][0]) for path in replace_paths}

    labels = {}
    for kind in {kind for _, _, kind in files.values()} | {"vendor_file"}:
        labels[kind] = out / (kind + ".label")
        labels[kind].write_bytes(f"u:object_r:{kind}:s0\0".encode())
    check_label = out / "label-readback"
    for path in replace_paths:
        if read_label(original, path, check_label) != labels[files[path][2]].read_bytes():
            raise ValueError(f"Unexpected existing label at {path}")
        check_label.unlink()

    commands = [f"rm {path}" for path in replace_paths]
    for directory in ("/etc/gnss", "/etc/gnss/config", "/lib64/lya-gnss"):
        if not original.stat(directory):
            label = debug_quote(str(labels["vendor_file"]))
            commands.extend((f"mkdir {directory}", f"set_inode_field {directory} mode 040755",
                             f"ea_set -f {label} {directory} security.selinux"))
    for path, (source, mode, kind) in files.items():
        if path not in replace_paths and original.stat(path):
            raise ValueError(f"GNSS would overwrite {path}")
        label = debug_quote(str(labels[kind]))
        commands.extend((f"write {debug_quote(str(source))} {path}",
                         f"set_inode_field {path} mode {0o100000 | mode:07o}",
                         f"ea_set -f {label} {path} security.selinux"))

    image = out / VENDOR_NAME
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", base, image], check=True)
    batch = out / "vendor-debugfs.cmd"
    batch.write_text("\n".join(commands) + "\n")
    logged(["debugfs", "-w", "-f", batch, image], out / "vendor-debugfs.log")
    logged(["e2fsck", "-fn", image], out / "vendor-e2fsck.log")

    changed = Ext4(image, out)
    checks = {}
    for path, (source, mode, kind) in files.items():
        actual = changed.stat(path)
        if (not actual or actual["mode"] != mode or changed.read(path) != source.read_bytes()
                or read_label(changed, path, check_label) != labels[kind].read_bytes()):
            raise ValueError(f"GNSS vendor readback failed at {path}")
        check_label.unlink()
        if path not in replace_paths:
            checks["/mnt/lya-a17-vendor" + path] = sha(source)
    return image, checks, replaced_hashes


def prepare_handoff(base, out, checks, replaced_hashes):
    staged_runtime = out / "runtime"
    shutil.copytree(base / "runtime", staged_runtime)
    header = staged_runtime / "android-handoff.h"
    body = replace(header.read_text(), MTP_VENDOR, VENDOR_NAME, count=2)
    for before, after in replaced_hashes.items():
        body = replace(body, before, after)
    anchor = "static bool handoff_graphics_images() {\n    const struct { const char *path, *sha; } checks[] = {\n"
    header.write_text(replace(body, anchor, anchor + "".join(
        f'        {{"{path}", "{digest}"}},\n' for path, digest in checks.items())))

    runtime.RUNTIME = staged_runtime
    runtime.WORKDIR = out / "runtime-build"
    binary, _, _, _ = runtime.compile_runtime(False)
    cpio = out / "mtp-handoff.cpio"
    entries = read_archive((base / cpio.name).read_bytes())
    mode, previous, major, minor = entries["sbin/lya-usb-init"]
    if previous != (base / "runtime-build/init").read_bytes():
        raise ValueError("Parent CPIO does not contain the matched handoff binary")
    entries["sbin/lya-usb-init"] = (mode, binary.read_bytes(), major, minor)
    cpio.write_bytes(runtime.archive([(name, *entry) for name, entry in entries.items()]))
    if read_archive(cpio.read_bytes()) != entries:
        raise ValueError("GNSS handoff archive readback failed")

    mounts = out / "prepare-mounts-mtp.sh"
    script = replace((base / mounts.name).read_text(), MTP_VENDOR, VENDOR_NAME)
    for before, after in replaced_hashes.items():
        script = replace(script, before, after)
    anchor = 'file="$stage/unencrypted/lya-ack/userdata.img"'
    commands = "".join(f'[ "$(tb sha256sum {path})" = "{digest}  {path}" ]\n'
                       for path, digest in checks.items())
    mounts.write_text(replace(script, anchor, commands + anchor))
    return cpio, mounts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mtp_profile", type=Path, help="manifest of the verified MTP profile")
    parser.add_argument("stock_vendor", type=Path, help="read-only EMUI 9 vendor extraction")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work") or out.exists():
        parser.error("use a new output directory under work/")
    base = args.mtp_profile.resolve().parent
    profile = json.loads(args.mtp_profile.read_text())
    for name, key in ((SYSTEM_NAME, "system"), (MTP_VENDOR, "vendor"),
                      ("mtp-handoff.cpio", "handoff"), ("prepare-mounts-mtp.sh", "mounts")):
        if sha(base / name) != profile[key + "_sha256"]:
            raise ValueError(f"MTP profile readback failed at {name}")
    if profile["vendor_sha256"] != MTP_VENDOR_SHA:
        raise ValueError("Unknown MTP vendor")
    stock = args.stock_vendor.resolve()
    pinned = json.loads((HAL / "emui9-sha256.json").read_text())
    for path in STOCK_FILES:
        if sha(stock / path) != pinned[path]:
            raise ValueError(f"EMUI 9 input mismatch at {path}")
    if shutil.disk_usage(ROOT).free < 2 * (base / MTP_VENDOR).stat().st_size:
        raise ValueError("Insufficient space for the GNSS vendor image")
    out.mkdir(mode=0o700)
    image, checks, replaced_hashes = prepare_vendor(
        base / MTP_VENDOR, stock, build_hal(out), out)
    cpio, mounts = prepare_handoff(base, out, checks, replaced_hashes)
    (out / SYSTEM_NAME).symlink_to(base / SYSTEM_NAME)
    profile.update(
        gnss_base_vendor_sha256=MTP_VENDOR_SHA, vendor_name=VENDOR_NAME,
        vendor_bytes=image.stat().st_size, vendor_sha256=sha(image),
        handoff_sha256=sha(cpio), mounts_sha256=sha(mounts), gnss_files=checks,
    )
    (out / "manifest.json").write_text(json.dumps(profile, indent=2) + "\n")
    print(out / "manifest.json")


if __name__ == "__main__":
    main()
