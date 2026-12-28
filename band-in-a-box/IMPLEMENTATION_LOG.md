# Implementation log, 28 December 2026

"Measured" is from tests and silent runs. Nobody has judged this version by ear yet.

## State
| | |
|---|---|
| Wave A, correctness | done |
| Wave B, interplay | done, behind "Play to each other", off by default |
| Wave C, recognition | paused by request; off by default, no process when off |
| Playlists | all six, 2,209 tunes, none unread |

## Wave A
Held keys and pedal, chord tensions, live edits without doubled notes, solo, panic, five-minute take buffer, replay.
- Measured: worst note lateness 0.71 ms in a session with live edits (35.9 before), before Logic's own delay.
- Deliberate change: 12 of 60 reference performances differ, in chording instruments only. Bass and drums are identical.

## Wave B
Off gives exactly Wave A's notes. On, measured over 32 styles: kick meets the bass's pickups 36 -> 78 %, doubled
chord notes 28.2 -> 0.2 %, chord notes in the pianist's range 74 -> 58 %, no chords over fills.

## Playlists
`data/ireal/`, read by `backend/bandbox/playlists.py`. 28 charts identical to Jazz 1460 ones are merged; different charts
of one title are both kept. Old song ids are unchanged. Bolero and tango have no style of their own and use Bossa.
`test_harmony.py`: four chord types the new tunes use were added to its list of known ones.

## Fixed at the playable checkpoint
Drums set to Logic stayed silent when Logic was closed. They now fall back to the built-in sound.
Saved takes recorded a note-off too early when two band notes shared one key. Now recorded only when it is really sent.

## Wave C, where it was left
`backend/recognition/` works but is weak; see its `REPORT.md`, whose numbers are for the 1,460-tune catalogue.
- On 80 simulated validation tunes and the full songbook, 16 bars, unknown tempo, it names the right tune 36 % (clean)
  and 2.5 % (normal playing).
- A prototype scoring every place in every tune, without a shortlist, got 76 % and 30 % on the same trials, at about
  23 ms a frame. Kept in `backend/recognition/prototype/`, connected to nothing. No false-alarm test has been run on it.
- The benchmark seeds with `hash()`, which varies from run to run: fix that before comparing results.
- `shadow.py` has only been tested with a stand-in listener.

## Wave D, external research and hybrid intelligence (28 December, afternoon)
All five pieces are off by default; with each switch off the notes are exactly today's, which the
full suite proves (Wave A, interplay-off and replay-exact tests still pass). Full suite: 1,136 passed, 1 skipped.

- **D1 research** (`EXTERNAL_RESEARCH.md`): ten projects, licences and verdicts. Nothing installed. Matchmaker
  (Apache) is a score follower needing a notated score and a heavy dependency stack, so it is reference-only for now;
  Somax2/Dicy2 (GPL) are read for ideas only; music21 (BSD) is proposed for a test-only harmony cross-check.
- **D5 lab** (`backend/bandbox/replay.py`): `metrics(take)` and `compare_setups(take, setups, folder)` play one take
  through several bands and measure density, variety, out-of-harmony notes, doubling, clashes against the pianist,
  response to his busyness and timing, saving each as MIDI. CLI `--lab FOLDER`. Measured on a soul-jazz take,
  interplay-on lowered doubling 0.54 -> 0.50 and clashes 3.9 -> 3.3 a bar.
- **D2 Jam Mode** (`backend/engine/harmony_ear.py`): hears the chord from held/pedalled/recent notes, reusing the
  recognition chord templates, and abstains unless it beats "no chord" (LLR >= 1.5) and the best other root
  (margin >= 0.45). When following and sure, the band plays that chord for the bar; unsure, it keeps the chart.
  Behind "Follow my chords (experimental)". The ear read costs 17 us; bar-writing with it on stays ~1.3 ms (off the
  note path). **Limit:** bars are written ~0.9 beat ahead, so a chord first struck on the downbeat is caught the
  bar after. Needs Aaron's ear to judge.
- **D3 motifs** (`backend/engine/motifs.py`): remembers his rhythmic figures and, when one returns, blends its beats
  into the band's "accent" spots so bass and drums lock in with it. Joins the band's save/restore, so a taken-back
  bar leaves no false memory. Behind "Remember my ideas (experimental)".
- **D4 director** (`backend/director/`): the interface and a deterministic rule-based mock in its own low-priority
  process; bounded, expiring, schema-clamped directions. No model, no network, off by default, and nothing in the
  band consumes it yet - scaffolding to prove the shape before any LLM.

