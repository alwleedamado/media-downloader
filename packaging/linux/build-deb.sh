#!/usr/bin/env bash
# Build a Debian package and a portable tarball from the PyInstaller output.
set -euo pipefail

VERSION="${1:?usage: build-deb.sh <version> [target]}"
TARGET="${2:-linux-x86_64}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_NAME="media-downloader"
DIST="$ROOT/dist/$APP_NAME"
PKG_ROOT="$ROOT/build/deb/${APP_NAME}_${VERSION}_amd64"

if [ ! -x "$DIST/$APP_NAME" ]; then
  echo "Missing PyInstaller output: $DIST/$APP_NAME" >&2
  exit 1
fi

rm -rf "$PKG_ROOT"
mkdir -p "$PKG_ROOT/DEBIAN" \
         "$PKG_ROOT/opt/$APP_NAME" \
         "$PKG_ROOT/usr/bin" \
         "$PKG_ROOT/usr/share/applications" \
         "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps"

cp -a "$DIST/." "$PKG_ROOT/opt/$APP_NAME/"

# The PyInstaller app keeps config/DB next to its executable. /opt is not
# writable for normal users, so the launcher redirects both into XDG dirs.
cat > "$PKG_ROOT/usr/bin/$APP_NAME" <<'LAUNCHER'
#!/bin/sh
set -eu
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/media-downloader"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/media-downloader"
mkdir -p "$CONFIG_DIR" "$DATA_DIR"
export MEDIA_DOWNLOADER_CONFIG="${MEDIA_DOWNLOADER_CONFIG:-$CONFIG_DIR/config.json}"
export MEDIA_DOWNLOADER_DB="${MEDIA_DOWNLOADER_DB:-$DATA_DIR/yt_playlists.db}"
exec /opt/media-downloader/media-downloader "$@"
LAUNCHER
chmod 755 "$PKG_ROOT/usr/bin/$APP_NAME"

install -m 644 "$ROOT/packaging/linux/media-downloader.desktop" \
  "$PKG_ROOT/usr/share/applications/$APP_NAME.desktop"
install -m 644 "$ROOT/packaging/linux/media-downloader.svg" \
  "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/$APP_NAME.svg"

cat > "$PKG_ROOT/DEBIAN/control" <<CONTROL
Package: $APP_NAME
Version: $VERSION
Section: video
Priority: optional
Architecture: amd64
Maintainer: Media Downloader <noreply@example.com>
Depends: libc6, libstdc++6, libgl1, libegl1, libxkbcommon0, libfontconfig1, libdbus-1-3, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1, libxkbcommon-x11-0
Recommends: ffmpeg
Description: Media Downloader
 Queue-first playlist and video download console powered by yt-dlp.
CONTROL
chmod 644 "$PKG_ROOT/DEBIAN/control"

dpkg-deb --build --root-owner-group "$PKG_ROOT" \
  "$ROOT/media-downloader-${VERSION}-${TARGET}.deb"

tar -czf "$ROOT/media-downloader-${VERSION}-${TARGET}-portable.tar.gz" \
  -C "$ROOT/dist" "$APP_NAME"
