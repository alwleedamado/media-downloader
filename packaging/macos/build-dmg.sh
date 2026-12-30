#!/usr/bin/env bash
# Build a macOS disk image and a portable zip from the PyInstaller .app bundle.
set -euo pipefail

VERSION="${1:?usage: build-dmg.sh <version> [target]}"
TARGET="${2:-macos-arm64}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP="$ROOT/dist/media-downloader.app"
STAGE="$ROOT/build/dmg"

if [ ! -d "$APP" ]; then
  echo "Missing PyInstaller app bundle: $APP" >&2
  exit 1
fi

# Ad-hoc signature keeps arm64 macOS from rejecting the unsigned bundle.
codesign --force --deep --sign - "$APP" 2>/dev/null || true

rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"

hdiutil create -volname "Media Downloader" \
  -srcfolder "$STAGE" \
  -ov -format UDZO \
  "$ROOT/media-downloader-${VERSION}-${TARGET}.dmg"

ditto -c -k --keepParent "$APP" \
  "$ROOT/media-downloader-${VERSION}-${TARGET}-portable.zip"
