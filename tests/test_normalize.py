import pytest

from metronome_bpm.lookup.normalize import candidates, clean_artist, clean_title, simplify


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Bohemian Rhapsody - Remastered 2011", "Bohemian Rhapsody"),
        ("Bohemian Rhapsody - 2011 Remaster", "Bohemian Rhapsody"),
        ("Get Lucky (Official Audio) ft. Pharrell Williams, Nile Rodgers", "Get Lucky"),
        ("Despacito (feat. Daddy Yankee)", "Despacito"),
        ("Hotel California - Live", "Hotel California"),
        ("Hotel California - Live at the Forum", "Hotel California"),
        ("Smells Like Teen Spirit [Official Music Video]", "Smells Like Teen Spirit"),
        ("Lose Yourself (Letra)", "Lose Yourself"),
        ("(Don't Fear) The Reaper", "(Don't Fear) The Reaper"),
        ("Video Killed the Radio Star", "Video Killed the Radio Star"),
        ("Live and Let Die - Remastered", "Live and Let Die"),
        ("Blinding Lights - Radio Edit", "Blinding Lights"),
        ("Clocks  (2008 Remaster)", "Clocks"),
    ],
)
def test_clean_title(raw, expected):
    assert clean_title(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Queen - Topic", "Queen"),
        ("DaftPunkVEVO", "DaftPunk"),
        ("Luis Fonsi, Daddy Yankee", "Luis Fonsi"),
        ("Simon & Garfunkel", "Simon"),
        ("Bad Bunny", "Bad Bunny"),
    ],
)
def test_clean_artist(raw, expected):
    assert clean_artist(raw) == expected


def test_candidates_spotify_keeps_artist_first():
    assert candidates("Queen", "Bohemian Rhapsody - Remastered 2011")[0] == ("Queen", "Bohemian Rhapsody")


def test_candidates_youtube_splits_title():
    c = candidates("DaftPunkVEVO", "Daft Punk - Get Lucky (Official Audio) ft. Pharrell Williams")
    assert c[0] == ("Daft Punk", "Get Lucky")


def test_candidates_youtube_without_artist():
    c = candidates("", "The Buggles - Video Killed The Radio Star (Official Music Video)")
    assert c[0] == ("The Buggles", "Video Killed The Radio Star")


def test_candidates_title_with_dash_but_real_artist():
    # Artista real distinto del lado izquierdo: primero se prueba tal cual.
    c = candidates("Muse", "Exogenesis: Symphony Part 1 - Overture")
    assert c[0] == ("Muse", "Exogenesis: Symphony Part 1 - Overture")
    assert ("Exogenesis: Symphony Part 1", "Overture") in c


def test_simplify():
    assert simplify("Canción Número  Uno!") == "cancion numero uno"
