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
4. Take care with Electron. On 27 December macOS blocked the old copy (31.7.7) as malware and removed it; whether that was a false alarm is unknown. Later that day `BandBox-app.command` and `electron/bandbox.js` were added, and version 45.8.2 was put in its place, checked against a checksum. If macOS objects again, stop and use `BandBox.command`. Never work around the block.
5. Keep all tests passing (commands at the end), and add tests for what you add.
6. Say what was measured and what was only assumed. Nobody has yet judged the 32 styles by ear.

## What exists

```
Nord ──MIDI──> band process ──> player_window (what the player is doing)
                    │                 │
                    │           ReactiveBand._decide  → one Intent per bar, the shared plan
                    │                 │
                    │        Musician.decide → each bends it its own way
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
| `backend/engine/musician.py` | `Musician`, `Stage`, `Personality` and the presets: who plays, in what mood, listening to whom |
| `backend/engine/bassist.py`, `drummer.py` | the improvising jazz players |
| `backend/engine/groove.py`, `genres.py` | pattern players, and the 32 styles built from them |
| `backend/engine/player_window.py` | touch, density, accents, swing and space, from the Nord |
| `backend/engine/master_clock.py` | time; writes the next bar about 0.9 beat ahead |
| `backend/bandbox/` | the app: band process, state, server, songbook, listening, page |
| `logic-arranger/` | reads and writes Logic projects offline (own environment and tests) |
| `scale-trainer/` | Aaron's practice app Étude ([repository](https://github.com/Adoucett/Piano), [site](https://adoucett.github.io/piano/)) |

Measured with a private MIDI loopback: notes leave a median of 0.06 ms late, worst 0.25 ms; the kick answers an accent in under 1 ms. That is MIDI only. What the player feels is mostly Logic's audio buffer, so "zero latency" means keeping that buffer small and never adding work to the band process.

## Wish list, in order

### 1. Every musician an independent engine (done 28 Dec)
- Each musician has its own dice, so changing one leaves the others' notes exactly as they were.
- The band still agrees on one plan a bar. `Musician.decide(stage)` then bends it by personality, mood, and what the others are doing.
- Bass settles first, then drums, then the rest. A bassist who listens to the drummer waits, and the drums go first.
- The mixer's on/off reaches the band (`Mixer.present`). Without a drummer the bass walks and plays more; without a bass the kick gets louder; nobody trades fours with an absent drummer. Solo is ignored on purpose.
- Proof that neutral musicians are unchanged: `test_same_notes.py` hands them the old shared dice and compares with the first fingerprint. **It was never re-recorded, so do not re-record it** unless the neutral band is meant to change.
- Still one process and one clock. Not done: musicians announcing a fill or build *before* they play it.

### 2. Personality and mood (first version done 28 Dec)
- Presets are in `PERSONALITIES`: five for bass, five for drums, four for the others. The ids are saved in `settings.json` as `players`; add, but do not rename.
- What a personality has: busyness, energy, risk, time feel, register, patience, confidence, moodiness, and whose rhythm it answers.
- Mood drifts with the music over about a chorus and is kept through a style change. It starts again with every tune.
- Measured, not heard: in the jazz trio Anchor plays 2.5 notes a bar and Explorer 4.5, six semitones higher; in funk a Partner bass lands on all of the drummer's off-beat kicks (72% when neutral). **Nobody has judged them by ear.** Tune the numbers in the table from what Aaron says.
- Next: memory for motifs (bring back an idea from the last chorus), moods that carry over a set, and one knob each for how strong a personality is.

### 3. The Nord as master controller
- **In:** the band already uses notes, touch and the sustain pedal (to tell a held chord from space). Everything else the Nord sends is ignored. Add "learn" for pedals and buttons: next section, ending, trade fours, drop the drums, tap tempo.
- Low-register gestures to cue the band. The lowest key already starts and stops it.
- **Out:** optional parts to the Nord on a chosen channel. Guard against notes echoing back in as if the player had played them.
- Survive unplugging in the middle of a song (reconnecting exists; test it on the real thing).
- Find out what the Nord Grand 2 sends and accepts from its manual before designing this.

### 4. Recording
- One button records the player and every musician as MIDI, with tempo map, chart, seed and settings, in `data/bandbox/takes/`.
- "Keep the last five minutes": done (K). Whole sessions are recorded by themselves in `data/bandbox/sessions` (done 28 Dec).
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

Ten ideas to turn a backing track that listens into a band you lead. **1 is the
priority**; 2 is built, 3 and 9 partly. Before any of it, play a few tunes in five or six styles and
say what feels wrong, because only the machine has judged this band so far.

### Playing
1. **Start by playing.** You vamp for two bars, the band catches your tempo and feel and comes in. No count-in, no click. (Today the tempo is fixed and set before you play.)
2. **Follow your harmony, not just the chart.** The band hears touch, rhythm and space, but its notes come from the written chords. If you reharmonise or sit on a pedal, the bass should hear it and go with you. The hard part is telling a deliberate substitution from a passing note, so test it on recorded takes before it plays live. The `Stage` is where a heard chord would be published for every musician.
3. **Jam with no chart.** First version done 28 Dec ("Free jam"). Still to do: learn faster, and save the loop as a song.
4. **React within the bar.** Accents and gaps already get an instant answer; bigger shifts in energy or density still wait for the next bar. Rewriting the rest of the current bar would make a sudden drop or build feel shared.
5. **A band that remembers.** The drummer brings back a rhythm you played two choruses ago; habits of yours carry over between sessions. Each musician's `memory` holds its last four bars; this needs more.

### Using it
6. **"More like that."** Tap a pedal when the band does something great; it saves that moment and its settings and leans that way in future.
7. **Stage view.** A dark screen showing only the current chord, the next one, and where you are in the form, readable from the bench.
8. **Soundcheck button.** One click checks the Nord, Logic, armed tracks and channels, then says what is wrong in plain words.
9. **Never go silent.** If Logic hangs, a warning offers the built-in sounds in one click (done 28 Dec). Still to do: by itself, on the next beat.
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

1,146 and 8 tests, all passing on 28 December 2026 (1 skipped). `test_same_notes.py` is the fingerprint
(time a bar with `SAME_NOTES_TIME=1`), `test_musicians.py` the personalities, moods and mutes.
Most of the time goes to tests that play in real time, so run the files side by side.

## Where to start

Ask Aaron how the personalities feel before building on them. Then "Start by playing" and
"Follow your harmony" from the list above; test the second on recorded takes first.

## Wave D (28 December, afternoon)
Done, all off by default, notes unchanged when off. See `IMPLEMENTATION_LOG.md`.
- Jam Mode "Follow my chords" (`backend/engine/harmony_ear.py` hears, `chord_follower.py` decides; reworked, see the log) and "Remember my ideas"
  (`backend/engine/motifs.py`) are the new experimental switches; "Follow your harmony" above is now built.
- Comparison lab in `backend/bandbox/replay.py` (`metrics`, `compare_setups`, `--lab`).
- Research in `EXTERNAL_RESEARCH.md`; optional mock director scaffold in `backend/director/` (consumed by nothing yet).
- Logic routing verified on this Mac; `LOGIC_SETUP.md` is the click-by-click setup + play test for a mouse-driving assistant.
- Protected invariant: `The Vigilante - Trio` + `The Vigilante - Logic MIDI` = `3e68d5e679b5e1813f25e536a9406f15481df85d`
  (unchanged today). `Live Band.logicx` drifts because Logic autosaves it while open.

## Trios and learning from records (28 December, early afternoon)
See the end of `IMPLEMENTATION_LOG.md`. Traits live in `conversation.py`, presets in `musician.py` (`TRIOS`), measuring in `study.py`,
learned trios in `data/bandbox/trios.json` (sent to the band process with the `learned` command). Next, in order: Aaron's verdict on the
four trios; the ruler on a real record; traits learned from his own sessions; drums from records (needs a better cymbal measure).

### Against the plans
- **Wave A** done. **Wave B** done, and now personalities that behave differently. **Wave C** (recognition) prototype, paused by Aaron.
- **Wave D of the roadmap**: following his chords is done, first version; free start and a clock that breathes are not begun.
- **Wave D plan (hybrid)**: research, lab, ear, motifs built; the director exists but nothing uses it.
- **Wave E**: not begun, except single pieces. **Wave F**: motif memory within a tune only; nothing carries over between sessions.
- **Not judged by ear**: everything since the first session.


## 28 December, 1:20-1:30 PM: after his first Blackbird session

- **Scroll**: the page measured bars from their own line, so it always jumped to the top. `reveal()` in `app.js` measures on screen.
- **Meter**: a chart that changes meter now gets the one it spends most time in (`main_time`), not the first it mentions. Blackbird is 4/4, not 3/4; its 3/4 and 2/4 bars are stretched to four beats.
- **Holiday 100** added (`data/ireal/holiday-100.txt`, from https://forums.irealpro.com/threads/holiday.5105/). Songbook: 2,309. Charts marked only "Jazz" no longer come up as rock.
- **`my-brad` removed** (copy in `data/bandbox/backup/`): the reading had 7.3 low notes a bar, probably including the piano's left hand (inferred). `believable()` in `study.py` now refuses such a record and says why. His players are the Mehldau preset, which was written by hand, not learned.
- **Chord ear** measured on his A Child Is Born take, 155 bars: 47/60 heard 75, right root 59; 47/64 (in use) heard 82, right root 63; 53/64 heard 89, right root 65.
- Not done: telling a real record's bass from the piano's left hand; learning from his own sessions.


## 28 December, 1:32-1:50 PM: his Auld Lang Syne take, and an AI bandleader

**From the take** (131 bars, replayed exactly, 5,869 of 5,869 notes; all with `interplay` on only):
- Rhythm guitar played 10.3 notes a bar however busy he was. In styles with improvised comping (`Stage.roomy`) it now plays two and four when he plays, nothing when he is everywhere, four to the bar when he rests. Replay: 4.7 a bar.
- A chord note a semitone (or a minor ninth) from a key he holds is left out (`interplay.rubs`). Guitar clashes 0.61 to 0.10 a bar in swing, 0.74 to 0.45 in bossa.
- Loudness follows him further (`CLOSER` 0.75, was 0.45, limit 20). Not judged by ear yet.
- `test_interplay` limit 0.10 to 0.11 (samba 0.536 against 0.535); `9+` added to the known holiday chords.

**AI bandleader** (`backend/director/gemini.py`, `backend/bandbox/leader.py`, switch "AI bandleader" under Piano; off by default):
- Own process. Every 8 bars it gets a report (tune, chords, tempo, his loudness and attacks a bar) and answers with changes to the existing knobs for the next phrase, on top of his. No audio, no notes; `store: false`. Late or failed answers change nothing.
- `gemini-3.5-flash-lite`: about 1 s and $0.0004 a call measured, roughly 11 cents an hour at 138. `gemini-4-hydrogen` took 3-4 s and cost 15-20 times more.
- Cap $0.50 a day (`ai_cap` in settings.json), counted in `data/bandbox/ai.json`. Key: macOS Keychain, `bandbox-gemini`.
- Its changes are in the session record as `tweaks` commands, so replays need no network.
- Not done: letting it hear his phrases or change personalities mid-tune.

## Newest (28 December 2026, afternoon)

Start with `backend/bandbox/talk.py`, `leader.py` and `backend/engine/ideas.py`; the log has the measurements and what is open. Invariants: nothing in the band process waits for the network, `backend/tests/same_notes.json` is never re-recorded, no idea means no change in the notes. Tests never use the network.
Gemini calls need a key in the Keychain or `GEMINI_API_KEY`; without one everything else works.
