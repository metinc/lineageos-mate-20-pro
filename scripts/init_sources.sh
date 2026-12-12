#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
mkdir -p "$PROJECT_ROOT/tools" "$ANDROID_SOURCE_DIR" "$REPO_CONFIG_DIR"
exec 9>"$PROJECT_ROOT/work/sync.lock"
flock -n 9 || { echo 'A source sync or build is active.' >&2; exit 1; }

# The commit tagged v2.74 in Google's git-repo project.
repo_revision=a816b88d2319089d5cbaa3fa336a68db917cb0f7
repo_sha256=cc50ac79cda7b9863c9aa29257d09aef956ee2f02fa04a6beb760f3a01051e90
if [[ ! -x "$REPO_LAUNCHER" ]] ||
   ! printf '%s  %s\n' "$repo_sha256" "$REPO_LAUNCHER" | sha256sum --status -c -; then
    download=$(mktemp "$PROJECT_ROOT/tools/.repo-launcher.XXXXXX")
    trap 'rm -f -- "$download"' EXIT
    curl --fail --location --proto '=https' --proto-redir '=https' --connect-timeout 15 \
        "https://gerrit.googlesource.com/git-repo/+/$repo_revision/repo?format=TEXT" \
        | base64 --decode > "$download"
    printf '%s  %s\n' "$repo_sha256" "$download" | sha256sum -c -
    chmod 0755 "$download"
    mv -T -- "$download" "$REPO_LAUNCHER"
    trap - EXIT
fi
printf '%s  %s\n' "$repo_sha256" "$REPO_LAUNCHER" | sha256sum -c -
cd "$ANDROID_SOURCE_DIR"
if [[ ! -d .repo/manifests ]]; then
    "$REPO_LAUNCHER" init -u https://github.com/LineageOS/android.git \
        -b e4b71068f6ee045ff30e4865a8d82f4047eb78ea --depth=1 --git-lfs --no-clone-bundle
fi
actual_manifest=$(git -C .repo/manifests rev-parse HEAD)
[[ "$actual_manifest" == e4b71068f6ee045ff30e4865a8d82f4047eb78ea ]] || {
    echo "Existing source tree has a different manifest: $actual_manifest" >&2
    exit 1
}
mkdir -p .repo/local_manifests
if ! cmp -s "$PROJECT_ROOT/manifests/legacy.xml" .repo/local_manifests/mate20pro.xml; then
    keep_complete=false
    if [[ -f "$PROJECT_ROOT/work/source-sync-complete" && -f .repo/local_manifests/mate20pro.xml ]] && \
        python3 "$PROJECT_ROOT/scripts/check_manifest_pins.py" \
            .repo/local_manifests/mate20pro.xml "$PROJECT_ROOT/manifests/legacy.xml" "$ANDROID_SOURCE_DIR"; then
        keep_complete=true
        saved_sync_stamp=$(cat "$PROJECT_ROOT/work/source-sync-complete")
    fi
    rm -f "$PROJECT_ROOT/work/source-sync-complete"
    cp "$PROJECT_ROOT/manifests/legacy.xml" .repo/local_manifests/mate20pro.xml
    if [[ "$keep_complete" == true ]]; then
        # No source content changed. Resolve the new manifest before restoring
        # completion, so an invalid extend-project still stops the pipeline.
        "$REPO_LAUNCHER" manifest -r -o "$PROJECT_ROOT/evidence/source-lock.xml"
        printf '%s\n' "$saved_sync_stamp" > "$PROJECT_ROOT/work/source-sync-complete"
    fi
fi
printf 'Source directory: %s\nNext: bash scripts/sync.sh from the project root.\n' "$ANDROID_SOURCE_DIR"
