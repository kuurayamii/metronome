# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Metrónomo de escritorio (Windows y Linux, Python + PySide6) que sigue el tempo de la música que suena en el PC. **Sin micrófono**: usa el loopback del audio del sistema y la sesión de medios del SO (SMTC en Windows, MPRIS en Linux). El código, los comentarios, los docstrings, la interfaz y el README están en español; mantén ese idioma.

## Comandos

```bash
uv venv -p 3.13 .venv && uv pip install -p .venv -e ".[dev]"   # o: python -m venv .venv && pip install -e ".[dev]"
.venv/bin/pytest -q                                           # todos los tests
.venv/bin/pytest tests/test_tempo.py -q                       # un archivo
.venv/bin/pytest "tests/test_controller.py::test_tap_tempo"   # un test
.venv/bin/python -m metronome_bpm                             # interfaz
.venv/bin/python -m metronome_bpm --list-devices | --debug-media | --debug-capture [--device X] [--seconds N]
pyinstaller --noconfirm packaging/MetronomoBPM.spec           # app en dist/MetronomoBPM/
bash packaging/linux/construir-deb.sh                         # .deb (Linux, tras PyInstaller)
powershell -File packaging\windows\construir.ps1              # PyInstaller + instalador Inno Setup (Windows)
```

**Empaquetado** (`packaging/`): el `.spec` incluye a mano los `.h` de `soundcard` (su hook falla si la máquina que compila no carga libpulse) y quita las partes de Qt que entran por plugins sin usar (Quick, QML, PDF, teclado virtual). Si la app empieza a usar alguna, quítala de `QT_SOBRANTE`. La versión del instalador sale de `pyproject.toml`. `.github/workflows/instaladores.yml` construye los dos instaladores y crea la Release al subir un tag `vX.Y.Z`.

No hay linter ni formateador configurado.

**Entorno WSL**: aquí no hay `libpulse` ni PortAudio, así que `soundcard` y `sounddevice` fallan al importarse, y SMTC solo existe en Windows nativo. Los tests no los necesitan (usan audio sintético y HTTP simulado con `respx`). La interfaz puede arrancarse sin pantalla con `QT_QPA_PLATFORM=offscreen` y degrada con mensajes en la barra de estado. Las pruebas con audio real deben hacerse con el Python de Windows o en un Linux con PipeWire/PulseAudio.

## Arquitectura

Flujo: loopback → `StreamingAnalyzer` (BPM + instante del último beat) ─┐
sesión de medios → `BpmLookupService` (BPM de metadatos) ─────────────────┴→ `TempoController` → `ClockState` → `ClickEngine` (clic) + UI.

**Hilos** (`app.py` hace todo el cableado):
- **Principal**: Qt + asyncio integrados con `qasync`. Ejecuta la UI, el `TempoController`, el sondeo de la sesión de medios (`_media_loop`, cada 1 s) y las búsquedas HTTP.
- **`LoopbackCapture`**: graba y llama a `StreamingAnalyzer.feed()`. Los resultados cruzan al hilo principal por una `Signal` de `_Bridge`.
- **Callback de `sounddevice`**: `ClickScheduler.render()` coloca cada clic en su muestra exacta. Solo lee `engine.state`, un `ClockState` inmutable que se reasigna desde el hilo principal; no compartas estado mutable con este hilo.

**Referencia temporal**: todo usa `time.monotonic()`, en "tiempo de mezclador". Los beats del análisis se fechan con el instante en que terminó el bloque capturado, y los clics con el instante del callback más `stream.latency`. La latencia de captura (`capture_latency_s`) no está calibrada (vale 0), y el slider de sincronía (`offset_ms`) compensa a mano.

