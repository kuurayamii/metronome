# Metrónomo BPM

Metrónomo de escritorio (Windows y Linux) que **sigue automáticamente el tempo de la música que suena en el PC**, venga de la app que venga: Spotify, YouTube en el navegador, Apple Music, Deezer, VLC…

**No usa micrófono.** Lee el audio que sale por los altavoces (*loopback*) y la información de reproducción del sistema operativo.

## Cómo funciona

```
Sesión de medios del SO ──► título/artista ──► Deezer / GetSongBPM ──► BPM de la canción
       (SMTC / MPRIS)          estado (play/pausa)       (caché local)          │
                                                                                ▼
Loopback (audio del sistema) ──► análisis de onsets ──► BPM estimado + fase ──► Controlador ──► clic + indicador visual
```

1. **Sesión de medios**: Windows (SMTC) y Linux (MPRIS) publican qué está sonando en cualquier app. Con eso se busca el BPM en Deezer (sin clave) y, opcionalmente, en GetSongBPM.
2. **Análisis del loopback**: se estima el tempo y, sobre todo, **dónde caen los beats** (fase), para que el clic suene encima del pulso de la canción. Si la canción no está en ninguna base de datos, el BPM sale también de aquí.
3. **Controlador**: combina ambas fuentes. Corrige la octava del análisis (70 frente a 140) usando los metadatos, ignora unos metadatos que el audio contradice de forma persistente (por ejemplo, otra versión de la canción) y para el metrónomo cuando pausas la música.
4. **Clic**: es un pulso tonal entre 2,4 y 2,7 kHz. El análisis ignora esa banda, así que el loopback no "oye" el clic aunque suene por los mismos altavoces. El clic y la música salen por el mismo dispositivo, por lo que la latencia de los auriculares Bluetooth afecta a los dos por igual.

## Instalación

Requiere Python 3.10 o superior.

### Windows

> ⚠️ Ejecuta la app con el **Python de Windows**, no dentro de WSL: el loopback (WASAPI) y la sesión de medios (SMTC) sólo existen en Windows nativo.

```powershell
cd metronome-bpm
py -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m metronome_bpm
```

### Linux (PipeWire o PulseAudio)

```bash
sudo apt install libportaudio2 libpulse0      # Debian/Ubuntu
# Fedora: sudo dnf install portaudio pulseaudio-libs
cd metronome-bpm
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python -m metronome_bpm
```

## Uso

| Control | Qué hace |
|---|---|
| **Metrónomo activo** (Espacio) | Enciende o apaga el metrónomo. |
| **Seguir la música** | Si está desactivado, se congela el BPM actual y funciona como un metrónomo normal. |
| **÷2 / ×2** | Corrige la octava del tempo para la canción actual. |
| **Tap (T)** | Pulsa al ritmo para fijar el tempo a mano. Se descarta al cambiar de canción. |
| **Marcar 1** | El próximo pulso pasa a ser el primero del compás (el acentuado). |
| **½ pulso** | Desplaza el clic medio pulso si se enganchó al contratiempo. |
| **Tempo manual + Fijar** | BPM fijo escrito a mano. "Volver a automático" lo quita. |
| **Sincronía** | Ajuste fino en ms: positivo retrasa el clic, negativo lo adelanta. |
| **Guardar BPM** | Recuerda el BPM actual para esta canción. Tiene prioridad sobre Deezer y GetSongBPM y sirve para corregirlos. |
| **Olvidar BPM guardado** | Borra lo guardado o aprendido de esta canción y la vuelve a buscar. |
| **Ajustes…** | Dispositivo a analizar, salida del clic y API key de GetSongBPM. |

### BPM guardados y aprendidos

