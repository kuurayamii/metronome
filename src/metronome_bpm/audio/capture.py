"""Captura por loopback: el audio que sale por los altavoces, sin micrófono.

``soundcard`` ofrece la misma API en Windows (WASAPI loopback) y en Linux
(fuente "monitor" de PulseAudio/PipeWire).
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import warnings
from collections.abc import Callable

import numpy as np

from metronome_bpm.analysis.analyzer import AnalysisResult, StreamingAnalyzer

log = logging.getLogger(__name__)

DEFAULT_SR = 48000
BLOCK = 1024


_import_lock = threading.Lock()


def _soundcard():
    """Importa ``soundcard`` sin chocar con un COM ya inicializado.

    En Windows, ``soundcard`` llama a ``CoInitializeEx`` al importarse y lanza
    ``RuntimeError: Error 0x100000001`` si el hilo ya tenía COM inicializado en
    el mismo modo (S_FALSE). Eso pasa en el hilo de captura tras ``_com_init`` y
    puede pasar en el hilo principal si ``winrt`` (SMTC) ya inicializó COM. Por
    eso la primera importación se hace en un hilo nuevo, que aún no tiene COM.
    """
    if sys.platform == "win32" and "soundcard" not in sys.modules:
        with _import_lock:
            if "soundcard" not in sys.modules:
                errors: list[BaseException] = []

                def _import() -> None:
                    try:
                        import soundcard  # noqa: F401
                    except BaseException as exc:  # noqa: BLE001 - se relanza abajo
                        errors.append(exc)

                t = threading.Thread(target=_import, name="soundcard-import", daemon=True)
                t.start()
                t.join()
                if errors:
                    raise errors[0]
    import soundcard

    return soundcard


def _com_init() -> None:
    """WASAPI necesita COM inicializado en el hilo que graba.

    Si el hilo ya lo tenía inicializado, ``CoInitializeEx`` devuelve S_FALSE y no
    pasa nada: el código de retorno se ignora a propósito.
    """
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED


def list_loopback_devices() -> list[str]:
    sc = _soundcard()

    return [m.name for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]


def resolve_loopback(name: str | None):
    """Dispositivo loopback por nombre, o el de la salida predeterminada."""
    sc = _soundcard()

    if name:
        try:
            return sc.get_microphone(name, include_loopback=True)
        except (IndexError, RuntimeError):
            log.warning("Loopback %r no encontrado; uso la salida predeterminada", name)
    speaker = sc.default_speaker()
    return sc.get_microphone(id=str(speaker.name), include_loopback=True)


class LoopbackCapture(threading.Thread):
    """Hilo que graba el loopback y alimenta un ``StreamingAnalyzer``."""

    def __init__(
        self,
        analyzer: StreamingAnalyzer,
        on_result: Callable[[AnalysisResult], None],
        device_name: str | None = None,
        on_error: Callable[[Exception], None] | None = None,
        block: int = BLOCK,
    ) -> None:
        super().__init__(name="loopback-capture", daemon=True)
        self.analyzer = analyzer
        self.on_result = on_result
        self.on_error = on_error
        self.device_name = device_name
        self.block = block
        self.device_label = ""
        self._stop = threading.Event()

    def stop(self, timeout: float = 1.0) -> None:
        self._stop.set()
        # Con WASAPI, ``record`` puede bloquearse mientras no suena nada; el hilo
        # es daemon, así que no esperamos indefinidamente.
        self.join(timeout)

    def run(self) -> None:
        try:
            sc = _soundcard()  # antes de _com_init: ver _soundcard()
            _com_init()

            warnings.filterwarnings("ignore", category=sc.SoundcardRuntimeWarning)
            mic = resolve_loopback(self.device_name)
            self.device_label = mic.name
            sr = self.analyzer.sr
            log.info("Capturando loopback de: %s (%d Hz)", mic.name, sr)
            block_s = self.block / sr
            with mic.recorder(samplerate=sr, blocksize=self.block) as rec:
                last = time.monotonic()
                while not self._stop.is_set():
                    data = rec.record(numframes=self.block)
                    now = time.monotonic()
                    if now - last > 4 * block_s + 0.25:
                        # Hueco en la captura (p. ej. no sonaba nada en WASAPI):
                        # el audio ya no es continuo, se reinicia el historial.
                        self.analyzer.request_reset()
                    last = now
                    mono = data.mean(axis=1) if data.ndim == 2 else data
                    res = self.analyzer.feed(np.asarray(mono, dtype=np.float32), now)
                    if res is not None:
                        self.on_result(res)
        except Exception as exc:  # noqa: BLE001 - se informa a la UI
            log.exception("La captura por loopback falló")
            if self.on_error is not None:
                self.on_error(exc)
