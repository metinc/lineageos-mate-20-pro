# Workspace after consolidation

The Git repository is at the workspace root. The full project instructions
are in the root `AGENTS.md`. The workspace previously used a
`mate20pro-lineage/` subdirectory.

Sources, scripts, documentation, reports and build data were moved within
the same filesystem. The Git history and the previously untracked report
were preserved. The two VS Code configurations were merged with the watcher
and Python exclusions intact.

A total of 147854 absolute symlinks were updated to the new project path.
The generated kernel configurations and the Makefile for the shared kernel
output also use the new path. Historical configuration snapshots and
reports still show the path used when they were created. Build tools can
regenerate additional dependency files on the next build. The move was
completed without a full Android system rebuild.

The supplied P30 PDF is under `evidence/hardware/` with its original content
hash. The move preserved the large build outputs and reference files.

Start Android 17 from the repository root.

```sh
cd .
python3 scripts/start_android17.py
```
