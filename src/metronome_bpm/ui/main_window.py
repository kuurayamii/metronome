"""Ventana principal."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from metronome_bpm import APP_DISPLAY_NAME
from metronome_bpm.audio.click import BeatEvent
from metronome_bpm.control.controller import ControllerView
from metronome_bpm.lookup.library import SOURCE_LEARNED, SOURCE_USER
from metronome_bpm.media.base import PlaybackStatus
from metronome_bpm.ui.beat_indicator import BeatIndicator

if TYPE_CHECKING:
    from metronome_bpm.app import MetronomeApp

_STATUS_TEXT = {
    PlaybackStatus.PLAYING: "Reproduciendo",
    PlaybackStatus.PAUSED: "En pausa",
    PlaybackStatus.STOPPED: "Detenido",
    PlaybackStatus.UNKNOWN: "Estado desconocido",
}
_BAR_OPTIONS = [("2/4", 2), ("3/4", 3), ("4/4", 4), ("5/4", 5), ("6/8", 6), ("7/8", 7)]


def _hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    return line


class MainWindow(QMainWindow):
    def __init__(self, app: MetronomeApp) -> None:
        super().__init__()
        self.app = app
        s = app.settings
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setMinimumWidth(460)

        # --- Qué suena
        self.track_label = QLabel("Sin música detectada")
        self.track_label.setWordWrap(True)
        f = self.track_label.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        f.setBold(True)
        self.track_label.setFont(f)
        self.session_label = QLabel("")
        self.session_label.setStyleSheet("color: gray;")

        # --- BPM
        self.bpm_label = QLabel("--")
        self.bpm_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        big = QFont(self.bpm_label.font())
        big.setPointSize(64)
        big.setBold(True)
        self.bpm_label.setFont(big)
        bpm_unit = QLabel("BPM")
        bpm_unit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bpm_unit.setStyleSheet("color: gray; letter-spacing: 3px;")
        self.source_label = QLabel("")
        self.source_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label = QLabel("")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setStyleSheet("color: gray;")

        self.beats = BeatIndicator()
        self.beats.set_beats_per_bar(s.beats_per_bar)

        # --- Botones principales
        self.run_button = QPushButton("Metrónomo activo")
        self.run_button.setCheckable(True)
        self.run_button.setChecked(True)
        self.run_button.toggled.connect(self._on_run_toggled)
        self.auto_check = QCheckBox("Seguir la música")
        self.auto_check.setChecked(s.auto_follow)
        self.auto_check.toggled.connect(app.set_auto_follow)

        half_btn = QPushButton("÷2")
        half_btn.setToolTip("Mitad de tempo")
        half_btn.clicked.connect(app.ctrl.half)
        double_btn = QPushButton("×2")
        double_btn.setToolTip("Doble de tempo")
        double_btn.clicked.connect(app.ctrl.double)
        tap_btn = QPushButton("Tap (T)")
        tap_btn.setToolTip("Pulsa al ritmo para fijar el tempo a mano")
        tap_btn.clicked.connect(app.ctrl.tap)
        one_btn = QPushButton("Marcar 1")
        one_btn.setToolTip("El próximo pulso será el primero del compás")
        one_btn.clicked.connect(app.ctrl.mark_downbeat)
        shift_btn = QPushButton("½ pulso")
        shift_btn.setToolTip("Desplaza el clic medio pulso si cae en el contratiempo")
        shift_btn.clicked.connect(app.ctrl.shift_half_beat)

        row1 = QHBoxLayout()
        row1.addWidget(self.run_button)
        row1.addWidget(self.auto_check)
        row1.addStretch()
        row2 = QHBoxLayout()
        for b in (half_btn, double_btn, tap_btn, one_btn, shift_btn):
            row2.addWidget(b)

        # --- Ajustes rápidos
        self.manual_spin = QDoubleSpinBox()
        self.manual_spin.setRange(20, 300)
        self.manual_spin.setDecimals(1)
        self.manual_spin.setSingleStep(1.0)
        self.manual_spin.setValue(120)
        self.manual_spin.setSuffix(" BPM")
        set_manual = QPushButton("Fijar")
        set_manual.clicked.connect(lambda: app.ctrl.set_manual_bpm(self.manual_spin.value()))
        self.clear_manual_btn = QPushButton("Volver a automático")
        self.clear_manual_btn.clicked.connect(app.ctrl.clear_manual)
        manual_row = QHBoxLayout()
        manual_row.addWidget(self.manual_spin)
        manual_row.addWidget(set_manual)
        manual_row.addWidget(self.clear_manual_btn)

        self.save_bpm_btn = QPushButton("Guardar BPM")
        self.save_bpm_btn.setToolTip("Recuerda el BPM actual para esta canción (también si suena en otra app)")
        self.save_bpm_btn.clicked.connect(app.save_current_bpm)
        self.forget_bpm_btn = QPushButton("Olvidar BPM guardado")
        self.forget_bpm_btn.setToolTip("Borra el BPM guardado o aprendido de esta canción y lo vuelve a buscar")
        self.forget_bpm_btn.clicked.connect(app.forget_saved_bpm)
        song_row = QHBoxLayout()
        song_row.addWidget(self.save_bpm_btn)
        song_row.addWidget(self.forget_bpm_btn)
        song_row.addStretch()

        self.bar_combo = QComboBox()
        for label, n in _BAR_OPTIONS:
            self.bar_combo.addItem(label, n)
        self.bar_combo.setCurrentIndex(max(0, self.bar_combo.findData(s.beats_per_bar)))
        self.bar_combo.currentIndexChanged.connect(lambda _: app.set_beats_per_bar(self.bar_combo.currentData()))

        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(s.volume * 100))
        self.volume.valueChanged.connect(lambda v: app.set_volume(v / 100))
        self.mute_check = QCheckBox("Silenciar clic")
        self.mute_check.setChecked(s.muted)
        self.mute_check.toggled.connect(app.set_muted)
        vol_row = QHBoxLayout()
        vol_row.addWidget(self.volume)
        vol_row.addWidget(self.mute_check)

        self.offset = QSlider(Qt.Orientation.Horizontal)
        self.offset.setRange(-250, 250)
        self.offset.setValue(s.offset_ms)
        self.offset_label = QLabel()
        self.offset.valueChanged.connect(self._on_offset)
        self._on_offset(s.offset_ms, notify=False)
        offset_row = QHBoxLayout()
        offset_row.addWidget(self.offset)
        offset_row.addWidget(self.offset_label)

        grid = QGridLayout()
        grid.addWidget(QLabel("Tempo manual:"), 0, 0)
        grid.addLayout(manual_row, 0, 1)
        grid.addWidget(QLabel("Compás:"), 1, 0)
        grid.addWidget(self.bar_combo, 1, 1)
        grid.addWidget(QLabel("Volumen:"), 2, 0)
        grid.addLayout(vol_row, 2, 1)
        grid.addWidget(QLabel("Sincronía:"), 3, 0)
        grid.addLayout(offset_row, 3, 1)
        grid.addWidget(QLabel("Esta canción:"), 4, 0)
        grid.addLayout(song_row, 4, 1)

        settings_btn = QPushButton("Ajustes…")
        settings_btn.clicked.connect(app.open_settings)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(settings_btn)

        layout = QVBoxLayout()
        layout.addWidget(self.track_label)
        layout.addWidget(self.session_label)
        layout.addWidget(_hline())
        layout.addWidget(self.bpm_label)
        layout.addWidget(bpm_unit)
        layout.addWidget(self.source_label)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.beats)
        layout.addLayout(row1)
        layout.addLayout(row2)
        layout.addWidget(_hline())
        layout.addLayout(grid)
        layout.addLayout(bottom)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        QShortcut(QKeySequence("T"), self, activated=app.ctrl.tap)
        QShortcut(QKeySequence("Space"), self, activated=self.run_button.toggle)

    # ------------------------------------------------------------ callbacks
    def _on_run_toggled(self, checked: bool) -> None:
        self.run_button.setText("Metrónomo activo" if checked else "Metrónomo apagado")
        self.app.ctrl.set_enabled(checked)

    def _on_offset(self, value: int, notify: bool = True) -> None:
        self.offset_label.setText(f"{value:+d} ms")
        if notify:
            self.app.set_offset_ms(value)

    # ------------------------------------------------------------- vistas
    def update_view(self, v: ControllerView) -> None:
        np = v.now_playing
        if np is not None and np.title:
            self.track_label.setText(f"{np.title} — {np.artist}" if np.artist else np.title)
            self.session_label.setText(f"{np.app or 'App desconocida'} · {_STATUS_TEXT[np.status]}")
        else:
            self.track_label.setText("Sin sesión de medios")
            self.session_label.setText("Siguiendo sólo el audio" + (" (silencio)" if v.silent else ""))

        if v.bpm is None:
            self.bpm_label.setText("--")
        else:
            self.bpm_label.setText(f"{v.bpm:.0f}" if abs(v.bpm - round(v.bpm)) < 0.05 else f"{v.bpm:.1f}")
        self.bpm_label.setStyleSheet("" if v.running else "color: gray;")

        source = v.source if v.bpm is not None else ("Buscando BPM…" if v.metadata_pending else "Esperando música…")
        if v.bpm is not None and v.multiplier != 1.0:
            source += f" · ×{v.multiplier:g}" if v.multiplier > 1 else f" · ÷{1 / v.multiplier:g}"
        if v.bpm is not None and v.phase_locked:
            source += " · sincronizado"
        self.source_label.setText(source)

        parts = []
        if v.metadata_pending:
            parts.append("metadatos: buscando…")
        elif v.metadata is not None:
            parts.append(f"{v.metadata.source}: {v.metadata.bpm:.1f}")
        elif v.learned_bpm is not None:
            parts.append(f"{SOURCE_LEARNED}: {v.learned_bpm:.1f}")
        elif np is not None and np.title:
            parts.append("sin BPM en la base de datos")
        if v.learn_samples:
            parts.append(f"aprendiendo del audio {min(v.learn_samples, v.learn_needed)}/{v.learn_needed}")
        if v.analysis_bpm is not None:
            parts.append(f"análisis: {v.analysis_bpm:.1f} ({v.analysis_confidence:.0%})")
        self.detail_label.setText("  ·  ".join(parts))

        self.clear_manual_btn.setEnabled(self.app.ctrl.manual_bpm is not None)
        has_song = np is not None and bool(np.title.strip())
        self.save_bpm_btn.setEnabled(has_song and v.bpm is not None)
        saved = v.learned_bpm is not None or (v.metadata is not None and v.metadata.source in (SOURCE_USER, SOURCE_LEARNED))
        self.forget_bpm_btn.setEnabled(has_song and saved)
        if not self.manual_spin.hasFocus() and v.bpm is not None:
            self.manual_spin.blockSignals(True)
            self.manual_spin.setValue(v.bpm)
            self.manual_spin.blockSignals(False)
        if self.auto_check.isChecked() != v.auto_follow:
            self.auto_check.blockSignals(True)
            self.auto_check.setChecked(v.auto_follow)
            self.auto_check.blockSignals(False)
        self.beats.set_beats_per_bar(v.beats_per_bar)

    def on_beat(self, beat: BeatEvent, delay_ms: float) -> None:
        QTimer.singleShot(int(max(0.0, delay_ms)), lambda: self.beats.flash(beat.position_in_bar, beat.accent))

    def show_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 15000)

    def closeEvent(self, event) -> None:  # noqa: N802 - API de Qt
        self.app.save_settings()
        super().closeEvent(event)
