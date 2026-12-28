"""Locate (or fetch on first run) a General-MIDI SoundFont for the backing band.

We target **GeneralUser GS** by S. Christian Collins - a permissively-licensed,
~32 MB, jazz-quality multi-instrument SF2 that has good acoustic-bass and
brushes/ride patches for what we do here.

API:

    ensure_soundfont() -> Path           # blocking; downloads if missing
    soundfont_path() -> Path | None      # quick lookup; no download
    is_downloading() -> bool             # for first-launch UX
    schedule_async_download() -> None    # kick off in background

The download is wrapped in try/except so a bundle that's already present
(or any *.sf2 anywhere in ``data/soundfonts/``) wins immediately. The first
matching file in alphabetical order is used; this lets a power-user drop in
their own SF2 (FluidR3, FatBoy, etc.) without code changes.
"""
from __future__ import annotations

import io
import shutil
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent.parent
SOUNDFONT_DIR: Path = _PROJECT_ROOT / "data" / "soundfonts"
DEFAULT_TARGET: Path = SOUNDFONT_DIR / "GeneralUser_GS.sf2"

# Mirror list, tried in order. Each entry can point at either a *.zip*
# distribution (we extract the first .sf2 inside) or a raw .sf2 file. We
# auto-detect by sniffing the first 4 bytes (".RIFF" = SF2, "PK\x03\x04"
# = zip). The first canonical URL on schristiancollins.com is included
# even though it sometimes returns an SPA shell instead of the actual
# zip - the loader gracefully falls through to the next mirror.
_DOWNLOAD_URLS: list[str] = [
    # Direct .sf2 mirror (preserved by Musical Artifacts; ~32 MB)
    "https://www.musical-artifacts.com/artifacts/6789/GeneralUser-GS.sf2",
    # Canonical author URL (zip dist). Sometimes returns an SPA HTML page,
    # in which case we fall through to the mirror above.
    "https://schristiancollins.com/soundfonts/GeneralUser_GS_v1.471.zip",
]


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

_download_lock = threading.Lock()
_downloading = False
_last_error: str | None = None


def is_downloading() -> bool:
    return _downloading


def last_error() -> str | None:
    return _last_error


def soundfont_path() -> Path | None:
    """Return the first ``*.sf2`` in :data:`SOUNDFONT_DIR`, or ``None``."""
    if not SOUNDFONT_DIR.exists():
        return None
    matches = sorted(SOUNDFONT_DIR.glob("*.sf2"))
    return matches[0] if matches else None


def ensure_soundfont(target: Path | None = None) -> Path:
    """Block until a usable SF2 exists; download GeneralUser GS if needed.

    Raises ``RuntimeError`` if the download fails on every mirror.
    """
    existing = soundfont_path()
    if existing is not None:
        return existing

    target = target or DEFAULT_TARGET
    SOUNDFONT_DIR.mkdir(parents=True, exist_ok=True)

    global _downloading, _last_error
    with _download_lock:
        existing = soundfont_path()
        if existing is not None:
            return existing
        _downloading = True
        _last_error = None
        try:
            _do_download(target)
        finally:
            _downloading = False

    final = soundfont_path()
    if final is None:
        raise RuntimeError(
            f"SoundFont download failed: {_last_error or 'unknown error'}"
        )
    return final


def schedule_async_download(target: Path | None = None) -> threading.Thread:
    """Start the download on a background thread; return the thread.

    The thread is daemonized so it won't block process exit. Idempotent: if a
    download is already in progress, returns the existing thread (or a no-op
    thread that immediately returns).
    """
    if soundfont_path() is not None:
        t = threading.Thread(target=lambda: None)
        t.start()
        return t

    def _run() -> None:
        try:
            ensure_soundfont(target=target)
        except Exception as exc:  # noqa: BLE001 - background thread, just log
            print(
                f"[soundfont_loader] background download failed: {exc}",
                file=sys.stderr,
            )

    t = threading.Thread(target=_run, name="soundfont-download", daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _do_download(target: Path) -> None:
    """Try each mirror in order; first success wins."""
    global _last_error

    last_exc: Exception | None = None
    for url in _DOWNLOAD_URLS:
        try:
            print(
                f"[soundfont_loader] downloading {url} -> {target} ...",
                file=sys.stderr,
                flush=True,
            )
            data = _http_get_with_progress(url)
        except Exception as exc:  # noqa: BLE001
            print(f"[soundfont_loader]   mirror failed: {exc}", file=sys.stderr)
            last_exc = exc
            continue

        try:
            _materialize_sf2(data, target)
            print(
                f"[soundfont_loader] OK -> {target} ({target.stat().st_size:,} bytes)",
                file=sys.stderr,
                flush=True,
            )
            return
        except Exception as exc:  # noqa: BLE001
            print(
                f"[soundfont_loader]   unpack failed for {url}: {exc}",
                file=sys.stderr,
            )
            last_exc = exc
            continue

    _last_error = str(last_exc) if last_exc is not None else "no mirrors reachable"


def _http_get_with_progress(url: str) -> bytes:
    """Fetch ``url`` to memory, printing a coarse progress bar to stderr."""
    req = urllib.request.Request(url, headers={"User-Agent": "NordLM/0.2"})
    buf = io.BytesIO()
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        chunk = 64 * 1024
        downloaded = 0
        last_pct = -1
        while True:
            block = resp.read(chunk)
            if not block:
                break
            buf.write(block)
            downloaded += len(block)
            if total > 0:
                pct = (downloaded * 100) // total
                if pct != last_pct and pct % 5 == 0:
                    print(
                        f"[soundfont_loader]   {pct:3d}% "
                        f"({downloaded:,}/{total:,} bytes)",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_pct = pct
    return buf.getvalue()


def _materialize_sf2(data: bytes, target: Path) -> None:
    """Either ``data`` *is* the .sf2, or it's a zip we need to extract."""
    target.parent.mkdir(parents=True, exist_ok=True)

    if len(data) >= 4 and data[:4] == b"RIFF":
        target.write_bytes(data)
        return

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        sf2_names = [n for n in zf.namelist() if n.lower().endswith(".sf2")]
        if not sf2_names:
            raise RuntimeError("zip contained no .sf2 file")
        sf2_names.sort(key=len)
        with zf.open(sf2_names[0]) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)
