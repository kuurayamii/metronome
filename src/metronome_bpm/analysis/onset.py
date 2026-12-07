"""Envolvente de onsets (spectral flux) calculada en streaming.

Cada frame de la envolvente mide cuánta energía espectral *nueva* aparece
respecto al frame anterior. Los golpes de batería y los ataques de notas
producen picos; el tempo se obtiene después buscando la periodicidad de esos
picos (ver ``tempo.py``).

La banda del clic del metrónomo (``CLICK_BAND_HZ``) se excluye para que el
loopback no "oiga" nuestro propio clic y se realimente.
"""

from __future__ import annotations

import numpy as np

#: Banda de frecuencias reservada al clic del metrónomo. El análisis la ignora.
CLICK_BAND_HZ: tuple[float, float] = (1900.0, 3200.0)


class OnsetDetector:
    """Calcula la envolvente de onsets a ~100 frames/s a partir de bloques de audio mono."""

    def __init__(
        self,
        sr: int,
        frame_rate: float = 100.0,
        fmin: float = 30.0,
        fmax: float = 8000.0,
        exclude_bands: tuple[tuple[float, float], ...] = (CLICK_BAND_HZ,),
        compression: float = 100.0,
        n_bands: int = 40,
    ) -> None:
        self.sr = int(sr)
        self.hop = max(1, int(round(self.sr / frame_rate)))
        self.fps = self.sr / self.hop
        n_fft = 1
        while n_fft < 2 * self.hop:
            n_fft *= 2
        self.n_fft = n_fft
        self.window = np.hanning(n_fft).astype(np.float32)
        # Escala para que una senoide de amplitud A dé un pico de magnitud ~A.
        self._scale = 2.0 / float(self.window.sum())
        freqs = np.fft.rfftfreq(n_fft, 1.0 / self.sr)
        fmax = min(fmax, self.sr / 2)
        mask = (freqs >= fmin) & (freqs <= fmax)
        for lo, hi in exclude_bands:
            mask &= ~((freqs >= lo) & (freqs <= hi))
        # Agrupa los bins en bandas logarítmicas: así el bombo (pocos bins
        # graves) pesa tanto como la caja o los platos (muchos bins agudos).
        edges = np.geomspace(fmin, fmax, n_bands + 1)
        band_of_bin = np.clip(np.digitize(freqs, edges) - 1, 0, n_bands - 1)
        weights = np.zeros((len(freqs), n_bands), dtype=np.float32)
        weights[np.nonzero(mask)[0], band_of_bin[mask]] = 1.0
        counts = weights.sum(axis=0)
        used = counts > 0
        self._band_weights = weights[:, used] / counts[used]
        self.compression = float(compression)
        self.reset()

    def reset(self) -> None:
        self._buf = np.zeros(0, dtype=np.float32)
        self._prev: np.ndarray | None = None
        #: Frames de envolvente emitidos desde el último reset.
        self.frames_emitted = 0
        #: Muestras recibidas desde el último reset.
        self.samples_consumed = 0

    def frame_center_sample(self, frame_index: float) -> float:
        """Índice de muestra (desde el último reset) al que corresponde un frame."""
        return frame_index * self.hop + self.n_fft / 2.0

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Añade audio y devuelve los frames de envolvente nuevos (posiblemente 0)."""
        x = np.asarray(samples, dtype=np.float32).ravel()
        self.samples_consumed += len(x)
        buf = np.concatenate([self._buf, x]) if len(self._buf) else x
        if len(buf) < self.n_fft:
            self._buf = buf.copy()
            return np.zeros(0, dtype=np.float64)

        n_frames = 1 + (len(buf) - self.n_fft) // self.hop
        idx = np.arange(self.n_fft)[None, :] + self.hop * np.arange(n_frames)[:, None]
        frames = buf[idx] * self.window
        mag = np.abs(np.fft.rfft(frames, axis=1)) * self._scale
        logmag = np.log1p(self.compression * (mag @ self._band_weights))

        prev = self._prev if self._prev is not None else logmag[0]
        stacked = np.vstack([prev[None, :], logmag])
        flux = np.maximum(np.diff(stacked, axis=0), 0.0).mean(axis=1)

        self._prev = logmag[-1]
        self._buf = buf[n_frames * self.hop :].copy()
        self.frames_emitted += n_frames
        return flux.astype(np.float64)


def onset_envelope(signal: np.ndarray, sr: int, **kwargs) -> tuple[np.ndarray, OnsetDetector]:
    """Versión offline: envolvente completa de una señal."""
    det = OnsetDetector(sr, **kwargs)
    env = det.process(signal)
    return env, det
