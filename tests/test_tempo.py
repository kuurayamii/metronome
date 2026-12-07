import pytest

from metronome_bpm.analysis.onset import onset_envelope
from metronome_bpm.analysis.tempo import estimate_tempo, fold_to_reference
from synth import SR, click_track, drum_pattern


@pytest.mark.parametrize("bpm", [80, 90, 100, 110, 120, 128, 140, 150, 160])
def test_drum_pattern_exact_tempo(bpm):
    env, det = onset_envelope(drum_pattern(bpm), SR)
    est = estimate_tempo(env, det.fps)
    assert est is not None
    assert est.bpm == pytest.approx(bpm, abs=1.0)
    assert est.confidence > 0.3


@pytest.mark.parametrize("bpm", [60, 72, 97, 123.5, 145, 174, 200])
def test_click_track_tempo_up_to_octave(bpm):
    # Un tren de golpes idénticos es ambiguo en octava (60 ≡ 120): se acepta ×2 / ÷2.
    env, det = onset_envelope(click_track(bpm), SR)
    est = estimate_tempo(env, det.fps)
    assert est is not None
    assert fold_to_reference(est.bpm, bpm, tolerance=1.0 / bpm) is not None, est.bpm


def test_noise_has_low_confidence():
    import numpy as np

    rng = np.random.default_rng(1)
    env, det = onset_envelope(0.1 * rng.standard_normal(SR * 10).astype("float32"), SR)
    est = estimate_tempo(env, det.fps)
    assert est is None or est.confidence < 0.2


def test_fold_to_reference():
    assert fold_to_reference(70.0, 140.0) == pytest.approx(140.0)
    assert fold_to_reference(181.0, 90.0) == pytest.approx(90.5)
    assert fold_to_reference(100.0, 150.0) == pytest.approx(150.0)
    assert fold_to_reference(100.0, 127.0) is None
