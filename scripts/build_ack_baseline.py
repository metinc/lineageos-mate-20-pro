#!/usr/bin/env python3
"""Build the pinned, unmodified GKI target; record results without flashing."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from sync_ack_build import MANIFEST, MANIFEST_SHA256, ROOT, WORK, git


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if sha(MANIFEST) != MANIFEST_SHA256:
        raise RuntimeError("Release manifest changed")
    sources = json.loads((ROOT / "reports/kernel-ack-build-sources.json").read_text())
    if sources["manifest_sha256"] != MANIFEST_SHA256:
        raise RuntimeError("Sync report belongs to a different manifest")
    for project in sources["projects"]:
        source = WORK / project["path"]
        if git(source, "rev-parse", "HEAD") != project["commit"] or git(source, "status", "--porcelain"):
            raise RuntimeError(f"Unpinned or modified source: {source}")
    command = ["tools/bazel", "build", "//common:kernel_aarch64",
               "--jobs=12", "--make_jobs=12",
               "--local_resources=memory=32768"]
    started = datetime.datetime.now(datetime.timezone.utc)
    log = WORK / "build-logs" / (started.strftime("%Y%m%dT%H%M%S.%fZ") + ".log")
    log.parent.mkdir(exist_ok=True)
    latest_log = WORK / "baseline-build.log"
    if latest_log.is_symlink():
        latest_log.unlink()
    elif latest_log.exists():
        raise RuntimeError("Unexpected regular baseline-build.log; preserve it before retrying")
    latest_log.symlink_to(log.relative_to(WORK))
    report_path = ROOT / "reports/kernel-ack-baseline-build.json"
    report = {"status": "running", "started_utc": started.isoformat(),
              "target": "//common:kernel_aarch64", "command": command,
              "manifest_sha256": MANIFEST_SHA256, "log": str(log.relative_to(ROOT)),
              "kernel_commit": json.loads((ROOT / "config/kernel-ack.json").read_text())["commit"],
              "flashed": False, "device_support_verified": False}
    tools = {"clang": WORK / "prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang",
             "rustc": WORK / "prebuilts/rust-toolchain/linux-x86/1.91.1.p3/bin/rustc"}
    report["tools"] = {name: {"sha256": sha(path), "version":
        subprocess.check_output([str(path), "--version"], text=True).strip()}
        for name, path in tools.items()}
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    log.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print("BUILD_STARTED", log, flush=True)
    with log.open("w") as output:
        result = subprocess.run(command, cwd=WORK, stdout=output, stderr=subprocess.STDOUT)
    report.update(exit_code=result.returncode,
                  finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  log_sha256=sha(log), status="failed" if result.returncode else "built_unmodified_not_device_validated")
    if result.returncode == 0:
        outputs = WORK / "bazel-bin/common/kernel_aarch64"
        report["artifacts"] = {name: {"bytes": (outputs / name).stat().st_size,
                                      "sha256": sha(outputs / name),
                                      "path": str((outputs / name).relative_to(ROOT))}
                               for name in ["Image", "Image.gz", "vmlinux", "System.map"]}
        image = (outputs / "Image").read_bytes()
        if image[56:60] != b"ARM\x64":
            raise RuntimeError("Build output is not an arm64 Linux Image")
        report["arm64_image_header_verified"] = True
        report["limitations"] = ["Generic GKI build only; no Kirin980 device drivers or Huawei packaging.",
                                  "No claim of bit-identical reproduction of Google's CI artifacts."]
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    log.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["status"], flush=True)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
