import httpx
import pytest
import respx

from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.cache import BpmCache
from metronome_bpm.lookup.deezer import DEEZER_API, DeezerClient
from metronome_bpm.lookup.getsongbpm import GETSONGBPM_API, GetSongBpmClient
from metronome_bpm.lookup.service import BpmLookupService


def _search(*items):
    return {"data": [{"id": i, "title": t, "artist": {"name": a}} for i, a, t in items]}


@respx.mock
async def test_deezer_finds_bpm():
    respx.get(f"{DEEZER_API}/search").respond(json=_search((1, "Someone Else", "Other Song"), (2, "Daft Punk", "Get Lucky (Radio Edit)")))
    respx.get(f"{DEEZER_API}/track/2").respond(json={"id": 2, "title": "Get Lucky", "artist": {"name": "Daft Punk"}, "bpm": 116.1})
    async with httpx.AsyncClient() as c:
        res = await DeezerClient(c).find_bpm("Daft Punk", "Get Lucky")
    assert res == LookupResult(116.1, "Deezer", "Daft Punk", "Get Lucky")


@respx.mock
async def test_deezer_bpm_zero_tries_next_match():
    respx.get(f"{DEEZER_API}/search").respond(json=_search((1, "Queen", "Bohemian Rhapsody"), (2, "Queen", "Bohemian Rhapsody - Remastered 2011")))
    respx.get(f"{DEEZER_API}/track/1").respond(json={"id": 1, "title": "Bohemian Rhapsody", "artist": {"name": "Queen"}, "bpm": 0})
    respx.get(f"{DEEZER_API}/track/2").respond(json={"id": 2, "title": "Bohemian Rhapsody", "artist": {"name": "Queen"}, "bpm": 71.2})
    async with httpx.AsyncClient() as c:
        res = await DeezerClient(c).find_bpm("Queen", "Bohemian Rhapsody")
    assert res is not None and res.bpm == 71.2


@respx.mock
async def test_deezer_rejects_bad_matches():
    respx.get(f"{DEEZER_API}/search").respond(json=_search((1, "Totally Different", "Nope")))
    async with httpx.AsyncClient() as c:
        assert await DeezerClient(c).find_bpm("Queen", "Bohemian Rhapsody") is None


@respx.mock
async def test_deezer_error_payload_raises():
    respx.get(f"{DEEZER_API}/search").respond(json={"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}})
    async with httpx.AsyncClient() as c:
        with pytest.raises(httpx.HTTPError):
            await DeezerClient(c).find_bpm("Queen", "Bohemian Rhapsody")


@respx.mock
async def test_getsongbpm():
    respx.get(f"{GETSONGBPM_API}/search/").respond(
        json={"search": [{"title": "Bohemian Rhapsody", "tempo": "72", "artist": {"name": "Queen"}}]}
    )
    async with httpx.AsyncClient() as c:
        res = await GetSongBpmClient(c, "KEY").find_bpm("Queen", "Bohemian Rhapsody")
    assert res is not None and res.bpm == 72.0


@respx.mock
async def test_getsongbpm_no_result():
    respx.get(f"{GETSONGBPM_API}/search/").respond(json={"search": {"error": "no result"}})
    async with httpx.AsyncClient() as c:
        assert await GetSongBpmClient(c, "KEY").find_bpm("Queen", "X") is None


class FakeProvider:
    def __init__(self, name, answers, fail=False):
        self.name = name
        self.answers = answers
        self.fail = fail
        self.calls = []

    async def find_bpm(self, artist, title):
        self.calls.append((artist, title))
        if self.fail:
            raise httpx.ConnectError("offline")
        bpm = self.answers.get((artist, title))
        return LookupResult(bpm, self.name) if bpm else None


async def test_service_uses_candidates_fallbacks_and_cache():
    first = FakeProvider("A", {})
    second = FakeProvider("B", {("Daft Punk", "Get Lucky"): 116.0})
    svc = BpmLookupService(cache=BpmCache(), providers=[first, second])
    res = await svc.lookup("DaftPunkVEVO", "Daft Punk - Get Lucky (Official Video)")
    assert res == LookupResult(116.0, "B")
    # Segunda vez sale de la caché.
    first.calls.clear()
    assert await svc.lookup("DaftPunkVEVO", "Daft Punk - Get Lucky (Official Video)") == res
    assert first.calls == []
    await svc.aclose()


async def test_service_caches_negative_but_not_errors():
    offline = FakeProvider("A", {}, fail=True)
    svc = BpmLookupService(cache=BpmCache(), providers=[offline])
    assert await svc.lookup("X", "Y") is None
    assert svc.cache.get("x|y") == (False, None)  # error de red: no se cachea

    empty = FakeProvider("A", {})
    svc2 = BpmLookupService(cache=BpmCache(), providers=[empty])
    assert await svc2.lookup("X", "Y") is None
    assert svc2.cache.get("x|y") == (True, None)
    await svc.aclose()
    await svc2.aclose()
