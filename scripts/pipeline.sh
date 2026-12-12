#!/usr/bin/env bash
# Wait for the existing sync, then compile and inspect both system variants.
# Stops at the first source/build/preflight failure. Never operates on a phone.
set -euo pipefail
source "$(dirname -- "$0")/common.sh"
mkdir -p "$PROJECT_ROOT/work" "$PROJECT_ROOT/logs" "$PROJECT_ROOT/reports"
exec 7>"$PROJECT_ROOT/work/pipeline.lock"
flock -n 7 || { echo 'Another build pipeline is already running.' >&2; exit 1; }
pipeline_log="$PROJECT_ROOT/logs/pipeline-$(date -u +%Y%m%dT%H%M%SZ).log"
exec > >(tee "$pipeline_log") 2>&1
phase=waiting_for_source_sync
record() {
    python3 - "$PROJECT_ROOT/work/pipeline.json" "$phase" "$pipeline_log" "${1:-running}" <<'PY'
import datetime,json,pathlib,sys
path,phase,log,status=sys.argv[1:]
p=pathlib.Path(path)
tmp=p.with_suffix('.tmp')
tmp.write_text(json.dumps({'updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'phase':phase,'status':status,'log':log,'phone_operations':0,'flash_ready':False},indent=2)+'\n')
tmp.replace(p)
PY
}
trap 'rc=$?; if (( rc != 0 )); then record "failed_exit_$rc"; fi' EXIT
record
exec 8>"$PROJECT_ROOT/work/sync.lock"
flock -s 8
[[ -f "$PROJECT_ROOT/work/source-sync-complete" ]] || { echo 'Source sync did not complete successfully.' >&2; exit 1; }
flock -u 8
# Apply reviewed manifest pins added while the first source download was active.
phase=checking_manifest_pins
record
bash "$PROJECT_ROOT/scripts/init_sources.sh"
if [[ ! -f "$PROJECT_ROOT/work/source-sync-complete" ]]; then
    phase=syncing_pinned_sources
    record
    bash "$PROJECT_ROOT/scripts/sync.sh"
fi
for variant in vanilla gapps; do
    phase="building_$variant"
    record
    bash "$PROJECT_ROOT/scripts/build.sh" "$variant"
    phase="checking_$variant"
    record
    args=()
    [[ "$variant" != gapps ]] || args+=(--require-gapps)
    python3 "$PROJECT_ROOT/scripts/check_image.py" \
        "$PROJECT_ROOT/work/out-$variant/target/product/lya/system.img" \
        "${args[@]}" --output "$PROJECT_ROOT/reports/image-$variant.json"
    phase="checking_vendor_compatibility_$variant"
    record
    python3 "$PROJECT_ROOT/scripts/check_vendor_compatibility.py" \
        --variant "$variant" --report "$PROJECT_ROOT/reports/vintf-$variant.json"
    phase="checking_vendor_policy_$variant"
    record
    python3 "$PROJECT_ROOT/scripts/check_vendor_policy.py" \
        --variant "$variant" --report "$PROJECT_ROOT/reports/policy-$variant.json"
done
phase=system_images_built_and_statically_checked
record finished
echo 'System image builds finished. Kernel/boot compatibility remains unverified; no phone changes made.'
