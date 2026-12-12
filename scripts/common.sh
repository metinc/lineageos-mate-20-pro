#!/usr/bin/env bash
# Source this file; all mutable paths default to the project on the Linux SSD.
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ANDROID_SOURCE_DIR="${ANDROID_SOURCE_DIR:-$PROJECT_ROOT/work/android}"
export REPO_CONFIG_DIR="${REPO_CONFIG_DIR:-$PROJECT_ROOT/work/repo-config}"
REPO_LAUNCHER="$PROJECT_ROOT/tools/repo"
export LC_ALL=C.UTF-8
export GIT_TERMINAL_PROMPT=0
export PYTHONDONTWRITEBYTECODE=1

acquire_lya_build_lock() {
    local lock="$PROJECT_ROOT/work/sync.lock"
    # A wrapper can pass its existing open descriptor to a nested build.
    if [[ ! /proc/self/fd/9 -ef $lock ]]; then
        exec 9>"$lock"
    fi
    if flock -n 9; then
        return
    fi
    if [[ ${LYA_WAIT_BUILD_LOCK:-0} == 1 ]]; then
        echo 'Waiting for the existing Android build or sync to finish.' >&2
        flock 9
    else
        echo 'Another build or sync holds the project lock.' >&2
        return 1
    fi
}
