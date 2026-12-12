#!/usr/bin/env python3
"""Stage private modem NV seeds or initialize working copies on the LYA reference phone."""
from lya_local import REFERENCE_SERIAL
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shlex
import stat
import subprocess

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = REFERENCE_SERIAL
REFERENCE = ROOT / "reports/ack-cellular-reference-storage-v1.json"
PROBE = ROOT / "work/ack-persistent-data-v1/fscrypt-policy-probe"
PROBE_SHA = "fd2ff072ec81974634e5e74057267c5858fd1678178c7f330e0d3413e9a91f66"
KERNEL_SHA = "8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689"
RAMDISK_SHA = "47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25"
DEST = "/data/unencrypted/lya-ack"
SEED_NAME = "modem-nv-seed-v1"
WORKING_NAME = "modem-nv-v1"
SECURE_NAME = "modem-secure-v1"
COLD_PATCH_CAPTURE = ROOT / "work/ack-modem-cold-patch-reference-v1"
COLD_PATCH_NAME = "cold-patch.bin"
COLD_PATCH_SIZE = 88
DCXO_CAPTURE = ROOT / "work/ack-modem-dcxo-reference-v1"
DCXO_NAME = "dcxo-calibration.bin"
DCXO_SIZE = 6
EFUSE_CAPTURE = ROOT / "work/ack-modem-efuse-reference-v1"
EFUSE_NAME = "efuse-ids.bin"
EFUSE_SIZE = 28
SECURE_FILES = 6
SECURE_DIRS = 4
RAW = ("modemnvm_backup", "modemnvm_update", "modemnvm_cust", "modemnvm_factory", "modem_patch_nv")
NV_FILES = ("modem_nv/nv_rdwr.bin", "modem_nv/nv_rdwr.bk", "modem_nv/nv_flag.txt",
            "mbn_nv/comm.bin", "mbn_nv/carrier.bin")


def adb(*args, **kwargs):
    return subprocess.run(["adb", "-s", SERIAL, *map(str, args)], check=True, **kwargs)


def device(script, timeout=45):
    return adb("shell", "-T", "su", "-c", "sh", input=script, text=True,
               capture_output=True, timeout=timeout).stdout


def reference_guard(boot, source):
    return f"""set -eCu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(uname -r)" = {shlex.quote(source["kernel_release"])} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(getprop ro.build.version.sdk)" = 28 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = {RAMDISK_SHA} ]
[ "$(stat -c '%u:%a:%F' {DEST})" = '0:700:directory' ]
[ "$(readlink -f {DEST})" = {DEST} ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
"""


