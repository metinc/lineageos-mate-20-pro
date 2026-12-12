#!/usr/bin/env python3
"""Rehearse the pinned MADV backport using temporary source files only.

Source checks and an optional host-kernel semantic oracle do not constitute
compilation or execution of the Huawei kernel candidate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs).stdout


def spf_blocks(text):
    """Capture complete Huawei speculative-fault conditional blocks."""
    blocks, current, depth = [], [], 0
    for line in text.splitlines():
        if not current and line == "#ifdef CONFIG_SPECULATIVE_PAGE_FAULT":
            current = [line]
            depth = 1
        elif current:
            current.append(line)
            if re.match(r"#if(n?def)?\b", line):
                depth += 1
            elif line.startswith("#endif"):
                depth -= 1
                if depth == 0:
                    blocks.append("\n".join(current))
                    current = []
    return blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "work/kernel/source")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "work/kernel-feature-review")
    parser.add_argument("--host-oracle", action="store_true")
    args = parser.parse_args()
    pins = json.loads((HERE / "madv-wipeonfork.json").read_text())
    report = {"static_pass": False, "kernel_units_compiled": False,
              "target_runtime_tested": False, "flash_ready": False,
              "baseline_source_mutations": 0, "config_changes": [], "checks": []}

    def check(name, ok, details):
        report["checks"].append({"name": name, "passed": bool(ok), "details": details})
        if not ok:
            raise ValueError(name)

    try:
        head = run(["git", "-C", str(args.source), "rev-parse", "HEAD"]).strip()
        check("source_revision", head == pins["source_revision"], head)
        args.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="verify-", dir=args.work_dir) as temporary:
            tree = Path(temporary)
            before = {}
            for path, expected in pins["files_sha256"].items():
                content = (args.source / path).read_bytes()
                if digest(content) != expected:
                    raise ValueError("Modified baseline input: " + path)
                before[path] = content
                target = tree / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            check("all_input_hashes", True, len(before))
            run(["git", "init", "-q", str(tree)])
            for patch in pins["patches"]:
                path = HERE / patch["file"]
                check(patch["file"] + "_hash", digest(path.read_bytes()) == patch["sha256"], patch["sha256"])
                run(["git", "-C", str(tree), "apply", "--check", str(path)])
                run(["git", "-C", str(tree), "apply", str(path)])
                check(patch["file"] + "_apply", True, "temporary source snapshot only")

            mm = (tree / "include/linux/mm.h").read_text()
            advice = (tree / "mm/madvise.c").read_text()
            fork = (tree / "kernel/fork.c").read_text()
            uapi = (tree / "include/uapi/asm-generic/mman-common.h").read_text()
            check("arm_uapi_values", bool(re.search(r"#define MADV_WIPEONFORK\s+18\b", uapi)) and
                  bool(re.search(r"#define MADV_KEEPONFORK\s+19\b", uapi)), "ARM64 and ARM32 generic UAPI:18/19")
            flags = re.findall(r"^#\s*define\s+(VM_\w+)\s+(0x[0-9a-fA-F]+)\b", mm, re.M)
            check("vma_flag_no_collision", [name for name, value in flags if int(value, 16) == 0x02000000] == ["VM_WIPEONFORK"], "0x02000000 replaces the unused ARM VM_ARCH_2 slot")
            check("mpx_uses_mask_not_bit_number", bool(re.search(r"# define VM_MPX\s+VM_HIGH_ARCH_4\b", mm)), "upstream fa87b91 fix included")
            wipe = advice.split("case MADV_WIPEONFORK:", 1)[1].split("case MADV_DONTDUMP:", 1)[0]
            check("mapping_restrictions_and_clear", all(token in wipe for token in (
                "vma->vm_file || vma->vm_flags & VM_SHARED", "error = -EINVAL;",
                "new_flags |= VM_WIPEONFORK;", "case MADV_KEEPONFORK:", "new_flags &= ~VM_WIPEONFORK;")),
                "private anonymous only; KEEP clears the inherited flag")
            anon = fork.split("if (tmp->vm_flags & VM_WIPEONFORK)", 1)[1].split("tmp->vm_flags &=", 1)[0]
            check("deferred_anon_vma", "tmp->anon_vma = NULL;" in anon and "anon_vma_prepare(" not in anon and
                  "else if (anon_vma_fork(tmp, mpnt))" in anon, "no parent anon_vma reuse for wiped child")
            check("no_parent_page_table_copy", "if (!(tmp->vm_flags & VM_WIPEONFORK))\n\t\t\tretval = copy_page_range(mm, oldmm, mpnt);" in fork,
                  "child retains VMA while page tables are omitted")
            original_fork = before["kernel/fork.c"].decode()
            check("huawei_spf_unchanged", spf_blocks(original_fork) == spf_blocks(fork), len(spf_blocks(fork)))
            check("huawei_uffd_reset_unchanged", "~(VM_LOCKED|VM_LOCKONFAULT|VM_UFFD_MISSING|VM_UFFD_WP);" in fork and
                  "tmp->vm_userfaultfd_ctx = NULL_VM_UFFD_CTX;" in fork, "existing child reset remains")
            report["patched_files_sha256"] = {path: digest((tree / path).read_bytes()) for path in sorted(before)}
            for patch in reversed(pins["patches"]):
                run(["git", "-C", str(tree), "apply", "--reverse", "--check", str(HERE / patch["file"])])
                run(["git", "-C", str(tree), "apply", "--reverse", str(HERE / patch["file"])])
            check("complete_series_reverse", all((tree / p).read_bytes() == b for p, b in before.items()), "all11files byte-identical to baseline")
            check("baseline_preserved", all((args.source / p).read_bytes() == b for p, b in before.items()), "read-only baseline inputs unchanged")
            if args.host_oracle:
                binary = tree / "wipeonfork_semantics"
                compiler = run(["cc", "--version"]).splitlines()[0]
                run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                     str(HERE / "tests/wipeonfork_semantics.c"), "-o", str(binary)])
                output = run([str(binary)], timeout=30).strip()
                report["host_semantic_oracle"] = {"passed": True, "kernel": platform.release(),
                    "machine": platform.machine(), "compiler": compiler, "output": output,
                    "scope": "Host running kernel only; not the Huawei candidate"}
        report["static_pass"] = True
        report["kernel_compile_blocker"] = "OEM CFI/RANDSTRUCT/STRUCTLEAK plugins and CFI runtime absent; existing baseline build evidence in docs/kernel-build.md; no protection disabled"
    except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, IndexError) as exc:
        report["error"] = str(exc)
        if isinstance(exc, subprocess.CalledProcessError):
            report["stderr"] = exc.stderr
    print(json.dumps(report, indent=2) + "\n", end="")
    return 0 if report["static_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
