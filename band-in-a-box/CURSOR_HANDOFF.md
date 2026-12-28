# Handoff: Band Box, from control panel to instrument

Written 27 December 2026 for an agent in Cursor. Read this, then `BAND_BOX.md` (using it) and `LIVE_BAND.md` (Logic setup).

## The idea

Two instruments, one performance.

- **The MacBook is an instrument.** It holds a band of independent musicians. Each has its own ears, mood and habits. They play into Logic, live.
- **The Nord Grand 2 is the other instrument**, and the master controller: MIDI in from it, and MIDI out to it when wanted.
- Playing and recording come first. This is not a teaching app.

## The player

- Aaron plays percussive, chord-based, human piano. **The player leads and the band follows.**
- Never quantize the player's take. Loose, human timing is the point.
- Prefers fast, reusable tools and one-click launching.

## Rules

1. Do not modify anything in `The Vigilante - Trio/`. It is a finished piece.
2. This folder is **not under version control**. Ask Aaron to start a git repository or make a copy before a long unattended run. Do not commit unless asked.
3. Do not send notes into Logic, or change a Logic project, without asking. Use `./BandBox.command --silent` or the offline tests.
4. Leave Electron out of it. On 27 December macOS blocked `electron/node_modules/electron/dist/Electron.app` as malware and removed it. Whether that was a false alarm is unknown. Do not reinstall it or work around the block; that is Aaron's decision. `NordLM-electron.command` will not work until then. Band Box runs in the browser.
5. Keep all tests passing (commands at the end), and add tests for what you add.
6. Say what was measured and what was only assumed. Nobody has yet judged the 32 styles by ear.

## What exists

```
Nord ──MIDI──> band process ──> player_window (what the player is doing)
                    │                 │
                    │           ReactiveBand._decide  → one Intent per bar, for everybody
                    │                 │
                    │        Bassist · Drummer · parts (keys, guitar, pad, lead, perc)
                    │                 │
              master_clock ──> mixer ──> Logic (virtual port "Live Band") or built-in sounds
                    │
            JSON lines on stdin/stdout
                    │
                studio.py ──> server.py ──WebSocket──> static/ (the page)
```

| File | Job |
|---|---|
| `backend/engine/style_reactive.py` | `ReactiveBand`, `Tweaks`, `Intent`: how the band listens and decides |
| `backend/engine/bassist.py`, `drummer.py` | the improvising jazz players |
| `backend/engine/groove.py`, `genres.py` | pattern players, and the 32 styles built from them |
| `backend/engine/player_window.py` | touch, density, accents, swing and space, from the Nord |
| `backend/engine/master_clock.py` | time; writes the next bar about 0.9 beat ahead |
| `backend/bandbox/` | the app: band process, state, server, songbook, listening, page |
| `logic-arranger/` | reads and writes Logic projects offline (own environment and tests) |
| `scale-trainer/` | Aaron's practice app Étude ([repository](https://github.com/Adoucett/Piano), [site](https://adoucett.github.io/piano/)) |

Measured with a private MIDI loopback: notes leave a median of 0.06 ms late, worst 0.25 ms; the kick answers an accent in under 1 ms. That is MIDI only. What the player feels is mostly Logic's audio buffer, so "zero latency" means keeping that buffer small and never adding work to the band process.

## Wish list, in order

### 1. Every musician an independent engine
Today `_decide` makes one `Intent` and every player obeys it. They share one heat, one busyness and one mood.

- Add a `Musician`: its own random source, memory, personality and `decide(stage)`.
- Add a shared `Stage`: what the player is doing, what each musician played in the last bars, what each says it is about to do (fill, build, drop out), and the form.
- Each musician reads the stage, forms its own opinion and publishes it. Bass and drums settle first, the rest react to them.
- Keep one process and one clock. Separate processes per musician would add timing risk and buy nothing musically.
- **Do it in steps.** First wrap the present players so output is note-for-note the same with neutral personalities, and prove it with a fixed-seed test. Then let them differ.
- Done when: two bass personalities give clearly different lines on one tune; muting the drummer changes what the bass does; time and tests are as good as before.
- **Step one is done (27 Dec).** `backend/engine/musician.py` adds `Musician`, `Stage` and a neutral `Personality`. `ReactiveBand._hire` now hires a musician per player, and `bar_events` lets bass and drums settle first and each publish to a shared `Stage`. Output is proven note-for-note unchanged by `backend/tests/test_same_notes.py`; a bar still writes in ~1.85 ms median.
- **Two things the next step must face.** (a) Every player draws from one `self._rng` in a fixed order, so giving each its own dice *will* change the music; re-record the fingerprint on purpose (`SAME_NOTES_RECORD=1`). (b) The band cannot see the mixer's mutes yet; "mute the drummer and the bass changes" needs that fed in from `backend/bandbox/mixer.py`.

### 2. Personality and mood
- Per musician: confidence, listens to (player, drums, bass, itself), busyness, risk, time feel (ahead or behind, in ms), register, patience, memory for motifs.
- Mood drifts over a set and is nudged by the player: play hard for a chorus and the drummer warms up.
- `Tweaks` are band-wide now. Keep them as the "whole band" knobs and add the same per musician.
- Page: click a musician in the mixer for their personality. A few named presets each. Describe them by behaviour, not as real musicians.

### 3. The Nord as master controller
- **In:** the band already uses notes, touch and the sustain pedal (to tell a held chord from space). Everything else the Nord sends is ignored. Add "learn" for pedals and buttons: next section, ending, trade fours, drop the drums, tap tempo.
- Low-register gestures to cue the band. The lowest key already starts and stops it.
- **Out:** optional parts to the Nord on a chosen channel. Guard against notes echoing back in as if the player had played them.
- Survive unplugging in the middle of a song (reconnecting exists; test it on the real thing).
- Find out what the Nord Grand 2 sends and accepts from its manual before designing this.

