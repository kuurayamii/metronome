import pytest

from metronome_bpm.analysis.analyzer import AnalysisResult
from metronome_bpm.control.controller import LEARN_MIN_SAMPLES, LearnedBpm, TempoController
from metronome_bpm.lookup.base import LookupResult
from metronome_bpm.lookup.library import SOURCE_LEARNED, SOURCE_USER
from metronome_bpm.media.base import NowPlaying, PlaybackStatus

KEY = ("artist", "song")


def song(status=PlaybackStatus.PLAYING, title="Song"):
    return NowPlaying(title=title, artist="Artist", app="Spotify", status=status)


def analysis(bpm, conf=0.6):
    return AnalysisResult(100.0, 0.1, False, bpm, conf, None, 0.0)


@pytest.fixture
def ctl():
    c = TempoController(now=lambda: 100.0)
    c.learned = []
    c.add_learn_listener(c.learned.append)
    return c


def feed(ctl, values):
    for b in values:
        ctl.on_analysis(analysis(b))


def test_learns_when_apis_have_no_bpm(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [123.4, 123.6, 123.5] * 6)  # 18 estimaciones: aún no
    assert ctl.learned == []
    assert ctl.view().learn_samples == 18
    feed(ctl, [123.5, 123.5])
    assert ctl.learned == [LearnedBpm(KEY, "Artist", "Song", 123.5)]
    assert ctl.view().learned_bpm == 123.5
    feed(ctl, [123.5] * 10)
    assert len(ctl.learned) == 1  # sólo una vez por canción


def test_octave_flips_are_folded_while_learning(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [140.0, 70.0] * (LEARN_MIN_SAMPLES // 2))
    assert ctl.learned and ctl.learned[0].bpm == 140.0


def test_unstable_analysis_is_not_learned(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [100.0, 127.0, 113.0, 91.0] * 10)
    assert ctl.learned == []


def test_low_confidence_estimates_do_not_count(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    for _ in range(40):
        ctl.on_analysis(analysis(120.0, conf=0.2))
    assert ctl.learned == []


@pytest.mark.parametrize(
    "setup",
    [
        lambda c: c.on_metadata(KEY, LookupResult(120.0, "Deezer")),  # las APIs sí lo tienen
        lambda c: None,  # búsqueda aún en curso
        lambda c: (c.on_metadata(KEY, None), c.set_manual_bpm(90.0)),  # tempo manual
        lambda c: (c.on_metadata(KEY, None), c.on_media(song(PlaybackStatus.PAUSED))),  # en pausa
        lambda c: (c.on_metadata(KEY, None), c.set_auto_follow(False)),  # sin seguir la música
    ],
)
def test_does_not_learn_in_other_situations(ctl, setup):
    ctl.on_media(song())
    setup(ctl)
    feed(ctl, [120.0] * 30)
    assert ctl.learned == []


def test_octave_correction_updates_learned_bpm(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [60.0] * LEARN_MIN_SAMPLES)
    assert ctl.learned[-1].bpm == 60.0
    ctl.double()
    assert ctl.learned[-1].bpm == 120.0
    assert ctl.bpm == 120.0


def test_learned_bpm_from_library_can_be_octave_corrected(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, LookupResult(65.0, SOURCE_LEARNED))
    ctl.double()
    assert ctl.learned == [LearnedBpm(KEY, "Artist", "Song", 130.0)]


def test_user_saved_bpm_is_not_relearned_on_octave_change(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, LookupResult(65.0, SOURCE_USER))
    ctl.double()
    assert ctl.learned == []


def test_contradicted_learned_bpm_is_relearned(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, LookupResult(100.0, SOURCE_LEARNED))
    feed(ctl, [127.0] * 30)  # el audio contradice lo aprendido (6 para rechazarlo, 20 para aprender)
    assert ctl.learned and ctl.learned[-1].bpm == 127.0


def test_apply_saved_bpm_replaces_manual_and_multiplier(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, LookupResult(80.0, "Deezer"))
    ctl.double()
    ctl.apply_saved_bpm(KEY, LookupResult(160.0, SOURCE_USER))
    assert ctl.bpm == 160.0
    assert ctl.view().source == SOURCE_USER
    assert ctl.multiplier == 1.0


def test_apply_saved_bpm_for_other_song_is_ignored(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, LookupResult(80.0, "Deezer"))
    ctl.apply_saved_bpm(("artist", "other"), LookupResult(160.0, SOURCE_USER))
    assert ctl.bpm == 80.0


def test_forgotten_bpm_is_not_relearned_until_song_plays_again(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [120.0] * LEARN_MIN_SAMPLES)
    assert len(ctl.learned) == 1
    ctl.reset_metadata()
    assert ctl.view().metadata_pending
    ctl.on_metadata(KEY, None)
    feed(ctl, [121.0] * 30)
    assert len(ctl.learned) == 1
    # Otra canción y vuelta a la primera: se aprende de nuevo.
    ctl.on_media(song(title="Other"))
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [121.0] * LEARN_MIN_SAMPLES)
    assert len(ctl.learned) == 2


def test_view_shows_relearned_bpm_after_octave_change(ctl):
    views = []
    ctl.add_listener(views.append)
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [60.0] * LEARN_MIN_SAMPLES)
    assert views[-1].learned_bpm == 60.0
    ctl.double()
    assert views[-1].learned_bpm == 120.0


def test_track_change_restarts_learning(ctl):
    ctl.on_media(song())
    ctl.on_metadata(KEY, None)
    feed(ctl, [120.0] * 10)
    ctl.on_media(song(title="Other"))
    ctl.on_metadata(("artist", "other"), None)
    assert ctl.view().learn_samples == 0
    feed(ctl, [90.0] * LEARN_MIN_SAMPLES)
    assert ctl.learned == [LearnedBpm(("artist", "other"), "Artist", "Other", 90.0)]
