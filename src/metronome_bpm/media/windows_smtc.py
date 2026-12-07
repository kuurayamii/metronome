"""Sesión de medios de Windows (System Media Transport Controls).

Cualquier app que muestre sus controles en el panel de volumen de Windows
(Spotify, navegadores con YouTube/SoundCloud, Apple Music, VLC, foobar2000 con
plugin, etc.) publica aquí título, artista y estado.
"""

from __future__ import annotations

import logging

from metronome_bpm.media.base import (
    MediaSessionProvider,
    NowPlaying,
    PlaybackStatus,
    pick_session,
    pretty_app_name,
)

log = logging.getLogger(__name__)

# GlobalSystemMediaTransportControlsSessionPlaybackStatus
_STATUS = {
    0: PlaybackStatus.STOPPED,  # Closed
    1: PlaybackStatus.STOPPED,  # Opened
    2: PlaybackStatus.PAUSED,  # Changing
    3: PlaybackStatus.STOPPED,  # Stopped
    4: PlaybackStatus.PLAYING,  # Playing
    5: PlaybackStatus.PAUSED,  # Paused
}


def _seconds(value) -> float | None:
    if value is None:
        return None
    if hasattr(value, "total_seconds"):
        return float(value.total_seconds())
    duration = getattr(value, "duration", None)  # TimeSpan antiguo: unidades de 100 ns
    return duration / 1e7 if duration is not None else None


class SmtcProvider(MediaSessionProvider):
    name = "Windows SMTC"

    def __init__(self) -> None:
        self._manager = None

    async def start(self) -> None:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as SessionManager,
        )

        try:  # registra la proyección de colecciones (IVectorView)
            import winrt.windows.foundation.collections  # noqa: F401
        except ImportError:
            pass
        self._manager = await SessionManager.request_async()

    async def get_now_playing(self) -> NowPlaying | None:
        if self._manager is None:
            await self.start()
        items: list[NowPlaying] = []
        for session in list(self._manager.get_sessions()):
            try:
                props = await session.try_get_media_properties_async()
                info = session.get_playback_info()
                status = _STATUS.get(int(info.playback_status), PlaybackStatus.UNKNOWN) if info else PlaybackStatus.UNKNOWN
                timeline = session.get_timeline_properties()
                items.append(
                    NowPlaying(
                        title=props.title or "",
                        artist=props.artist or props.album_artist or "",
                        album=props.album_title or "",
                        app=pretty_app_name(session.source_app_user_model_id or ""),
                        status=status,
                        position=_seconds(timeline.position) if timeline else None,
                    )
                )
            except Exception:  # una sesión rota no debe tumbar las demás
                log.debug("Sesión SMTC ilegible", exc_info=True)
        return pick_session(items)
