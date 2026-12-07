"""Modelo común de "qué está sonando" para todas las plataformas."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum


class PlaybackStatus(Enum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class NowPlaying:
    title: str
    artist: str
    album: str = ""
    app: str = ""
    status: PlaybackStatus = PlaybackStatus.UNKNOWN
    #: Posición en segundos, si la app la publica.
    position: float | None = None

    @property
    def track_key(self) -> tuple[str, str]:
        return (self.artist.strip().lower(), self.title.strip().lower())

    @property
    def is_playing(self) -> bool:
        return self.status is PlaybackStatus.PLAYING


def pick_session(sessions: list[NowPlaying]) -> NowPlaying | None:
    """Elige la sesión relevante: la primera que esté reproduciendo, o la primera con título."""
    with_title = [s for s in sessions if s.title.strip()]
    for s in with_title:
        if s.is_playing:
            return s
    return with_title[0] if with_title else None


def pretty_app_name(app_id: str) -> str:
    """'Spotify.exe' → 'Spotify', 'Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic' → 'ZuneMusic'."""
    name = app_id.split("!")[-1]
    name = re.sub(r"\.exe$", "", name, flags=re.IGNORECASE)
    name = name.split(".")[-1] if "." in name else name
    name = name.split("_")[0]
    return name[:1].upper() + name[1:] if name else app_id


class MediaSessionProvider(ABC):
    """Fuente de información de reproducción del sistema operativo."""

    name = "base"

    async def start(self) -> None:  # noqa: B027 - opcional
        pass

    @abstractmethod
    async def get_now_playing(self) -> NowPlaying | None: ...

    async def close(self) -> None:  # noqa: B027 - opcional
        pass


class NullProvider(MediaSessionProvider):
    """Sin sesión de medios: el metrónomo dependerá sólo del análisis de audio."""

    name = "ninguno"

    def __init__(self, reason: str = "") -> None:
        self.reason = reason

    async def get_now_playing(self) -> NowPlaying | None:
        return None
