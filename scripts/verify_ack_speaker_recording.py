#!/usr/bin/env python3
"""Match a physical microphone recording to the requested playback file.

Requires ffmpeg and NumPy. Short, independently matched windows tolerate the
phone/webcam clock drift; several consistent positions reject ambient noise.
This checks recorded sound, not the audio service or DMA completion counters.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np


def decode(path):
    raw = subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-i', str(path),
        '-ar', '8000', '-ac', '1', '-f', 'f32le', '-',
    ])
    return np.frombuffer(raw, dtype='<f4').astype(np.float64)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('recording', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    reference, recording = decode(args.reference), decode(args.recording)
    rms = float(np.sqrt(np.mean(recording ** 2)))
    # Remove room/bias-dominated low frequencies without phase-changing filters.
    reference = np.r_[0., np.diff(reference)]
    recording = np.r_[0., np.diff(recording)]
    width, rate = 2000, 8000
    if min(len(reference), len(recording)) < width:
        parser.error('Need at least 250 ms in both inputs')
    size = 1 << (len(reference) + width - 1).bit_length()
    spectrum = np.fft.rfft(reference, size)
    sums = np.r_[0., np.cumsum(reference ** 2)]
    energy = sums[width:] - sums[:-width]
    matches = []
    for start in range(0, min(len(recording) - width + 1, 20 * rate), rate // 2):
        window = recording[start:start + width]
        correlation = np.fft.irfft(spectrum * np.conj(np.fft.rfft(window, size)), size)
        correlation = correlation[:len(energy)]
        correlation /= np.sqrt(np.maximum(energy, 1e-30) * np.sum(window ** 2)) + 1e-30
        peak = int(np.argmax(np.abs(correlation)))
        score = float(abs(correlation[peak]))
        if score >= 0.16:
            matches.append(dict(recording_seconds=start / rate,
                                reference_seconds=peak / rate, correlation=score))
    best = []
    # A known song can contain repetitions; require a single consistent run.
    for seed in matches:
        offset = seed['reference_seconds'] - seed['recording_seconds']
        group = [m for m in matches if abs(m['reference_seconds'] - m['recording_seconds'] - offset) <= .08]
        if len(group) < 4:
            continue
        times = np.array([m['recording_seconds'] for m in group])
        positions = np.array([m['reference_seconds'] for m in group])
        slope, intercept = np.polyfit(times, positions, 1)
        inliers = [m for m in group if abs(m['reference_seconds'] - (intercept + slope * m['recording_seconds'])) <= .015]
        if .99 <= slope <= 1.01 and len(inliers) > len(best):
            best = inliers
    span = max((m['recording_seconds'] for m in best), default=0) - min((m['recording_seconds'] for m in best), default=0)
    passed = len(best) >= 4 and span >= 2
    result = dict(status='recorded_playback_matched' if passed else 'recorded_playback_not_matched',
                  reference=str(args.reference), recording=str(args.recording),
                  reference_sha256=hashlib.sha256(args.reference.read_bytes()).hexdigest(),
                  recording_sha256=hashlib.sha256(args.recording.read_bytes()).hexdigest(),
                  recording_rms_dbfs=round(20 * np.log10(max(rms, 1e-15)), 3),
                  matching_windows=len(best), matching_span_seconds=span,
                  consistent_matches=best, candidate_matches=matches,
                  criterion='At least four 250-ms waveform matches above 0.16 correlation, spanning at least 2 s, with <=15-ms timing residual and <=1% clock-rate difference.')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k not in ('consistent_matches', 'candidate_matches')}))
    raise SystemExit(0 if passed else 1)


if __name__ == '__main__':
    main()
