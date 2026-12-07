"""Decide qué BPM y qué fase sigue el metrónomo.

Fuentes, por prioridad:
1. Manual / tap tempo (si el usuario lo fija).
2. BPM de metadatos de la canción actual: guardado por el usuario, aprendido
   antes del audio, o de Deezer/GetSongBPM.
3. BPM estimado por el análisis del loopback.

Aprendizaje: si las APIs no tienen el BPM de la canción, cuando el análisis
lleva un rato estable se emite un ``LearnedBpm`` para que la app lo guarde en
la biblioteca local; la próxima vez el BPM estará disponible desde el inicio.

El análisis también aporta la **fase**: el instante de los beats, con el que
se corrige suavemente el reloj (``BeatClock``).

Es Python puro (sin Qt ni audio) para poder probarlo con eventos simulados.
Todos los métodos se llaman desde el hilo principal.
"""

from __future__ import annotations

import statistics
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from metronome_bpm.analysis.analyzer import AnalysisResult
from metronome_bpm.analysis.tempo import fold_to_reference
from metronome_bpm.control.pll import BeatClock, ClockState
from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.library import SOURCE_LEARNED
from metronome_bpm.media.base import NowPlaying

MIN_BPM, MAX_BPM = 20.0, 300.0

SOURCE_NONE = "—"
SOURCE_ANALYSIS = "Análisis de audio"
SOURCE_MANUAL = "Manual"
SOURCE_TAP = "Tap tempo"

#: Fuerza mínima de la rejilla de fase para usarla como corrección.
MIN_PHASE_STRENGTH = 1.4
#: Estimaciones consecutivas que contradicen a los metadatos antes de ignorarlos.
DISAGREE_LIMIT = 6

#: Estimaciones del análisis (una por segundo) necesarias para aprender un BPM.
LEARN_MIN_SAMPLES = 20
#: Se usan las últimas N estimaciones para decidir.
LEARN_WINDOW = 30
#: Confianza mínima de una estimación para contar en el aprendizaje.
LEARN_MIN_CONFIDENCE = 0.4
#: Fracción de estimaciones que deben quedar a ±LEARN_TOLERANCE de la mediana.
LEARN_MIN_INLIERS = 0.8
LEARN_TOLERANCE = 0.02


@dataclass(frozen=True)
class LearnedBpm:
    """BPM aprendido del audio para una canción, listo para guardarse."""

    key: tuple[str, str]
    artist: str
    title: str
    bpm: float


@dataclass(frozen=True)
class ControllerView:
    """Lo que necesita la interfaz para pintarse."""

    bpm: float | None
    source: str
    running: bool
    enabled: bool
    auto_follow: bool
    now_playing: NowPlaying | None
    metadata: LookupResult | None
    metadata_pending: bool
    analysis_bpm: float | None
    analysis_confidence: float
    silent: bool
    beats_per_bar: int
    phase_locked: bool
    multiplier: float = 1.0
    #: Estimaciones acumuladas para aprender (0 si no se está aprendiendo).
    learn_samples: int = 0
    learn_needed: int = LEARN_MIN_SAMPLES
    #: BPM aprendido en esta reproducción (``None`` si aún no).
    learned_bpm: float | None = None


@dataclass
class _Track:
    key: tuple[str, str] | None = None
    metadata: LookupResult | None = None
    metadata_pending: bool = False
    analysis: deque = field(default_factory=lambda: deque(maxlen=6))
    disagree: int = 0
    metadata_rejected: bool = False
    learn_samples: list[float] = field(default_factory=list)
    learned: float | None = None
    #: El usuario olvidó el BPM de esta canción: no reaprender hasta que vuelva a sonar.
    learning_disabled: bool = False


