"""BPM desde GetSongBPM (requiere API key gratuita: https://getsongbpm.com/api)."""

from __future__ import annotations

import httpx

from metronome_bpm.lookup.base import LookupResult, match_score

GETSONGBPM_API = "https://api.getsong.co"
MIN_SCORE = 0.6


class GetSongBpmClient:
    name = "GetSongBPM"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self.client = client
        self.api_key = api_key

    async def find_bpm(self, artist: str, title: str) -> LookupResult | None:
        lookup = f"song:{title} artist:{artist}" if artist else title
        r = await self.client.get(
            f"{GETSONGBPM_API}/search/",
            params={"api_key": self.api_key, "type": "both" if artist else "song", "lookup": lookup},
        )
        r.raise_for_status()
        results = r.json().get("search")
        if not isinstance(results, list):  # {"search": {"error": "no result"}}
            return None
        best = None
        for item in results:
            got_artist = (item.get("artist") or {}).get("name", "")
            score = match_score(artist, title, got_artist, item.get("title", ""))
            try:
                bpm = float(item.get("tempo") or 0)
            except ValueError:
                continue
            if score >= MIN_SCORE and bpm > 0 and (best is None or score > best[0]):
                best = (score, LookupResult(bpm, self.name, got_artist, item.get("title", "")))
        return best[1] if best else None
