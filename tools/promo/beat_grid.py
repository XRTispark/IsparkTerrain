"""Detect the beat grid of the rough-cut BGM.

Decodes the audio with ffmpeg, computes a spectral-flux onset envelope, picks
peaks, estimates the tempo by autocorrelation and writes a JSON beat table:

    python tools/promo/beat_grid.py \
        --audio "C:\\Users\\34784\\Downloads\\YOUTH - Troye Sivan.flac" \
        --out promo/music/beats.json

The rough cut uses ``beats`` for hard cuts and ``suggested_start`` as the first
beat of the loudest 32-beat window (after the 25 s mark), so the edit starts on
a section with a full arrangement.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

import numpy as np

SR = 22050
HOP = 512
WIN = 1024


def decode(ffmpeg: str, audio: pathlib.Path) -> np.ndarray:
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(audio),
           "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout
    return np.frombuffer(raw, dtype="<f4").astype(np.float32)


def onset_envelope(samples: np.ndarray) -> np.ndarray:
    if len(samples) < WIN:
        return np.zeros(1)
    count = 1 + (len(samples) - WIN) // HOP
    window = np.hanning(WIN).astype(np.float32)
    frames = np.lib.stride_tricks.as_strided(
        samples,
        shape=(count, WIN),
        strides=(samples.strides[0] * HOP, samples.strides[0]),
        writeable=False,
    )
    spectrum = np.abs(np.fft.rfft(frames * window, axis=1))
    flux = np.diff(spectrum, axis=0)
    flux = np.maximum(flux, 0.0).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    if flux.max() > 0:
        flux /= flux.max()
    return flux


def estimate_bpm(flux: np.ndarray, min_bpm: float, max_bpm: float) -> float:
    frame_rate = SR / HOP
    centered = flux - flux.mean()
    corr = np.correlate(centered, centered, mode="full")[len(centered) - 1:]
    lo = int(frame_rate * 60.0 / max_bpm)
    hi = int(frame_rate * 60.0 / min_bpm)
    hi = min(hi, len(corr) - 1)
    if hi <= lo:
        return 120.0
    lag = lo + int(np.argmax(corr[lo:hi]))
    if lag == 0 or corr[lag] <= 0:
        return 120.0
    return 60.0 * frame_rate / lag


def pick_peaks(flux: np.ndarray, threshold: float, min_gap: float) -> list[float]:
    frame_rate = SR / HOP
    peaks = []
    last = -1e9
    for index in range(1, len(flux) - 1):
        if flux[index] < threshold:
            continue
        if flux[index] < flux[index - 1] or flux[index] < flux[index + 1]:
            continue
        time = index / frame_rate
        if time - last < min_gap:
            continue
        peaks.append(float(time))
        last = time
    return peaks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--out", default="promo/music/beats.json")
    parser.add_argument("--min-bpm", type=float, default=60.0)
    parser.add_argument("--max-bpm", type=float, default=180.0)
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parents[2]
    audio = pathlib.Path(args.audio)
    if not audio.is_absolute():
        audio = root / audio
    samples = decode(args.ffmpeg, audio)
    duration = len(samples) / SR
    flux = onset_envelope(samples)
    bpm = estimate_bpm(flux, args.min_bpm, args.max_bpm)
    threshold = float(np.median(flux) + 0.6 * np.std(flux))
    peaks = pick_peaks(flux, threshold, min_gap=0.25)
    if len(peaks) < 8:
        peaks = pick_peaks(flux, float(np.percentile(flux, 99.0)), min_gap=0.25)

    beat = 60.0 / bpm
    beats = []
    time = peaks[0] if peaks else 0.0
    while time < duration:
        nearest = min(peaks, key=lambda p: abs(p - time)) if peaks else time
        beats.append(round(nearest if abs(nearest - time) <= beat * 0.25 else time, 3))
        time += beat

    best_start = 0.0
    best_score = -1.0
    for beat_time in beats:
        if beat_time < 25.0:
            continue
        window_end = beat_time + 32 * beat
        score = float(sum(
            flux[int(t * SR / HOP)] for t in beats if beat_time <= t < window_end and int(t * SR / HOP) < len(flux)
        ))
        if score > best_score:
            best_start, best_score = beat_time, score

    payload = {
        "audio": str(audio),
        "duration": round(duration, 3),
        "bpm": round(bpm, 2),
        "beat_interval": round(beat, 4),
        "confidence": round(float(np.max(flux) if len(flux) else 0.0), 3),
        "suggested_start": round(best_start, 3),
        "beats": beats,
        "grid": "detected" if len(peaks) >= 8 else "fixed",
    }
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"bpm={bpm:.1f} beats={len(beats)} start={best_start:.2f}s duration={duration:.1f}s")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