class TempoController:
    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self.clock = BeatClock()
        self.enabled = True
        self.auto_follow = True
        self.manual_bpm: float | None = None
        self.manual_source = SOURCE_MANUAL
        self.multiplier = 1.0
        self.beats_per_bar = 4
        self.downbeat_index = 0
        self.half_beat_shift = False
        self.now_playing: NowPlaying | None = None
        self.silent = True
        self.last_analysis: AnalysisResult | None = None
        self.phase_locked = False
        self._track = _Track()
        self._taps: list[float] = []
        self._bpm: float | None = None
        self._held_bpm: float | None = None
        #: Último BPM del análisis usado, sin multiplicador (referencia de octava).
        self._analysis_base: float | None = None
        self._source = SOURCE_NONE
        self._listeners: list[Callable[[ControllerView], None]] = []
        self._learn_listeners: list[Callable[[LearnedBpm], None]] = []

    # ------------------------------------------------------------------ salida
    def add_listener(self, fn: Callable[[ControllerView], None]) -> None:
        self._listeners.append(fn)

    def add_learn_listener(self, fn: Callable[[LearnedBpm], None]) -> None:
        """``fn`` recibe cada BPM aprendido (para guardarlo en la biblioteca)."""
        self._learn_listeners.append(fn)

    @property
    def bpm(self) -> float | None:
        return self._bpm

    @property
    def running(self) -> bool:
        if not self.enabled or self._bpm is None:
            return False
        if self.manual_bpm is not None or not self.auto_follow:
            return True  # metrónomo normal: suena aunque no haya música
        if self.now_playing is not None:
            return self.now_playing.is_playing
        return not self.silent

    @property
    def period_hint(self) -> float | None:
        """Periodo (s) que el analizador debe usar para calcular la fase."""
        return 60.0 / self._bpm if self._bpm else None

    def clock_state(self) -> ClockState:
        return ClockState(self.running, self.clock.t0, self.clock.period, self.beats_per_bar, self.downbeat_index)

    def view(self) -> ControllerView:
        a = self.last_analysis
        return ControllerView(
            bpm=self._bpm,
            source=self._source,
            running=self.running,
            enabled=self.enabled,
            auto_follow=self.auto_follow,
            now_playing=self.now_playing,
            metadata=self._track.metadata,
            metadata_pending=self._track.metadata_pending,
            analysis_bpm=a.bpm if a else None,
            analysis_confidence=a.confidence if a else 0.0,
            silent=self.silent,
            beats_per_bar=self.beats_per_bar,
            phase_locked=self.phase_locked,
            multiplier=self.multiplier,
            learn_samples=len(self._track.learn_samples) if self._can_learn() else 0,
            learned_bpm=self._track.learned,
        )

    def _notify(self) -> None:
        v = self.view()
        for fn in self._listeners:
            fn(v)

    # ----------------------------------------------------------------- entradas
    def on_media(self, np: NowPlaying | None) -> bool:
        """Actualiza la sesión de medios. Devuelve ``True`` si cambió la canción."""
        key = np.track_key if np and np.title.strip() else None
        changed = key != self._track.key
        self.now_playing = np
        if changed:
            self._track = _Track(key=key, metadata_pending=key is not None)
            self.multiplier = 1.0
            self._analysis_base = None
            self.phase_locked = False
            if self.auto_follow and self.manual_source != SOURCE_MANUAL:
                self.manual_bpm = None  # el tap tempo era para la canción anterior
        self._recompute()
        return changed

    def on_metadata(self, key: tuple[str, str] | None, result: LookupResult | None) -> None:
        if key != self._track.key:
            return  # respuesta tardía de una canción anterior
        self._track.metadata = result
        self._track.metadata_pending = False
        self._recompute()

    def on_analysis(self, res: AnalysisResult) -> None:
        self.last_analysis = res
        self.silent = res.silent
        track = self._track
        if res.bpm is not None:
            track.analysis.append(res.bpm)
            meta = track.metadata
            if meta is not None and not track.metadata_rejected:
                if fold_to_reference(res.bpm, meta.bpm) is None and res.confidence >= 0.4:
                    track.disagree += 1
                    if track.disagree >= DISAGREE_LIMIT:
                        track.metadata_rejected = True  # probablemente otra versión de la canción
                else:
                    track.disagree = 0
        self._recompute()
        self._learn(res)

        follows_audio = self.auto_follow and self.manual_bpm is None
        if (
            follows_audio
            and self.running
            and res.last_beat_time is not None
            and res.beat_strength >= MIN_PHASE_STRENGTH
        ):
            observed = res.last_beat_time
            if self.half_beat_shift:
                observed += self.clock.period / 2
            self.clock.correct(observed, snap=not self.phase_locked)
            self.phase_locked = True
        self._notify()

    # ------------------------------------------------------- acciones de usuario
    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._notify()

    def set_auto_follow(self, auto: bool) -> None:
        self.auto_follow = auto
        if auto:
            self.manual_bpm = None
        elif self._bpm is not None:
            self.manual_bpm = None
            self._held_bpm = self._bpm
        self._recompute()

    def set_manual_bpm(self, bpm: float | None, source: str = SOURCE_MANUAL) -> None:
        self.manual_bpm = None if bpm is None else min(MAX_BPM, max(MIN_BPM, bpm))
        self.manual_source = source
        self.multiplier = 1.0
        self._recompute()

    def clear_manual(self) -> None:
        self.manual_bpm = None
        self.manual_source = SOURCE_MANUAL
        self._recompute()

    def apply_saved_bpm(self, key: tuple[str, str] | None, result: LookupResult) -> None:
        """El usuario guardó el BPM actual: pasa a ser el BPM de metadatos de la canción."""
        if key != self._track.key:
            return
        track = self._track
        track.metadata = result
        track.metadata_pending = False
        track.metadata_rejected = False
        track.disagree = 0
        self.multiplier = 1.0
        self.manual_bpm = None
        self.manual_source = SOURCE_MANUAL
        self._recompute()

    def reset_metadata(self) -> None:
        """Olvida el BPM de metadatos de la canción actual (se volverá a buscar).

        No se reaprende en esta reproducción: si el usuario lo olvidó es porque
        no se fía; volverá a aprenderse la próxima vez que suene la canción.
        """
        track = self._track
        track.metadata = None
        track.metadata_pending = track.key is not None
        track.metadata_rejected = False
        track.disagree = 0
        track.learn_samples.clear()
        track.learned = None
        track.learning_disabled = True
        self.multiplier = 1.0
        self._recompute()

    def tap(self) -> None:
        now = self._now()
        if self._taps and now - self._taps[-1] > 2.0:
            self._taps.clear()
        self._taps.append(now)
        self._taps = self._taps[-8:]
        if len(self._taps) >= 2:
            intervals = [b - a for a, b in zip(self._taps, self._taps[1:])]
            self.set_manual_bpm(60.0 / statistics.median(intervals), SOURCE_TAP)
            self.clock.correct(now, snap=True)
            self.phase_locked = True
            self._notify()

    def double(self) -> None:
        self._scale(2.0)

    def half(self) -> None:
        self._scale(0.5)

    def _scale(self, factor: float) -> None:
        if self.manual_bpm is not None:
            self.manual_bpm = min(MAX_BPM, max(MIN_BPM, self.manual_bpm * factor))
        else:
            self.multiplier = min(4.0, max(0.25, self.multiplier * factor))
        self._recompute()
        # Corregir la octava de un BPM aprendido también corrige lo guardado.
        track = self._track
        relearn = track.learned is not None or (
            track.metadata is not None and track.metadata.source == SOURCE_LEARNED and not track.metadata_rejected
        )
        if relearn and self.manual_bpm is None and self._bpm is not None:
            track.learned = round(self._bpm, 1)
            self._emit_learned(track.learned)
            self._notify()

    def set_beats_per_bar(self, n: int) -> None:
        self.beats_per_bar = max(1, int(n))
        self._notify()

    def mark_downbeat(self) -> None:
        """El próximo beat pasa a ser el "1" del compás."""
        n, _ = self.clock.next_beat_after(self._now())
        self.downbeat_index = n
        self._notify()

    def shift_half_beat(self) -> None:
        """Desplaza el clic medio pulso (si el análisis se enganchó al contratiempo)."""
        self.half_beat_shift = not self.half_beat_shift
        self.clock.t0 += self.clock.period / 2
        self._notify()

    # ------------------------------------------------------------ aprendizaje
    def _can_learn(self) -> bool:
        track = self._track
        if track.key is None or track.metadata_pending or track.learned is not None or track.learning_disabled:
            return False
        if not self.auto_follow or self.manual_bpm is not None:
            return False
        if self.now_playing is None or not self.now_playing.is_playing:
            return False
        if track.metadata is None:
            return True  # las APIs no tienen el BPM
        # Un BPM aprendido antes que el audio contradice se puede reaprender.
        return track.metadata_rejected and track.metadata.source == SOURCE_LEARNED

    def _learn(self, res: AnalysisResult) -> None:
        if res.bpm is None or res.confidence < LEARN_MIN_CONFIDENCE or not self._can_learn():
            return
        samples = self._track.learn_samples
        if samples:
            ref = statistics.median(samples[-LEARN_WINDOW:])
            folded = fold_to_reference(res.bpm, ref, tolerance=0.03)
            samples.append(folded if folded is not None else res.bpm)
        else:
            samples.append(res.bpm)
        if len(samples) < LEARN_MIN_SAMPLES:
            return
        recent = samples[-LEARN_WINDOW:]
        m = statistics.median(recent)
        inliers = sum(abs(b - m) / m <= LEARN_TOLERANCE for b in recent)
        if inliers / len(recent) < LEARN_MIN_INLIERS:
            return
        # Se guarda el BPM efectivo: si el usuario corrigió la octava con ×2/÷2, cuenta.
        bpm = round(min(MAX_BPM, max(MIN_BPM, m * self.multiplier)), 1)
        self._track.learned = bpm
        self._emit_learned(bpm)
        self._notify()

    def _emit_learned(self, bpm: float) -> None:
        np = self.now_playing
        key = self._track.key
        if np is None or key is None:
            return
        event = LearnedBpm(key, np.artist, np.title, bpm)
        for fn in self._learn_listeners:
            fn(event)

    # ------------------------------------------------------------------ lógica
    def _stable_analysis_bpm(self) -> float | None:
        hist = list(self._track.analysis)[-4:]
        if len(hist) < 3:
            return None
        ref = hist[-1]
        folded = [fold_to_reference(b, ref, tolerance=0.03) for b in hist]
        if any(f is None for f in folded):
            return None
        m = statistics.median(folded)
        return m if all(abs(f - m) / m <= 0.02 for f in folded) else None

    def _target(self) -> tuple[float | None, str]:
        if self.manual_bpm is not None:
            return self.manual_bpm, self.manual_source
        if not self.auto_follow:
            return self._held_bpm or self._bpm, SOURCE_MANUAL
        meta = self._track.metadata
        ana = self._stable_analysis_bpm()
        if meta is not None and not self._track.metadata_rejected:
            return meta.bpm * self.multiplier, meta.source
        if ana is not None:
            if self._analysis_base is not None:
                # Evita saltos de octava entre estimaciones sucesivas.
                folded = fold_to_reference(ana, self._analysis_base, tolerance=0.03)
                ana = folded if folded is not None else ana
            self._analysis_base = ana
            return ana * self.multiplier, SOURCE_ANALYSIS
        if self._track.metadata_pending or self._track.key is None:
            # Mientras se busca, se mantiene el tempo anterior si lo había.
            return self._bpm, self._source if self._bpm else SOURCE_NONE
        return None, SOURCE_NONE

    def _recompute(self) -> None:
        bpm, source = self._target()
        if bpm is not None:
            bpm = min(MAX_BPM, max(MIN_BPM, bpm))
            if self._bpm is None or abs(bpm - self._bpm) > 0.01:
                if self._bpm is None or abs(bpm - self._bpm) / self._bpm > 0.03:
                    self.phase_locked = False
                self.clock.set_period(60.0 / bpm, self._now())
        self._bpm = bpm
        self._source = source if bpm is not None else SOURCE_NONE
        self._notify()
