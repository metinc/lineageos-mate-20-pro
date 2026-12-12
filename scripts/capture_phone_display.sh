#!/usr/bin/env bash
# User-supplied V4L2 workaround: stream first, move focus, then capture frame 180.
set -euo pipefail
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
capture_dir="$project_dir/work/kernel-visual-diag/camera"
mkdir -p -- "$capture_dir"
output=${1:-"$capture_dir/phone-$(date -u +%Y%m%dT%H%M%SZ).jpg"}
if [[ -e "$output" ]]; then
    printf 'Refusing to overwrite existing capture: %s\n' "$output" >&2
    exit 1
fi
exec 9>"$capture_dir/.capture.lock"
flock -n 9 || { echo 'Another phone capture is running' >&2; exit 1; }
lya_pid=
cleanup() {
    if [[ -n "$lya_pid" ]]; then
        kill "$lya_pid" 2>/dev/null || true
        wait "$lya_pid" 2>/dev/null || true
    fi
}
trap cleanup EXIT
ffmpeg -hide_banner -loglevel warning -nostdin -n \
    -f v4l2 -input_format mjpeg -video_size 1920x1080 -framerate 30 \
    -i /dev/video0 -vf "select='gte(n,180)',transpose=clock" \
    -fps_mode vfr -frames:v 1 -q:v 2 -update 1 "$output" &
lya_pid=$!
sleep 2
v4l2-ctl -d /dev/video0 --set-ctrl=focus_automatic_continuous=0
v4l2-ctl -d /dev/video0 --set-ctrl=focus_absolute=21
sleep 1
v4l2-ctl -d /dev/video0 --set-ctrl=focus_absolute=23
v4l2-ctl -d /dev/video0 --set-ctrl=auto_exposure=1
v4l2-ctl -d /dev/video0 --set-ctrl=exposure_time_absolute=50
if ! wait "$lya_pid"; then
    lya_pid=
    echo 'Photo capture failed' >&2
    exit 1
fi
lya_pid=
printf '%s\n' "$output"
