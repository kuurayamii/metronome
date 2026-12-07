"""Señales sintéticas para probar el análisis sin audio real."""

from __future__ import annotations

import numpy as np

SR = 48000


def _kick(sr: int) -> np.ndarray:
    t = np.arange(int(0.15 * sr)) / sr
    freq = 50 + 100 * np.exp(-t / 0.03)
    return np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t / 0.05)


def _noise_hit(sr: int, dur: float, decay: float, rng: np.random.Generator, highpass: bool) -> np.ndarray:
    n = int(dur * sr)
    x = rng.standard_normal(n)
    if highpass:
        x = np.diff(x, prepend=0.0)
    return x * np.exp(-np.arange(n) / sr / decay)


def _add(sig: np.ndarray, hit: np.ndarray, at: float, sr: int, gain: float) -> None:
    i = int(round(at * sr))
    if i >= len(sig):
        return
    m = min(len(hit), len(sig) - i)
    sig[i : i + m] += gain * hit[:m]


def click_track(bpm: float, seconds: float = 10.0, first_beat: float = 0.0, sr: int = SR, noise: float = 0.01, seed: int = 0) -> np.ndarray:
    """Golpes de ruido idénticos en cada beat."""
    rng = np.random.default_rng(seed)
    sig = noise * rng.standard_normal(int(seconds * sr))
    hit = _noise_hit(sr, 0.05, 0.01, rng, highpass=False)
    t = first_beat
    while t < seconds:
        _add(sig, hit, t, sr, 0.5)
        t += 60.0 / bpm
    return sig.astype(np.float32)


def drum_pattern(bpm: float, seconds: float = 12.0, first_beat: float = 0.0, sr: int = SR, seed: int = 0) -> np.ndarray:
    """Bombo en 1 y 3, caja en 2 y 4, charles en corcheas, más un poco de ruido."""
    rng = np.random.default_rng(seed)
    sig = 0.005 * rng.standard_normal(int(seconds * sr))
    kick = _kick(sr)
    snare = _noise_hit(sr, 0.12, 0.04, rng, highpass=False)
    hat = _noise_hit(sr, 0.03, 0.008, rng, highpass=True)
    beat = 60.0 / bpm
    i = 0
    t = first_beat
    while t < seconds:
        if i % 2 == 0:
            _add(sig, kick, t, sr, 0.8)
        else:
            _add(sig, snare, t, sr, 0.5)
        _add(sig, hat, t, sr, 0.15)
        _add(sig, hat, t + beat / 2, sr, 0.1)
        t += beat
        i += 1
    return sig.astype(np.float32)


def feed_in_blocks(analyzer, signal: np.ndarray, sr: int = SR, block: int = 1024, t_offset: float = 0.0):
    """Alimenta el analizador por bloques; ``t_end`` = tiempo de la señal (+offset)."""
    results = []
    for start in range(0, len(signal), block):
        chunk = signal[start : start + block]
        t_end = t_offset + (start + len(chunk)) / sr
        res = analyzer.feed(chunk, t_end)
        if res is not None:
            results.append(res)
    return results
