"""Diálogo de ajustes: dispositivos de audio y clave de GetSongBPM."""

from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from metronome_bpm.config import Settings

log = logging.getLogger(__name__)

DEFAULT_LABEL = "(Predeterminado del sistema)"


def _safe(fn) -> list[str]:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - el backend de audio puede no estar disponible
        log.exception("No se pudieron listar dispositivos")
        return []


def _loopback_names() -> list[str]:
    from metronome_bpm.audio.capture import list_loopback_devices

    return list_loopback_devices()


def _output_labels() -> list[str]:
    from metronome_bpm.audio.click import list_output_devices

    return [d.label for d in list_output_devices()]


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ajustes")
        self.setMinimumWidth(520)

        self.loopback = self._combo(_safe(_loopback_names), settings.loopback_device)
        self.output = self._combo(_safe(_output_labels), settings.output_device)
        self.api_key = QLineEdit(settings.getsongbpm_api_key)
        self.api_key.setPlaceholderText("Opcional")
        self.api_key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)

        form = QFormLayout()
        form.addRow("Audio a analizar (loopback):", self.loopback)
        form.addRow("Salida del clic:", self.output)
        form.addRow("API key de GetSongBPM:", self.api_key)

        hint = QLabel(
            "Consejo: si envías el clic a otro dispositivo (p. ej. auriculares) distinto del que "
            "se analiza, el análisis no lo oirá en absoluto. Con el mismo dispositivo también "
            "funciona: el clic usa una banda de frecuencias que el análisis ignora.\n"
            "La API key de GetSongBPM se obtiene gratis en getsongbpm.com/api y amplía la "
            "búsqueda cuando Deezer no tiene el BPM."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    @staticmethod
    def _combo(items: list[str], current: str) -> QComboBox:
        combo = QComboBox()
        combo.addItem(DEFAULT_LABEL, "")
        for item in items:
            combo.addItem(item, item)
        if current and current not in items:
            combo.addItem(f"{current} (no conectado)", current)
        idx = combo.findData(current)
        combo.setCurrentIndex(max(0, idx))
        return combo

    def apply_to(self, settings: Settings) -> None:
        settings.loopback_device = self.loopback.currentData() or ""
        settings.output_device = self.output.currentData() or ""
        settings.getsongbpm_api_key = self.api_key.text().strip()
