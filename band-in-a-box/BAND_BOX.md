# Band Box

The control panel for the live band. Double-click `BandBox.command`. It opens in a
Chrome window of its own (or your normal browser). Keep the Terminal window open
while you play; closing it stops the band.

## Playing

| | |
|---|---|
| Space | start; again: the band plays an ending; again: stop now |
| Up / Down, T | tempo, tap |
| [ and ] | key, a half step at a time |
| Click a bar | go there (or start there) |
| Drag over bars | loop them. L lets go |
| / | search. A adds a song, E edits the chart |

- **Songbook**: 1,460 tunes from the iReal "Jazz 1460" set already in this project. Chords and form, no melodies.
- **Changes**: 71 progressions, from 2-5-1s to Coltrane, in any key. "Every chorus" moves them through the keys or speeds them up.
- **Styles**: 32, each with its own bass, drums and other players. Any song can be played in any style.
- **Mine**: what you typed, imported or changed. Removing a song moves its file to `data/bandbox/removed`.
- **Mix**: click a name for its sound, octave and pan. "Logic / Built-in" says where it plays.
- **Feel**: double-click a knob to put it back.
- **Sidecar** (Chrome only): a small window that floats over Logic.

Each song remembers its style, tempo and key; each style remembers its mix.

## Adding songs

Paste a YouTube link, an `irealb://` link, or chords such as `Dm7 | G7 | Cmaj7 | %`,
or drop in an audio file.

A recording is listened to for tempo, bar lines, key and chords. The sound is deleted
afterwards. If the title is in the songbook you are offered that chart as well, which
is nearly always the better one. **Treat heard chords as a draft.** On the band's own
renders it finds about nine roots in ten; on a dense real take ("With Aaron v2") only
about half. If it counted a tune twice too fast, press E, then "Half time".

## Logic

Out of the box, jazz bass and drums go to the Logic tracks described in `LIVE_BAND.md`.
Other instruments use built-in sounds. To play one from Logic, add a track that listens
to the port **Live Band** on its channel, then click "Built-in" on its strip:

bass 2, keys 3, guitar 4, pad 5, lead 6, second keys 7, percussion 8, drums 10.

## How it is built

`backend/bandbox/`: `band.py` is the band in its own process, so the screen cannot
disturb the time; `studio.py` holds the state; `server.py` serves this computer only;
`listen.py` and `ear.json` do the listening; `static/` is the page. The styles are in
`backend/engine/genres.py`. Tests: `backend/tests/test_bandbox.py`.
Try it without sound: `./BandBox.command --silent`.
