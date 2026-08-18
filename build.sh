#!/usr/bin/env bash
set -euo pipefail

PKG="leoclean"
VERSION="0.1.0-1"
ARCH="all"
BUILD="build"
STAGE="$BUILD/$PKG"
DEB="$PKG"_"$VERSION"_"$ARCH.deb"

MIME_DEPS="python3, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, python3-filetype"

rm -rf "$BUILD"
mkdir -p "$STAGE"/DEBIAN
mkdir -p "$STAGE"/usr/bin
mkdir -p "$STAGE"/usr/lib/python3/dist-packages/"$PKG"/core
mkdir -p "$STAGE"/usr/share/doc/"$PKG"
mkdir -p "$STAGE"/usr/share/applications

# --- INYECCIÓN AUTOMÁTICA DEL SHEBANG ---
echo '#!/usr/bin/env python3' > "$STAGE"/usr/bin/$PKG
cat main.py >> "$STAGE"/usr/bin/$PKG
chmod 755 "$STAGE"/usr/bin/$PKG
# ----------------------------------------

cp "$PKG"/__init__.py      "$STAGE"/usr/lib/python3/dist-packages/$PKG/
cp "$PKG"/core/__init__.py "$STAGE"/usr/lib/python3/dist-packages/$PKG/core/
cp "$PKG"/core/scanner.py  "$STAGE"/usr/lib/python3/dist-packages/$PKG/core/
gzip -9nc debian/changelog > "$STAGE"/usr/share/doc/$PKG/changelog.gz

cat > "$STAGE"/usr/share/applications/leoclean.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Leoclean
Comment=Limpieza y análisis de disco para GNOME
Exec=leoclean
Icon=leoclean
Terminal=false
Categories=Utility;System;
Keywords=disk;cleaner;storage;
DESKTOP

if [ -f "$PKG"/../data/icons/leoclean.svg ]; then
  install -Dm644 "$PKG"/../data/icons/leoclean.svg \
    "$STAGE"/usr/share/icons/hicolor/scalable/apps/leoclean.svg
fi

cat > "$STAGE"/DEBIAN/control <<CONTROL
Package: $PKG
Version: $VERSION
Architecture: $ARCH
Maintainer: Tu Nombre <tu@email.com>
Section: utils
Priority: optional
Depends: $MIME_DEPS
Description: Limpieza y análisis de disco para GNOME
 Herramienta nativa GTK4/Libadwaita que escanea directorios y
 muestra los archivos más grandes con su tamaño y tipo MIME.
CONTROL

dpkg-deb --build --root-owner-group "$STAGE" "$DEB"
echo "OK -> $DEB"