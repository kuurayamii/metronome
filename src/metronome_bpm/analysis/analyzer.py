"""Analizador en streaming: audio → (BPM, confianza, instante del último beat).

Es independiente de la fuente de audio: se le pasan bloques mono junto con el
instante (``time.monotonic()``) en que terminó cada bloque. Así se puede
probar con audio sintético y usar con el loopback real.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass

import numpy as np

from metronome_bpm.analysis.onset import OnsetDetector
from metronome_bpm.analysis.phase import estimate_phase
from metronome_bpm.analysis.tempo import estimate_tempo


@dataclass(frozen=True)
class AnalysisResult:
    #: Instante monotónico del final del audio analizado.
    time: float
    rms: float
    silent: bool
    #: ``None`` si no hay un pulso fiable.
    bpm: float | None
    confidence: float
    #: Instante monotónico (referencia: salida del mezclador) del último beat detectado.
    last_beat_time: float | None
    beat_strength: float


class StreamingAnalyzer:
    def __init__(
        self,
        sr: int,
        window_s: float = 8.0,
        min_window_s: float = 4.0,
        interval_s: float = 1.0,
        silence_rms: float = 3e-4,
        min_confidence: float = 0.2,
        min_env_level: float = 0.01,
        capture_latency_s: float = 0.0,
    ) -> None:
        self.sr = int(sr)
        self.onset = OnsetDetector(self.sr)
        self.fps = self.onset.fps
        self.window_frames = int(round(window_s * self.fps))
        self.min_window_frames = int(round(min_window_s * self.fps))
        self.interval_samples = int(round(interval_s * self.sr))
        self.silence_rms = silence_rms
        self.min_confidence = min_confidence
        self.min_env_level = min_env_level
        self.capture_latency_s = capture_latency_s
        #: Periodo (s) sugerido por el controlador para calcular la fase. Se
        #: asigna desde otro hilo: la asignación de un float es atómica.
        self.period_hint: float | None = None
        self._reset_requested = threading.Event()
        self._reset()

    def request_reset(self) -> None:
        """Pide vaciar el historial (p. ej. al cambiar de canción). Seguro entre hilos."""
        self._reset_requested.set()

    def _reset(self) -> None:
        self.onset.reset()
        self._env: deque[float] = deque(maxlen=self.window_frames)
        self._since = 0
        self._sq_sum = 0.0
        self._sq_count = 0

    def feed(self, samples: np.ndarray, t_end: float) -> AnalysisResult | None:
        """Procesa un bloque. Devuelve un resultado cada ``interval_s`` segundos de audio."""
        if self._reset_requested.is_set():
            self._reset_requested.clear()
            self._reset()

        x = np.asarray(samples, dtype=np.float32).ravel()
        self._env.extend(self.onset.process(x))
        self._sq_sum += float(np.dot(x, x))
        self._sq_count += len(x)
        self._since += len(x)
        if self._since < self.interval_samples:
            return None
        self._since = 0

        rms = float(np.sqrt(self._sq_sum / max(self._sq_count, 1)))
        self._sq_sum, self._sq_count = 0.0, 0
        silent = rms < self.silence_rms
        empty = AnalysisResult(t_end, rms, silent, None, 0.0, None, 0.0)
        if silent or len(self._env) < self.min_window_frames:
            return empty

        env = np.fromiter(self._env, dtype=np.float64, count=len(self._env))
        # Si la envolvente es casi plana no hay ataques reales (p. ej. sólo
        # suena nuestro clic, cuya banda se excluye): no inventamos un tempo.
        if np.percentile(env, 95) < self.min_env_level:
            return empty

        est = estimate_tempo(env, self.fps)
        bpm, confidence = None, 0.0
        if est is not None and est.confidence >= self.min_confidence:
            bpm, confidence = est.bpm, est.confidence

        period_s = self.period_hint or (60.0 / bpm if bpm else None)
        last_beat_time, strength = None, 0.0
        if period_s:
            ph = estimate_phase(env, self.fps, period_s * self.fps)
            if ph is not None:
                abs_frame = self.onset.frames_emitted - len(env) + ph.last_beat_frame
                sample = self.onset.frame_center_sample(abs_frame)
                lag_s = (self.onset.samples_consumed - sample) / self.sr
                last_beat_time = t_end - lag_s - self.capture_latency_s
                strength = ph.strength

        return AnalysisResult(t_end, rms, silent, bpm, confidence, last_beat_time, strength)
