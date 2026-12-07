"""Sesión de medios de Linux (MPRIS sobre D-Bus).

Spotify, Firefox/Chromium (YouTube, etc.), VLC, Rhythmbox, Elisa, mpv con
mpv-mpris… exponen un servicio ``org.mpris.MediaPlayer2.*``.
"""

from __future__ import annotations

import logging

from metronome_bpm.media.base import MediaSessionProvider, NowPlaying, PlaybackStatus, pick_session

log = logging.getLogger(__name__)

_PREFIX = "org.mpris.MediaPlayer2."
_PATH = "/org/mpris/MediaPlayer2"
_STATUS = {
    "Playing": PlaybackStatus.PLAYING,
    "Paused": PlaybackStatus.PAUSED,
    "Stopped": PlaybackStatus.STOPPED,
}


def _unwrap(v):
    return getattr(v, "value", v)


def parse_mpris(bus_name: str, props: dict) -> NowPlaying:
    """Convierte las propiedades de ``org.mpris.MediaPlayer2.Player`` en ``NowPlaying``."""
    md = {k: _unwrap(v) for k, v in (_unwrap(props.get("Metadata")) or {}).items()}
    artist = md.get("xesam:artist") or md.get("xesam:albumArtist") or ""
    if isinstance(artist, (list, tuple)):
        artist = ", ".join(str(a) for a in artist)
    position = _unwrap(props.get("Position"))
    app = bus_name.removeprefix(_PREFIX).split(".")[0]
    return NowPlaying(
        title=str(md.get("xesam:title") or ""),
        artist=str(artist),
        album=str(md.get("xesam:album") or ""),
        app=app[:1].upper() + app[1:],
        status=_STATUS.get(str(_unwrap(props.get("PlaybackStatus"))), PlaybackStatus.UNKNOWN),
        position=position / 1e6 if isinstance(position, (int, float)) else None,
    )


class MprisProvider(MediaSessionProvider):
    name = "MPRIS"

    def __init__(self) -> None:
        self._bus = None

    async def start(self) -> None:
        from dbus_fast.aio import MessageBus

        self._bus = await MessageBus().connect()

    async def _call(self, **kwargs):
        from dbus_fast import Message, MessageType

        reply = await self._bus.call(Message(**kwargs))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(f"{reply.error_name}: {reply.body}")
        return reply.body

    async def get_now_playing(self) -> NowPlaying | None:
        if self._bus is None or not self._bus.connected:
            await self.start()
        (names,) = await self._call(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="ListNames",
        )
        items: list[NowPlaying] = []
        for name in sorted(n for n in names if n.startswith(_PREFIX)):
            try:
                (props,) = await self._call(
                    destination=name,
                    path=_PATH,
                    interface="org.freedesktop.DBus.Properties",
                    member="GetAll",
                    signature="s",
                    body=["org.mpris.MediaPlayer2.Player"],
                )
                items.append(parse_mpris(name, props))
            except Exception:
                log.debug("Reproductor MPRIS ilegible: %s", name, exc_info=True)
        return pick_session(items)

    async def close(self) -> None:
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
