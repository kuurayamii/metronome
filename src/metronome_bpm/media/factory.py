from __future__ import annotations

import logging
import sys

from metronome_bpm.media.base import MediaSessionProvider, NullProvider

log = logging.getLogger(__name__)


def create_provider() -> MediaSessionProvider:
    """Proveedor de sesión de medios para el SO actual (o uno nulo si no está disponible)."""
    try:
        if sys.platform == "win32":
            from metronome_bpm.media.windows_smtc import SmtcProvider

            return SmtcProvider()
        if sys.platform.startswith("linux"):
            from metronome_bpm.media.linux_mpris import MprisProvider

            return MprisProvider()
    except ImportError as exc:
        log.warning("Sesión de medios no disponible: %s", exc)
        return NullProvider(str(exc))
    return NullProvider(f"plataforma no soportada: {sys.platform}")
