import pytest

from metronome_bpm.analysis.analyzer import AnalysisResult
from metronome_bpm.control.controller import SOURCE_ANALYSIS, SOURCE_MANUAL, SOURCE_TAP, TempoController
from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.media.base import NowPlaying, PlaybackStatus


class FakeTime:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def song(title="Song", artist="Artist", status=PlaybackStatus.PLAYING):
    return NowPlaying(title=title, artist=artist, app="Spotify", status=status)


def analysis(bpm, t=100.0, beat=None, strength=2.0, conf=0.6, silent=False):
    return AnalysisResult(t, 0.1, silent, bpm, conf if bpm else 0.0, beat, strength if beat is not None else 0.0)


@pytest.fixture
def ctl():
    return TempoController(now=FakeTime())


def test_metadata_sets_bpm_and_runs_when_playing(ctl):
    assert ctl.on_media(song()) is True
    assert ctl.bpm is None and not ctl.running
    ctl.on_metadata(("artist", "song"), LookupResult(128.0, "Deezer"))
    assert ctl.bpm == 128.0
    assert ctl.view().source == "Deezer"
    assert ctl.running


def test_pause_stops_metronome(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(128.0, "Deezer"))
    assert ctl.on_media(song(status=PlaybackStatus.PAUSED)) is False  # misma canción
    assert not ctl.running
    assert ctl.bpm == 128.0


def test_stale_metadata_is_ignored(ctl):
    ctl.on_media(song("A"))
    ctl.on_media(song("B"))
    ctl.on_metadata(("artist", "a"), LookupResult(90.0, "Deezer"))
    assert ctl.bpm is None


def test_analysis_used_when_no_metadata(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), None)
    for b in (121.0, 120.4, 120.6):
        ctl.on_analysis(analysis(b))
    assert ctl.bpm == pytest.approx(120.6, abs=0.5)
    assert ctl.view().source == SOURCE_ANALYSIS


def test_analysis_octave_errors_are_folded(ctl):
    ctl.on_media(None)
    for b in (140.0, 70.1, 140.2, 69.9):
        ctl.on_analysis(analysis(b))
    assert ctl.bpm is not None
    assert ctl.bpm == pytest.approx(140, abs=1) or ctl.bpm == pytest.approx(70, abs=1)


def test_metadata_wins_over_octave_equivalent_analysis(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(140.0, "Deezer"))
    for _ in range(10):
        ctl.on_analysis(analysis(70.0))
    assert ctl.bpm == 140.0


def test_persistently_contradicting_analysis_overrides_metadata(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(100.0, "Deezer"))
    for _ in range(8):
        ctl.on_analysis(analysis(127.0))
    assert ctl.bpm == pytest.approx(127.0)
    assert ctl.view().source == SOURCE_ANALYSIS


def test_without_session_silence_stops(ctl):
    ctl.on_media(None)
    for b in (120.0, 120.0, 120.0):
        ctl.on_analysis(analysis(b))
    assert ctl.running
    ctl.on_analysis(analysis(None, silent=True))
    assert not ctl.running


def test_phase_snaps_then_corrects_gently():
    clock_time = FakeTime(100.0)
    ctl = TempoController(now=clock_time)
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(120.0, "Deezer"))
    ctl.on_analysis(analysis(120.0, beat=100.13))
    assert ctl.phase_locked
    assert ctl.clock.phase_error(100.13) == pytest.approx(0.0, abs=1e-9)
    # Una corrección posterior de 40 ms sólo se aplica parcialmente.
    ctl.on_analysis(analysis(120.0, beat=100.17 + 0.5 * 4))
    err = ctl.clock.phase_error(100.17 + 0.5 * 4)
    assert 0.0 < err < 0.04


def test_weak_phase_is_ignored(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(120.0, "Deezer"))
    ctl.on_analysis(analysis(120.0, beat=100.13, strength=1.1))
    assert not ctl.phase_locked


def test_manual_bpm_overrides_and_runs_without_music(ctl):
    ctl.set_manual_bpm(90.0)
    assert ctl.bpm == 90.0 and ctl.running
    assert ctl.view().source == SOURCE_MANUAL
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(128.0, "Deezer"))
    assert ctl.bpm == 90.0  # el manual escrito por el usuario se mantiene
    ctl.clear_manual()
    assert ctl.bpm == 128.0


def test_tap_tempo():
    t = FakeTime(10.0)
    ctl = TempoController(now=t)
    for i in range(4):
        t.t = 10.0 + i * 0.6
        ctl.tap()
    assert ctl.bpm == pytest.approx(100.0)
    assert ctl.view().source == SOURCE_TAP
    assert ctl.clock.phase_error(t.t) == pytest.approx(0.0, abs=1e-9)
    # Cambiar de canción descarta el tap tempo.
    ctl.on_media(song())
    assert ctl.manual_bpm is None


def test_double_and_half(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(80.0, "Deezer"))
    ctl.double()
    assert ctl.bpm == 160.0
    ctl.half()
    ctl.half()
    assert ctl.bpm == 40.0
    ctl.on_media(song("Other"))
    ctl.on_metadata(("artist", "other"), LookupResult(100.0, "Deezer"))
    assert ctl.bpm == 100.0  # el multiplicador se reinicia con cada canción


def test_auto_follow_off_holds_bpm(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), LookupResult(128.0, "Deezer"))
    ctl.set_auto_follow(False)
    ctl.on_media(song("Other"))
    ctl.on_metadata(("artist", "other"), LookupResult(90.0, "Deezer"))
    assert ctl.bpm == 128.0
    ctl.set_auto_follow(True)
    assert ctl.bpm == 90.0


def test_mark_downbeat_sets_next_beat_as_one():
    t = FakeTime(100.0)
    ctl = TempoController(now=t)
    ctl.set_manual_bpm(120.0)
    t.t = 100.26
    ctl.mark_downbeat()
    state = ctl.clock_state()
    n, when = ctl.clock.next_beat_after(100.26)
    assert state.is_accent(n)
    assert not state.is_accent(n + 1)


def test_listener_receives_views(ctl):
    views = []
    ctl.add_listener(views.append)
    ctl.set_manual_bpm(100.0)
    assert views[-1].bpm == 100.0


def test_double_works_when_following_analysis(ctl):
    ctl.on_media(song())
    ctl.on_metadata(("artist", "song"), None)
    for b in (60.0, 60.1, 59.9, 60.0):
        ctl.on_analysis(analysis(b))
    assert ctl.bpm == pytest.approx(60.0, abs=0.2)
    ctl.double()
    assert ctl.bpm == pytest.approx(120.0, abs=0.4)
    ctl.on_analysis(analysis(60.0))
    assert ctl.bpm == pytest.approx(120.0, abs=0.4)  # se mantiene con nuevas estimaciones
