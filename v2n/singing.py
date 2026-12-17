"""Find where somebody is singing rather than talking, from pitch alone (numpy only).

Speech glides: its pitch hardly ever stays on one note for a quarter of a second, while sung
syllables do. So: track pitch every 10 ms, mark frames that sit on a steady note, and call a
stretch singing when enough of its voiced time is steady. Runs at ~600x real time.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

RATE, HOP, WIN, FFT = 16000, 160, 640, 2048   # 10 ms hop, 40 ms window
LAG_LO, LAG_HI = 20, 200                      # 800 Hz down to 80 Hz
FPS = RATE // HOP


def _pitch(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pitch in semitones, periodicity (0-1) and loudness of every 10 ms frame."""
    taper = np.hanning(WIN).astype("f4")
    bias = np.fft.irfft(np.abs(np.fft.rfft(taper, FFT)) ** 2)[:LAG_HI + 1]
    bias /= bias[0]
    f0, strength, loud = [], [], []
    tail = np.zeros(0, "f4")
    with wave.open(str(path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("需要 16 kHz 单声道 16 位 WAV")
        while block := w.readframes(RATE * 60):
            x = np.concatenate([tail, np.frombuffer(block, "<i2").astype("f4") / 32768])
            if len(x) < WIN:
                tail = x
                continue
            frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
            tail = x[len(frames) * HOP:]
            frames = frames - frames.mean(1, keepdims=True)
            loud.append(np.sqrt((frames ** 2).mean(1)))
            ac = np.fft.irfft(np.abs(np.fft.rfft(frames * taper, FFT)) ** 2, axis=1)[:, :LAG_HI + 1]
            r = (ac / (ac[:, :1] + 1e-9) / bias)[:, LAG_LO:LAG_HI]
            best = r.max(1)
            # the shortest lag that is nearly as good as the best one avoids octave-down errors
            peak = (r >= best[:, None] * .92) & (r >= np.roll(r, 1, 1)) & (r >= np.roll(r, -1, 1))
            lag = np.where(peak.any(1), peak.argmax(1), r.argmax(1)) + LAG_LO
            f0.append(12 * np.log2(RATE / lag / 100))
            strength.append(best)
    if not f0:
        return (np.zeros(0),) * 3
    return np.concatenate(f0), np.concatenate(strength), np.concatenate(loud)


def _steady(f0: np.ndarray, strength: np.ndarray, loud: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(voiced, steady) per frame; steady = within 0.9 semitone over the surrounding 250 ms."""
    voiced = (strength > .7) & (loud > max(.004, np.median(loud) * .5))
    half = 12
    around = np.lib.stride_tricks.sliding_window_view(np.pad(f0, half, mode="edge"), 2 * half + 1)
    all_voiced = np.lib.stride_tricks.sliding_window_view(np.pad(voiced, half), 2 * half + 1).mean(1) > .95
    steady = np.zeros(len(f0), bool)
    idx = np.flatnonzero(all_voiced)
    if len(idx):
        lo, hi = np.percentile(around[idx], [10, 90], axis=1)  # tolerates vibrato and slips
        steady[idx] = hi - lo < .9
    return voiced, steady


def detect(path: Path, *, window: float = 5.0, ratio: float = .15, min_len: float = 1.5,
           join: float = 1.5, held: float = .6) -> list[dict]:
    """Sung stretches as [{start, end}], in seconds."""
    voiced, steady = _steady(*_pitch(path))
    n = len(voiced)
    if n < FPS:
        return []
    size = min(int(window * FPS), n)
    total = lambda a: np.convolve(a.astype("f4"), np.ones(size, "f4"), "same")  # noqa: E731
    v, s = total(voiced), total(steady)
    active = (s > held * FPS) & (s > ratio * v)
    edges = np.flatnonzero(np.diff(np.r_[0, active.astype(int), 0]))
    regions: list[list[int]] = []
    for a, b in edges.reshape(-1, 2):
        inside = np.flatnonzero(voiced[a:b])  # trim the window's spill into silence
        if not len(inside):
            continue
        a, b = a + inside[0], a + inside[-1] + 1
        if regions and a - regions[-1][1] < join * FPS:
            regions[-1][1] = b
        else:
            regions.append([a, b])
    return [{"start": round(a / FPS, 2), "end": round(b / FPS, 2)}
            for a, b in regions if b - a >= min_len * FPS]


def tag(segs: list[dict], regions: list[dict]) -> int:
    """Mark transcript lines that are mostly inside a sung stretch; returns how many."""
    for s in segs:
        inside = sum(max(0.0, min(s["end"], r["end"]) - max(s["start"], r["start"])) for r in regions)
        if inside >= .5 * max(s["end"] - s["start"], .1):
            s["sung"] = True
        else:
            s.pop("sung", None)
    return sum(1 for s in segs if s.get("sung"))


def fit_demos(notes: dict, regions: list[dict], reach: float = 6.0, pad: float = .4) -> int:
    """Stretch demo clips so they don't cut into singing that starts or ends just outside them.

    Only ever lengthens a clip, by at most `reach` seconds at each end: the model often picks a
    demo that contrasts talking with singing, so shrinking it to the sung part would lose half."""
    changed = 0
    for sec in notes["sections"]:
        for d in sec.get("demos") or []:
            start, end = d["start"], d["end"]
            for r in regions:
                if r["end"] < d["start"] or r["start"] > d["end"]:
                    continue
                start = min(start, max(r["start"] - pad, d["start"] - reach, 0))
                end = max(end, min(r["end"] + pad, d["end"] + reach))
            if (start, end) != (d["start"], d["end"]):
                d["start"], d["end"] = round(start, 2), round(end, 2)
                changed += 1
    return changed
