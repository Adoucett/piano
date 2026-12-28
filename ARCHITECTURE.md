# Architecture

How the two apps in this repository are built, with the live band described in
enough detail to work on it, and an expert review of the approach.

## Two instruments, one repository

```
piano/
├── band-in-a-box/   a live backing band, local on a Mac, playing into Logic Pro
└── etude/           a browser practice app, deployed to GitHub Pages
```

They share a player (a Nord Grand 2) and a sensibility, but no code: Étude is a Vite +
React + TypeScript site; Band in a Box is Python speaking CoreMIDI. The Pages workflow
in [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) builds only `etude/`.

The rest of this document is about Band in a Box, which is where the hard parts are.

## The idea

You play piano. The Mac is a whole band — the players, the DAW and the sounds — that
listens to you and plays along, live, over a known chord chart. The player leads and
the band follows, and the player's take is never quantised: loose, human timing is the
point. Latency has to be small and steady, so the design spends its whole effort on
keeping the timing path short.

## The shape of it

```
Nord ──MIDI──▶ band process ──▶ player_window        (what the player is doing)
                    │                 │
                    │     ReactiveBand._decide ──▶ one Intent per bar, for everybody
                    │                 │
                    │     Musician(bass) · Musician(drums) · Musician(parts…)
                    │                 │   each reads a shared Stage
                    │                 ▼
              master_clock ──▶ mixer ──▶ Logic ("Live Band" port) or a built-in synth
                    │
            JSON lines on stdin / stdout
                    │
                studio.py ──▶ server.py ──WebSocket──▶ static/ (the control panel)
```

### Processes, and why

The band runs in **its own OS process** ([`backend/bandbox/band.py`](band-in-a-box/backend/bandbox/band.py)),
talking to the control panel over JSON lines on stdin/stdout. Nothing the screen does —
a WebSocket stall, a slow redraw — runs in the band's
process. The process ends when its stdin
closes, so it can never outlive the app.

Inside the band process, [`realtime.py`](band-in-a-box/backend/engine/realtime.py) asks
macOS for real-time scheduling, and [`master_clock.py`](band-in-a-box/backend/engine/master_clock.py)
runs the clock.

### The clock

`MasterClock` keeps one grid of time. It writes each bar **about 0.9 of a beat before
its barline** (a heap of pending events, `lookahead_beats = 0.9`), and fires events by
sleeping until just before each one, then spinning the last ~1.5 ms so the OS scheduler
cannot make it late. Measured over a private MIDI loopback: notes leave a **median
0.06 ms late, worst 0.25 ms**. That is the MIDI path only; what the player feels is
mostly Logic's audio buffer, so "zero latency" means keeping that buffer small and
never adding work to this process.

### Listening

