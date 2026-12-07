"""Cadena de búsqueda de BPM: caché → Deezer → GetSongBPM (si hay clave)."""

from __future__ import annotations

import logging

import httpx

from metronome_bpm import APP_NAME, __version__
from metronome_bpm.lookup.base import BpmProvider, LookupResult
from metronome_bpm.lookup.cache import BpmCache, cache_key
from metronome_bpm.lookup.deezer import DeezerClient
from metronome_bpm.lookup.getsongbpm import GetSongBpmClient
from metronome_bpm.lookup.normalize import candidates

log = logging.getLogger(__name__)


class BpmLookupService:
    def __init__(
        self,
        cache: BpmCache | None = None,
        getsongbpm_key: str = "",
        providers: list[BpmProvider] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.cache = cache or BpmCache()
        self._client = client or httpx.AsyncClient(timeout=8.0, headers={"User-Agent": f"{APP_NAME}/{__version__}"})
        if providers is None:
            providers = [DeezerClient(self._client)]
            if getsongbpm_key:
                providers.append(GetSongBpmClient(self._client, getsongbpm_key))
        self.providers = providers

    async def lookup(self, artist: str, title: str) -> LookupResult | None:
        key = cache_key(artist, title)
        found, cached = self.cache.get(key)
        if found:
            return cached

        had_error = False
        for a, t in candidates(artist, title):
            for provider in self.providers:
                try:
                    result = await provider.find_bpm(a, t)
                except (httpx.HTTPError, ValueError) as exc:
                    had_error = True
                    log.warning("%s falló buscando %r - %r: %s", provider.name, a, t, exc)
                    continue
                if result is not None:
                    self.cache.put(key, result)
                    return result
        # Sólo se recuerda el "no encontrado" si todas las consultas respondieron.
        if not had_error:
            self.cache.put(key, None)
        return None

    async def aclose(self) -> None:
        await self._client.aclose()
