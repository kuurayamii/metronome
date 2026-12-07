"""Caché SQLite de BPM por (artista, título), incluidos los "no encontrado"."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from metronome_bpm.lookup.base import LookupResult

NEGATIVE_TTL_S = 3 * 24 * 3600


def cache_key(artist: str, title: str) -> str:
    return f"{artist.strip().lower()}|{title.strip().lower()}"


class BpmCache:
    def __init__(self, path: Path | str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS bpm_cache ("
                " key TEXT PRIMARY KEY, bpm REAL, source TEXT, artist TEXT, title TEXT, ts REAL NOT NULL)"
            )

    def get(self, key: str) -> tuple[bool, LookupResult | None]:
        """``(encontrado_en_caché, resultado)``. Un resultado ``None`` en caché = "no hay BPM"."""
        with self._lock:
            row = self._db.execute("SELECT bpm, source, artist, title, ts FROM bpm_cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            return False, None
        bpm, source, artist, title, ts = row
        if bpm is None:
            if time.time() - ts > NEGATIVE_TTL_S:
                return False, None
            return True, None
        return True, LookupResult(bpm, source, artist or "", title or "")

    def put(self, key: str, result: LookupResult | None) -> None:
        values = (key, None, None, None, None, time.time())
        if result is not None:
            values = (key, result.bpm, result.source, result.artist, result.title, time.time())
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO bpm_cache VALUES (?, ?, ?, ?, ?, ?)", values)

    def close(self) -> None:
        self._db.close()
