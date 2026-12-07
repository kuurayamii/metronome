"""Limpieza de títulos y artistas para buscarlos en bases de datos de BPM.

Las sesiones de medios devuelven cosas como:
- Spotify:  artista "Queen",  título "Bohemian Rhapsody - Remastered 2011"
- YouTube:  artista "DaftPunkVEVO", título "Daft Punk - Get Lucky (Official Audio) ft. Pharrell Williams"
"""

from __future__ import annotations

import re
import unicodedata

_NOISE = (
    r"official|oficial|video|vídeo|audio|lyrics?|letra|visuali[sz]er|remaster(?:ed)?|"
    r"hd|hq|4k|m/?v|live|en vivo|en directo|directo|feat\.?|ft\.?|featuring|prod\.?|"
    r"explicit|clean|radio edit|edit|version|versión|mono|stereo|mix|remix|single|"
    r"deluxe|bonus|anniversary|\d{4}"
)
_NOISE_RE = re.compile(rf"\b(?:{_NOISE})\b", re.IGNORECASE)
# Sufijos tras " - " que describen la versión, no el título. Es estricto a
# propósito: "Video Killed the Radio Star" o "Live and Let Die" son títulos.
_SUFFIX_RE = re.compile(
    r"^(?:\d{4}\s+)?(?:"
    r"remaster(?:ed)?(?:\s+(?:version|\d{4}))*|"
    r"live(?:\s+(?:at|in|from|on|version|recording)\b.*)?|"
    r"en vivo.*|en directo.*|ao vivo.*|"
    r"(?:radio|single|album|extended|clean|explicit)\s+(?:edit|version|mix)|"
    r".*\bversion|.*\bversión|mono|stereo|acoustic|ac[úu]stico|bonus track|demo|"
    r"from\s+.*|del?\s+.*\bsoundtrack.*"
    r")$",
    re.IGNORECASE,
)
_BRACKETS_RE = re.compile(r"\s*[\(\[\{【]([^\)\]\}】]*)[\)\]\}】]")
_DASH_SPLIT_RE = re.compile(r"\s+[-–—|]\s+")
_FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_SPACES_RE = re.compile(r"\s+")


def _squash(s: str) -> str:
    return _SPACES_RE.sub(" ", s).strip(" -–—|·:")


def clean_title(title: str) -> str:
    """Quita etiquetas como "(Official Video)", "- Remastered 2011", "feat. X"."""
    t = title.strip()
    # Paréntesis/corchetes con ruido; los demás ("(Don't Fear) The Reaper") se quedan.
    t = _BRACKETS_RE.sub(lambda m: "" if _NOISE_RE.search(m.group(1)) else m.group(0), t)
    # Sufijos tras guion con ruido: "Song - Remastered 2011", "Song - Live at Wembley".
    parts = _DASH_SPLIT_RE.split(t)
    while len(parts) > 1 and _SUFFIX_RE.match(parts[-1].strip()):
        parts.pop()
    t = " - ".join(parts)
    t = _FEAT_RE.sub("", t)
    return _squash(t)


def clean_artist(artist: str) -> str:
    """'DaftPunkVEVO' → 'DaftPunk', 'Queen - Topic' → 'Queen', 'A, B & C' → 'A'."""
    a = artist.strip()
    a = re.sub(r"\s*-\s*Topic$", "", a, flags=re.IGNORECASE)
    a = re.sub(r"\s*(?:VEVO|Official|Oficial)$", "", a, flags=re.IGNORECASE)
    a = re.split(r"\s*(?:,|&|;|/|\bx\b|\bfeat\.?|\bft\.?)\s*", a, maxsplit=1, flags=re.IGNORECASE)[0]
    return _squash(a)


def _looks_like_channel(artist: str) -> bool:
    return bool(re.search(r"(VEVO|\s-\sTopic|Records|Music|TV|Official)$", artist.strip(), re.IGNORECASE))


def candidates(artist: str, title: str) -> list[tuple[str, str]]:
    """Pares (artista, título) a buscar, del más al menos probable."""
    a = clean_artist(artist)
    t = clean_title(title)
    result: list[tuple[str, str]] = []

    parts = _DASH_SPLIT_RE.split(t, maxsplit=1)
    split_pair = None
    if len(parts) == 2 and parts[0] and parts[1]:
        split_pair = (clean_artist(parts[0]), clean_title(parts[1]))

    if split_pair:
        left = split_pair[0].lower()
        prefer_split = not a or _looks_like_channel(artist) or left in a.lower() or a.lower() in left
        if prefer_split:
            result.append(split_pair)
    result.append((a, t))
    if split_pair and split_pair not in result:
        result.append(split_pair)

    seen, unique = set(), []
    for pair in result:
        key = (pair[0].lower(), pair[1].lower())
        if pair[1] and key not in seen:
            seen.add(key)
            unique.append(pair)
    return unique


def simplify(s: str) -> str:
    """Forma comparable: minúsculas, sin acentos ni puntuación."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    return _squash(s)
