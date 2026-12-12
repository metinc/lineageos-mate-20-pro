#!/usr/bin/env python3
"""Report source/build progress without modifying the phone or source tree."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
source = Path(os.environ.get("ANDROID_SOURCE_DIR", root / "work/android"))
result = {"source_directory": str(source), "free_gib": round(shutil.disk_usage(root).free / 2**30, 1),
          "source_sync_complete": (root / "work/source-sync-complete").exists(),
          "source_or_build_job_active": False, "flash_ready": False}
lock = root / "work/sync.lock"
if lock.exists():
    with lock.open() as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            result["source_or_build_job_active"] = True
if (source / ".repo/manifest.xml").exists():
    with tempfile.TemporaryDirectory(prefix="status-", dir=root / "work") as temporary:
        manifest = Path(temporary) / "manifest.xml"
        env = dict(os.environ, REPO_CONFIG_DIR=str(root / "work/repo-config"))
        proc = subprocess.run([str(root / "tools/repo"), "manifest", "-o", str(manifest)],
                              cwd=source, env=env, capture_output=True, timeout=30)
        if proc.returncode == 0:
            projects = ET.parse(manifest).getroot().findall("project")
            result["projects_total"] = len(projects)
            result["projects_checked_out"] = sum((source / p.get("path", p.get("name")) / ".git").exists() for p in projects)
        else:
            result["manifest_error"] = proc.stderr.decode(errors="replace")
latest = root / "work/latest-sync-log"
if latest.exists():
    path = Path(latest.read_text().strip())
    result["sync_log"] = str(path)
    if path.exists():
        with path.open("rb") as handle:
            handle.seek(max(0, path.stat().st_size - 4000))
            result["sync_log_tail"] = handle.read().decode(errors="replace")
result["images"] = [str(p) for p in (root / "work").glob("out-*/target/product/lya/system.img")]
pipeline = root / "work/pipeline.json"
if pipeline.exists():
    result["pipeline"] = json.loads(pipeline.read_text())
build_logs = list((root / "logs").glob("build-*.log"))
if build_logs:
    latest_build = max(build_logs, key=lambda p: p.stat().st_mtime)
    result["build_log"] = str(latest_build)
    with latest_build.open("rb") as handle:
        handle.seek(max(0, latest_build.stat().st_size - 4000))
        result["build_log_tail"] = handle.read().decode(errors="replace")
print(json.dumps(result, indent=2))
