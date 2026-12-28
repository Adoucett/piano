# Logic Arranger

Record a take in Logic, and this builds a band around it: it reads your notes straight out of the project,
cleans them without flattening your feel, and writes a left hand, bass and brush drums that follow you.
Your project is never changed; the result is always a new copy with the same sounds, effects and mix.

Save and close (or just save) the project in Logic first, then from this folder:

| Command | What it does |
|---|---|
| `.venv/bin/python -m arranger listen "My Song.logicx" --part "Concert Grand"` | Lists the parts, then key, swing, timing, touch and chords of one part |
| `.venv/bin/python -m arranger fit songs/my-song/song.json` | Shows where the chord chart fights what you played, with closer chords |
| `.venv/bin/python -m arranger arrange songs/my-song/song.json` | Writes the new project (`--dry-run` only reports) |
| `.venv/bin/python -m arranger check folder --gain "Concert Grand=-3.6"` | Peaks, balance and clipping of tracks exported from Logic |

## A new song
Copy `songs/the-vigilante/song.json` and edit it. The project needs one MIDI region per part (lead, left hand, bass, drums);
the names are the *region* names in Logic. Notes in the band regions are replaced. Regions must be as long as the song.
Chords: one or two per bar. Per section: `bass` two / walk / pedal / none, `drums` brushes / ride / hats / none,
`density` (left-hand chords per bar), `lift` (louder or softer), `left_hand` false. Swing comes from your playing unless set.
`first_bar` is where the first section starts; `seed` gives a different version of the same chart.

## Polishing a take
Without anything extra, accidental brushes go and timing moves part-way toward your own groove; fast runs move as one gesture and are never snapped to the grid.
For a hand-reviewed edit, add `"edits": "edits.txt"` to the song: one fix per line (`drop`, `vel`, `pitch`, `add`, `len`, `fall`), see the Vigilante one.

## Limits
- 4/4 only. The project format is undocumented and was worked out on Logic Pro 12.2, so a Logic update could break it. Every write is read back and checked note for note.
- The general band is plainer than the hand-finished Vigilante arrangement. Song-specific moments (shared hits, riffs, drum breaks) still need writing.
- `songs/the-vigilante/exact-scripts` holds the one-off scripts and final notes of both versions of that arrangement, for reference; they expect their original folder.

Tests: `.venv/bin/python -m pytest -q`
