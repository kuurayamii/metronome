"""Reloj de beats con corrección suave de fase y periodo (un PLL sencillo).

La rejilla de beats es ``t0 + n * period`` en tiempo monotónico. Las
correcciones mueven ``t0`` un poco cada vez para no producir saltos audibles,
y un término integral ajusta el periodo si el BPM nominal está ligeramente
desviado del real.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ClockState:
    """Instantánea inmutable que lee el hilo de audio."""

    running: bool
    t0: float
    period: float
    beats_per_bar: int
    downbeat_index: int

    def is_accent(self, index: int) -> bool:
        return (index - self.downbeat_index) % max(1, self.beats_per_bar) == 0


class BeatClock:
    def __init__(self, period: float = 0.5, t0: float = 0.0) -> None:
        self.period = period
        self.nominal_period = period
        self.t0 = t0

    def index_at(self, t: float) -> float:
        return (t - self.t0) / self.period

    def next_beat_after(self, t: float) -> tuple[int, float]:
        n = math.floor(self.index_at(t)) + 1
        return n, self.t0 + n * self.period

    def set_period(self, period: float, now: float) -> None:
        """Cambia el periodo manteniendo continua la posición en la rejilla en ``now``."""
        x = self.index_at(now)
        self.period = period
        self.nominal_period = period
        self.t0 = now - x * period

    def phase_error(self, observed_beat: float) -> float:
        """Error (s) entre un beat observado y el beat más cercano de la rejilla, en ±period/2."""
        x = (observed_beat - self.t0) / self.period
        return (x - round(x)) * self.period

    def correct(
        self,
        observed_beat: float,
        snap: bool = False,
        gain: float = 0.25,
        freq_gain: float = 0.02,
        max_period_dev: float = 0.01,
    ) -> float:
        """Acerca la rejilla a un beat observado. Devuelve el error medido (s)."""
        err = self.phase_error(observed_beat)
        if snap:
            self.t0 += err
            return err
        self.t0 += gain * err
        # Término integral: si siempre llegamos tarde/pronto, el periodo está mal.
        lo = self.nominal_period * (1 - max_period_dev)
        hi = self.nominal_period * (1 + max_period_dev)
        new_period = min(hi, max(lo, self.period + freq_gain * err))
        if new_period != self.period:
            # Mantener la posición actual de la rejilla al cambiar el periodo.
            x = self.index_at(observed_beat)
            self.period = new_period
            self.t0 = observed_beat - x * new_period
        return err
