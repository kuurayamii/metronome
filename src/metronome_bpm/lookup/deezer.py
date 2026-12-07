"""BPM desde la API pública de Deezer (sin clave). El campo ``bpm`` puede venir a 0."""

from __future__ import annotations

import logging

import httpx

from metronome_bpm.lookup.base import LookupResult, match_score

log = logging.getLogger(__name__)

DEEZER_API = "https://api.deezer.com"
MIN_SCORE = 0.6


class DeezerClient:
    name = "Deezer"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _get(self, path: str, **params) -> dict:
        r = await self.client.get(f"{DEEZER_API}{path}", params=params or None)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and "error" in data:
            # Deezer devuelve errores (cuota, etc.) con HTTP 200.
            raise httpx.HTTPError(f"Deezer: {data['error']}")
        return data

    async def find_bpm(self, artist: str, title: str) -> LookupResult | None:
        queries = [f'artist:"{artist}" track:"{title}"' if artist else f'track:"{title}"']
        queries.append(f"{artist} {title}".strip())
        tried: set[int] = set()
        for q in queries:
            data = await self._get("/search", q=q, limit=10)
            hits = []
            for item in data.get("data") or []:
                score = match_score(artist, title, (item.get("artist") or {}).get("name", ""), item.get("title", ""))
                if score >= MIN_SCORE and item.get("id") not in tried:
                    hits.append((score, item))
            hits.sort(key=lambda h: h[0], reverse=True)
            for _, item in hits[:3]:
                tried.add(item["id"])
                track = await self._get(f"/track/{item['id']}")
                bpm = float(track.get("bpm") or 0)
                if bpm > 0:
                    return LookupResult(bpm, self.name, (track.get("artist") or {}).get("name", ""), track.get("title", ""))
        return None
