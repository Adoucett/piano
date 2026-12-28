"""Start Band Box: ``python -m backend.bandbox``.

Prints the address once it answers; ``--browser`` (what ``BandBox.command`` uses)
opens it too, in a window without tabs if Chrome is there.
"""
from __future__ import annotations

import argparse
import logging
import socket
import subprocess
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .server import make_app
from .songs import HOME
from .studio import Studio

PORT = 8765
CHROME = Path("/Applications/Google Chrome.app")


def free_port(first: int) -> int:
    for port in (*range(first, first + 20), 0):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise SystemExit("no free port")


def open_window(url: str) -> None:
    if CHROME.exists():
        if subprocess.run(["open", "-na", str(CHROME), "--args", f"--app={url}"], check=False).returncode == 0:
            return
    webbrowser.open(url)


def main() -> None:
    p = argparse.ArgumentParser(prog="bandbox", description="Control panel for the live band.")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--browser", action="store_true", help="open it in the web browser")
    p.add_argument("--silent", action="store_true", help="make no sound (for testing)")
    p.add_argument("--home", help="where songs and settings are kept")
    a = p.parse_args()
    logging.basicConfig(level=logging.WARNING)
    port = free_port(a.port)
    app = make_app(Studio(Path(a.home) if a.home else HOME, silent=a.silent))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", ws_max_size=2**20, timeout_graceful_shutdown=2))
    url = f"http://127.0.0.1:{port}"

    def when_ready() -> None:
        while not server.started:
            if server.should_exit:
                return
            threading.Event().wait(0.05)
        print(f"READY {url}", flush=True)
        if a.browser:
            open_window(url)

    threading.Thread(target=when_ready, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