def staging_script(boot, source, name, probe):
    reference = source["partitions"]
    raw = "\n".join(f"stage_raw {key} {reference[key]['node']} {reference[key]['bytes']}"
                    for key in RAW)
    files = "\n".join(f"stage_file {key} {source['observed_regular_files_under_mnvm2'][key]}"
                      for key in NV_FILES)
    return reference_guard(boot, source) + f"""
base={DEST}
seed="$base/{name}"
pending="$seed.pending"
probe={probe}
[ ! -e "$seed" ]
[ ! -L "$seed" ]
[ ! -e "$pending" ]
[ ! -L "$pending" ]
[ "$(sha256sum "$probe" | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 "$probe"
set -- $(stat -f -c '%a %S' "$base")
# Compare blocks to avoid overflowing the stock shell's 32-bit arithmetic.
[ "$1" -gt "$(({sum(reference[key]["bytes"] for key in RAW) + 128 * 1024**2} / $2))" ]
umask 077
mkdir -m 0700 "$pending"
mkdir -m 0700 "$pending/raw" "$pending/nv-tree" "$pending/nv-tree/modem_nv" "$pending/nv-tree/mbn_nv"
manifest="$pending/private-sha256.txt"
: > "$manifest"

digest() {{
    sha256sum "$1" | cut -d' ' -f1
}}

stage_copy() {{
    src="$1"
    relative="$2"
    bytes="$3"
    printf 'Checking %s\n' "$relative" >&2
    input="$(digest "$src")"
    [ "${{#input}}" = 64 ]
    cat "$src" > "$pending/$relative"
    [ "$(stat -c '%u:%a:%h:%s' "$pending/$relative")" = "0:600:1:$bytes" ]
    [ "$(digest "$pending/$relative")" = "$input" ]
    [ "$(digest "$src")" = "$input" ]
    "$probe" "$pending/$relative" > /dev/null
    printf '%s  %s\n' "$input" "$relative" >> "$manifest"
}}

stage_raw() {{
    label="$1"
    node="$2"
    bytes="$3"
    dev="/dev/block/$node"
    [ "$(readlink -f "/dev/block/by-name/$label")" = "$dev" ]
    [ -b "$dev" ]
    [ "$(blockdev --getsize64 "$dev")" = "$bytes" ]
    [ -z "$(ls -A "/sys/class/block/$node/holders")" ]
    number="$(cat "/sys/class/block/$node/dev")"
    grep_status=0
    grep -Eq "^[0-9]+ [0-9]+ $number " /proc/self/mountinfo || grep_status=$?
    [ "$grep_status" = 1 ]
    stage_copy "$dev" "raw/$label.raw" "$bytes"
}}

tree={shlex.quote(reference["modemnvm_img"]["ext4_mount"])}
[ "$(readlink -f /dev/block/by-name/modemnvm_img)" = /dev/block/{reference["modemnvm_img"]["node"]} ]
[ "$(readlink -f "$tree")" = "$tree" ]
number="$(cat /sys/class/block/{reference["modemnvm_img"]["node"]}/dev)"
grep -Eq "^[0-9]+ [0-9]+ $number [^ ]+ $tree " /proc/self/mountinfo

stage_file() {{
    path="$tree/$1"
    [ "$(readlink -f "$path")" = "$path" ]
    [ -f "$path" ]
    [ ! -L "$path" ]
    [ "$(stat -c %s "$path")" = "$2" ]
    stage_copy "$path" "nv-tree/$1" "$2"
}}

{raw}
{files}
[ "$(wc -l < "$manifest")" -eq {len(RAW) + len(NV_FILES)} ]
"$probe" "$manifest" > /dev/null
sync
(cd "$pending"; sha256sum -c private-sha256.txt > /dev/null)
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ ! -e "$seed" ]
[ ! -L "$seed" ]
mv -n "$pending" "$seed"
[ ! -e "$pending" ]
sync
(cd "$seed"; sha256sum -c private-sha256.txt > /dev/null)
printf 'MODEM_NV_SEED_VERIFIED\n'
"""


def working_script(boot, source, name, probe):
    raw = {f"raw/{key}.raw": source["partitions"][key]["bytes"] for key in RAW}
    nv_tree = {f"nv-tree/{key}": source["observed_regular_files_under_mnvm2"][key]
               for key in NV_FILES}
    checks = "\n".join(f'    "$1" {key} {size}' for key, size in (raw | nv_tree).items())
    return reference_guard(boot, source) + f"""
seed={DEST}/{name}
working={DEST}/{WORKING_NAME}
pending="$working.pending"
manifest="$seed/private-sha256.txt"
probe={probe}
for path in "$working" "$pending"; do
    if [ -e "$path" ] || [ -L "$path" ]; then
        printf 'Working NV path already exists: %s\\n' "$path" >&2
        exit 1
    fi
done
[ "$(sha256sum "$probe" | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 "$probe"
for directory in "$seed" "$seed/raw" "$seed/nv-tree" "$seed/nv-tree/modem_nv" "$seed/nv-tree/mbn_nv"; do
    [ "$(readlink -f "$directory")" = "$directory" ]
    [ "$(stat -c '%u:%a:%F' "$directory")" = '0:700:directory' ]
done
[ -f "$manifest" ]
[ ! -L "$manifest" ]
[ "$(stat -c '%u:%a:%h' "$manifest")" = '0:600:1' ]
[ "$(wc -l < "$manifest")" -eq {len(raw) + len(nv_tree)} ]
set -- $(stat -f -c '%a %S' {DEST})
[ "$1" -gt "$(({sum(raw.values()) + sum(nv_tree.values()) + 128 * 1024**2} / $2))" ]

check_file() {{
    [ -f "$1" ]
    [ ! -L "$1" ]
    [ "$(stat -c '%u:%a:%h:%s' "$1")" = "0:600:1:$2" ]
    "$probe" "$1" > /dev/null
}}

check_copy() {{
    check_file "$copy_root/$1" "$2"
    [ "$(stat -c '%d:%i' "$seed/$1")" != "$(stat -c '%d:%i' "$copy_root/$1")" ]
    digest="$(sha256sum "$copy_root/$1" | cut -d' ' -f1)"
    grep -Fqx "$digest  $1" "$manifest"
}}

copy_seed() {{
    printf 'Preparing %s\\n' "$1" >&2
    check_file "$seed/$1" "$2"
    cat "$seed/$1" > "$pending/$1"
    check_copy "$1" "$2"
}}

for_each_file() {{
{checks}
}}

umask 077
mkdir -m 0700 "$pending"
mkdir -m 0700 "$pending/raw" "$pending/nv-tree" "$pending/nv-tree/modem_nv" "$pending/nv-tree/mbn_nv"
copy_root="$pending"
for_each_file copy_seed
sync
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ ! -e "$working" ]
[ ! -L "$working" ]
mv -n "$pending" "$working"
[ ! -e "$pending" ]
sync
copy_root="$working"
for_each_file check_copy
printf 'MODEM_NV_WORKING_VERIFIED\\n'
"""


