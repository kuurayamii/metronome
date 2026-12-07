from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Protocol

from metronome_bpm.lookup.normalize import clean_artist, clean_title, simplify


@dataclass(frozen=True)
class LookupResult:
    bpm: float
    source: str
    artist: str = ""
    title: str = ""


class BpmProvider(Protocol):
    name: str

    async def find_bpm(self, artist: str, title: str) -> LookupResult | None: ...


def match_score(want_artist: str, want_title: str, got_artist: str, got_title: str) -> float:
    """Similitud 0..1 entre lo buscado y un resultado de la API."""
    t = SequenceMatcher(None, simplify(want_title), simplify(clean_title(got_title))).ratio()
    if not want_artist:
        return t
    a = SequenceMatcher(None, simplify(want_artist), simplify(clean_artist(got_artist))).ratio()
    return 0.6 * t + 0.4 * a
