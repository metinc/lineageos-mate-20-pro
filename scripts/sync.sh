#!/usr/bin/env bash
# Resume the pinned Android source sync.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
[[ -d "$ANDROID_SOURCE_DIR/.repo" ]] || { echo 'Initialize sources first.' >&2; exit 1; }
mkdir -p "$PROJECT_ROOT/logs" "$PROJECT_ROOT/evidence"
cd "$ANDROID_SOURCE_DIR"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'Another project sync is running.' >&2; exit 1; }
full_sync=false
if (( $# == 0 )) || { (( $# == 1 )) && [[ "$1" == --local-only ]]; }; then
    full_sync=true
fi
if [[ "$full_sync" == true ]]; then
    rm -f "$PROJECT_ROOT/work/source-sync-complete"
fi
free_kib=$(df --output=avail -k . | tail -1 | tr -d ' ')
(( free_kib >= 180 * 1024 * 1024 )) || { echo 'Less than 180 GiB free; keep room for build output.' >&2; exit 1; }
log="$PROJECT_ROOT/logs/sync-$(date -u +%Y%m%dT%H%M%SZ).log"
printf '%s\n' "$log" > "$PROJECT_ROOT/work/latest-sync-log"
printf 'Syncing Android sources. Log: %s\n' "$log"
# repo displays its project counts only on a terminal. Give it one even when
# Docker and tee pipe the output, and preserve the sync exit status.
printf -v sync_command '%q ' "$REPO_LAUNCHER" sync -c -j"${SYNC_JOBS:-2}" \
    --retry-fetches=3 --no-clone-bundle --no-tags --fail-fast "$@"
SHELL=/bin/bash script -qefc "stty rows 24 cols 80; exec $sync_command" /dev/null 2>&1 | tee "$log"
if [[ "$full_sync" == true ]]; then
    "$REPO_LAUNCHER" manifest -r -o "$PROJECT_ROOT/evidence/source-lock.xml"
    printf '%s\n' "$(date -u +%FT%TZ)" > "$PROJECT_ROOT/work/source-sync-complete"
fi
printf 'Android source sync complete.\n'