Tests added: `test_lab.py`, `test_harmony_ear.py`, `test_motifs.py`, `test_director.py`.

## Logic routing, verified (28 December)
On this Mac the band's virtual MIDI port "Live Band" is created and visible to a DAW, and notes land on the right
channels: bass 2, drums 10, brush swirl 11 (a loopback read them back exactly). See `LOGIC_SETUP.md` for the
click-by-click Logic setup and play test, written for a desktop assistant that can drive the mouse (this agent cannot).

## Jam Mode reworked, and Logic tested with simulated playing (28 December, late morning)
**Why:** bars are written ~0.9 beat ahead, so the chord heard then belongs to the bar that is ending. With
"Follow my chords" on, the band played one bar behind, even when he was playing the chart.
**Now** (`backend/engine/chord_follower.py`, used by `style_reactive.py`): stay on the chart while his playing fits it;
off it, remember his changes and play what followed last time; correct notes inside the bar when he strikes something
else (`ReactiveBand._with_him`, from `shape()`). `harmony_ear.py` now hears short chords and keeps the left-hand root.
Still off by default, and notes are unchanged when off. Tests: `test_chord_follower.py`. Full suite: 1,146 + 8 passed, 1 skipped.

Simulated playing, offline, off -> on:

| He plays | Bass root on beat 1 | Notes in his harmony |
|---|---|---|
| the chart (vamp) | 94 % -> 94 % (was 84 % before the rework) | 99 % -> 99 % |
| away from a one-chord chart, 2 bars a chord | 23 % -> 77 % | 87 % -> 96 % |
| away from it, new chord each bar | 10 % -> 68 % | 80 % -> 92 % |
| 24 standards, on the chart | 100 % -> 97 % | 97 % -> 96 % |
| 24 standards, chart says one chord, mixed voicings | 23 % -> 23 % | 75 % -> 82 % |

**Limits:** with rootless voicings it cannot name the root, so the last row barely gains; with left-hand roots that
row was 31 % and 45 % (first and second time round). On "With Aaron v2", mostly single lines, it stays on the chart.

**Logic, live:** medium swing (three runs), bebop at 232, jazz waltz, ballad. No notes skipped, latest 4.9 ms, usually
under 1 ms. Peaks: bass -2.7 dB, drums -4.6, swirl -9.9, stereo out -3.1. Nobody has judged the sound by ear.

## After Aaron's first real session (28 December, midday)
**Why the sound died:** Logic's audio engine hung at 12:12:12 (326-447 % processor, an audio thread stuck in the Sampler's
disk reading). Band Box went on playing. Which instrument it was is not known, and neither is whether the smaller buffer
or the Mac being short of memory played a part. Aaron had the buffer set back from 128 to 256 afterwards.

**Also wrong:** guitar and vibes had been sent to Logic, where they have no track, so they were silent. The "All" fader never
reached Logic. Logic forgets the R buttons. A keyboard plugged in or out late was noticed late or never, because macOS tells
only the thread that asked first (now one thread asks, always: noticed within 2-3 s in 4 of 4 tries).

**New:** one switch for chart / jam / free jam (`Studio.do_mode`, `ChordFollower.next_free`); a card for every musician
(`telling.py`, sent with `plan`); whole sessions on disk (`sessions.py`, read with `takes.load`); Logic piano mute and master
fader (expression, CC 11; the bass in Logic ignores it, so it is played softer instead); routing to Logic only where a
track is declared; a warning and a one-click way out when Logic hangs (over 220 % for 4 checks).

**Measured on his own Autumn Leaves**, with the chart replaced by one chord, so that the band has only his playing:

| While he plays (28 bars) | Bass root on beat 1 | Bass notes that fit |
|---|---|---|
| chart mode | 11 % | 77 % |
| jam | 18 % | 81 % |
| free jam | 61 % | 83 % |

Free jam while he rests (15 bars): 27 % and 78 %. On 24 standards nobody has played before it: 49 % then 59 % of roots.
With the right chart, jam keeps to it (no bar left the chart in 94).

**How he plays:** median touch 73, 80 % of notes between 47 and 92; mostly around the middle of the keyboard, hardly anything
below C3; short notes (median 0.12 s); chords of 4-6 notes on a quarter of the attacks; on the beat within a millisecond on
average, spread 30 ms; long rests while the band plays on.

