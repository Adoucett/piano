#!/bin/bash
# Band Box as a desktop app, in its own window. Double-click it.
# BandBox.command does the same in the browser and needs no Electron.

set -e
cd "$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"

if [ ! -d ".venv" ]; then
    echo "==> Creating virtual environment (one-time setup)..."
    python3 -m venv .venv
fi
if ! .venv/bin/python -c "import mido, rtmidi, fluidsynth, numpy, appdirs, fastapi, uvicorn, websockets, multipart" 2>/dev/null; then
    echo "==> Installing backend dependencies (one-time setup)..."
    .venv/bin/python -m pip install -q -r backend/requirements.txt
fi

# Electron comes straight from its official release and must match the checksum
# Electron publishes. Its builds are not signed or notarized by Apple. macOS malware
# protection stays on: if it objects, stop and use BandBox.command instead.
VERSION="45.8.2"
DIST="electron/node_modules/electron/dist"
ELECTRON="$DIST/Electron.app"
if [ ! -x "$ELECTRON/Contents/MacOS/Electron" ] || [ "$(cat "$DIST/version" 2>/dev/null)" != "$VERSION" ]; then
    case "$(uname -m)" in
        arm64) ARCH=arm64; SUM=4b70082b29acbb746d1a0d4f20290ca7f988f2c07a29a2082b2b3b88bac79b1e ;;
        *)     ARCH=x64;   SUM=5f24b6b10fdc4c40ca1ff4927cc4f7f29a3743f63230a4970d10c282f5b8ab2f ;;
    esac
    echo "==> Downloading Electron $VERSION (one-time setup)..."
    TMP="$(mktemp -d)"
    trap 'rm -rf "$TMP"' EXIT
    curl -fL --progress-bar -o "$TMP/electron.zip" \
        "https://github.com/electron/electron/releases/download/v$VERSION/electron-v$VERSION-darwin-$ARCH.zip"
    echo "$SUM  $TMP/electron.zip" | shasum -a 256 -c -
    ditto -xk "$TMP/electron.zip" "$TMP/dist"
    rm -rf "$DIST"
    mkdir -p "$(dirname "$DIST")"
    ditto "$TMP/dist" "$DIST"
    [ -f "$DIST/version" ] || echo "$VERSION" > "$DIST/version"
    rm -rf "$TMP"
    trap - EXIT
fi

echo "Band Box is opening. Closing its window stops the band."
unset ELECTRON_RUN_AS_NODE
exec "$ELECTRON/Contents/MacOS/Electron" electron/bandbox.js "$@"
