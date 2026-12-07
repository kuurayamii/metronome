"""Estimación de la fase del pulso (dónde caen los beats) en la envolvente."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from metronome_bpm.analysis.tempo import prepare_envelope


@dataclass(frozen=True)
class PhaseEstimate:
    #: Posición (en frames, relativa al inicio de la envolvente) del último beat.
    last_beat_frame: float
    #: Cuánto destaca la rejilla elegida frente a la media (≈1 = sin pulso claro).
    strength: float


def estimate_phase(env: np.ndarray, fps: float, period_frames: float) -> PhaseEstimate | None:
    """Busca el desfase de una rejilla de periodo ``period_frames`` que mejor encaja con los onsets."""
    x = prepare_envelope(env, fps)
    n = len(x)
    if period_frames <= 1 or n < 2 * period_frames:
        return None
    x = x - x.min()
    # Suavizado ligero para que la interpolación sea estable.
    kernel = np.array([0.25, 0.5, 0.25])
    x = np.convolve(x, kernel, mode="same")

    n_offsets = int(np.ceil(period_frames))
    offsets = np.arange(n_offsets, dtype=np.float64)
    k = np.arange(int(n // period_frames) + 1, dtype=np.float64)
    pos = offsets[:, None] + k[None, :] * period_frames
    valid = pos <= n - 1
    vals = np.interp(np.where(valid, pos, 0.0), np.arange(n), x) * valid
    # Los beats recientes pesan más (el tempo puede variar ligeramente).
    w = np.exp((pos - n) / (n / 2.0)) * valid
    wsum = w.sum(axis=1)
    score = (vals * w).sum(axis=1) / np.maximum(wsum, 1e-12)

    best = int(np.argmax(score))
    # Refinado parabólico circular.
    a = score[(best - 1) % n_offsets]
    b = score[best]
    c = score[(best + 1) % n_offsets]
    denom = a - 2 * b + c
    delta = 0.5 * (a - c) / denom if denom != 0 else 0.0
    delta = float(np.clip(delta, -0.5, 0.5))
    phi = (best + delta) % period_frames

    last = phi + np.floor((n - 1 - phi) / period_frames) * period_frames
    mean = float(score.mean())
    strength = float(b / mean) if mean > 1e-12 else 0.0
    return PhaseEstimate(last_beat_frame=float(last), strength=strength)
