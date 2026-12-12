#!/usr/bin/env bash
# Capture a phone boot with the user's V4L2 focus/exposure workaround.
# A .ready file is created after focus settles, before the caller reboots.
set -euo pipefail
[[ $# == 1 || $# == 2 || $# == 3 ]] || { echo 'Usage: record_phone_boot.sh OUTPUT.mkv [SECONDS: 5..180] [--compact]' >&2; exit 1; }
output=$1
[[ "${output,,}" == *.mkv ]] || { echo 'Video output must end in .mkv; use capture_phone_display.sh for photos' >&2; exit 1; }
duration=${2:-45}
[[ "$duration" =~ ^[1-9][0-9]*$ ]] && ((duration >= 5 && duration <= 180)) || {
    echo 'Recording duration must be 5..180 seconds' >&2; exit 1;
}
video_args=(-c:v copy)
if [[ $# == 3 ]]; then
    [[ $3 == --compact ]] || { echo 'Unknown recording option' >&2; exit 1; }
    # Keep the same MJPEG acquisition/focus sequence; compress only the saved video.
    video_args=(-c:v libx264 -preset veryfast -crf 16 -pix_fmt yuv420p)
fi
[[ ! -e "$output" && ! -e "$output.ready" ]] || { echo 'Output already exists' >&2; exit 1; }
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
capture_dir="$project_dir/work/kernel-visual-diag/camera"
mkdir -p -- "$capture_dir"
exec 9>"$capture_dir/.capture.lock"
flock -n 9 || { echo 'Another phone capture is running' >&2; exit 1; }
lya_pid=
cleanup() {
    if [[ -n "$lya_pid" ]]; then
        kill "$lya_pid" 2>/dev/null || true
        wait "$lya_pid" 2>/dev/null || true
    fi
    rm -f -- "$output.ready"
}
trap cleanup EXIT
ffmpeg -hide_banner -loglevel warning -nostdin -n \
    -f v4l2 -input_format mjpeg -video_size 1920x1080 -framerate 30 \
    -i /dev/video0 -t "$duration" "${video_args[@]}" "$output" &
lya_pid=$!
sleep 2
v4l2-ctl -d /dev/video0 --set-ctrl=focus_automatic_continuous=0
v4l2-ctl -d /dev/video0 --set-ctrl=focus_absolute=21
sleep 1
v4l2-ctl -d /dev/video0 --set-ctrl=focus_absolute=23
v4l2-ctl -d /dev/video0 --set-ctrl=auto_exposure=1
v4l2-ctl -d /dev/video0 --set-ctrl=exposure_time_absolute=50
kill -0 "$lya_pid"
touch -- "$output.ready"
printf 'CAMERA_READY %s\n' "$output"
if ! wait "$lya_pid"; then
    lya_pid=
    echo 'Video recording failed' >&2
    exit 1
fi
lya_pid=
printf 'CAPTURED %s\n' "$output"
