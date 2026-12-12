#!/usr/bin/env python3
"""Supervise a phone photo (.jpg/.jpeg) or boot video (.mkv)."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def process_identity(pid):
    try:
        # The comm field can contain spaces; fields after its final ')' are fixed.
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return fields[19] if fields[0] not in ('Z', 'X') else None
    except FileNotFoundError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', '_worker'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--seconds', type=int, default=180)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work') or not 5 <= args.seconds <= 180:
        parser.error('Output must be inside work/; duration must be 5..180 seconds')
    if output.suffix.lower() not in ('.jpg', '.jpeg', '.mkv'):
        parser.error('Use .jpg or .jpeg for a photo, or .mkv for a video')
    photo = output.suffix.lower() in ('.jpg', '.jpeg')
    state_path = Path(str(output) + '.capture.json')

    if args.action == 'status':
        state = json.loads(state_path.read_text())
        state['worker_alive'] = process_identity(state['pid']) == state['process_start_ticks']
        state['ready_file_present'] = Path(str(output) + '.ready').exists()
        print(json.dumps(state, indent=2))
        return

    if args.action == 'start':
        assert not output.exists() and not state_path.exists(), 'Inspect existing capture first'
        output.parent.mkdir(parents=True, exist_ok=True)
        with Path(str(output) + '.supervisor.log').open('x') as log:
            worker = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), '_worker', str(output),
                 '--seconds', str(args.seconds)], cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
        for _ in range(40):
            if state_path.exists():
                state = json.loads(state_path.read_text())
                if state['state'] != 'starting':
                    print(json.dumps(state, indent=2))
                    if state['state'] not in ('recording', 'capturing', 'completed'):
                        raise SystemExit(1)
                    return
            if worker.poll() is not None:
                raise RuntimeError('Capture worker exited; inspect supervisor log')
            time.sleep(0.25)
        raise RuntimeError('Capture readiness timed out; inspect this worker before retrying')

    helper = ROOT / ('scripts/capture_phone_display.sh' if photo else 'scripts/record_phone_boot.sh')
    state = dict(state='starting', pid=os.getpid(), process_start_ticks=process_identity(os.getpid()),
                 started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 output=str(output.relative_to(ROOT)), capture_type='photo' if photo else 'video',
                 helper_sha256=hashlib.sha256(helper.read_bytes()).hexdigest())
    if not photo:
        state['requested_seconds'] = args.seconds

    def save():
        temporary = Path(str(state_path) + f'.{os.getpid()}.tmp')
        temporary.write_text(json.dumps(state, indent=2) + '\n')
        temporary.replace(state_path)

    save()
    with Path(str(output) + '.helper.log').open('x') as log:
        command = ['bash', str(helper), str(output)]
        if not photo:
            command += [str(args.seconds), '--compact']
        child = subprocess.Popen(command,
                                 cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, close_fds=True)
        state['helper_pid'] = child.pid
        if photo:
            # A photo has no video-ready marker; capturing means the helper is
            # running, not that the camera has completed focusing.
            state['state'] = 'capturing'
            save()
        while child.poll() is None:
            if state['state'] == 'starting' and Path(str(output) + '.ready').exists():
                state['state'] = 'recording'
                save()
            time.sleep(0.25)
        valid = child.returncode == 0 and output.is_file() and output.stat().st_size > 0
        if photo and valid:
            decoded = subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin',
                                      '-i', str(output), '-frames:v', '1', '-f', 'null', '-'],
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            state['decode_returncode'] = decoded.returncode
            valid = decoded.returncode == 0
        state.update(state='completed' if valid else 'failed',
                     helper_returncode=child.returncode,
                     ended_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
        save()


if __name__ == '__main__':
    main()
