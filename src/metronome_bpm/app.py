"""Conecta los componentes y arranca la interfaz.

Hilos:
- principal: Qt + asyncio (qasync) → UI, controlador, sesión de medios, búsquedas HTTP.
- ``loopback-capture``: graba y analiza; envía resultados por una señal Qt.
- callback de audio de ``sounddevice``: genera el clic; lee instantáneas inmutables del reloj.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QDialog

from metronome_bpm import APP_DISPLAY_NAME
from metronome_bpm.analysis.analyzer import StreamingAnalyzer
from metronome_bpm.audio.capture import DEFAULT_SR, LoopbackCapture
from metronome_bpm.audio.click import BeatEvent, ClickEngine
from metronome_bpm.config import Settings, data_dir
from metronome_bpm.control.controller import ControllerView, LearnedBpm, TempoController
from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.cache import BpmCache
from metronome_bpm.lookup.library import SOURCE_LEARNED, SOURCE_USER, BpmLibrary
from metronome_bpm.lookup.service import BpmLookupService
from metronome_bpm.media.base import NowPlaying, NullProvider
from metronome_bpm.media.factory import create_provider
from metronome_bpm.ui.main_window import MainWindow
from metronome_bpm.ui.settings_dialog import SettingsDialog

log = logging.getLogger(__name__)

MEDIA_POLL_S = 1.0


class _Bridge(QObject):
    """Lleva eventos de otros hilos al hilo de Qt (conexiones en cola)."""

    analysis = Signal(object)
    beat = Signal(object)
    error = Signal(str)


class MetronomeApp:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.bridge = _Bridge()

        self.ctrl = TempoController()
        self.ctrl.auto_follow = settings.auto_follow
        self.ctrl.beats_per_bar = settings.beats_per_bar

        self.analyzer = StreamingAnalyzer(DEFAULT_SR)
        self.capture: LoopbackCapture | None = None
        self.engine = self._make_engine()

        self.media = create_provider()
        self.library = BpmLibrary(data_dir() / "bpm_library.sqlite3")
        self.lookup = BpmLookupService(
            cache=BpmCache(data_dir() / "bpm_cache.sqlite3"),
            getsongbpm_key=settings.getsongbpm_api_key,
            library=self.library,
        )
        self._tasks: list[asyncio.Future] = []
        self._lookup_task: asyncio.Future | None = None

        self.window = MainWindow(self)
        self.bridge.analysis.connect(self.ctrl.on_analysis)
        self.bridge.beat.connect(self._on_beat)
        self.bridge.error.connect(self.window.show_status)
        self.ctrl.add_listener(self._on_view)
        self.ctrl.add_learn_listener(self._on_learned)

    # -------------------------------------------------------------- arranque
    def _make_engine(self) -> ClickEngine:
        engine = ClickEngine(self.settings.output_device or None, on_beat=self.bridge.beat.emit)
        engine.scheduler.volume = self.settings.volume
        engine.scheduler.muted = self.settings.muted
        engine.scheduler.offset_s = self.settings.offset_ms / 1000
        return engine

    def start(self) -> None:
        self._start_engine()
        self._start_capture()
        self._tasks.append(asyncio.ensure_future(self._media_loop()))
        if isinstance(self.media, NullProvider):
            self.window.show_status(f"Sin sesión de medios ({self.media.reason}); sólo análisis de audio")
        self._on_view(self.ctrl.view())
        self.window.show()

    def _start_engine(self) -> None:
        try:
            self.engine.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo abrir la salida de audio")
            self.window.show_status(f"No se pudo abrir la salida de audio: {exc}")

    def _start_capture(self) -> None:
        if self.capture is not None:
            self.capture.stop()
        self.analyzer.request_reset()
        self.capture = LoopbackCapture(
            self.analyzer,
            on_result=self.bridge.analysis.emit,
            device_name=self.settings.loopback_device or None,
            on_error=lambda exc: self.bridge.error.emit(f"Captura por loopback no disponible: {exc}"),
        )
        self.capture.start()

    # ---------------------------------------------------- sesión de medios
    async def _media_loop(self) -> None:
        started = False
        while True:
            try:
                if not started:
                    await self.media.start()
                    started = True
                np = await self.media.get_now_playing()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - reintenta más tarde
                log.warning("Sesión de medios: %s", exc)
                started = False
                self.ctrl.on_media(None)
                await asyncio.sleep(5.0)
                continue
            if self.ctrl.on_media(np):
                self.analyzer.request_reset()
                if self._lookup_task is not None:
                    self._lookup_task.cancel()
                    self._lookup_task = None
                if np is not None and np.title.strip():
                    self._lookup_task = asyncio.ensure_future(self._lookup(np))
            await asyncio.sleep(MEDIA_POLL_S)

    async def _lookup(self, np: NowPlaying) -> None:
        try:
            result = await self.lookup.lookup(np.artist, np.title)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Búsqueda de BPM fallida")
            result = None
        if result:
            log.info("BPM de %s - %s: %.1f (%s)", np.artist, np.title, result.bpm, result.source)
        self.ctrl.on_metadata(np.track_key, result)

    # ------------------------------------------------------------ eventos
    def _on_view(self, view: ControllerView) -> None:
        self.engine.state = self.ctrl.clock_state()
        self.analyzer.period_hint = self.ctrl.period_hint
        self.window.update_view(view)

    def _on_beat(self, beat: BeatEvent) -> None:
        self.window.on_beat(beat, (beat.time - time.monotonic()) * 1000)

    def _on_learned(self, learned: LearnedBpm) -> None:
        if self.library.save(learned.artist, learned.title, learned.bpm, SOURCE_LEARNED):
            log.info("BPM aprendido: %s - %s = %.1f", learned.artist, learned.title, learned.bpm)
            self.window.show_status(f"BPM aprendido del audio y guardado: {learned.bpm:.1f} ({learned.title})")

    # ------------------------------------------------- BPM guardados por el usuario
    def save_current_bpm(self) -> None:
        np = self.ctrl.now_playing
        bpm = self.ctrl.bpm
        if np is None or not np.title.strip() or bpm is None:
            self.window.show_status("No hay ninguna canción con BPM que guardar")
            return
        bpm = round(bpm, 1)
        self.library.save(np.artist, np.title, bpm, SOURCE_USER)
        self.ctrl.apply_saved_bpm(np.track_key, LookupResult(bpm, SOURCE_USER, np.artist, np.title))
        self.window.show_status(f"Guardado: {np.title} = {bpm:g} BPM")

    def forget_saved_bpm(self) -> None:
        np = self.ctrl.now_playing
        if np is None or not np.title.strip():
            return
        self.library.delete(np.artist, np.title)
        self.ctrl.reset_metadata()
        if self._lookup_task is not None:
            self._lookup_task.cancel()
        self._lookup_task = asyncio.ensure_future(self._lookup(np))
        self.window.show_status(f"BPM guardado olvidado: {np.title}")

    # ---------------------------------------------- acciones de la interfaz
    def set_auto_follow(self, auto: bool) -> None:
        self.settings.auto_follow = auto
        self.ctrl.set_auto_follow(auto)

    def set_beats_per_bar(self, n: int) -> None:
        self.settings.beats_per_bar = n
        self.ctrl.set_beats_per_bar(n)

    def set_volume(self, volume: float) -> None:
        self.settings.volume = volume
        self.engine.scheduler.volume = volume

    def set_muted(self, muted: bool) -> None:
        self.settings.muted = muted
        self.engine.scheduler.muted = muted

    def set_offset_ms(self, ms: int) -> None:
        self.settings.offset_ms = ms
        self.engine.scheduler.offset_s = ms / 1000

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self.window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        before = (self.settings.loopback_device, self.settings.output_device, self.settings.getsongbpm_api_key)
        dialog.apply_to(self.settings)
        self.save_settings()
        loopback, output, key = self.settings.loopback_device, self.settings.output_device, self.settings.getsongbpm_api_key
        if output != before[1]:
            self.engine.stop()
            self.engine = self._make_engine()
            self.engine.state = self.ctrl.clock_state()
            self._start_engine()
        if loopback != before[0]:
            self._start_capture()
        if key != before[2]:
            old = self.lookup
            self.lookup = BpmLookupService(cache=old.cache, getsongbpm_key=key, library=self.library)
            asyncio.ensure_future(old.aclose())

    def save_settings(self) -> None:
        try:
            self.settings.save()
        except OSError:
            log.exception("No se pudieron guardar los ajustes")

    async def aclose(self) -> None:
        for task in self._tasks + ([self._lookup_task] if self._lookup_task else []):
            task.cancel()
        if self.capture is not None:
            self.capture.stop(timeout=0.5)
        self.engine.stop()
        await self.media.close()
        await self.lookup.aclose()
        self.lookup.cache.close()
        self.library.close()


def run_gui() -> int:
    import qasync

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(APP_DISPLAY_NAME)
    # En Linux enlaza la ventana con su entrada del menú (packaging/linux/metronomo-bpm.desktop).
    qt_app.setDesktopFileName("metronomo-bpm")
    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)

    closing = asyncio.Event()
    qt_app.aboutToQuit.connect(closing.set)

    app = MetronomeApp(Settings.load())
    with loop:
        app.start()
        loop.run_until_complete(closing.wait())
        app.save_settings()
        loop.run_until_complete(app.aclose())
    return 0
