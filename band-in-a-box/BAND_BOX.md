# Band Box

The control panel for the live band. Double-click `BandBox.command`. It opens in a
Chrome window of its own (or your normal browser). Keep the Terminal window open
while you play; closing it stops the band.

## Just play, without a tune

1. Open `Live Band/Live Band.logicx` in Logic, then double-click `BandBox.command`.
2. Turn R on for bass, brush kit and swirl in Logic (it forgets them), and pick how the band plays with you, above the chart:
   - **Play the chart**: it reads the chart and follows your touch, not your chords.
   - **Jam on this tune**: it starts from the chart, and when you play other chords it goes with you.
   - **Free jam**: no chart. Comp a few bars and it picks up your changes. Until it knows a chord it plays the chart.
3. **Changes** tab, "Modal & vamps", pick a vamp. Or **Add a song** and type your own chords,
   such as `Dm11 | % | Ebmaj7#11 | %`. One chord is enough.
4. For your Logic bass and drums choose Medium Swing, Bebop, Ballad, Slow Swing or Jazz Waltz as
   the style. Every other style plays its bass and drums on the built-in sounds.
5. Space. While it plays, E edits the chords and [ ] moves the key without stopping.

In a jam the line beside the switch says what chord it hears and what the band is on. Under the chart every musician
says what they are doing and why, and the bar shows how hard they play.

**Everything you play is recorded** from your first note until you have been away for three minutes (fifteen if the band
plays on): your notes and pedals, every note of the band, and every change of a setting, in `data/bandbox/sessions`.
About 5 MB an hour, with a MIDI file beside it. The red dot at the bottom shows it is on. Switch it off under Piano.

## Playing

| | |
|---|---|
| Space | start; again: the band plays an ending; again: stop now |
| Up / Down, T | tempo, tap |
| [ and ] | key, a half step at a time |
| Click a bar | go there (or start there) |
| Drag over bars | loop them. L lets go |
| / | search. A adds a song, E edits the chart |
| J | chart, jam, free jam |
| M | Logic's own piano on or off, when you want to hear only the Nord |
| K | keep the last five minutes as MIDI, in `data/bandbox/takes` |
| Esc | panic: silence at once |

- **Songbook**: 2,309 tunes: seven iReal Pro playlists (Jazz 1460, Brazilian, Latin, Blues, Pop, Country, Holiday 100). Filter by playlist. Chords and form, no melodies.
- **Changes**: 71 progressions, from 2-5-1s to Coltrane, in any key. "Every chorus" moves them through the keys or speeds them up.
- **Styles**: 32, each with its own bass, drums and other players. Any song can be played in any style.
- **Mine**: what you typed, imported or changed. Removing a song moves its file to `data/bandbox/removed`.
- **Mix**: click a name for its personality, sound, octave and pan. "Logic / Built-in" says where it plays.
- **Personalities**: each player has a few, such as an Anchor or Explorer bassist and a Firestarter or Late night drummer.
  They stay with you from style to style. Everybody starts neutral.
- **Switching a player off changes the others**: with no drummer the bass keeps the time, with no bass the kick
  gets louder. Solo does not do this; it is only for listening.
- **All** turns the whole band down, in Logic too. Logic's own faders are never moved.
- **Fine tuning** holds the knobs. Double-click one to put it back.
- **Play to each other** (on in every jam): fills are given room, the kick meets the bass, chords keep out of your range.
- **Jam on this tune**: the band plays the chord it hears you play instead of the
  one on the stand. While you are on the chart it plays the chart. When you leave it, a new chord is answered inside the
  same bar, and changes you repeat are learned and played on time. It needs chords with a low root in the left hand:
  rootless voicings and single-note lines leave it on the chart.
- **Free jam** does best with a few bars a chord, repeated. Changes it has never heard are partly guessed: on standards
  about half of first-time roots are right. If you are playing a tune in the songbook, use "Jam on this tune" instead.
- **Bass and drums** (top of the mixer) picks two players who belong together: after Brad Mehldau's, Bill Evans's,
  Oscar Peterson's or Keith Jarrett's trio. They are written from what is generally said about those bands, not measured
  from their records. Some answer your phrases when you leave room, hold one note under the changes, break the time up,
  play threes across the barline, and rise and fall slowly over a couple of minutes. Turn guitar, piano and vibes off for a real trio.
- **Learn a bass player from records**: paste links to trio recordings you like. It measures how much the bass walks, how many
  notes it plays and how often off the beat, and keeps only those numbers (`data/bandbox/trios.json`). The rest, and the
  drummer, come from the trio you had picked. Not yet tried on a real record.
- **Remember my ideas** (on in every jam): when you keep returning to a rhythmic figure, the band locks in with it.
- **Guess what I am playing** (experimental, off at first): unreliable for now. Off, it does not run at all.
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
to the port **Live Band** on its channel and arm it, then click "Built-in" on its strip and "I have that track". Without
a track it would be silent, so Band Box keeps the built-in sound until you say so:

bass 2, keys 3, guitar 4, pad 5, lead 6, second keys 7, percussion 8, drums 10.

## How it is built

`backend/bandbox/`: `band.py` is the band in its own process, so the screen cannot
disturb the time; `studio.py` holds the state; `server.py` serves this computer only;
`sessions.py` records, `telling.py` puts the musicians into words; `listen.py` and `ear.json` do the listening; `static/` is the page. The styles are in
`backend/engine/genres.py`. Tests: `backend/tests/test_bandbox.py`.
Try it without sound: `./BandBox.command --silent`.

## AI bandleader

Tick "AI bandleader" under Piano. Every eight bars Google's Gemini gets a short report of the playing and suggests where the band could go; what it says
appears above the musicians. It never overrules a knob you set, and the band plays on without it if the network is slow. About 11 cents an hour; it stops at 50 cents a day.

## Talk to the Band, links and the AI bandleader

- **Talk to the Band** (above the chart): type what you want. "Blackbird, Brad Mehldau trio", "a dark late-night trio", "trade a riff with me", "build over two minutes", "back to yesterday's trio", "how was my playing?". While the band plays, changes arrive with the next four bars. **Undo** takes the last one back.
- **Paste a YouTube link** in the same box. The tune is looked up in the songbook by its title and the recording is laid along the chart, which gives key, tempo (including half or double time), swing and place in the form. Gemini listens to the video for the style. A tune that is not in the songbook gets the chords that were heard. The sound is deleted afterwards.
- **AI bandleader** (Piano section): every phrase Gemini reads *every note you played* and what the band did under it, steers the next phrase and starts ideas: riffs with room to answer, vamps, breaks, drums or bass out, pedal, bass solo, and your own phrases brought back changed. Pick a character or set the four dials. *What it decided* lists what it heard, what it did, why, and what you did with it.
- The key is read from the macOS Keychain (`bandbox-gemini`) or `GEMINI_API_KEY`. It is never written to a file. Daily limit: `ai_cap` in `data/bandbox/settings.json`, $0.50 unless changed.
- Silent rehearsal with a recording: `python -m backend.bandbox.playalong LINK`.
