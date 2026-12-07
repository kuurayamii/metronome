from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.cache import BpmCache
from metronome_bpm.lookup.library import SOURCE_LEARNED, SOURCE_USER, BpmLibrary
from metronome_bpm.lookup.service import BpmLookupService


def test_saved_in_spotify_is_found_from_youtube():
    lib = BpmLibrary()
    assert lib.save("Queen", "Bohemian Rhapsody - Remastered 2011", 72.0, SOURCE_USER)
    hit = lib.get("Queen Official", "Queen - Bohemian Rhapsody (Official Video)")
    assert hit == LookupResult(72.0, SOURCE_USER, "Queen", "Bohemian Rhapsody")


def test_matching_ignores_case_and_accents():
    lib = BpmLibrary()
    lib.save("Rosalía", "Despechá", 130.0, SOURCE_LEARNED)
    assert lib.get("ROSALIA", "despecha (Official Video)").bpm == 130.0


def test_learned_never_overwrites_user():
    lib = BpmLibrary()
    lib.save("A", "Song", 100.0, SOURCE_USER)
    assert lib.save("A", "Song", 50.0, SOURCE_LEARNED) is False
    assert lib.get("A", "Song").bpm == 100.0


def test_user_overwrites_learned_and_learned_updates_learned():
    lib = BpmLibrary()
    lib.save("A", "Song", 50.0, SOURCE_LEARNED)
    lib.save("A", "Song", 51.0, SOURCE_LEARNED)
    assert lib.get("A", "Song") == LookupResult(51.0, SOURCE_LEARNED, "A", "Song")
    lib.save("A", "Song", 100.0, SOURCE_USER)
    assert lib.get("A", "Song").source == SOURCE_USER
    assert lib.count() == 1


def test_delete_and_invalid_input():
    lib = BpmLibrary()
    lib.save("A", "Song", 100.0, SOURCE_USER)
    assert lib.delete("A", "Song (Official Video)")
    assert lib.get("A", "Song") is None
    assert not lib.delete("A", "Song")
    assert not lib.save("A", "", 100.0, SOURCE_USER)
    assert not lib.save("A", "Song", 0.0, SOURCE_USER)


def test_persists_on_disk(tmp_path):
    path = tmp_path / "lib.sqlite3"
    lib = BpmLibrary(path)
    lib.save("A", "Song", 123.4, SOURCE_USER)
    lib.close()
    assert BpmLibrary(path).get("A", "Song").bpm == 123.4


class CountingProvider:
    name = "API"

    def __init__(self):
        self.calls = 0

    async def find_bpm(self, artist, title):
        self.calls += 1
        return LookupResult(999.0, self.name)


async def test_service_prefers_library_over_apis():
    lib = BpmLibrary()
    lib.save("A", "Song", 100.0, SOURCE_USER)
    api = CountingProvider()
    svc = BpmLookupService(cache=BpmCache(), providers=[api], library=lib)
    assert await svc.lookup("A", "Song") == LookupResult(100.0, SOURCE_USER, "A", "Song")
    assert api.calls == 0
    assert (await svc.lookup("B", "Other")).bpm == 999.0
    await svc.aclose()
