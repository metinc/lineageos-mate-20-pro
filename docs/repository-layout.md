# Repository and local working files

Commit source changes after each verified step together with the tests and
results. For larger sets of changes, commit the system build, kernel boot and
BPF port separately. This keeps `git status` focused on work in progress.

| Directory | Contents | Tracked in Git |
| --- | --- | --- |
| `device/`, `manifests/`, `config/` | Product configuration and source provenance | Yes, except `config/local.env` |
| `patches/` | Ports and their host checks | Yes |
| `scripts/`, `tests/` | Reusable tools and device tests | Yes |
| `docs/`, `reports/` | Documentation and concise test results | Yes |
| `evidence/` | Selected provenance and comparison records | Yes, except local device captures |
| `work/` | Source checkouts, build directories, temporary test runs and raw logs | No |
| `artifacts/` | Images, modules and test executables | No |
| `logs/`, `tools/` | Local run logs and downloaded tools | No |

On November 9, 2026, the previously outstanding 332 files were recorded in
focused commits. The 317 new files totaled approximately 3.6 MB, including
191 test reports. Build outputs and images were already excluded by
`.gitignore`. The original files and historical test results were preserved.

`work/` and `artifacts/` hold files needed for builds, evidence checks and
phone recovery. Review individual files before cleanup. Some test reports
refer to these local files. A fresh Git checkout omits the corresponding
large artifacts. Keep the original reference archive read-only.

To inspect the current state, run these commands.

```bash
git status --short
git diff --stat
git log -5 --oneline
```

Record new evidence in separate run directories. Keep failed test results
alongside the corrected reruns. Before citing a historical report as evidence
for a new kernel, verify that its inputs match.
