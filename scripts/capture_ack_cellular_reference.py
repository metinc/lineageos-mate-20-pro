#!/usr/bin/env python3
"""Read-only reference capture for the ACK cellular port; binaries stay in work/."""
from lya_local import REFERENCE_SERIAL
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SERIAL = REFERENCE_SERIAL


def run(argv):
    return subprocess.check_output(argv, timeout=45).decode(errors="replace")


def shell(command):
    return run(["adb", "-s", SERIAL, "shell", "su -c " + shlex.quote(command)]).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new capture directory under work/")
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("captures must remain in ignored work/")
    identity = shell("id -u; cat /proc/sys/kernel/random/boot_id; uname -r; "
                     "cat /sys/kernel/notes | od -An -tx1")
    lines = identity.splitlines()
    if lines[0] != "0" or not lines[2].startswith("4.9.148-lya-diag-"):
        raise SystemExit("Requires rooted, rebuilt Huawei reference kernel")
    notes = bytes.fromhex(" ".join(lines[3:]))
    # ELF note header: namesz, descsz, type followed by aligned name/descriptor.
    import struct
    build_id = None
    offset = 0
    while offset + 12 <= len(notes):
        namesz, descsz, kind = struct.unpack_from("<III", notes, offset)
        offset += 12
        name = notes[offset:offset + namesz]
        offset += (namesz + 3) & ~3
        desc = notes[offset:offset + descsz]
        offset += (descsz + 3) & ~3
        if name == b"GNU\0" and kind == 3 and len(desc) == descsz:
            build_id = desc.hex()
    if not build_id or shell("getprop sys.boot_completed") != "1":
        raise SystemExit("Missing build identity or incomplete reference boot")
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    pid = shell("pidof rild")
    if not re.fullmatch(r"[0-9]+", pid):
        raise SystemExit("Expected exactly one reference rild")
    maps = shell(f"cat /proc/{pid}/maps")
    files = sorted(set(re.findall(r"(/(?:vendor|system)/\S+)", maps)))
    libraries = {}
    for remote in files:
        if not remote.startswith("/vendor/"):
            continue
        local = out / remote.lstrip("/")
        local.parent.mkdir(parents=True, exist_ok=True)
        # Reference su can transform binary line endings even with exec-out.
        encoded = shell("base64 " + shlex.quote(remote))
        local.write_bytes(base64.b64decode("".join(encoded.split()), validate=True))
        expected = shell("sha256sum " + shlex.quote(remote)).split()[0]
        if digest(local) != expected:
            raise SystemExit(f"Binary readback hash mismatch: {remote}")
        dynamic = run(["readelf", "-dW", str(local)])
        symbols = run(["readelf", "-Ws", str(local)])
        strings = run(["strings", "-a", str(local)])
        libraries[remote] = {
            "sha256": digest(local), "bytes": local.stat().st_size,
            "needed": re.findall(r"\(NEEDED\).*?\[(.*?)\]", dynamic),
            "undefined_symbols": sorted(set(re.findall(
                r"\bUND\s+(\S+)", symbols))),
            "device_paths": sorted(set(re.findall(r"/dev/[\w/.-]+", strings))),
        }
    fds = shell(f"ls -l /proc/{pid}/fd")
    # Never persist registry output: it can contain subscriber/cell identifiers.
    registry = shell("dumpsys telephony.registry")
    current = "\n".join(line for line in registry.splitlines()
                        if line.strip().startswith("mServiceState="))
    states = re.findall(r"mDataRegState=(\d+)\(([^)]+)\)", current)
    report = {
        "status": "reference_inventory_only_ack_cellular_unimplemented",
        "serial": SERIAL, "root_uid": 0, "boot_id": lines[1],
        "kernel_release": lines[2], "kernel_build_id": build_id,
        "sim_states": shell("getprop gsm.sim.state").split(","),
        "data_registration": [state for _, state in states],
        "baseband": shell("getprop gsm.version.baseband"),
        "ril_device_fds": sorted(set(re.findall(r"-> (/dev/\S+)", fds))),
        "radio_hal": shell("lshal | grep -E 'android.hardware.radio@|vendor.huawei.hardware.hisiradio@'"),
        "modem_fstab": shell("cat /vendor/etc/fstab.modem"),
        "modem_init": shell("cat /vendor/etc/init/init.balong_modem.rc"),
        "ril_init": shell("cat /vendor/etc/init/rild.rc"),
        "libraries": libraries,
        "limitations": ["No cellular traffic test or ACK modem boot performed.",
                        "No modem NV, SIM identifiers or subscriber credentials captured.",
                        "Reference RW modem mounts cannot be copied into the ACK UFS guard."],
    }
    if shell("cat /proc/sys/kernel/random/boot_id") != lines[1]:
        raise SystemExit("Boot changed during capture")
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Captured {len(libraries)} RIL binaries and their ELF dependencies in {out}")


if __name__ == "__main__":
    main()
