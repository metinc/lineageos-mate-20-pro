#!/usr/bin/env python3
"""Generate the bounded adbd/FunctionFS lifecycle experiment, not a resume fix."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA = 'c4f17bbb097540b7c4e7e0ee1b97e625e11298cb42bec824bf8200828ede8628'
# Changes to the pinned detached RTC runner: briefly hold the daemon, observe
# kernel enumeration for at most three seconds, and release it even on failure.
PATCHES = [
    (r"""held=0
cleanup() {""", r"""held=0
held_adbd=0
release_adbd() {
 if [ "$held_adbd" = 1 ]; then
  if [ -r /proc/$adbd_pid/stat ] && [ "$(awk '{print $22}' /proc/$adbd_pid/stat)" = "$adbd_start" ]; then
   kill -CONT "$adbd_pid"
   echo ADBD_RELEASE_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
  fi
  held_adbd=0
 fi
}
cleanup() {"""),
    (r""" set +e
 echo freezer""", r""" set +e
 release_adbd
 echo freezer"""),
    (r"""echo none > /sys/power/pm_test""", r"""adbd_pid=$(pidof adbd)
case "$adbd_pid" in *[!0-9]*|'') exit 2 ;; esac
adbd_start=$(awk '{print $22}' /proc/$adbd_pid/stat)
held_adbd=1
kill -STOP "$adbd_pid"
attempt=0
while [ "$(awk '{print $3}' /proc/$adbd_pid/stat)" != T ]; do
 [ "$attempt" -lt 10 ] || exit 1
 attempt=$((attempt+1))
 sleep 0.05
done
echo ADBD_STOPPED_PID=$adbd_pid UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
echo none > /sys/power/pm_test"""),
    (r"""direct_read
echo UFS_DIRECT_BLOCK_MATCH=15d59234""", r"""direct_read
echo UFS_DIRECT_BLOCK_MATCH=15d59234
# Observe enumeration for at most three seconds with FunctionFS descriptors
# still open, before allowing adbd to process its completed shutdown requests.
attempt=0
while [ "$attempt" -lt 12 ]; do
 value=$(cat /sys/class/udc/*/state)
 echo HELD_ADBD_USB_UPTIME=$(cut -d ' ' -f 1 /proc/uptime) STATE=$value
 [ "$value" != configured ] || break
 attempt=$((attempt+1))
 sleep 0.25
done
release_adbd"""),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    base = ROOT / 'scripts/ack_integrated_resume_test.sh'
    if hashlib.sha256(base.read_bytes()).hexdigest() != BASE_SHA:
        raise SystemExit('Baseline runner changed; review the held-adbd probe first')
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work'):
        raise SystemExit('Probe output must be inside ignored work/')
    script = base.read_text()
    for old, new in PATCHES:
        if script.count(old) != 1:
            raise SystemExit('Probe anchor is not unique')
        script = script.replace(old, new)
    with output.open('x') as stream:
        stream.write(script)
    print('ACK_USB_HOLD_PROBE', hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