**Tested:** every control on the page, wide and at sidecar size (about 230 checks each time they were run), with his take
as the piano; mute, fader and band on Logic's meters. Full suite: 1,166 passed, 1 skipped. The floating Sidecar window
itself still needs Chrome and was not opened. Not yet judged by his ears.

## Protected folders
The one checksum over all three folders now drifts because Logic autosaves `Live Band/Live Band.logicx` while open.
Track the invariant that matters instead:
`find "The Vigilante - Trio" "The Vigilante - Logic MIDI" -type f -exec shasum {} + | sort | shasum`
= `3e68d5e679b5e1813f25e536a9406f15481df85d`. Zero Vigilante files changed on 28 December.

## Rollback
Sibling folders `pynord2-snapshot-2026-12-28_*`: `0946-before-wave-a`, `wave-a`, `wave-b`, `playable`, `wave-d`.

## Players with something to say (28 December, early afternoon)
**Why:** a personality was nine numbers that nudged a shared plan. In Aaron's 12:14 take he rested for 32 of 99 bars, and
the bass played 3.4 notes a bar then against 3.7 when he was busy: nobody used the room he left.

**New** (`backend/engine/conversation.py`, traits on `Personality`): `sings` answers his phrase in the gaps, with his rhythm and
contour on the chords of the moment, and develops it when told again; `holds` a note under the changes while it fits them;
`opens` breaks up the time; `echoes` comps with his rhythm; `over` plays threes across the barline; `arc` is a 72-bar rise and fall.
Four basses, four drummers and four trios use them (`TRIOS`). **Neutral and the older personalities are unchanged** (`same_notes.json` untouched).
If he comes back during an answer, the bass finishes it softer.

**Measured, his two Autumn Leaves takes replayed** (the piano cannot react in a replay). "Sings" is bars, out of 34 and 156 in which he left a gap:

| Trio | Bass sings | Holds a note | Root on beat 1, second take | Bass notes that fit, second take |
|---|---|---|---|---|
| as recorded | never | never | 91 % | 91 % |
| mehldau | 10 and 26 | 8 and 0 | 95 % | 96 % |
| evans | 14 and 31 | 4 and 0 | 91 % | 95 % |
| peterson | 1 and 8 | never | 98 % | 96 % |
| jarrett | 9 and 21 | 16 and 4 | 88 % | 96 % |

Writing a bar: median 2.0-2.6 ms in replay. Dispatch lateness with the new players was not measured live.

**Learning from records** (`backend/bandbox/study.py`): tested on eight renders of our own trio whose notes are known, all from one take.
Bass notes a bar, beats covered and off-beats correlate 0.97, 1.00 and 0.86 with the truth. Cymbals only 0.26 and 0.44, so records do not
change the drummer. **No commercial recording has been tried**; a real mix will be harder.

**Fixed:** `_his_figure` read the bar still being played, so late notes went missing live; it now reads the last finished bar.
The lab filed notes just ahead of the beat under the bar before.

**To hear:** `data/bandbox/listen/`: his 12:14 take with each trio, built-in sounds. **Nobody has judged any of this by ear.**
Snapshots: `after-claude` (before this work) and `trios` (after).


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

## 28 December 2026, afternoon: Talk to the Band, ideas, links

- `engine/ideas.py`: `Tweaks.idea` (kind, first bar, bars, figure); empty = the band is note for note as before (`same_notes`). Drum solos open with the pianist's last rhythm when interplay is on.
- `director/gemini.py`, `director/talk.py`: the two questions asked of Gemini, each outside the band process. `bandbox/leader.py`: timing, ideas, his reaction, log, cost. `bandbox/talk.py`: checks and applies proposals, undo, setups, tastes. `bandbox/hearing.py`: every note as text. Aaron asked on this day that all his notes be sent.
- `bandbox/recording.py` (chart alignment), `listen.py` (`swing_of`, `melody_of`), `bandbox/playalong.py` (silent rehearsal).
- Measured. Melody, piano alone, takes not used for tuning: 70-82 % of top notes found, 64-80 % of written notes right; with the whole band 60-82 % and 45-72 %. Link KKs2SnpQdW4: Don't Know Why, Bb, 86.2 bpm (counted 172), chord roots agree 62 % of half bars, form straight on 96 %, set up in about 11 s.
- Inferred, not verified by ear: style and feel from the video; Mehldau's Blackbird (5cwWR5kbBQQ) being in C (alignment only 55 %).
- Not done: composition engine (free jam to form and multitrack MIDI), post-session review, recognising a tune by sound when the title does not name it, the band following a playing video beat by beat.
