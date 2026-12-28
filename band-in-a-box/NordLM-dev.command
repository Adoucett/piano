#!/bin/bash
# NordLM dev launcher - active-development mode.
#
# Runs the backend on :8000 and the Vite dev server on :5173 concurrently.
# Vite proxies /api and /ws to the backend, and gives you hot-module-reload.
#
# CORS is open for http://localhost:5173 and http://127.0.0.1:5173, so the
# dev UI can hit the backend directly.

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

# --- Pick a JS package manager --------------------------------------------

JS_PM=""
if command -v bun >/dev/null 2>&1; then
    JS_PM="bun"
elif [ -x "$HOME/.bun/bin/bun" ]; then
    export PATH="$HOME/.bun/bin:$PATH"
    JS_PM="bun"
elif command -v npm >/dev/null 2>&1; then
    JS_PM="npm"
else
    echo "==> ERROR: bun or npm is required for dev mode."
    echo "    Install bun (https://bun.sh) or Node.js (https://nodejs.org), then re-run."
    exit 1
fi

if [ ! -d "frontend/node_modules" ]; then
    echo "==> Installing frontend dependencies (first run)..."
    (cd frontend && "$JS_PM" install)
fi

# --- Launch backend in background, Vite in foreground ---------------------

cleanup() {
    if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

echo "==> Starting backend on http://127.0.0.1:8000 (reload mode)..."
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload &
BACKEND_PID=$!

# Give the backend a beat to bind its port before Vite tries to proxy.
sleep 1

echo "==> Starting Vite dev server on http://127.0.0.1:5173..."
echo "==> Open http://127.0.0.1:5173 in your browser (it proxies /api and /ws to the backend)."

cd frontend
exec "$JS_PM" run dev
