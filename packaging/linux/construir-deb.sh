#!/usr/bin/env bash
# Empaqueta dist/MetronomoBPM/ (salida de PyInstaller) en un .deb para Debian/Ubuntu.
#
# Uso, desde la raíz del repositorio y después de ejecutar PyInstaller:
#
#     bash packaging/linux/construir-deb.sh
#
# Resultado: dist/metronomo-bpm_<versión>_<arquitectura>.deb
#
# Instala la app en /opt/metronomo-bpm, el lanzador en /usr/bin/metronomo-bpm y la entrada del menú.
# libpulse (soundcard) y PortAudio (sounddevice) se cargan al ejecutarse buscándolas en el
# sistema, así que van como dependencias del paquete y no dentro de él.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP="$RAIZ/dist/MetronomoBPM"
PAQUETE="metronomo-bpm"

if [[ ! -x "$APP/MetronomoBPM" ]]; then
    echo "No existe $APP/MetronomoBPM. Ejecuta antes: pyinstaller --noconfirm packaging/MetronomoBPM.spec" >&2
    exit 1
fi

VERSION="$(python3 - "$RAIZ/pyproject.toml" <<'EOF'
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    print(tomllib.load(f)["project"]["version"])
EOF
)"
ARQ="$(dpkg --print-architecture)"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
RAIZ_DEB="$TMP/$PAQUETE"

install -d "$RAIZ_DEB/DEBIAN" "$RAIZ_DEB/opt" "$RAIZ_DEB/usr/bin" \
    "$RAIZ_DEB/usr/share/applications" \
    "$RAIZ_DEB/usr/share/icons/hicolor/256x256/apps" \
    "$RAIZ_DEB/usr/share/icons/hicolor/scalable/apps"

cp -a "$APP" "$RAIZ_DEB/opt/$PAQUETE"
ln -s "/opt/$PAQUETE/MetronomoBPM" "$RAIZ_DEB/usr/bin/$PAQUETE"
install -m 644 "$RAIZ/packaging/linux/metronomo-bpm.desktop" "$RAIZ_DEB/usr/share/applications/$PAQUETE.desktop"
install -m 644 "$RAIZ/packaging/icono/icono.png" "$RAIZ_DEB/usr/share/icons/hicolor/256x256/apps/$PAQUETE.png"
install -m 644 "$RAIZ/packaging/icono/icono.svg" "$RAIZ_DEB/usr/share/icons/hicolor/scalable/apps/$PAQUETE.svg"

TAMANO_KB="$(du -sk "$RAIZ_DEB" | cut -f1)"
cat > "$RAIZ_DEB/DEBIAN/control" <<EOF
Package: $PAQUETE
Version: $VERSION
Architecture: $ARQ
Maintainer: kuurayamii
Installed-Size: $TAMANO_KB
Depends: libpulse0, libportaudio2, libxcb-cursor0, libxkbcommon-x11-0, libegl1
Section: sound
Priority: optional
Homepage: https://github.com/kuurayamii/metronome
Description: Metrónomo que sigue el tempo de la música que suena en el PC
 Lee el audio del sistema (loopback, sin micrófono) y la canción que se
 está reproduciendo (MPRIS) para hacer sonar un clic sobre el pulso.
EOF

# Refresca el menú y la caché de iconos si las herramientas están instaladas.
cat > "$RAIZ_DEB/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
EOF
cp "$RAIZ_DEB/DEBIAN/postinst" "$RAIZ_DEB/DEBIAN/postrm"
chmod 755 "$RAIZ_DEB/DEBIAN/postinst" "$RAIZ_DEB/DEBIAN/postrm"

SALIDA="$RAIZ/dist/${PAQUETE}_${VERSION}_${ARQ}.deb"
dpkg-deb --root-owner-group --build "$RAIZ_DEB" "$SALIDA"
echo "Generado $SALIDA"
