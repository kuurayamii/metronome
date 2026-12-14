"""Genera ``icono.png`` (256 px, para Linux) e ``icono.ico`` (Windows) a partir de ``icono.svg``.

Uso: ``python packaging/icono/generar.py``. Solo necesita PySide6. Ejecútalo cada vez que cambies el SVG.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

AQUI = Path(__file__).resolve().parent
TAMANOS_ICO = (16, 24, 32, 48, 64, 128, 256)


def renderizar(renderer: QSvgRenderer, lado: int) -> QImage:
    img = QImage(lado, lado, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    return img


def a_png(img: QImage) -> bytes:
    datos = QByteArray()
    buf = QBuffer(datos)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(datos.data())


def escribir_ico(renderer: QSvgRenderer, destino: Path) -> None:
    """ICO con una imagen PNG por tamaño (formato admitido desde Windows Vista).

    El plugin ICO de Qt solo guarda una imagen, y Windows la reescala mal en tamaños pequeños.
    """
    imagenes = [(lado, a_png(renderizar(renderer, lado))) for lado in TAMANOS_ICO]
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    entradas = b""
    cuerpo = b""
    desplazamiento = 6 + 16 * len(imagenes)
    for lado, png in imagenes:
        dim = 0 if lado >= 256 else lado  # 0 significa 256 en el formato ICO
        entradas += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), desplazamiento)
        cuerpo += png
        desplazamiento += len(png)
    destino.write_bytes(cabecera + entradas + cuerpo)


def main() -> int:
    app = QGuiApplication(sys.argv)  # noqa: F841  (Qt necesita una aplicación para pintar)
    renderer = QSvgRenderer(str(AQUI / "icono.svg"))
    if not renderer.isValid():
        print("icono.svg no es un SVG válido", file=sys.stderr)
        return 1
    png = AQUI / "icono.png"
    ico = AQUI / "icono.ico"
    if not renderizar(renderer, 256).save(str(png)):
        print(f"No se pudo guardar {png}", file=sys.stderr)
        return 1
    escribir_ico(renderer, ico)
    print(f"Generados {png.name} e {ico.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
