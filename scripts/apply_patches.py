#!/usr/bin/env python3
"""Apply the pinned, reviewed legacy patch series without resetting source trees.

All patches are hash checked and rehearsed, in order, in isolated source-file
snapshots before any real source file is changed. A reverse check recognizes
patches already present. This verifies application only, not build/runtime safety.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import shutil
import subprocess
import sys
import tempfile


PROJECT = Path(__file__).resolve().parents[1]


def git(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(directory), *args],
        text=True, capture_output=True, check=False,
    )


def relative_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise ValueError(f"Unsafe relative path: {value!r}")
    return str(path)


def touched_paths(patch: Path) -> set[str]:
    paths: set[str] = set()
    for line in patch.read_text().splitlines():
        if not line.startswith("diff --git "):
            continue
        fields = shlex.split(line)
        if len(fields) != 4 or not fields[2].startswith("a/") or not fields[3].startswith("b/"):
            raise ValueError(f"Unsupported diff header in {patch}: {line}")
        paths.add(relative_path(fields[2][2:]))
        paths.add(relative_path(fields[3][2:]))
    if not paths:
        raise ValueError(f"No diff paths in {patch}")
    return paths


def dirty_paths(repo: Path) -> set[str]:
    result = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    records = iter(result.stdout.split("\0"))
    paths: set[str] = set()
    for record in records:
        if not record:
            continue
        paths.add(record[3:])
        if "R" in record[:2] or "C" in record[:2]:
            paths.add(next(records))
    return paths


def fingerprint(path: Path) -> tuple[str, str]:
    if path.is_symlink():
        return "symlink", os.readlink(path)
    if path.is_file():
        return "file", hashlib.sha256(path.read_bytes()).hexdigest()
    if not path.exists():
        return "absent", ""
    raise ValueError(f"Expected file, symlink or absent path: {path}")


def prepare(args: argparse.Namespace, report: dict) -> list[dict]:
    series_file = args.series.resolve()
    series = json.loads(series_file.read_text())
    if series.get("schema_version") != 1:
        raise ValueError("Unsupported patch-series schema")
    source = args.source_dir.resolve()
    entries = series["patches"]
    if not entries:
        raise ValueError("Patch series is empty")
    groups: dict[str, dict] = {}
    for entry in entries:
        project = relative_path(entry["project"])
        patch = series_file.parent / relative_path(entry["file"])
        if hashlib.sha256(patch.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"Patch SHA256 mismatch: {patch}")
        expected = entry.get("validation", {}).get("source_tree", {}).get("upstream_head")
        if not expected or len(expected) != 40:
            raise ValueError(f"Missing full upstream HEAD pin: {entry['file']}")
        group = groups.setdefault(project, {"expected": expected, "paths": set()})
        if group["expected"] != expected:
            raise ValueError(f"Conflicting HEAD pins for {project}")
        group["paths"].update(touched_paths(patch))
        entry = dict(entry)
        entry["patch_path"] = patch
        group.setdefault("entries", []).append(entry)

    planned: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="mate20pro-patch-check-") as tmp:
        for project, group in groups.items():
            repo = source / project
            if not repo.is_dir() or not repo.resolve().is_relative_to(source):
                raise ValueError(f"Missing or out-of-tree source project: {repo}")
            head = git(repo, "rev-parse", "HEAD")
            if head.returncode or head.stdout.strip() != group["expected"]:
                raise ValueError(
                    f"Source HEAD mismatch for {project}: expected {group['expected']}, "
                    f"got {head.stdout.strip() or head.stderr.strip()}"
                )
            unrelated = dirty_paths(repo) - group["paths"]
            if unrelated and not args.allow_unrelated_dirty:
                raise ValueError(
                    f"Unrelated local edits in {project}: {', '.join(sorted(unrelated)[:12])}. "
                    "Inspect them first; --allow-unrelated-dirty explicitly preserves them."
                )
            snapshot = Path(tmp) / "reverse" / project
            snapshot.mkdir(parents=True)
            if git(snapshot, "init", "-q").returncode:
                raise RuntimeError(f"Could not initialize patch snapshot: {project}")
            originals = {}
            for rel in sorted(group["paths"]):
                origin, target = repo / rel, snapshot / rel
                if not origin.parent.resolve().is_relative_to(repo.resolve()):
                    raise ValueError(f"Patch path escapes source project: {origin}")
                originals[rel] = fingerprint(origin)
                if originals[rel][0] == "absent":
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if origin.is_symlink():
                    target.symlink_to(os.readlink(origin))
                else:
                    shutil.copy2(origin, target)
            report["projects"][project] = {
                "upstream_head": head.stdout.strip(),
                "unrelated_dirty_paths_preserved": sorted(unrelated),
            }
            # Later patches can modify the context of earlier ones. Discover
            # already-applied patches in reverse order, undoing them only in
            # the temporary snapshot (e.g. VNDK28 follows the VNDK29 stanza).
            present: set[str] = set()
            for entry in reversed(group["entries"]):
                patch = entry["patch_path"]
                reverse = git(snapshot, "apply", "--reverse", "--check", str(patch))
                if reverse.returncode == 0:
                    undone = git(snapshot, "apply", "--reverse", str(patch))
                    if undone.returncode:
                        raise RuntimeError(undone.stderr)
                    present.add(entry["file"])

            forward = Path(tmp) / "forward" / project
            forward.mkdir(parents=True)
            if git(forward, "init", "-q").returncode:
                raise RuntimeError(f"Could not initialize forward snapshot: {project}")
            for rel in sorted(group["paths"]):
                origin, target = repo / rel, forward / rel
                if originals[rel][0] == "absent":
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if origin.is_symlink():
                    target.symlink_to(os.readlink(origin))
                else:
                    shutil.copy2(origin, target)
            for entry in group["entries"]:
                patch = entry["patch_path"]
                action = "already-applied" if entry["file"] in present else "apply"
                if action == "apply":
                    check = git(forward, "apply", "--check", str(patch))
                    if check.returncode:
                        raise RuntimeError(f"Patch does not apply: {project}/{entry['file']}\n{check.stderr}")
                    applied = git(forward, "apply", str(patch))
                    if applied.returncode:
                        raise RuntimeError(applied.stderr)
                planned.append({
                    "project": project, "file": entry["file"],
                    "patch": patch, "sha256": entry["sha256"], "action": action,
                    "upstream_head": head.stdout.strip(),
                    "repo": repo, "originals": originals,
                })

    # No writes to the live source tree occur before every project passes.
    checked: set[str] = set()
    for entry in planned:
        if entry["project"] in checked:
            continue
        checked.add(entry["project"])
        for rel, expected in entry["originals"].items():
            if fingerprint(entry["repo"] / rel) != expected:
                raise RuntimeError(f"Source changed during preflight: {entry['project']}/{rel}")
    return planned


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=PROJECT / "work/android")
    parser.add_argument("--series", type=Path, default=PROJECT / "patches/legacy/series.json")
    parser.add_argument("--report", type=Path, default=PROJECT / "reports/legacy-patch-application.json")
    parser.add_argument("--check", action="store_true", help="Validate only; do not modify source files")
    parser.add_argument("--allow-unrelated-dirty", action="store_true", help="Preserve inspected unrelated edits")
    args = parser.parse_args()
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "check" if args.check else "apply", "status": "failed",
        "projects": {}, "results": [], "compilation": "not-run", "boot_test": "not-run",
    }
    result = 1
    try:
        planned = prepare(args, report)
        for entry in planned:
            action = entry["action"]
            row = {k: entry[k] for k in ("project", "file", "sha256", "upstream_head")}
            row["action"] = action
            if action == "apply" and not args.check:
                check = git(entry["repo"], "apply", "--check", str(entry["patch"]))
                if check.returncode:
                    raise RuntimeError(f"Source changed before application: {entry['file']}\n{check.stderr}")
                applied = git(entry["repo"], "apply", str(entry["patch"]))
                if applied.returncode:
                    raise RuntimeError(applied.stderr)
                row["applied"] = True
            else:
                row["applied"] = action == "already-applied"
            report["results"].append(row)
            print(f"{action}: {entry['project']}: {entry['file']}")
        report["status"] = "validated" if args.check else "applied"
        result = 0
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        report["error"] = str(exc)
        print(str(exc), file=sys.stderr)
    finally:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
