# NordLM frontend

React + TypeScript + Tailwind + shadcn/ui app for NordLM v2. Talks to the
Python FastAPI backend at `http://127.0.0.1:8000` via REST + a single
WebSocket on `/ws/midi` for real-time MIDI in both directions.

## Quick start

The repo is set up to use **Bun** for the package manager + dev server
runtime. It installs in ~1.5 s and runs Vite faster than Node. If you'd
rather use npm, every script works there too — just swap `bun` for `npm`.

### One-time setup

```bash
# from the frontend/ directory
bun install      # or `npm install`
```

### Dev workflow

From the project root the easiest path is `./NordLM-dev.command`, which
spins up the backend on `:8000` and the Vite dev server on `:5173`
concurrently. Vite proxies `/api` and `/ws` to the backend so you can use
relative URLs everywhere.

If you'd rather run them by hand:

```bash
# terminal 1 (project root)
PYTHONPATH=. python -m uvicorn backend.main:app --port 8000 --reload

# terminal 2
cd frontend && bun run dev    # or `npm run dev`
```

Open `http://127.0.0.1:5173` for the dev UI, `http://127.0.0.1:8000/docs`
for the OpenAPI explorer.

### Production build

```bash
bun run build     # or `npm run build`
```

Outputs to `frontend/dist/`. The FastAPI app at `backend/main.py` mounts
`/assets` from `dist/assets/` and serves `dist/index.html` at `/`, so
`./NordLM.command` will just work after a build.

## Why bun

- Cold install of Phase 2's dependency tree: **~1.5 s** with bun vs
  ~25–30 s with npm on the same machine.
- Drop-in compatible — `package.json` scripts are identical.
- npm still works as a fallback (the launcher detects either).

## Project layout

```
frontend/
├── index.html                    # Vite entry; loads Inter + Bravura fonts
├── package.json
├── vite.config.ts                # /api + /ws proxy to localhost:8000 in dev
├── tailwind.config.ts            # design tokens, animations, dark theme
├── tsconfig*.json                # strict TS, path alias @/* -> src/*
└── src/
    ├── main.tsx                  # mounts <App/>
    ├── App.tsx                   # three-pane shell + mode router
    ├── index.css                 # tailwind directives + HSL theme vars
    ├── lib/
    │   ├── api.ts                # typed REST client + wsUrl()
    │   └── utils.ts              # cn(), midi helpers, degreeLabel()
    ├── stores/                   # Zustand state
    │   ├── session.ts            # current mode, active standard, scale tints
    │   ├── midi.ts               # WS state, held pitches, recent events
    │   └── playback.ts           # transport, BPM, style, current bar/beat
    ├── hooks/
    │   ├── useMidiWs.ts          # auto-reconnecting /ws/midi client
    │   ├── useApi.ts             # useStandards, useStandard, useChordDetect, ...
    │   └── useWebAudioClick.ts   # sample-accurate metronome (5 presets)
    ├── components/
    │   ├── shell/                # TopBar, SideNav, NowPlaying, StatusBar
    │   ├── viz/                  # PianoKeyboard, PianoRoll, ChordReadout
    │   ├── standards/            # StandardsBrowser + right-rail preview
    │   └── ui/                   # shadcn/ui primitives
    └── types/                    # shared type declarations
```

## Design system

Dark theme by default (the `<html>` element ships with `class="dark"`).

- **Background:** zinc-950 (`hsl(240 6% 6%)`)
- **Foreground:** zinc-100 (`hsl(240 5% 96%)`)
- **Card / surface:** zinc-900 (`hsl(240 5% 9%)`)
- **In-scale / correct:** `text-scale` / `bg-scale` — teal-400 (`hsl(174 72% 56%)`)
- **Current / target:** `text-target` / `bg-target` — amber-400 (`hsl(43 96% 56%)`)
- **Wrong:** `text-wrong` / `bg-wrong` — rose-400 (`hsl(351 95% 71%)`)
- **Play state:** `text-playstate` / `bg-playstate` — emerald-500 (`hsl(160 84% 39%)`)
- **Primary accent:** teal-400 (same as scale highlight)

Typography:

- **Inter** for all UI text (loaded from rsms.me)
- **Bravura Text** for chord symbols, accidentals, etc. (`font-bravura`)
- **JetBrains Mono / system mono** for numeric / progression text

Spacing + accessibility:

- 44 px minimum tap targets on `Button` / icon buttons (`h-11 w-11`)
- Full keyboard shortcuts: `Space` play/pause, `1`–`5` switch modes, `,` settings
- All `Radix` primitives ship with the expected ARIA attributes

## Component contracts (for Phase 3)

These are the seams Phase 3 plugs into without changing the Phase 2 surface:

- **`<PianoKeyboard heldVelocities scaleHighlight targetPitches wrongFlash scaleRoot />`**
  Pure SVG. `targetPitches` is the bright-amber "play me next" set —
  set it from the lesson runner. Bumping `wrongFlash` triggers a red overlay
  flash; treat it as an incrementing counter, not a boolean.
- **`<PianoRoll />`** — driven by `useMidiStore`, no props needed.
- **`<ChordReadout compact />`** — debounced auto-detect from `useMidiStore`
  via `useChordDetect`.
- **`useSessionStore`** — `activeStandard`, `scaleRoot`, `scaleHighlight`
  drive every viz. Phase 3 ChordChart should write to these when the bar
  changes so the keyboard auto-tints.
- **`usePlaybackStore`** — `currentBar`/`currentBeat`/`currentChord` are
  the contract for whatever drives playback (Phase 3 chord chart + Phase 4
  master clock).

## Smoke test

```bash
bun install
bun run build
# In another terminal:
PYTHONPATH=.. python -m uvicorn backend.main:app --port 8000

curl http://127.0.0.1:8000/                              # index.html
curl -I http://127.0.0.1:8000/assets/index-*.js          # 200
```

## Common gotchas

- The Inter / Bravura fonts come from CDN URLs in `index.html`. If you're
  packaging for offline distribution (Phase 6 Electron), swap them for
  bundled npm packages (`@fontsource/inter`, `@svgmoji/bravura`).
- `useMidiWs` reconnects automatically with exponential backoff. The
  `MidiHub` on the backend handles multiple subscribers (one per tab),
  so opening two tabs is fine.
- The Standards table virtualizes — don't be surprised when the DOM only
  has 30 rows for 1460 standards.
