#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "Building Kinoflux.app with PyInstaller..."
pyinstaller --noconfirm --clean packaging/kinoflux.spec

echo "Signing Kinoflux.app..."
if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
  codesign --force --deep --options runtime --timestamp --sign "$MACOS_SIGN_IDENTITY" dist/Kinoflux.app
else
  # Ad-hoc signature prevents Apple Silicon macOS from reporting the app as "damaged"
  codesign --force --deep --sign - dist/Kinoflux.app
fi

mkdir -p dist/installer
DMG_PATH="dist/installer/Kinoflux-macOS.dmg"
rm -f "$DMG_PATH"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

cp -R dist/Kinoflux.app "$STAGE_DIR/Kinoflux.app"
ln -s /Applications "$STAGE_DIR/Applications"

for attempt in 1 2 3; do
  if hdiutil create \
    -volname "Kinoflux" \
    -srcfolder "$STAGE_DIR" \
    -ov -format UDZO \
    "$DMG_PATH"; then
    break
  fi
  echo "hdiutil create failed on attempt $attempt; retrying in 3s..."
  rm -f "$DMG_PATH"
  sleep 3
done
test -f "$DMG_PATH"

echo "Created macOS installer: $DMG_PATH"
