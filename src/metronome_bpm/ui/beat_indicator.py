"""Fila de círculos que se iluminan con cada beat (el "1" del compás, más grande y de otro color)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

ACCENT = QColor("#ff7a45")
BEAT = QColor("#4fa3ff")
IDLE = QColor(128, 128, 128, 70)


class BeatIndicator(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.beats_per_bar = 4
        self.active: int | None = None
        self.active_accent = False
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._off = QTimer(self, singleShot=True, interval=140)
        self._off.timeout.connect(self._clear)

    def set_beats_per_bar(self, n: int) -> None:
        if n != self.beats_per_bar:
            self.beats_per_bar = n
            self.active = None
            self.update()

    def flash(self, position: int, accent: bool) -> None:
        self.active = position % max(1, self.beats_per_bar)
        self.active_accent = accent
        self._off.start()
        self.update()

    def _clear(self) -> None:
        self.active = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - API de Qt
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = max(1, self.beats_per_bar)
        h = self.height()
        slot = self.width() / n
        base = min(h * 0.62, slot * 0.6)
        for i in range(n):
            size = base if i == 0 else base * 0.78
            cx = slot * (i + 0.5)
            rect = QRectF(cx - size / 2, h / 2 - size / 2, size, size)
            if i == self.active:
                color = ACCENT if self.active_accent else BEAT
            else:
                color = IDLE
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(rect)
        p.end()
