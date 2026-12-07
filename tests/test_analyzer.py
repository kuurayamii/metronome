import numpy as np
import pytest

from metronome_bpm.analysis.analyzer import StreamingAnalyzer
from metronome_bpm.audio.click import ClickScheduler
from metronome_bpm.control.pll import ClockState
from synth import SR, drum_pattern, feed_in_blocks


def _phase_error(t: float, first_beat: float, period: float) -> float:
    x = (t - first_beat) / period
    return (x - round(x)) * period


@pytest.mark.parametrize("bpm,first_beat", [(100, 0.137), (120, 0.0), (128, 0.31), (150, 0.05)])
def test_streaming_bpm_and_phase(bpm, first_beat):
    analyzer = StreamingAnalyzer(SR)
    results = feed_in_blocks(analyzer, drum_pattern(bpm, seconds=12, first_beat=first_beat), t_offset=1000.0)
    late = [r for r in results if r.bpm is not None]
    assert len(late) >= 5
    last = late[-1]
    assert last.bpm == pytest.approx(bpm, abs=1.0)
    assert last.last_beat_time is not None
    assert last.last_beat_time <= last.time
    err = _phase_error(last.last_beat_time, 1000.0 + first_beat, 60.0 / bpm)
    assert abs(err) <= 0.020, f"error de fase {err * 1000:.1f} ms"
    assert last.beat_strength > 1.3


def test_period_hint_is_used_for_phase():
    analyzer = StreamingAnalyzer(SR)
    analyzer.period_hint = 60.0 / 120.0
    results = feed_in_blocks(analyzer, drum_pattern(120, seconds=10, first_beat=0.2))
    last = results[-1]
    assert abs(_phase_error(last.last_beat_time, 0.2, 0.5)) <= 0.02


def test_silence_is_reported():
    analyzer = StreamingAnalyzer(SR)
    results = feed_in_blocks(analyzer, np.zeros(SR * 6, dtype=np.float32))
    assert results and all(r.silent and r.bpm is None for r in results)


def test_reset_clears_history():
    analyzer = StreamingAnalyzer(SR)
    feed_in_blocks(analyzer, drum_pattern(120, seconds=8))
    analyzer.request_reset()
    results = feed_in_blocks(analyzer, drum_pattern(90, seconds=2), t_offset=8.0)
    # Tras el reset no hay suficiente historial (mínimo 4 s) para estimar.
    assert all(r.bpm is None for r in results)


def test_own_click_is_not_detected_as_tempo():
    """Autoeco: el loopback sólo captura nuestro propio clic → no debe detectarse tempo."""
    sched = ClickScheduler(SR)
    state = ClockState(running=True, t0=0.0, period=0.5, beats_per_bar=4, downbeat_index=0)
    blocks = [sched.render(1024, i * 1024 / SR, state)[0] for i in range(int(10 * SR / 1024))]
    audio = np.concatenate(blocks)
    assert np.abs(audio).max() > 0.3  # el clic suena
    results = feed_in_blocks(StreamingAnalyzer(SR), audio)
    assert results
    assert all(r.bpm is None for r in results), [r.bpm for r in results]


def test_music_plus_own_click_tracks_music():
    """Con música y nuestro clic a otro tempo, gana el tempo de la música."""
    music = drum_pattern(100, seconds=12)
    sched = ClickScheduler(SR)
    state = ClockState(True, 0.0, 60.0 / 137.0, 4, 0)
    clicks = np.concatenate([sched.render(1024, i * 1024 / SR, state)[0] for i in range(len(music) // 1024 + 1)])
    results = feed_in_blocks(StreamingAnalyzer(SR), music + clicks[: len(music)])
    assert results[-1].bpm == pytest.approx(100, abs=1.0)
