"""Estimación de tempo a partir de la envolvente de onsets.

Método: autocorrelación de la envolvente (sin tendencia), ponderada con un
prior log-normal centrado en ~120 BPM para resolver la ambigüedad de octava,
y refinada con varios armónicos del periodo para obtener precisión sub-frame.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class TempoEstimate:
    bpm: float
    #: Autocorrelación normalizada en el periodo elegido (0..1).
    confidence: float


def prepare_envelope(env: np.ndarray, fps: float) -> np.ndarray:
    """Quita la tendencia lenta y rectifica, dejando sólo los picos de onset."""
    x = np.asarray(env, dtype=np.float64)
    if len(x) == 0:
        return x
    w = max(1, int(round(fps * 0.5)))
    if len(x) > w:
        kernel = np.ones(w) / w
        trend = np.convolve(x, kernel, mode="same")
        x = np.maximum(x - trend, 0.0)
    return x - x.mean()


def _autocorr(x: np.ndarray) -> np.ndarray:
    n = len(x)
    nfft = 1 << (2 * n - 1).bit_length()
    f = np.fft.rfft(x, nfft)
    return np.fft.irfft(f * np.conj(f), nfft)[:n]


def _parabolic(y: np.ndarray, i: int) -> float:
    if i <= 0 or i >= len(y) - 1:
        return float(i)
    a, b, c = y[i - 1], y[i], y[i + 1]
    denom = a - 2 * b + c
    if denom == 0:
        return float(i)
    return i + 0.5 * (a - c) / denom


def estimate_tempo(
    env: np.ndarray,
    fps: float,
    min_bpm: float = 55.0,
    max_bpm: float = 215.0,
    prior_bpm: float = 120.0,
    prior_width_oct: float = 1.0,
    metrical_ratio: float = 0.5,
    fast_limit_bpm: float = 200.0,
) -> TempoEstimate | None:
    """Estima el tempo de una envolvente de onsets. ``None`` si no hay señal útil."""
    x = prepare_envelope(env, fps)
    n = len(x)
    if n < fps * 3 or x.std() < 1e-9:
        return None

    ac = _autocorr(x)
    if ac[0] <= 0:
        return None
    lags = np.arange(n, dtype=np.float64)
    # Corrige el sesgo (el solapamiento disminuye con el lag) y normaliza.
    ac = ac / ac[0] * (n / np.maximum(n - lags, 1.0))

    min_lag = max(1, int(np.floor(60.0 * fps / max_bpm)))
    max_lag = min(int(np.ceil(60.0 * fps / min_bpm)), int(n * 0.45))
    if max_lag <= min_lag + 1:
        return None

    cand = np.arange(min_lag, max_lag + 1)
    score = np.clip(ac[cand], 0.0, None)
    bpm_c = 60.0 * fps / cand
    prior = np.exp(-0.5 * (np.log2(bpm_c / prior_bpm) / prior_width_oct) ** 2)
    weighted = score * prior

    i = int(np.argmax(weighted))
    if weighted[i] <= 0:
        return None
    lag0 = int(cand[i])

    # Nivel métrico: en música con bombo/caja alternados el ciclo de 2 beats
    # suele correlar más que el beat. Si el periodo mitad también tiene un pico
    # claro, el pulso real es el más rápido.
    while True:
        half = lag0 / 2.0
        if half < min_lag or 60.0 * fps / half > min(max_bpm, fast_limit_bpm):
            break
        j0 = int(round(half))
        j = j0 - 1 + int(np.argmax(ac[j0 - 1 : j0 + 2]))
        if ac[j] >= metrical_ratio * ac[lag0]:
            lag0 = j
        else:
            break

    # Refinado: localiza el pico cerca de k*lag0 para varios k y promedia lag/k.
    periods, weights = [], []
    limit = int(n * 0.75)
    for k in range(1, 9):
        center = k * lag0
        radius = max(2, k)
        lo, hi = center - radius, center + radius
        if hi + 1 >= limit:
            break
        j = lo + int(np.argmax(ac[lo : hi + 1]))
        peak = ac[j]
        if peak <= 0:
            continue
        periods.append(_parabolic(ac, j) / k)
        weights.append(peak * k)  # los armónicos lejanos dan más precisión
    period = float(np.average(periods, weights=weights)) if periods else float(lag0)

    bpm = 60.0 * fps / period
    confidence = float(np.clip(ac[lag0], 0.0, 1.0))
    return TempoEstimate(bpm=bpm, confidence=confidence)


def fold_to_reference(bpm: float, reference: float, tolerance: float = 0.04) -> float | None:
    """Devuelve ``bpm`` multiplicado por 2, ½, 3/2… si así coincide con ``reference``."""
    for factor in (1.0, 2.0, 0.5, 1.5, 2.0 / 3.0, 3.0, 1.0 / 3.0, 4.0, 0.25):
        candidate = bpm * factor
        if abs(candidate - reference) / reference <= tolerance:
            return candidate
    return None
