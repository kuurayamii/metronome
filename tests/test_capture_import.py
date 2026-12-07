import sys
import threading

from metronome_bpm.audio import capture


def test_soundcard_is_first_imported_in_a_fresh_thread_on_windows(tmp_path, monkeypatch):
    # soundcard inicializa COM al importarse y falla si el hilo ya lo tenía
    # inicializado: la primera importación debe hacerse en un hilo nuevo.
    (tmp_path / "soundcard.py").write_text(
        "import threading\nIMPORTED_IN = threading.current_thread().name\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delitem(sys.modules, "soundcard", raising=False)
    try:
        sc = capture._soundcard()
        assert sc.IMPORTED_IN == "soundcard-import"
        assert sc.IMPORTED_IN != threading.current_thread().name
        assert capture._soundcard() is sc  # las siguientes llamadas reutilizan el módulo
    finally:
        sys.modules.pop("soundcard", None)
