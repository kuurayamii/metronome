"""Generación y reproducción del clic del metrónomo.

``ClickScheduler`` es puro (sin dependencias de audio) y decide en qué muestra
exacta de cada buffer cae cada clic. ``ClickEngine`` lo conecta a un
``sounddevice.OutputStream``.

El clic es un pulso tonal corto dentro de ``CLICK_BAND_HZ``: el analizador
ignora esa banda, así que el loopback no confunde nuestro clic con la música.
"""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from metronome_bpm.control.pll import ClockState

log = logging.getLogger(__name__)

NORMAL_FREQ_HZ = 2400.0
ACCENT_FREQ_HZ = 2700.0


def make_click(sr: int, freq: float, amp: float, dur: float = 0.06) -> np.ndarray:
    """Pulso senoidal con ataque suave y caída exponencial (espectro estrecho)."""
    n = int(round(sr * dur))
    t = np.arange(n) / sr
    env = np.exp(-t / 0.012)
    attack = int(round(sr * 0.003))
    if attack > 0:
        env[:attack] *= 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, attack))
    release = int(round(sr * 0.008))
    if release > 0:
        env[-release:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, release))
    return (amp * env * np.sin(2 * np.pi * freq * t)).astype(np.float32)


@dataclass(frozen=True)
class BeatEvent:
    index: int
    accent: bool
    #: Instante monotónico en que el clic llega al mezclador del sistema.
    time: float
    beats_per_bar: int
    downbeat_index: int

    @property
    def position_in_bar(self) -> int:
        return (self.index - self.downbeat_index) % max(1, self.beats_per_bar)


class ClickScheduler:
    def __init__(self, sr: int) -> None:
        self.sr = int(sr)
        self.normal = make_click(self.sr, NORMAL_FREQ_HZ, 0.55)
        self.accent = make_click(self.sr, ACCENT_FREQ_HZ, 0.9)
        self.volume = 0.7
        self.muted = False
        #: Desplazamiento manual (s) aplicado a todos los clics.
        self.offset_s = 0.0
        self._tail = np.zeros(0, dtype=np.float32)
        self._last_click_time = -math.inf

    def render(self, n_frames: int, buf_start: float, state: ClockState) -> tuple[np.ndarray, list[BeatEvent]]:
        """Genera ``n_frames`` muestras que empiezan en el instante ``buf_start``."""
        out = np.zeros(n_frames, dtype=np.float32)
        if len(self._tail):
            m = min(n_frames, len(self._tail))
            out[:m] += self._tail[:m]
            self._tail = self._tail[m:]

        beats: list[BeatEvent] = []
        if state.running and state.period > 0:
            p = state.period
            t0 = state.t0 + self.offset_s
            buf_end = buf_start + n_frames / self.sr
            # Nunca dos clics separados por menos de medio periodo (p. ej. tras
            # un salto de fase o un callback con jitter).
            start = max(buf_start, self._last_click_time + 0.5 * p)
            k = math.ceil((start - t0) / p - 1e-9)
            tb = t0 + k * p
            while tb < buf_end:
                accent = state.is_accent(k)
                if not self.muted:
                    self._mix(out, max(0, int(round((tb - buf_start) * self.sr))), self.accent if accent else self.normal)
                beats.append(BeatEvent(k, accent, tb, state.beats_per_bar, state.downbeat_index))
                self._last_click_time = tb
                k += 1
                tb = t0 + k * p
        return out, beats

    def _mix(self, out: np.ndarray, offset: int, click: np.ndarray) -> None:
        click = click * self.volume
        n = len(out)
        end = offset + len(click)
        if end <= n:
            out[offset:end] += click
            return
        head = n - offset
        if head > 0:
            out[offset:] += click[:head]
        rest = click[max(head, 0) :]
        if len(self._tail) < len(rest):
            self._tail = np.concatenate([self._tail, np.zeros(len(rest) - len(self._tail), dtype=np.float32)])
        self._tail[: len(rest)] += rest


@dataclass(frozen=True)
class OutputDevice:
    index: int
    label: str


def _hostapi_names() -> list[str]:
    import sounddevice as sd

    return [h["name"] for h in sd.query_hostapis()]


def list_output_devices() -> list[OutputDevice]:
    import sounddevice as sd

    apis = _hostapi_names()
    devices = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            devices.append(OutputDevice(i, f"{d['name']} [{apis[d['hostapi']]}]"))
    return devices


def resolve_output_device(label: str | None) -> int | None:
    """Convierte la etiqueta guardada en ajustes en un índice. ``None`` = predeterminado."""
    import sounddevice as sd

    if label:
        for dev in list_output_devices():
            if dev.label == label:
                return dev.index
        log.warning("Dispositivo de salida %r no encontrado; uso el predeterminado", label)
    if sys.platform == "win32":
        # WASAPI tiene mucha menos latencia que MME (el predeterminado de PortAudio).
        for h in sd.query_hostapis():
            if "WASAPI" in h["name"] and h["default_output_device"] >= 0:
                return int(h["default_output_device"])
    return None


class ClickEngine:
    """Reproduce el clic en un dispositivo de salida siguiendo un ``ClockState``."""

    def __init__(
        self,
        device_label: str | None = None,
        sr: int = 48000,
        on_beat: Callable[[BeatEvent], None] | None = None,
    ) -> None:
        self.device_label = device_label
        self.sr = sr
        self.on_beat = on_beat
        self.scheduler = ClickScheduler(sr)
        #: Lo asigna el hilo principal; el callback de audio sólo lo lee.
        self.state = ClockState(False, 0.0, 0.5, 4, 0)
        self._stream = None
        self._latency = 0.0
        self._next_start: float | None = None
        self._lock = threading.Lock()

    @property
    def output_latency(self) -> float:
        return self._latency

    def start(self) -> None:
        import sounddevice as sd

        device = resolve_output_device(self.device_label)
        info = sd.query_devices(device, "output") if device is not None else sd.query_devices(kind="output")
        sr = int(info["default_samplerate"]) or self.sr
        if sr != self.sr:
            self.sr = sr
            old = self.scheduler
            self.scheduler = ClickScheduler(sr)
            self.scheduler.volume, self.scheduler.muted, self.scheduler.offset_s = old.volume, old.muted, old.offset_s
        channels = min(2, int(info["max_output_channels"]))
        self._next_start = None
        self._stream = sd.OutputStream(
            samplerate=self.sr,
            channels=channels,
            dtype="float32",
            device=device,
            latency="low",
            callback=self._callback,
        )
        self._latency = float(self._stream.latency)
        self._stream.start()
        log.info("Salida de clic: %s (%d Hz, latencia %.1f ms)", info["name"], self.sr, self._latency * 1000)

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    def _callback(self, outdata, frames, time_info, status) -> None:  # hilo de audio
        measured = time.monotonic() + self._latency
        expected = self._next_start
        if expected is None or abs(measured - expected) > 0.05:
            start = measured
        else:
            # Suaviza el jitter del callback siguiendo el reloj de muestras.
            start = expected + 0.02 * (measured - expected)
        self._next_start = start + frames / self.sr

        audio, beats = self.scheduler.render(frames, start, self.state)
        outdata[:] = audio[:, None]
        if self.on_beat is not None:
            for b in beats:
                try:
                    self.on_beat(b)
                except Exception:  # nunca romper el hilo de audio
                    log.exception("Error en on_beat")