### 4. Recording
- One button records the player and every musician as MIDI, with tempo map, chart, seed and settings, in `data/bandbox/takes/`.
- "Keep the last five minutes": always recording, saved only when asked.
- Export a multitrack MIDI file with the take exactly as played.
- Replay a take with a different band: `backend/midi/simulated_player.py` already replays takes through the live input.
- Audio stays in Logic. Offer a checklist first; sync by MIDI clock or MIDI Time Code second.
- After a take, optional facts about it (early or late, swing, touch). `scale-trainer/src/practice/matcher.ts` has early/late scoring to borrow from.

### 5. Logic's Session Players (an experiment, not a promise)
- Apple documents that a Session Player region follows its own chords or the project's **Chord track**, and that regions can be converted to MIDI. The [iPad guide](https://support.apple.com/guide/logicpro-ipad/lpipc614f032/ipados) says dragging a MIDI region to the Chord track analyses it into chords. Check the same on the Mac; Logic 12.2 is installed here.
- No documented way was found to drive them live from outside. Assume they are **not** reactive until shown otherwise.
- Try, in this order, each on a copy of a project:
  1. Export a song from Band Box as block chords in a MIDI file, put it on the Chord track, and add a bass and keyboard player.
  2. If that works, see whether `logic-arranger` can write the Chord track itself. The format is undocumented, so read back and verify every write.
  3. Convert good results to MIDI and compare them with our players for feel.
- Best use is probably polished backing for a recording, while our musicians do the live playing.

### 6. Borrow from Étude
The `scale-trainer/` files checked are identical to the repository's.
- `theory/catalog.ts` and `theory/engine.ts`: which scales fit which chords, spelled well. The soloing and bass players need this; port the data to Python.
- `exercises/patterns.ts`: enclosures, bebop lines, guide tones. Vocabulary for a soloist who can trade with the player.
- `teachers/`: one file per style, found automatically. A good shape for personalities.
- Leave its sound and MIDI code; the band's own is ahead of it.

### 7. Versatility
- Sets: an order of songs that flow into each other, with the band remembering the evening.
- More instruments through Logic: a template project with a track for every channel in `BAND_BOX.md`.
- Tempo that can breathe with the player, as an option. It is fixed today. This is the hardest item here; prototype it offline against recorded takes.
- Better chords from recordings: finds about nine roots in ten on our own renders, about half on a dense real take. The training scripts were temporary, so recreate them. The missing training material is slash chords and real recordings.

## Playing and usability, next

Ten ideas to turn a backing track that listens into a band you lead. **1 and 2 are the
priorities** once the independent-musicians step is further along; the rest are roughly
in order. None is built. Before any of it, play a few tunes in five or six styles and
say what feels wrong, because only the machine has judged this band so far.

### Playing
1. **Start by playing.** You vamp for two bars, the band catches your tempo and feel and comes in. No count-in, no click. (Today the tempo is fixed and set before you play.)
2. **Follow your harmony, not just the chart.** The band hears touch, rhythm and space, but its notes come from the written chords. If you reharmonise or sit on a pedal, the bass should hear it and go with you. The hard part is telling a deliberate substitution from a passing note, so test it on recorded takes before it plays live. The `Stage` from step one is where a heard chord would be published for every musician.
3. **Jam with no chart.** Loop a few bars, the band learns the changes and joins in, and the loop is saved as a song.
4. **React within the bar.** Accents and gaps already get an instant answer; bigger shifts in energy or density still wait for the next bar. Rewriting the rest of the current bar would make a sudden drop or build feel shared.
5. **A band that remembers.** The drummer brings back a rhythm you played two choruses ago; habits of yours carry over between sessions. The per-musician `memory` from step one is the start of this.

### Using it
6. **"More like that."** Tap a pedal when the band does something great; it saves that moment and its settings and leans that way in future.
7. **Stage view.** A dark screen showing only the current chord, the next one, and where you are in the form, readable from the bench.
8. **Soundcheck button.** One click checks the Nord, Logic, armed tracks and channels, then says what is wrong in plain words.
9. **Never go silent.** If Logic quits mid-tune, the built-in sounds take over on the next beat.
10. **Measure the real delay.** Time it from key press to sound leaving the speakers, so we fix whatever is actually slow. The MIDI numbers above are only part of the story.

## Known gaps

- A real YouTube download has not been tried. Link reading, and the same path with a local file, work.
- The floating "Sidecar" window needs Chrome and is untested there.
- Built-in sounds were rendered to files and the output opens, but nobody has listened to all 32 styles.
- The older app (`backend/main.py`, `frontend/`) still plays some songbook repeats too many times. The fix is `backend/analysis/ireal_form.py`; only the live band uses it.
- The songbook has chords and form, no melodies.

## Tests

```bash
.venv/bin/python -m pytest -q backend/tests
```
```bash
cd logic-arranger && .venv/bin/python -m pytest -q
```

150 and 8 tests, all passing on 27 December 2026. New since the first handoff:
`backend/tests/test_same_notes.py` (the fingerprint that holds the band's output still;
re-record on purpose with `SAME_NOTES_RECORD=1`, time a bar with `SAME_NOTES_TIME=1`) and
`backend/tests/test_musicians.py` (the musician seam).

## Where to start

Step one of item 1 is done. Next is the first audible step: give each musician its own
random source and let two bass and two drum personalities differ, then feed the mixer's
mutes into the band. Expect the music to change, and re-record the fingerprint on purpose.
