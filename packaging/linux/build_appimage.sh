#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "Building Kinoflux Linux bundle with PyInstaller..."
pyinstaller --noconfirm --clean packaging/kinoflux.spec

mkdir -p dist/installer

# Normalize permissions inside portable bundle
chmod 0755 dist/Kinoflux/Kinoflux
cp packaging/icons/kinoflux.png dist/Kinoflux/kinoflux.png
chmod 0644 dist/Kinoflux/kinoflux.png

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
chmod 0644 dist/Kinoflux/kinoflux.desktop

# Zero-sudo desktop menu integration script for Linux users
cat > dist/Kinoflux/install.sh <<'INSTALL'
#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
cp "$APP_DIR/kinoflux.png" "$HOME/.local/share/icons/hicolor/256x256/apps/kinoflux.png"
sed "s|^Exec=.*|Exec=$APP_DIR/Kinoflux|" "$APP_DIR/kinoflux.desktop" > "$HOME/.local/share/applications/kinoflux.desktop"
chmod 0644 "$HOME/.local/share/applications/kinoflux.desktop"
echo "Kinoflux registered in your application menu ($HOME/.local/share/applications/kinoflux.desktop)."
INSTALL
chmod 0755 dist/Kinoflux/install.sh

tar -czf dist/installer/Kinoflux-Linux-x64.tar.gz -C dist Kinoflux
echo "Created portable Linux bundle: dist/installer/Kinoflux-Linux-x64.tar.gz"

# Additionally build AppImage if appimagetool is available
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
fi
