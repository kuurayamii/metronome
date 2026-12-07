import numpy as np
import pytest

from metronome_bpm.audio.click import ClickScheduler
from metronome_bpm.control.pll import BeatClock, ClockState

SR = 48000


def render_seconds(sched, state, seconds, block=512, t_start=0.0):
    beats, audio = [], []
    for i in range(int(seconds * SR / block)):
        out, b = sched.render(block, t_start + i * block / SR, state)
        audio.append(out)
        beats.extend(b)
    return np.concatenate(audio), beats


def test_clicks_land_on_exact_samples():
    sched = ClickScheduler(SR)
    state = ClockState(True, 0.1, 0.5, 4, 0)
    audio, beats = render_seconds(sched, state, 3.0)
    assert [round(b.time, 6) for b in beats] == pytest.approx([0.1, 0.6, 1.1, 1.6, 2.1, 2.6])
    # Primera muestra no nula de cada clic en su sitio (±1 muestra).
    nz = np.flatnonzero(np.abs(audio) > 1e-6)
    onsets = nz[np.insert(np.diff(nz) > 1000, 0, True)]
    assert np.allclose(onsets, [round(t * SR) for t in (0.1, 0.6, 1.1, 1.6, 2.1, 2.6)], atol=2)


def test_accents_follow_bar():
    sched = ClickScheduler(SR)
    state = ClockState(True, 0.0, 0.25, 3, 1)
    _, beats = render_seconds(sched, state, 2.0)
    assert [b.accent for b in beats[:7]] == [False, True, False, False, True, False, False]
    assert beats[1].position_in_bar == 0


def test_click_tail_crosses_buffer_boundary():
    sched = ClickScheduler(SR)
    # Beat justo al final del primer buffer de 512 muestras.
    state = ClockState(True, 500 / SR, 10.0, 4, 0)
    a1, _ = sched.render(512, 0.0, state)
    a2, _ = sched.render(512, 512 / SR, state)
    full = sched.accent * sched.volume
    joined = np.concatenate([a1, a2])[500 : 500 + 524]
    assert np.allclose(joined, full[:524], atol=1e-6)


def test_no_double_click_when_buffer_start_jumps_back():
    sched = ClickScheduler(SR)
    state = ClockState(True, 0.01, 0.5, 4, 0)
    _, b1 = sched.render(1024, 0.0, state)
    _, b2 = sched.render(1024, 0.005, state)  # jitter: el siguiente buffer "empieza antes"
    assert len(b1) == 1 and b2 == []


def test_muted_still_reports_beats():
    sched = ClickScheduler(SR)
    sched.muted = True
    audio, beats = render_seconds(sched, ClockState(True, 0.0, 0.5, 4, 0), 1.0)
    assert len(beats) == 2 and not np.any(audio)


def test_stopped_is_silent():
    audio, beats = render_seconds(ClickScheduler(SR), ClockState(False, 0.0, 0.5, 4, 0), 1.0)
    assert beats == [] and not np.any(audio)


def test_clock_set_period_is_continuous():
    c = BeatClock(period=0.5, t0=0.0)
    c.set_period(0.4, now=1.25)  # 2.5 beats
    assert c.index_at(1.25) == pytest.approx(2.5)
    n, t = c.next_beat_after(1.25)
    assert n == 3 and t == pytest.approx(1.25 + 0.5 * 0.4)


def test_clock_converges_to_slightly_different_tempo():
    # Rejilla nominal a 120 BPM, música real a 119.5 BPM.
    c = BeatClock(period=0.5, t0=0.0)
    true_period = 60 / 119.5
    errs = []
    for k in range(4, 400, 2):  # una observación cada 2 beats
        errs.append(c.correct(k * true_period))
    assert abs(errs[-1]) < 0.005
    assert c.period == pytest.approx(true_period, rel=1e-3)


def test_clock_phase_error_wraps():
    c = BeatClock(period=0.5, t0=0.0)
    assert c.phase_error(10.1) == pytest.approx(0.1)
    assert c.phase_error(10.4) == pytest.approx(-0.1)
