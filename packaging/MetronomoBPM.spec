# Receta de PyInstaller. Uso, desde la raíz del repositorio:
#
#     pyinstaller --noconfirm packaging/MetronomoBPM.spec
#
# Genera dist/MetronomoBPM/ (modo carpeta, que es lo que empaquetan los instaladores).
# PyInstaller no compila de forma cruzada: ejecútalo en Windows para Windows y en Linux para Linux.
#
# - MetronomoBPM: la interfaz, sin ventana de consola.
# - MetronomoBPM-cli (solo Windows): el mismo programa con consola, para --list-devices y --debug-*.
#   En Linux no hace falta: el ejecutable principal ya escribe en la terminal.

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH).parent  # noqa: F821  (SPECPATH lo define PyInstaller)
SRC = RAIZ / "src"
ICONO = RAIZ / "packaging" / "icono" / ("icono.ico" if sys.platform == "win32" else "icono.png")

hiddenimports = []
if sys.platform == "win32":
    # winrt se importa dentro de funciones y sus módulos son paquetes de espacio de nombres:
    # PyInstaller no los encuentra solo.
    hiddenimports += collect_submodules("winrt")

# soundcard lee al importarse sus .h (mediafoundation.py.h, pulseaudio.py.h). Trae su propio hook,
# pero PyInstaller lo ignora si la máquina que compila no puede cargar la librería de audio
# (por ejemplo, un Linux sin libpulse), así que se incluyen a mano.
datas = collect_data_files("soundcard")

# Partes de Qt que entran por plugins que la app no usa: el teclado virtual (arrastra Qt Quick y
# QML) y el lector de PDF como formato de imagen. Quitarlas ahorra unos 30 MB.
QT_SOBRANTE = re.compile(
    r"^(lib)?qt6(quick|qml|pdf|virtualkeyboard)|^(lib)?qtvirtualkeyboardplugin\.|^(lib)?qpdf\.",
    re.IGNORECASE,
)

a = Analysis(  # noqa: F821
    [str(SRC / "metronome_bpm" / "__main__.py")],
    pathex=[str(SRC)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "respx"],
    noarchive=False,
)
# En Linux, PyInstaller añade además enlaces simbólicos a esas librerías (en a.datas).
a.binaries = [b for b in a.binaries if not QT_SOBRANTE.search(Path(b[0]).name)]
a.datas = [d for d in a.datas if not QT_SOBRANTE.search(Path(d[0]).name)]
pyz = PYZ(a.pure)  # noqa: F821

exe_gui = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MetronomoBPM",
    console=False,
    icon=str(ICONO),
    upx=False,
)

ejecutables = [exe_gui]
if sys.platform == "win32":
    ejecutables.append(
        EXE(  # noqa: F821
            pyz,
            a.scripts,
            [],
            exclude_binaries=True,
            name="MetronomoBPM-cli",
            console=True,
            icon=str(ICONO),
            upx=False,
        )
    )

coll = COLLECT(  # noqa: F821
    *ejecutables,
    a.binaries,
    a.datas,
    upx=False,
    name="MetronomoBPM",
)
