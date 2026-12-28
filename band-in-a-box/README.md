# Band in a Box

A live, reactive backing band that follows you on piano, in real time, through Logic
Pro. You play a Nord Grand 2 (or any MIDI keyboard); the Mac plays bass, brush drums
and other instruments that listen to your touch, timing, space and accents and play
along over known chord charts, in 32 styles.

This is a **local macOS tool**, not a website. For the browser practice app that ships
from this repo, see [`../etude`](../etude). How the two relate is in
[`../ARCHITECTURE.md`](../ARCHITECTURE.md).

> The MacBook is one instrument (the band, the DAW and the sounds). The Nord is the
> other, and the master controller. The player leads; the band follows, and is never
> quantised.

## What you need

- macOS with **Logic Pro** (built for 12.2) for the good sounds. Without Logic it
  falls back to a built-in synth.
- **Python 3.11+** (3.12 recommended).
- A MIDI keyboard. A Nord is auto-detected; any USB MIDI keyboard works.

## Run it

Everything is one-click. From this folder:

```bash
./BandBox.command      # the control panel, opens in your browser
```

The first launch makes a `.venv` and installs the Python dependencies
(`backend/requirements.txt`); later launches just start. Keep the Terminal window
open while you play. There is also a terminal-only band:

```bash
./NordLM-band.command        # asks for a tune and tempo, counts in, loops
./NordLM-band.command --sim  # no keyboard needed: replays a recorded take
```

To try the control panel with **no MIDI sent to Logic** (safe for development):

```bash
./BandBox.command --silent
```

Full control-panel guide: [`BAND_BOX.md`](BAND_BOX.md). Logic setup (tracks, MIDI
channels, the `Live Band.logicx` template): [`LIVE_BAND.md`](LIVE_BAND.md).

## Logic setup, in short

On a new Mac, first install the custom brush swirl instrument, then open the project:

```bash
mkdir -p ~/Music/"Audio Music Apps"/"Sampler Instruments"
cp "Live Band/Sampler Instruments/Vigilante Brush Swirl.exs" ~/Music/"Audio Music Apps"/"Sampler Instruments"/
```

It plays samples from Logic's own Drum Kit Designer library. That library, Studio Bass
and Studio Piano must be downloaded in Logic (Sound Library). Logic setup on a second
Mac has not been tested yet.

Open `Live Band/Live Band.logicx`. It has a track per player, each armed and set to
its own MIDI **In** channel (piano 1, bass 2, drums 10, swirl 11). The band sends to
the virtual CoreMIDI port **Live Band**. Details, including the other instrument
channels, are in [`LIVE_BAND.md`](LIVE_BAND.md).

## Layout

| Path | What it is |
|---|---|
| `backend/engine/` | the band: `style_reactive.py` decides, `bassist.py`/`drummer.py` improvise, `groove.py`/`genres.py` are the 32 styles, `player_window.py` listens, `master_clock.py` keeps time, `musician.py` is the per-player seam |
| `backend/bandbox/` | the Band Box app: `band.py` (band process), `studio.py` (state), `server.py` (local server), `songs.py` (1,460 standards), `listen.py` (hear a recording), `static/` (the page) |
| `logic-arranger/` | reads and writes Logic projects offline (its own venv and tests) |
| `frontend/` + `backend/main.py` | the older NordLM app: a two-way bridge between the piano and an LLM (see [`SYSTEM_PROMPT.md`](SYSTEM_PROMPT.md)) |
| `Live Band/` | the Logic template the band plays into |
| `data/jazz1460.txt.rtf` | the iReal "Jazz 1460" songbook source |

## Tests

```bash
python3 -m venv .venv && .venv/bin/python -m pip install -r backend/requirements.txt pytest httpx
.venv/bin/python -m pytest -q backend/tests          # the band and the app
```

The `logic-arranger` tests need the finished *Vigilante* Logic project, which is not in
this repository, so they do not run from a clone.

The band's output is pinned by `backend/tests/test_same_notes.py`: a fingerprint per
bar across 32 styles and the tricky cases, so a refactor can prove it changed nothing
you can hear. Re-record it on purpose with `SAME_NOTES_RECORD=1`.

## Where it is going

The roadmap and the rules for working on this (hands off the finished trio, never
quantise the player, don't send notes to Logic without asking) are in
[`CURSOR_HANDOFF.md`](CURSOR_HANDOFF.md).