- Si las APIs no tienen el BPM de una canción, la app **lo aprende del audio**: cuando el análisis lleva unos 20 s estable, lo guarda solo. La próxima vez que suene, el BPM estará disponible desde el primer segundo.
- Si corriges la octava de un BPM aprendido con **×2** o **÷2**, se guarda la corrección.
- Lo que guardas tú con **Guardar BPM** nunca se sobrescribe con lo aprendido.
- Si olvidas el BPM de una canción, no se vuelve a aprender hasta la próxima vez que suene.
- Las canciones se reconocen por artista y título limpios, así que un BPM guardado escuchando en Spotify también sirve en YouTube.
- Todo se guarda en `bpm_library.sqlite3`, en el directorio de datos del usuario, separado de la caché de las APIs (`bpm_cache.sqlite3`).

Los ajustes se guardan en el directorio de configuración del usuario y la caché de BPM en el de datos (vía `platformdirs`).

## Diagnóstico

```bash
python -m metronome_bpm --list-devices     # dispositivos de loopback y de salida
python -m metronome_bpm --debug-media      # canción detectada y BPM encontrado
python -m metronome_bpm --debug-capture    # BPM estimado del loopback, cada segundo
```

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Los tests usan audio sintético y respuestas HTTP simuladas, así que no necesitan tarjeta de sonido ni red. Se pueden ejecutar en WSL.

### Ejecutable e instaladores

Todo lo necesario está en `packaging/`. Se hace en dos pasos: PyInstaller genera la app en `dist/MetronomoBPM/` y después se empaqueta en un instalador. PyInstaller no compila de forma cruzada: el de Windows se genera en Windows (no en WSL) y el de Linux en Linux.

**Windows**: necesita [Inno Setup](https://jrsoftware.org/isinfo.php) 6.3 o superior (`winget install JRSoftware.InnoSetup`).

```powershell
pip install -e ".[dev]"
powershell -ExecutionPolicy Bypass -File packaging\windows\construir.ps1
```

Genera `dist\MetronomoBPM-Setup-<versión>.exe`. Se instala por usuario sin pedir permisos de administrador, con entrada en el menú Inicio y desinstalador. Junto a `MetronomoBPM.exe` va `MetronomoBPM-cli.exe`, el mismo programa con consola, para los modos de diagnóstico (`MetronomoBPM-cli.exe --list-devices`).

**Linux (Debian/Ubuntu)**: compila en la versión más antigua de Ubuntu o Debian que quieras soportar, porque el ejecutable necesita una glibc igual o más nueva.

```bash
sudo apt install libportaudio2 libpulse0 libxcb-cursor0 libxkbcommon-x11-0
pip install -e ".[dev]"
pyinstaller --noconfirm packaging/MetronomoBPM.spec
bash packaging/linux/construir-deb.sh
sudo apt install ./dist/metronomo-bpm_<versión>_amd64.deb
```

El paquete instala la app en `/opt/metronomo-bpm`, el comando `metronomo-bpm` y la entrada en el menú de aplicaciones.

**Con GitHub Actions** (`.github/workflows/instaladores.yml`): al subir un tag `vX.Y.Z` se pasan los tests, se construyen los dos instaladores y se publican en una Release de GitHub. El tag tiene que coincidir con la versión de `pyproject.toml`. También se puede lanzar a mano desde la pestaña *Actions*; en ese caso los instaladores quedan como artefactos de la ejecución.

```bash
git tag v0.1.0 && git push origin v0.1.0
```

La versión se toma de `pyproject.toml`; súbela también en `src/metronome_bpm/__init__.py`. El icono está en `packaging/icono/icono.svg`; si lo cambias, regenera el `.png` y el `.ico` con `python packaging/icono/generar.py`.

## Limitaciones conocidas

- Algunas apps no publican la sesión de medios (pocas). En ese caso el metrónomo sigue sólo el análisis del audio.
- Deezer no tiene BPM para todas las canciones (devuelve 0), y puede encontrar otra versión. Si el audio contradice el BPM de forma persistente, el controlador pasa al análisis. Las canciones sin BPM se aprenden del audio la primera vez que suenan.
- No se detecta el primer tiempo del compás: usa **Marcar 1**.
- Las canciones con cambios de tempo fuertes o sin percusión (piano libre, ambient) son difíciles de seguir.
- En Windows, si no suena nada, WASAPI deja de entregar audio. Es normal: la captura se reanuda sola.
