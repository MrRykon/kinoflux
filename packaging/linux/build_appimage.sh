#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "Building Kinoflux Linux bundle with PyInstaller..."
pyinstaller --noconfirm --clean packaging/kinoflux.spec

mkdir -p dist/installer

cat > dist/Kinoflux/kinoflux.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Kinoflux
Comment=Cinema, Anime & Live IPTV Download Studio
Exec=Kinoflux
Icon=kinoflux
Categories=AudioVideo;Video;Network;
Terminal=false
EOF

cp packaging/icons/kinoflux.png dist/Kinoflux/kinoflux.png

if command -v appimagetool >/dev/null 2>&1; then
  APPDIR="$(mktemp -d)/Kinoflux.AppDir"
  mkdir -p "$APPDIR/usr/bin"
  cp -R dist/Kinoflux/* "$APPDIR/usr/bin/"
  cp packaging/icons/kinoflux.png "$APPDIR/kinoflux.png"
  cp dist/Kinoflux/kinoflux.desktop "$APPDIR/kinoflux.desktop"
  cat > "$APPDIR/AppRun" <<'APP'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/Kinoflux" "$@"
APP
  chmod +x "$APPDIR/AppRun"
  appimagetool "$APPDIR" dist/installer/Kinoflux-Linux-x64.AppImage
  echo "Created Linux AppImage: dist/installer/Kinoflux-Linux-x64.AppImage"
else
  tar -czf dist/installer/Kinoflux-Linux-x64.tar.gz -C dist Kinoflux
  echo "Created portable Linux bundle: dist/installer/Kinoflux-Linux-x64.tar.gz"
fi
