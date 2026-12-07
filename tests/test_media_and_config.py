from metronome_bpm.config import Settings
from metronome_bpm.media.base import NowPlaying, PlaybackStatus, pick_session, pretty_app_name
from metronome_bpm.media.linux_mpris import parse_mpris


class V:
    """Imita dbus_fast.Variant."""

    def __init__(self, value):
        self.value = value


def test_pick_session_prefers_playing():
    paused = NowPlaying("A", "x", status=PlaybackStatus.PAUSED)
    playing = NowPlaying("B", "y", status=PlaybackStatus.PLAYING)
    empty = NowPlaying("", "", status=PlaybackStatus.PLAYING)
    assert pick_session([empty, paused, playing]) is playing
    assert pick_session([empty, paused]) is paused
    assert pick_session([empty]) is None


def test_pretty_app_name():
    assert pretty_app_name("Spotify.exe") == "Spotify"
    assert pretty_app_name("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic") == "ZuneMusic"
    assert pretty_app_name("MSEdge") == "MSEdge"
    assert pretty_app_name("chrome") == "Chrome"


def test_parse_mpris():
    props = {
        "PlaybackStatus": V("Playing"),
        "Position": V(12_500_000),
        "Metadata": V({"xesam:title": V("Get Lucky"), "xesam:artist": V(["Daft Punk", "Pharrell"]), "xesam:album": V("RAM")}),
    }
    np = parse_mpris("org.mpris.MediaPlayer2.spotify", props)
    assert np == NowPlaying("Get Lucky", "Daft Punk, Pharrell", "RAM", "Spotify", PlaybackStatus.PLAYING, 12.5)


def test_parse_mpris_firefox_instance_without_metadata():
    np = parse_mpris("org.mpris.MediaPlayer2.firefox.instance_1_42", {"PlaybackStatus": V("Paused")})
    assert np.app == "Firefox" and np.title == "" and np.status is PlaybackStatus.PAUSED


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "s.json"
    s = Settings(volume=0.3, offset_ms=-25, getsongbpm_api_key="k")
    s.save(path)
    assert Settings.load(path) == s


def test_settings_ignores_unknown_and_broken(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"volume": 0.5, "removed_option": 1}')
    assert Settings.load(path).volume == 0.5
    path.write_text("{not json")
    assert Settings.load(path) == Settings()
