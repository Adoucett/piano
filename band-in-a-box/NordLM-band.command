#!/bin/bash
# Live backing band: bass and brush drums that follow your playing.
# Double-click it, or run it with options, e.g.  ./NordLM-band.command --sim
# Setup for Logic is in LIVE_BAND.md.

set -e

SCRIPT_DIR="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
cd "$SCRIPT_DIR"

if [ ! -d ".venv" ]; then
    echo "==> Creating virtual environment (one-time setup)..."
    python3 -m venv .venv
fi

if ! .venv/bin/python -c "import mido, rtmidi, fluidsynth, numpy, appdirs" 2>/dev/null; then
    echo "==> Installing backend dependencies (one-time setup)..."
    .venv/bin/python -m pip install -q -r backend/requirements.txt
fi

exec .venv/bin/python -m backend.live_band "$@"
