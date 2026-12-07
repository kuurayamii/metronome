"""Biblioteca local de BPM guardados por el usuario o aprendidos del audio.

Es independiente de la caché de las APIs (``cache.py``): la caché se puede
borrar sin perder lo que el usuario guardó. Las claves se calculan con el
artista y el título *limpios*, así que un BPM guardado escuchando la canción
en Spotify también se reconoce en YouTube.

Prioridad: lo guardado por el usuario nunca se sobrescribe con lo aprendido.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.normalize import candidates, simplify

SOURCE_USER = "Guardado por ti"
SOURCE_LEARNED = "Aprendido del audio"


def library_keys(artist: str, title: str) -> list[str]:
    """Claves posibles de una canción, de la más a la menos probable."""
    keys = []
    for a, t in candidates(artist, title):
        key = f"{simplify(a)}|{simplify(t)}"
        if simplify(t) and key not in keys:
            keys.append(key)
    return keys


class BpmLibrary:
    def __init__(self, path: Path | str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS saved_bpm ("
                " key TEXT PRIMARY KEY, bpm REAL NOT NULL, source TEXT NOT NULL,"
                " artist TEXT, title TEXT, ts REAL NOT NULL)"
            )

    def get(self, artist: str, title: str) -> LookupResult | None:
        for key in library_keys(artist, title):
            with self._lock:
                row = self._db.execute("SELECT bpm, source, artist, title FROM saved_bpm WHERE key = ?", (key,)).fetchone()
            if row is not None:
                return LookupResult(row[0], row[1], row[2] or "", row[3] or "")
        return None

    def save(self, artist: str, title: str, bpm: float, source: str) -> bool:
        """Guarda el BPM. Devuelve ``False`` si no se guardó (aprendido sobre uno del usuario)."""
        keys = library_keys(artist, title)
        if not keys or bpm <= 0:
            return False
        existing = self.get(artist, title)
        if source == SOURCE_LEARNED and existing is not None and existing.source == SOURCE_USER:
            return False
        a, t = candidates(artist, title)[0]
        with self._lock, self._db:
            # Quita entradas con claves alternativas para que no haya dos valores.
            self._db.executemany("DELETE FROM saved_bpm WHERE key = ?", [(k,) for k in keys])
            self._db.execute(
                "INSERT INTO saved_bpm VALUES (?, ?, ?, ?, ?, ?)",
                (keys[0], round(float(bpm), 2), source, a, t, time.time()),
            )
        return True

    def delete(self, artist: str, title: str) -> bool:
        keys = library_keys(artist, title)
        with self._lock, self._db:
            cur = self._db.executemany("DELETE FROM saved_bpm WHERE key = ?", [(k,) for k in keys])
        return cur.rowcount > 0

    def count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM saved_bpm").fetchone()[0])

    def close(self) -> None:
        self._db.close()
