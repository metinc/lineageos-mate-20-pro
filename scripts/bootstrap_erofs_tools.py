#!/usr/bin/env python3
"""Build pinned native EROFS inspection tools outside the Android checkout.

Uses existing host tools and the already-synced external/erofs-utils Git objects.
No downloads, host package installation, Android build, or source-tree changes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tarfile
import tempfile

REVISION = "abbde14092ad3abd8908b864fa9b04685820577b"
PROJECT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(command, cwd, log, env, timeout=300):
    with log.open("a") as stream:
        stream.write("\nCOMMAND: " + json.dumps(command) + "\n")
        stream.flush()
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=stream,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise RuntimeError(f"Timed out after {timeout}s: {command[0]}; see {log}")
        if code:
            raise RuntimeError(f"Exit {code}: {command[0]}; see {log}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--android-source", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=PROJECT / "work/host-erofs")
    args = parser.parse_args()
    android = args.android_source.resolve(strict=True)
    source = android / "external/erofs-utils"
    work = args.work_dir.resolve()
    work_root = (PROJECT / "work").resolve()
    if work == work_root or not work.is_relative_to(work_root):
        parser.error("work-dir must be a dedicated directory below project/work")
    if work == android or work.is_relative_to(android) or android.is_relative_to(work):
        parser.error("host tool work-dir must not overlap the Android checkout")
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"],
                                       text=True, timeout=30).strip()
    if revision != REVISION:
        parser.error(f"erofs-utils must be pinned to {REVISION}; found {revision}")
    report_path = work / "provenance.json"
    if report_path.is_file():
        report = json.loads(report_path.read_text())
        valid = report.get("revision") == REVISION and report.get("bootstrap_sha256") == digest(Path(__file__))
        valid = valid and all((work / "bin" / name).is_file() and
                              digest(work / "bin" / name) == report.get("tools", {}).get(name, {}).get("sha256")
                              for name in ["fsck.erofs", "dump.erofs"])
        if valid:
            print(json.dumps({"cached": True, "provenance": str(report_path),
                              "fsck_erofs": str(work / "bin/fsck.erofs")}, indent=2))
            return
        raise RuntimeError(f"Existing host-tool cache failed verification: {work}; select a fresh --work-dir")
    required = ["git", "autoreconf", "autoconf", "automake", "aclocal", "libtoolize", "make", "pkg-config", "cc"]
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise RuntimeError("Missing existing host tools (no packages installed): " + ", ".join(missing))
    work.mkdir(parents=True, exist_ok=True)
    build = Path(tempfile.mkdtemp(prefix="build-", dir=work))
    log = build / "bootstrap.log"
    archive = build / "source.tar"
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "CC": shutil.which("cc"), "MAKEFLAGS": "", "GNUMAKEFLAGS": ""})
    try:
        with archive.open("wb") as stream:
            subprocess.run(["git", "-C", str(source), "archive", "--format=tar", REVISION],
                           stdout=stream, check=True, timeout=60)
        copied_source = build / "source"
        copied_source.mkdir()
        with tarfile.open(archive) as tar:
            tar.extractall(copied_source, filter="data")
        commands = [["autoreconf", "-fi"],
                    ["./configure", "--without-selinux", "--disable-fuse"],
                    ["make", "-j4"]]
        for command in commands:
            run(command, copied_source, log, env)
        tools = {}
        (work / "bin").mkdir(exist_ok=True)
        for name, relative in [("fsck.erofs", "fsck/fsck.erofs"),
                               ("dump.erofs", "dump/dump.erofs")]:
            original = copied_source / relative
            destination = work / "bin" / name
            shutil.copyfile(original, destination)
            destination.chmod(0o755)
            tools[name] = {"bytes": destination.stat().st_size, "sha256": digest(destination)}
        report = {
            "source": "https://android.googlesource.com/platform/external/erofs-utils",
            "revision": REVISION,
            "source_archive_sha256": digest(archive), "bootstrap_sha256": digest(Path(__file__)),
            "commands": commands, "jobs": 4, "command_timeout_seconds": 300,
            "compiler": subprocess.check_output([env["CC"], "--version"], text=True, timeout=10),
            "tools": tools, "build_directory": str(build), "log": str(log),
            "host_packages_installed": False, "android_checkout_modified": False,
        }
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"cached": False, "provenance": str(report_path),
                          "fsck_erofs": str(work / "bin/fsck.erofs")}, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        (work / "failure.json").write_text(json.dumps({"revision": REVISION,
                                                       "error": str(error), "build_directory": str(build),
                                                       "log": str(log)}, indent=2) + "\n")
        raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"EROFS host-tool bootstrap failed: {error}") from error