[`player_window.py`](band-in-a-box/backend/engine/player_window.py) turns the incoming
notes into a reading of the player: touch (against the player's own learned normal),
density (attacks per bar), where the off-beats fall (swing), silence vs. a held chord
(the sustain pedal is used), accents, register and how low the left hand is sitting.

### Deciding, at three speeds

[`style_reactive.py`](band-in-a-box/backend/engine/style_reactive.py) is the band. It
reacts at three speeds:

- **A bar ahead.** Just before each barline, `ReactiveBand._decide` reads the player
  and settles one `Intent` for the bar — how hard, how busy, the feel, the swing, the
  bass mode, the drum mode, whether a fill is due, where the form is. Then each player
  plays that bar.
- **Inside the bar.** `checkpoint` runs twice a beat: a gap in the player's line gets
  an answer in the player's own rhythm, and the answer stops the moment the player
  comes back in. `shape` sees every note just before it sounds and matches its loudness
  to how the player is playing at that instant.
- **At once.** `react` fires on a note-on: a sharp accent gets the kick with it (and a
  big one a crash), in well under a millisecond.

### The players

Bass and drums improvise; the other instruments play written grooves.

- [`bassist.py`](band-in-a-box/backend/engine/bassist.py) plans a line **three bars
  ahead** with a small beam search — weighing where each note sits in the chord, how it
  moves from the last, and how it leads into the next chord — then plays one bar of it
  as walking, two-feel, broken time or a pedal. It avoids repeating bars it played
  lately and locks in with accents the player keeps repeating.
- [`drummer.py`](band-in-a-box/backend/engine/drummer.py) keeps time, comps in phrases
  with a brush and stick vocabulary, feathers the kick, marks the form with fills that
  land on the downbeat, trades fours and can take a solo. Every stroke carries a layer
  tag so a later stage can soften or drop one hand.
- [`groove.py`](band-in-a-box/backend/engine/groove.py) plays the pattern-based
  instruments (keys, guitar, pad, lead, percussion) for the styles that are not the
  jazz trio, voice-leading the chords and making room for the player.
- [`genres.py`](band-in-a-box/backend/engine/genres.py) defines the **32 styles**, each
  as the instruments, feels, tempos and grooves that make it.
- [`harmony.py`](band-in-a-box/backend/engine/harmony.py) reads chord symbols, including
  altered and extended jazz chords, into tones, scale and useful intervals.

### One musician each (the current direction)

The band is being pulled apart into independent musicians. Step one is done:
[`musician.py`](band-in-a-box/backend/engine/musician.py) adds a `Musician` (a slot, the
engine that makes its notes, a `Personality`, and a short memory), a `Stage` (what the
player is doing, where the form is, the shared plan, and what each musician just played
or announced), and a neutral `Personality`. `ReactiveBand` now hires a musician per
player, bass and drums settle first, and each publishes to the stage. Today every
musician is neutral, so the band sounds **note-for-note** as it did — pinned by
[`test_same_notes.py`](band-in-a-box/backend/tests/test_same_notes.py). The next step
gives each its own random source and a real personality, and the music will change.

### Out to Logic

[`mixer.py`](band-in-a-box/backend/bandbox/mixer.py) sends each player to its channel on
the virtual CoreMIDI port **Live Band**, which the `Live Band.logicx` template receives,
one instrument per track. The template covers piano, bass, drums and brush swirl; other
instruments use built-in sounds unless you add tracks. If Logic is closed at the start,
the band uses a built-in synth. It does not yet switch over if Logic quits mid-tune.

## Band Box, the control panel

[`server.py`](band-in-a-box/backend/bandbox/server.py) serves a single page
([`static/`](band-in-a-box/backend/bandbox/static)) to this computer only, over a
WebSocket for the playhead and meters and REST for the library.
[`studio.py`](band-in-a-box/backend/bandbox/studio.py) holds the state (song, style,
mix, tweaks) and drives the band process. The songbook is 1,460 iReal standards
([`songs.py`](band-in-a-box/backend/bandbox/songs.py), from
[`data/jazz1460.txt.rtf`](band-in-a-box/data/jazz1460.txt.rtf)), plus 71 common
progressions, plus anything you type, drop in as audio, or paste as a link —
[`listen.py`](band-in-a-box/backend/bandbox/listen.py) hears a recording for its tempo,
bar lines, key and chords.

## Keeping it honest

- `backend/tests/test_same_notes.py` — a fingerprint of the band's output across 32
  styles and the tricky cases, so a change proves it altered nothing unintended.
  Re-record on purpose with `SAME_NOTES_RECORD=1`; time a bar with `SAME_NOTES_TIME=1`
  (median ~1.85 ms on an M2 Max).
- `backend/tests/test_live_band.py` — reaction, timing and no hanging notes.
- `backend/tests/test_musicians.py` — the musician/stage seam.
- `backend/tests/test_bandbox.py` — the app, songbook and listening.
- `logic-arranger/` has its own venv and tests for the offline Logic file work.

## Expert review of the approach

Three AI reviewers, each given a specialist role, read the code on 27 December 2026.
They did not hear the band. Musical points are opinions to test by ear.

### Agreed

- Keep one process and one clock for sending notes. Independent musicians should be
  independent planners, not independent clocks.
- One plan per bar with three reaction speeds suits a live band.
- The musicians do not listen to each other yet. The `Stage` exists, but nothing reads it.

### Using the Mac

The band uses about one core, which is right for sending notes. Python threads would not
speed up planning. If planning outgrows its time, move it to separate processes that hand
over finished bars early. Today a bar takes about 1.9 ms to write.

One timing run had a single 9.6 ms bar. The reviewer suspected garbage collection and
ranked disabling it first. **That was tested and not supported:** over nine runs of 3,000
bars, the longest collection was 0.02 ms, turning it off made no difference, and the worst
bar was 2.4 ms. The spike did not recur and its cause is unknown. Writing a bar shares a
thread with sending notes, so a slow one could delay a note.

### Suggested order of work

1. Separate random sources, mixer mutes visible to the band, and musicians that read the
   `Stage`: simpler bass under fills, kick feathering that follows the bass.
2. Bass: a higher ceiling than D#3, leaps of a sixth, thirds as targets, dead notes.
3. Richer chords for the comping parts. `voicings.py` has quartal and thirteenth voicings
   that the live band does not use.
4. Rewrite the rest of the current bar after a big change in energy.
5. Pushes, shots, holds and rests written in the chart; fills that suit each style.
6. Start by playing, then tempo that follows. Prototype on recorded takes.
7. Small style fixes: gypsy jazz has brushes despite "no drums needed"; modal should use
   quartal chords; samba needs a second surdo.

Keep the 32 styles in Python, but check them when they load. A separate style file format
is worth it only when people who do not code want to write styles.

## Band in a Box: the AI and recordings

None of this runs in the band process, and nothing that plays waits for it.

- [`talk.py`](band-in-a-box/backend/bandbox/talk.py): a typed request or a YouTube link becomes checked changes to the same controls the page has, at the next four bars, with undo.
- [`leader.py`](band-in-a-box/backend/bandbox/leader.py): every phrase, a report of the pianist's notes ([`hearing.py`](band-in-a-box/backend/bandbox/hearing.py)) goes to Gemini; the answer steers the next phrase and may start an idea ([`ideas.py`](band-in-a-box/backend/engine/ideas.py)).
- [`director/`](band-in-a-box/backend/director): the Gemini calls, each in a process of its own. The key comes from the macOS Keychain or `GEMINI_API_KEY`, never from a file.
- [`listen.py`](band-in-a-box/backend/bandbox/listen.py) and [`recording.py`](band-in-a-box/backend/bandbox/recording.py): tempo, chords, swing and melody from sound, laid along the written chart. [`playalong.py`](band-in-a-box/backend/bandbox/playalong.py) rehearses with a recording in silence.
- Tests: `BANDBOX_SILENT=1 python -m pytest backend/tests`, run from `band-in-a-box/`; no network, no MIDI. What was measured and what is open: [`IMPLEMENTATION_LOG.md`](band-in-a-box/IMPLEMENTATION_LOG.md).
