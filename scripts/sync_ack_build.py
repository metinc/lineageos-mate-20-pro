#!/usr/bin/env python3
"""Fetch the GKI build subset of the published manifest at exact revisions.

Keeps existing checkouts intact; refuses a dirty or differently pinned checkout.
No phone access. Large downloads and all Git metadata stay below work/.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/kernel-ack-6.18"
MANIFEST = ROOT / "config/kernel-ack-release-manifest.xml"
MANIFEST_SHA256 = "b2e0fade4ee660f72387f93d118357bdabbd03d571480003b866ebefdb2d9809"
# Cone mode retains root metadata as well. These are the release's exact tools;
# unrelated compiler releases and non-Linux host binaries are not needed.
SPARSE = {
    "prebuilts/clang/host/linux-x86": ["clang-r584948c", "kleaf"],
    "prebuilts/rust-toolchain/linux-x86": ["1.91.1.p3"],
    "prebuilts/build-tools": ["common", "linux-x86", "linux_musl-x86", "sysroots", "path"],
}


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args],
                                   text=True, stderr=subprocess.STDOUT).strip()


def sync(project):
    path = WORK / project.attrib["path"]
    revision = project.attrib["revision"]
    log = WORK / "sync-logs" / (project.attrib["path"].replace("/", "_") + ".log")
    path.mkdir(parents=True, exist_ok=True)
    with log.open("a") as output:
        def run(*args):
            subprocess.run(["git", "-C", str(path), *args], check=True,
                           stdout=output, stderr=subprocess.STDOUT)
        if not (path / ".git").exists():
            if any(path.iterdir()):
                raise RuntimeError(f"Nonempty non-Git directory: {path}")
            run("init", "-q")
            run("remote", "add", "origin",
                "https://android.googlesource.com/" + project.attrib["name"])
        if git(path, "status", "--porcelain"):
            raise RuntimeError(f"Dirty checkout: {path}")
        try:
            head = git(path, "rev-parse", "--verify", "HEAD")
        except subprocess.CalledProcessError:
            head = None
        if head and head != revision:
            raise RuntimeError(f"Different existing HEAD: {path}: {head}")
        if head is None:
            sparse = SPARSE.get(project.attrib["path"])
            if sparse:
                run("config", "remote.origin.promisor", "true")
                run("config", "remote.origin.partialclonefilter", "blob:none")
                run("sparse-checkout", "init", "--cone")
                run("sparse-checkout", "set", *sparse)
                run("fetch", "--depth=1", "--filter=blob:none", "origin", revision)
            else:
                run("fetch", "--depth=1", "origin", revision)
            run("checkout", "--detach", "FETCH_HEAD")
        if git(path, "rev-parse", "HEAD") != revision:
            raise RuntimeError(f"Pin mismatch: {path}")
    for link in project.findall("linkfile"):
        dest = WORK / link.attrib["dest"]
        src = path / link.attrib["src"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() and dest.resolve() == src.resolve():
            continue
        if dest.exists() or dest.is_symlink():
            raise RuntimeError(f"Refusing to replace existing link destination: {dest}")
        dest.symlink_to(os.path.relpath(src, dest.parent))
    print("PIN_VERIFIED", project.attrib["path"], revision, flush=True)
    return {"path": project.attrib["path"], "commit": revision,
            "sparse_directories": SPARSE.get(project.attrib["path"])}


def main():
    if hashlib.sha256(MANIFEST.read_bytes()).hexdigest() != MANIFEST_SHA256:
        raise RuntimeError("Release manifest checksum mismatch")
    manifest = ET.fromstring(MANIFEST.read_bytes())
    pin = json.loads((ROOT / "config/kernel-ack.json").read_text())
    common = next(p for p in manifest.findall("project") if p.attrib["path"] == "common")
    if common.attrib["revision"] != pin["commit"]:
        raise RuntimeError("Manifest and kernel pin disagree")
    extras = {"common", "prebuilts/jdk/jdk11", "external/elfutils",
              "external/libcap", "external/libcap-ng"}
    projects = [p for p in manifest.findall("project")
                if p.attrib.get("groups") in {"ddk", "ddk-external"}
                or p.attrib["path"] in extras
                or p.attrib["path"].startswith("common-modules/")]
    (WORK / "sync-logs").mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(sync, projects))
    device_source = ROOT / "device/huawei/lya/ack"
    device_target = WORK / "devices/huawei/lya"
    device_target.parent.mkdir(parents=True, exist_ok=True)
    if device_target.is_symlink() and device_target.resolve() == device_source:
        pass
    elif device_target.exists() or device_target.is_symlink():
        raise RuntimeError(f"Unexpected device target: {device_target}")
    else:
        device_target.symlink_to(os.path.relpath(device_source, device_target.parent))
    report = {"status": "build_source_subset_pins_verified_not_built",
              "release_build_id": "16831611", "manifest_sha256": MANIFEST_SHA256,
              "projects": results, "excluded": [p.attrib["path"] for p in
                  manifest.findall("project") if p not in projects]}
    (ROOT / "reports/kernel-ack-build-sources.json").write_text(json.dumps(report, indent=2) + "\n")
    print("BUILD_SOURCES_VERIFIED", len(results), flush=True)


if __name__ == "__main__":
    main()
