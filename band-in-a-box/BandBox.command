#!/bin/bash
# Band Box: the control panel for the live band. Double-click it.
# Everything it does is described in BAND_BOX.md.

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

echo "Band Box is opening in your browser. Keep this window open while you play;"
echo "closing it (or Ctrl-C) stops the band."
exec .venv/bin/python -m backend.bandbox --browser "$@"
