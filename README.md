# Piano

Two instruments for a jazz pianist, in one repository.

- **[Band in a Box](band-in-a-box/)** — a live, reactive backing band (bass, brush
  drums and more) that follows you in real time through Logic Pro, in 32 styles. A
  local macOS tool. This is the active project.
- **[Étude](etude/)** — a browser practice app for scales, reading and rhythm, with
  live MIDI from the piano. Runs at <https://adoucett.github.io/piano/>.

How they fit together, and how the band works under the hood, is in
[ARCHITECTURE.md](ARCHITECTURE.md).

## Quick start

**Band in a Box** (needs macOS + Logic Pro + Python 3.11+):

```bash
cd band-in-a-box
./BandBox.command
```

**Étude** (needs Node 20+):

```bash
cd etude
npm install
npm run dev
```

## This repository

```
band-in-a-box/   the live backing band + control panel (Python, macOS)
etude/           the browser practice app (Vite + React + TypeScript)
ARCHITECTURE.md  how it all works, and an expert review of the approach
.github/         the Pages workflow that deploys Étude from etude/
```

The Étude site deploys automatically when `etude/**` changes on `main`; Band in a Box
is a local tool and is not deployed.

Built for and with Aaron Doucett, on a Nord Grand 2.
