"""Streaming analysis of local audio. All time offsets are in seconds."""

import re
import subprocess
import tempfile

import numpy as np

VERSION = 1
NOTES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
KEYS = {
    note + suffix: str((start + 7 * i - 1) % 12 + 1) + letter
    for suffix, start, letter in [("", 8, "B"), ("m", 5, "A")]
    for i, note in enumerate(NOTES)
}
PROFILES = [
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
]


def estimate_key(chroma):
    if np.count_nonzero(chroma > chroma.max() * 0.08) < 3 or not chroma.std():
        return {}
    scores = sorted(
        (np.corrcoef(chroma, np.roll(PROFILES[i // 12], i % 12))[0, 1], key)
        for i, key in enumerate(KEYS)
    )
    score, key = scores[-1]
    if score > 0.58 and score - scores[-2][0] > 0.04:
        return {"key": key, "key_confidence": round(float(score), 3)}
    return {}


def rhythm(levels):
    # Positive changes in 10 ms RMS, normalised autocorrelation, then phase fitting.
    if len(levels) < 1200:
        return {}
    x = np.maximum(np.diff(levels, prepend=0), 0)
    x = np.maximum(x - x.mean(), 0)
    if not x.max():
        return {}
    n = 1 << (2 * len(x) - 1).bit_length()
    ac = np.fft.irfft(abs(np.fft.rfft(x, n)) ** 2)[:401]
    ac /= ac[0]
    smooth = np.convolve(ac, [0.25, 0.75, 1, 0.75, 0.25], "same")
    lag = max(
        range(30, 101),
        key=lambda j: smooth[j] + 0.5 * smooth[j * 2] + 0.25 * smooth[j * 3],
    )
    confidence = min(1.0, float(smooth[lag]))
    if confidence < 0.22:
        return {}
    # Refine period over many cycles to limit accumulated grid drift.
    peaks = []
    for k in range(1, min(40, len(x) // (lag * 2))):
        mid = round(k * (np.median(peaks) if peaks else lag))
        radius = 3
        a = x[: -mid - radius]
        scores = [
            np.sum(a * x[j : j + len(a)]) for j in range(mid - radius, mid + radius + 1)
        ]
        if max(scores) > 0.12 * np.sum(a * a):
            peaks.append((mid - radius + int(np.argmax(scores))) / k)
    period = float(np.median(peaks[-20:])) if peaks else lag
    bins = np.rint(np.arange(len(x)) % period).astype(int)
    phase = int(np.argmax(np.bincount(bins, weights=x)))
    grid = np.arange(phase, len(x), period)
    beats = []
    threshold = x.mean() + 0.5 * x.std()
    for t in grid:
        start = max(0, round(t) - 5)
        j = start + int(np.argmax(x[start : round(t) + 6]))
        if x[j] > threshold:
            beats.append(j / 100)
    if len(beats) < 0.35 * len(grid):
        return {}
    bpm = round(6000 / period, 2)
    alternatives = [
        round(bpm * f, 2)
        for f in (0.5, 2)
        if 55 <= bpm * f <= 210 and smooth[round(period / f)] > 0.6 * confidence
    ]
    return {
        "bpm": bpm,
        "confidence": round(confidence, 3),
        "alternatives": alternatives,
        "beats": beats,
        "beatgrid": (grid / 100).round(3).tolist(),
    }


def analyze(path, checkpoint=lambda: None):
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-nostdin",
        "-xerror",
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(path),
        "-map",
        "0:a:0",
        "-af",
        "ebur128=peak=true:framelog=verbose",
        "-f",
        "null",
        "-",
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "12000",
        "-f",
        "f32le",
        "pipe:1",
    ]
    levels = []
    chroma = np.zeros(12)
    freq = np.fft.rfftfreq(8192, 1 / 12000)
    mask = (freq >= 55) & (freq < 1500)
    pitch = np.rint(69 + 12 * np.log2(freq[mask] / 440)).astype(int) % 12
    window = np.hanning(8192)
    with (
        tempfile.TemporaryFile() as log,
        subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
        ) as proc,
    ):
        try:
            while True:
                checkpoint()
                raw = proc.stdout.read(48000)
                if not raw:
                    break
                samples = np.frombuffer(raw, "<f4")
                if not np.isfinite(samples).all():
                    raise ValueError("Invalid PCM")
                frames = samples[: len(samples) // 120 * 120].reshape(-1, 120)
                levels.append(np.sqrt((frames**2).mean(axis=1)))
                if len(samples) >= 8192:
                    mag = abs(np.fft.rfft(samples[:8192] * window))[mask]
                    chroma += np.bincount(pitch, weights=mag, minlength=12)
            if proc.wait() or not levels:
                raise ValueError("FFmpeg decode failed")
        finally:
            if proc.poll() is None:
                proc.kill()
        log.seek(max(0, log.tell() - 8192))
        summary = log.read().decode(errors="replace")
    env = np.concatenate(levels)
    if len(env) < 40 or env.max() < 1e-6:
        raise ValueError("Silent or too short")
    result = estimate_key(chroma)
    result.update(rhythm(env))
    result["waveform"] = [
        round(float(part.max()), 5) for part in np.array_split(env, min(1024, len(env)))
    ]
    for field, pattern in [
        ("lufs", r"I:\s+(-?[\d.]+) LUFS"),
        ("true_peak", r"Peak:\s+(-?[\d.]+) dBFS"),
    ]:
        found = re.search(pattern, summary)
        if found and (field != "lufs" or float(found[1]) > -70):
            result[field] = float(found[1])
    if "lufs" in result:
        result["energy"] = max(1, min(10, round((result["lufs"] + 30) / 2.5)))
    if len(env) >= 3000 and result.get("confidence", 0) > 0.5:
        active = np.flatnonzero(
            np.convolve(env, np.ones(200) / 200, "valid") > np.percentile(env, 80) * 0.6
        )
        if active.size:
            if 400 <= active[0] <= len(env) * 0.3:
                result["intro_end"] = int(active[0]) / 100 + 1
            if len(env) * 0.7 <= active[-1] <= len(env) - 600:
                result["outro_start"] = int(active[-1]) / 100 + 1
    return result
