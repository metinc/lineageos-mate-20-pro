#!/usr/bin/env python3
"""Decode an MP3 and play it through the explicit ACK speaker endpoint."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', 'LYA-ACK-ANDROID17']


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mp3', type=Path)
    p.add_argument('--device-report', type=Path, required=True)
    p.add_argument('--work-dir', type=Path, required=True)
    p.add_argument('--seconds', type=int, help='Bound a diagnostic attempt')
    p.add_argument('--volume-percent', type=int, choices=range(101), metavar='0..100',
                   help='Set native speaker digital volume (bypasses Android media volume)')
    args = p.parse_args()
    out = args.work_dir.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        p.error('Work directory must be inside work/')
    out.mkdir(exist_ok=True, parents=True)
    expected = json.loads(args.device_report.read_text())

    def shell(script, timeout=20):
        return subprocess.run(ADB + ['shell', '-T', '/system/bin/nsenter', '-t', '1', '-m', '--', '/system/bin/sh'],
                              input=script, text=True, capture_output=True, timeout=timeout)

    identity = shell('id -u; cat /proc/sys/kernel/random/boot_id; getprop ro.build.version.sdk; uname -r\n')
    lines = identity.stdout.splitlines()
    if identity.returncode or lines[:3] != ['0', expected['boot_id'], '37'] or not lines[3].startswith('6.18.'):
        raise RuntimeError('Unexpected root, boot UUID, Android version or kernel release: ' + identity.stdout)
    notes = subprocess.run(ADB + ['exec-out', 'cat', '/sys/kernel/notes'], capture_output=True, check=True, timeout=20).stdout
    if build_id(notes) != expected['kernel_build_id']:
        raise RuntimeError('Kernel build ID differs from selected trial')
    guard = f'set -eu\n[ "$(id -u)" = 0 ]\n[ "$(cat /proc/sys/kernel/random/boot_id)" = {expected["boot_id"]} ]\n'
    selected_volume = None
    if args.volume_percent is not None:
        volume_path = '/sys/module/lya_speaker/parameters/volume_percent'
        volume = shell(guard + f'echo {args.volume_percent} > {volume_path}\ncat {volume_path}\n')
        if volume.returncode or volume.stdout.strip() != f'{args.volume_percent}.00':
            raise RuntimeError('Native volume setting/readback failed: ' + volume.stdout + volume.stderr)
        selected_volume = args.volume_percent
        print(f'NATIVE_SPEAKER_VOLUME_VERIFIED={selected_volume}%', flush=True)
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    source = ROOT / 'device/huawei/lya/ack/audio/lya-speaker-play.c'
    binary = out / 'lya-speaker-play'
    subprocess.run([str(compiler), '--target=aarch64-linux-gnu', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-nostdlib', '-static', '-fuse-ld=lld', '-fno-stack-protector', '-Wl,-e,_start',
                    '-I' + str(ROOT / 'work/kernel-ack-6.18/android-boot/primitives/uapi/include'),
                    str(source), '-o', str(binary)], check=True)
    pcm = out / 'track-48000-s16le.pcm'
    decode = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(args.mp3.resolve()), '-vn']
    if args.seconds:
        decode += ['-t', str(args.seconds)]
    decode += ['-ar', '48000', '-ac', '2', '-f', 's16le', str(pcm)]
    subprocess.run(decode, check=True)
    if not pcm.stat().st_size or pcm.stat().st_size % 4:
        raise RuntimeError('Invalid decoded stereo PCM size')
    for path, target in ((binary, 'lya-speaker-play'), (pcm, 'lya-speaker-track.pcm')):
        subprocess.run(ADB + ['push', str(path), '/data/local/tmp/' + target], check=True, timeout=120)
    before = shell(guard + 'dmesg\n')
    (out / 'dmesg-before.txt').write_text(before.stdout)
    start = time.monotonic()
    playback = shell(guard + 'chmod 0755 /data/local/tmp/lya-speaker-play\n/data/local/tmp/lya-speaker-play < /data/local/tmp/lya-speaker-track.pcm\n',
                     timeout=int(pcm.stat().st_size / 192000) + 90)
    elapsed = time.monotonic() - start
    (out / 'playback.txt').write_text(playback.stdout + playback.stderr)
    after = shell(guard + 'dmesg; cat /proc/sys/kernel/tainted\n')
    (out / 'dmesg-after.txt').write_text(after.stdout)
    finished = re.findall(r'speaker finished frames=(\d+) bus_fault=(\d+)', after.stdout)
    frames = pcm.stat().st_size // 4
    timestamps = re.findall(r'^\[\s*([0-9.]+)\]', before.stdout, re.M)
    cutoff = float(timestamps[-1]) if timestamps else 0
    new_audio_errors = []
    amplifier_status = {}
    amplifier_clock_reinitializations = 0
    for line in after.stdout.splitlines():
        stamp = re.match(r'^\[\s*([0-9.]+)\]', line)
        if stamp and float(stamp[1]) > cutoff:
            if 'speaker amplifier clock reinitialization attempt=2' in line:
                amplifier_clock_reinitializations += 1
            amp = re.search(r'speaker (prepared|finished) amp\[00d0002c\]=([0-9a-f]+) ret=(-?\d+)', line)
            if amp:
                amplifier_status[amp[1]] = dict(raw_status=int(amp[2], 16), returncode=int(amp[3]))
        if (stamp and float(stamp[1]) > cutoff and re.search(r'lya-speaker|lya-slimbus', line)
                and re.search(r'failed|error|lost sync', line, re.I)):
            new_audio_errors.append(line)
    amplifier_locked = (set(amplifier_status) == {'prepared', 'finished'}
                        and all(s['returncode'] == 0 and not s['raw_status'] & 0x2000
                                for s in amplifier_status.values()))
    success = (amplifier_locked and not new_audio_errors and playback.returncode == 0 and 'SPEAKER_PLAYBACK_COMPLETE' in playback.stderr + playback.stdout
               and finished and finished[-1] == (str(frames), '0'))
    result = dict(status='speaker_playback_complete' if success else 'speaker_playback_failed',
                  boot_id=expected['boot_id'], kernel_build_id=expected['kernel_build_id'],
                  mp3_sha256=sha(args.mp3), pcm_sha256=sha(pcm), expected_frames=frames,
                  elapsed_seconds=round(elapsed, 3), returncode=playback.returncode,
                  reported_audio_errors=new_audio_errors,
                  amplifier_pll_locked=amplifier_locked, amplifier_status=amplifier_status,
                  amplifier_clock_reinitializations=amplifier_clock_reinitializations,
                  audibility_confirmed=False,
                  native_digital_volume_percent=selected_volume,
                  source='host MP3 decode to 48kHz stereo S16_LE; device hardware DMA playback',
                  microphone_or_listening_confirmation=False,
                  output=playback.stdout + playback.stderr)
    (out / 'playback.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    if not success:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
