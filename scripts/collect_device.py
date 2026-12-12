#!/usr/bin/env python3
"""Collect build-relevant information over ADB, without root or phone writes."""
import argparse
import datetime
import hashlib
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROPERTIES = (
    "ro.product.model", "ro.product.device", "ro.board.platform",
    "ro.build.display.id", "ro.build.version.release", "ro.build.version.emui",
    "ro.build.version.security_patch", "ro.vndk.version", "ro.treble.enabled",
    "ro.boot.flash.locked", "ro.boot.verifiedbootstate", "ro.build.system_root_image",
    "ro.product.cpu.abilist", "ro.build.ab_update", "ro.boot.slot_suffix",
)
FILES = {
    "vendor-manifest.xml": "/vendor/etc/vintf/manifest.xml",
    "vendor-matrix.xml": "/vendor/etc/vintf/compatibility_matrix.xml",
    "vendor-policy-version.txt": "/vendor/etc/selinux/plat_sepolicy_vers.txt",
    "vendor-sepolicy.cil": "/vendor/etc/selinux/vendor_sepolicy.cil",
    "vendor-pub-versioned.cil": "/vendor/etc/selinux/plat_pub_versioned.cil",
    "vendor-file-contexts": "/vendor/etc/selinux/vendor_file_contexts",
    "linker-config-28.txt": "/system/etc/ld.config.28.txt",
    "kernel-policy-version.txt": "/sys/fs/selinux/policyvers",
    "mounts.txt": "/proc/mounts",
    "kernel-version.txt": "/proc/version",
    "loaded-modules.txt": "/proc/modules",
    "kernel-config.gz": "/proc/config.gz",
    "system-sectors.txt": "/sys/class/block/sdd63/size",
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="Required only when several devices are connected")
    args = parser.parse_args()
    adb = ["adb"] + (["-s", args.serial] if args.serial else [])
    state = subprocess.run(adb + ["get-state"], capture_output=True, timeout=10)
    if state.returncode or state.stdout.strip() != b"device":
        raise SystemExit("Exactly one authorized Android device must be selected; no changes made.")
    out = ROOT / "evidence" / ("device-" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    out.mkdir(parents=True, exist_ok=False)
    results = {"observed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "phone_writes": 0, "root_requested": False, "properties": {}, "files": {}}
    for prop in PROPERTIES:
        p = subprocess.run(adb + ["shell", "getprop", prop], capture_output=True, timeout=15)
        results["properties"][prop] = p.stdout.decode(errors="replace").strip() if p.returncode == 0 else None
    for name, remote in FILES.items():
        # shell-v2 transports the remote exit status; -T keeps binary files free
        # of PTY translation. exec-out alone can hide remote cat failures.
        p = subprocess.run(adb + ["shell", "-T", "cat", remote], capture_output=True, timeout=30)
        entry = {"remote": remote, "exit_code": p.returncode}
        if p.returncode == 0:
            (out / name).write_bytes(p.stdout)
            entry.update(bytes=len(p.stdout), sha256=hashlib.sha256(p.stdout).hexdigest())
        else:
            entry["error"] = (p.stderr + p.stdout).decode(errors="replace").strip()
        results["files"][name] = entry
    (out / "device.json").write_text(json.dumps(results, indent=2) + "\n")
    print(out)
    print(json.dumps(results["properties"], indent=2))
    print("Unreadable optional files:", ", ".join(k for k, v in results["files"].items() if v["exit_code"]))

if __name__ == "__main__":
    main()