**`TempoController`** (`control/controller.py`) es Python puro, sin Qt ni audio, con reloj inyectable (`now=`). Así se prueba con eventos simulados.
- Prioridad de fuentes: manual/tap > metadatos > análisis.
- Corrige la octava con `fold_to_reference`.
- Descarta los metadatos si el análisis los contradice `DISAGREE_LIMIT` veces seguidas.
- Corrige la fase con `BeatClock.correct()`, un PLL (`control/pll.py`): ajusta de golpe la primera vez y luego con ganancia 0,25 más un término integral sobre el periodo.
- Notifica a los listeners con un `ControllerView`. `app._on_view` reenvía ese estado al motor, `period_hint` al analizador y la vista a la ventana.
- Al cambiar de canción, `on_media()` devuelve `True`. `app` llama entonces a `analyzer.request_reset()` y lanza la búsqueda. `on_metadata()` descarta las respuestas cuya `track_key` ya no es la actual.

**Análisis** (`analysis/`): `onset.py` calcula el spectral flux sobre ~40 bandas logarítmicas a ~100 frames/s. `tempo.py` hace la autocorrelación con un prior log-normal centrado en 120 BPM, más una regla de nivel métrico (`metrical_ratio`) que evita devolver la mitad del tempo con patrones de bombo y caja. `phase.py` busca el desfase con una rejilla tipo peine. Estos parámetros son sensibles: valida cualquier cambio con `tests/test_tempo.py` y `tests/test_analyzer.py`, que generan baterías sintéticas con `tests/synth.py`.

**Invariante del clic**: el clic suena en 2400/2700 Hz (`audio/click.py`) y el analizador excluye `CLICK_BAND_HZ` (1900–3200 Hz, `analysis/onset.py`), para que el loopback no detecte el propio clic. Si cambias uno de los dos, mantén el otro coherente; `test_own_click_is_not_detected_as_tempo` lo vigila.

**Búsqueda de BPM** (`lookup/`): la cadena es biblioteca local → caché SQLite → Deezer → GetSongBPM (solo si hay API key).
- `BpmLibrary` (`library.py`, archivo `bpm_library.sqlite3`) guarda los BPM del usuario (`SOURCE_USER`) y los aprendidos del audio (`SOURCE_LEARNED`). Lo aprendido nunca sobrescribe lo del usuario. Las claves se calculan con `normalize.candidates()` + `simplify()`, para que coincidan entre apps.
- El aprendizaje lo decide `TempoController._learn()`: solo cuando las APIs no tienen el BPM, tras `LEARN_MIN_SAMPLES` estimaciones estables. Emite un `LearnedBpm` a los `add_learn_listener`, y `app._on_learned` lo guarda. ×2/÷2 sobre un BPM aprendido reemite el valor corregido; `reset_metadata()` (Olvidar) desactiva el aprendizaje hasta que la canción vuelva a sonar.
- `normalize.candidates()` genera pares (artista, título) limpios; entiende los títulos estilo YouTube ("Artista - Título (Official Video)", canales VEVO o "- Topic").
- Deezer devuelve `bpm: 0` cuando no lo conoce, y sus errores llegan con HTTP 200. `DeezerClient._get` convierte esos errores en excepción.
- El "no encontrado" solo se guarda en caché si ninguna consulta falló por red.
- La API `audio-features` de Spotify ya no está disponible para apps nuevas; no la añadas.

**Dependencias de plataforma**: `soundcard`, `sounddevice`, `winrt` y `dbus_fast` se importan dentro de funciones, nunca a nivel de módulo. Así el paquete y los tests se importan sin librerías de audio. Mantén ese patrón. `soundcard` se importa siempre con `capture._soundcard()`: en Windows inicializa COM al importarse y falla con `Error 0x100000001` si el hilo ya tenía COM, así que la primera importación se hace en un hilo nuevo. `media/factory.py` elige SMTC, MPRIS o `NullProvider` según la plataforma. Las dependencias por SO se declaran con marcadores de entorno en `pyproject.toml`, no con extras.

Usa imports absolutos (`from metronome_bpm...`): PyInstaller ejecuta `__main__.py` como script.

## Problemas conocidos

- Al cambiar de canción, el clic sigue con la fase de la canción anterior hasta que el análisis acumula 4 s de audio (`min_window_s`), unos 5–6 s en total. Durante la búsqueda se mantiene además el BPM anterior.
- `half_beat_shift` no se reinicia al cambiar de canción.
- No se detecta el primer tiempo del compás (para eso está el botón "Marcar 1").