def captured_record_script(boot, source, name, probe, *, directory, filename, size, metadata,
                           expected, immutable=False):
    capture = json.loads((directory / "manifest.json").read_text())
    path = directory / filename
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise SystemExit("Captured item must be a private regular file")
    record = path.read_bytes()
    digest = hashlib.sha256(record).hexdigest()
    if (capture["kernel_build_id"] != source["kernel_build_id"] or
            any(capture.get(key) != value for key, value in metadata.items()) or
            capture["stored"] is not True or
            capture["bytes"] != size or len(record) != size or capture["sha256"] != digest or
            (immutable and capture.get("repeat_read_verified") is not True)):
        raise SystemExit("Unexpected private NVE capture")
    payload = base64.b64encode(record).decode("ascii")
    return reference_guard(boot, source) + f"""
set -o pipefail
umask 077
seed={DEST}/{name}/raw
working={DEST}/{WORKING_NAME}/raw
probe={probe}
[ "$(sha256sum "$probe" | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 "$probe"
number="$(cat /sys/class/block/sdd67/dev)"
grep -Eq "^[0-9]+ [0-9]+ $number / /data rw[, ].* - f2fs " /proc/self/mountinfo
userdata="$(stat -c '%d' /data)"
for directory in "${{seed%/raw}}" "$seed" "${{working%/raw}}" "$working"; do
    [ "$(readlink -f "$directory")" = "$directory" ]
    [ "$(stat -c '%u:%a:%d:%F' "$directory")" = "0:700:$userdata:directory" ]
    "$probe" "$directory" > /dev/null
done

check_file() {{
    [ -f "$1" ]
    [ ! -L "$1" ]
    [ "$(stat -c '%u:%a:%h:%s:%d' "$1")" = "0:600:1:{size}:$userdata" ]
    "$probe" "$1" > /dev/null
}}

check_digest() {{
    [ "$(sha256sum "$1" | cut -d' ' -f1)" = {digest} ]
}}

publish() (
    target="$1/{filename}"
    if [ -e "$target" ] || [ -L "$target" ]; then
        check_file "$target"
        if [ "$1" = "$seed" ] || [ {int(immutable)} = 1 ]; then
            check_digest "$target"
        fi
        exit 0
    fi
    pending="$(mktemp "$1/.{filename}.XXXXXXXX")"
    trap 'rm -f "$pending"' EXIT
    printf '%s' {payload} | base64 -d >| "$pending"
    check_file "$pending"
    check_digest "$pending"
    sync
    mv -n "$pending" "$target"
    [ ! -e "$pending" ]
    sync
    check_file "$target"
    check_digest "$target"
)

publish "$seed"
publish "$working"
[ "$(stat -c '%d:%i' "$seed/{filename}")" != "$(stat -c '%d:%i' "$working/{filename}")" ]
printf '{expected}\\n'
"""


