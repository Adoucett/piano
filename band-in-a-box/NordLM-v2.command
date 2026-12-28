#!/bin/bash
# NordLM v2 launcher.
#
# - Boots the v2 engine on http://127.0.0.1:8010
# - Kills any prior v2 process listening on that port (orphans cause
#   the "phantom audio" bug — multiple FluidSynth instances were running)
# - Opens the app in the default browser

set -e

SCRIPT_DIR="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
cd "$SCRIPT_DIR"

# Kill any running v2 process before starting a new one. Otherwise an
# orphaned uvicorn keeps the audio engine + master clock alive forever.
PRIOR_PID=$(lsof -nP -iTCP:8010 -sTCP:LISTEN 2>/dev/null | awk 'NR>1 {print $2; exit}')
if [ -n "$PRIOR_PID" ]; then
    echo "==> Killing prior NordLM v2 instance (pid $PRIOR_PID)"
    kill "$PRIOR_PID" 2>/dev/null || true
    sleep 1
    kill -KILL "$PRIOR_PID" 2>/dev/null || true
fi
# Belt-and-braces: every uvicorn pointed at backend.v2.main
pkill -f "uvicorn backend.v2.main" 2>/dev/null || true

if [ ! -d ".venv" ]; then
    echo "==> Creating Python virtual environment..."
    python3 -m venv .venv
fi

source .venv/bin/activate

if ! python -c "import fastapi, uvicorn, mido, rtmidi, appdirs, fluidsynth" 2>/dev/null; then
    echo "==> Installing backend dependencies..."
    pip install --upgrade pip -q
    pip install -r backend/requirements.txt
fi

export PYTHONPATH="$SCRIPT_DIR"

echo "==> Starting NordLM v2 on http://127.0.0.1:8010"
echo "==> Esc = panic / silence everything. Ctrl-C in this terminal stops the server."
open "http://127.0.0.1:8010" >/dev/null 2>&1 || true
exec python -m uvicorn backend.v2.main:app --host 127.0.0.1 --port 8010
