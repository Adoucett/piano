#!/bin/bash
# NordLM launcher - double-click to start the backend (production mode).
#
# This script:
#   1) makes sure the backend Python venv exists + has deps,
#   2) builds the frontend if `frontend/dist/index.html` is missing or stale,
#   3) launches the FastAPI app on http://127.0.0.1:8000
#      (the backend serves the built frontend bundle from /).
#
# For active development with hot-reload, use NordLM-dev.command instead.

set -e

SCRIPT_DIR="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
cd "$SCRIPT_DIR"

# --- Python backend --------------------------------------------------------

if [ ! -d ".venv" ]; then
    echo "==> Creating virtual environment (one-time setup)..."
    python3 -m venv .venv
fi

source .venv/bin/activate

if ! python -c "import fastapi, uvicorn, mido, music21, numpy, appdirs" 2>/dev/null; then
    echo "==> Installing backend dependencies (one-time setup)..."
    pip install --upgrade pip -q
    pip install -r backend/requirements.txt
fi

export PYTHONPATH="$SCRIPT_DIR"

# --- Frontend build --------------------------------------------------------

# Pick a JS package manager. We try bun first (used during development),
# then npm. If neither is on PATH we keep going - we may already have a
# built dist/ from CI or a previous run.
JS_PM=""
if command -v bun >/dev/null 2>&1; then
    JS_PM="bun"
elif [ -x "$HOME/.bun/bin/bun" ]; then
    export PATH="$HOME/.bun/bin:$PATH"
    JS_PM="bun"
elif command -v npm >/dev/null 2>&1; then
    JS_PM="npm"
fi

if [ ! -f "frontend/dist/index.html" ]; then
    if [ -n "$JS_PM" ]; then
        echo "==> Building frontend with $JS_PM (first run only)..."
        (cd frontend && "$JS_PM" install && "$JS_PM" run build)
    else
        echo "==> WARNING: no bun or npm found and frontend/dist/index.html is missing."
        echo "    The backend will still start on http://127.0.0.1:8000, but"
        echo "    the UI will not be served. Install bun (https://bun.sh) or"
        echo "    npm (https://nodejs.org), then re-run this script."
    fi
fi

# --- Launch ----------------------------------------------------------------

echo "==> Launching NordLM backend on http://127.0.0.1:8000"
echo "==> Open http://127.0.0.1:8000 in your browser"
exec python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