def secure_script(boot, source, _name, probe):
    secure = source["partitions"]["modem_secure"]
    return reference_guard(boot, source) + f"""
set -o pipefail
export LC_ALL=C
secure={shlex.quote(secure["ext4_mount"])}
published={DEST}/{SECURE_NAME}
pending="$published.pending"
probe={probe}
# Keep private names and fingerprints out of ADB errors.
exec 3>&2 2>/dev/null
[ ! -e "$published" ]
[ ! -L "$published" ]
[ ! -e "$pending" ]
[ ! -L "$pending" ]
[ "$(sha256sum "$probe" | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 "$probe"
[ "$(readlink -f /dev/block/by-name/modem_secure)" = /dev/block/{secure["node"]} ]
[ "$(readlink -f "$secure")" = "$secure" ]
device_number="$(cat /sys/class/block/{secure["node"]}/dev)"
grep -Eq "^[0-9]+ [0-9]+ $device_number / $secure [^ ]+ .* - ext4 " /proc/self/mountinfo
nested=0
grep -Eq "^[0-9]+ [0-9]+ [^ ]+ [^ ]+ $secure/" /proc/self/mountinfo || nested=$?
[ "$nested" = 1 ]

tree_fingerprint() (
    set -e
    cd "$1"
    dev="$(stat -c %d .)"
    find . -xdev -print0 | sort -z | (
        directories=0
        files=0
        while IFS= read -r -d '' path; do
            [ ! -L "$path" ]
            [ "$(stat -c %d "$path")" = "$dev" ]
            meta="$(stat -c '%u:%g:%a:%h' "$path")"
            if [ -d "$path" ]; then
                case "$meta" in 0:0:700:*|0:0:755:*) ;; *) exit 1 ;; esac
                directories=$((directories + 1))
                printf '%s\\000%s\\000' "$path" "${{meta%:*}}"
            else
                [ -f "$path" ]
                [ "$meta" = '0:0:664:1' ]
                size="$(stat -c %s "$path")"
                [ "$size" -le {secure["bytes"]} ]
                if [ "$2" = copy ]; then "$probe" "$path" >/dev/null; fi
                digest="$(sha256sum < "$path" | cut -d' ' -f1)"
                [ "${{#digest}}" = 64 ]
                files=$((files + 1))
                printf '%s\\000%s\\000%s\\000' "$path" "$meta" "$digest"
            fi
        done
        [ "$directories" = {SECURE_DIRS} ]
        [ "$files" = {SECURE_FILES} ]
    ) | sha256sum | cut -d' ' -f1
)

copy_secure() (
    dest="$1"
    cd "$secure"
    mkdir -m "$(stat -c %a .)" "$dest"
    find . -mindepth 1 -xdev -print0 | sort -z | while IFS= read -r -d '' path; do
        [ ! -L "$path" ]
        mode="$(stat -c %a "$path")"
        if [ -d "$path" ]; then
            mkdir -m "$mode" "$dest/$path"
        else
            [ -f "$path" ]
            cat "$path" > "$dest/$path"
            chmod "$mode" "$dest/$path"
        fi
    done
)

printf 'Checking secure source tree\n' >&3
before="$(tree_fingerprint "$secure" source)"
umask 077
mkdir -m 0700 "$pending"
printf 'Creating secure seed and working trees\n' >&3
copy_secure "$pending/seed"
copy_secure "$pending/working"
[ "$(tree_fingerprint "$pending/seed" copy)" = "$before" ]
[ "$(tree_fingerprint "$pending/working" copy)" = "$before" ]
[ "$(tree_fingerprint "$secure" source)" = "$before" ]
sync
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ ! -e "$published" ]
[ ! -L "$published" ]
mv -n "$pending" "$published"
[ ! -e "$pending" ]
sync
printf 'Checking published secure trees\n' >&3
[ "$(tree_fingerprint "$published/seed" copy)" = "$before" ]
[ "$(tree_fingerprint "$published/working" copy)" = "$before" ]
printf 'MODEM_NV_SECURE_VERIFIED\\n'
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh local verification directory under work/")
    parser.add_argument("--name", default=SEED_NAME, help="seed directory name")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--initialize-working", action="store_true",
                      help=f"initialize {WORKING_NAME} from the verified seed")
    mode.add_argument("--stage-secure", action="store_true",
                      help=f"stage secure seed and working trees under {SECURE_NAME}")
    mode.add_argument("--stage-cold-patch", action="store_true",
                      help="stage the captured NVE item in the existing private NV trees")
    mode.add_argument("--stage-dcxo", action="store_true",
                      help="stage the verified stock CALC1C2 record in the private NV trees")
    mode.add_argument("--stage-efuse-ids", action="store_true",
                      help="stage the read-only chip and die ID snapshot in the private NV trees")
    args = parser.parse_args()
    if not re.fullmatch(r"modem-nv-seed-v[1-9][0-9]*", args.name):
        parser.error("name must be modem-nv-seed-v followed by a positive revision")
    immutable = args.stage_dcxo or args.stage_efuse_ids
    private_item = args.stage_cold_patch or immutable
    if (args.stage_secure or private_item) and args.name != SEED_NAME:
        parser.error("secure and NVE staging require the default seed name")
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("verification directory must be under work/")
    source = json.loads(REFERENCE.read_text())
    if hashlib.sha256(PROBE.read_bytes()).hexdigest() != PROBE_SHA:
        raise SystemExit("Unexpected fscrypt probe")
    notes = base64.b64decode(device("cat /sys/kernel/notes | base64\n"))
    if build_id(notes) != source["kernel_build_id"]:
        raise SystemExit("Unexpected reference kernel build")
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise SystemExit("Missing reference boot ID")
    device(reference_guard(boot, source))
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    temp = adb("shell", "-T", "mktemp", "-d", "/data/local/tmp/lya-modem-nv-probe.XXXXXXXX",
               capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r"/data/local/tmp/lya-modem-nv-probe\.[A-Za-z0-9]+", temp):
        raise SystemExit("Unexpected probe path")
    probe = f"{temp}/probe"
    try:
        adb("push", PROBE, probe, capture_output=True, timeout=30)
        if private_item:
            if args.stage_efuse_ids:
                directory, filename, size = EFUSE_CAPTURE, EFUSE_NAME, EFUSE_SIZE
                metadata = {"read_ioctls": [0x1000, 0x2000]}
                expected = "MODEM_NV_EFUSE_IDS_VERIFIED"
            elif args.stage_dcxo:
                directory, filename, size, item = DCXO_CAPTURE, DCXO_NAME, DCXO_SIZE, 259
                expected = "MODEM_NV_DCXO_VERIFIED"
            else:
                directory, filename, size, item = COLD_PATCH_CAPTURE, COLD_PATCH_NAME, COLD_PATCH_SIZE, 260
                expected = "MODEM_NV_COLD_PATCH_VERIFIED"
            if not args.stage_efuse_ids:
                metadata = {"item": item, "operation": 1, "ioctl_status": 0}
            script = captured_record_script(
                boot, source, args.name, probe, directory=directory, filename=filename,
                size=size, metadata=metadata, expected=expected, immutable=immutable,
            )
        else:
            if args.stage_secure:
                prepare, expected = secure_script, "MODEM_NV_SECURE_VERIFIED"
            elif args.initialize_working:
                prepare, expected = working_script, "MODEM_NV_WORKING_VERIFIED"
            else:
                prepare, expected = staging_script, "MODEM_NV_SEED_VERIFIED"
            script = prepare(boot, source, args.name, probe)
        if not immutable:
            (out / "stage.sh").write_text(script)
        try:
            result = device(script, timeout=180).strip()
        except subprocess.CalledProcessError as error:
            (out / "stage.stderr").write_text(error.stderr or "")
            raise SystemExit(f"Staging stopped. Inspect {out / 'stage.stderr'} and the device pending directory.") from None
    finally:
        adb("shell", "-T", "rm", "-f", probe, capture_output=True, timeout=30)
        adb("shell", "-T", "rmdir", temp, capture_output=True, timeout=30)
    if result != expected:
        raise SystemExit("Missing device verification")
    report = {
        "status": ("private_modem_nv_working_copy_verified" if args.initialize_working
                   else "private_modem_nv_seed_staged_on_reference"),
        "boot_id": boot,
        "kernel_build_id": source["kernel_build_id"],
        "device_seed": f"{DEST}/{args.name}",
        "raw_files_verified": len(RAW),
        "nv_tree_files_verified": len(NV_FILES),
        "fscrypt_policy": "ENODATA",
        "hash_manifest_stays_on_device": True,
        "ack_handoff_tested": False,
    }
    if args.initialize_working:
        report["device_working"] = f"{DEST}/{WORKING_NAME}"
        report["separate_inodes_verified"] = True
        report["published_readback_verified"] = True
    if args.stage_secure:
        report = {
            "status": "private_modem_secure_trees_verified",
            "boot_id": boot,
            "kernel_build_id": source["kernel_build_id"],
            "device_root": f"{DEST}/{SECURE_NAME}",
            "source_device": source["partitions"]["modem_secure"]["node"],
            "regular_files_per_tree_verified": SECURE_FILES,
            "directories_per_tree_verified": SECURE_DIRS,
            "fscrypt_policy": "ENODATA",
            "source_tree_fingerprint_matched_before_and_after_copy": True,
            "published_readback_verified": True,
            "ack_handoff_tested": False,
        }
    if private_item:
        record_kind = ("efuse_ids" if args.stage_efuse_ids else
                       "dcxo" if args.stage_dcxo else "cold_patch")
        report = {
            "status": f"private_modem_{record_kind}_seed_and_working_verified",
            "boot_id": boot,
            "kernel_build_id": source["kernel_build_id"],
            "device_seed": f"{DEST}/{SEED_NAME}/raw/{filename}",
            "device_working": f"{DEST}/{WORKING_NAME}/raw/{filename}",
            "bytes_per_file": size,
            "fscrypt_policy": "ENODATA",
            "separate_inodes_verified": True,
            "seed_matches_capture": True,
            "ack_handoff_tested": False,
        }
        if immutable:
            report["working_matches_capture"] = True
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    main()
