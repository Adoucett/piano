# Live band

The easiest way to run the band is its control panel: see [BAND_BOX.md](BAND_BOX.md).

You on piano, with a bass player and a brush drummer who follow you, all sounding in Logic.

1. Open `Live Band/Live Band.logicx` in Logic. Your piano, the bass, the brush kit and the brush swirl each have their own track, armed and ready.
2. Double-click `NordLM-band.command`, or run:

```bash
./NordLM-band.command
```

It asks for a song (a standard, your own chords, or Return for The Vigilante) and a tempo, counts in two bars and loops.
Press Ctrl-C once and the band plays an ending. Press it twice to stop at once.
To hear it without playing, add `--sim`: it replays your Vigilante take as if you were at the piano.

| Option | |
|---|---|
| `--chords "Am7 \| D7 \| Gmaj7 \| Gmaj7"` | your own changes, one bar between each `\|`; `%` repeats a bar |
| `--tune "Autumn Leaves"` | a standard from the iReal catalog |
| `--chart path/to/song.json` | a logic-arranger song |
| `--bpm 160` | tempo (fixed while playing) |
| `--sound builtin` | skip Logic and use the built-in synth |
| `--touch 70` | your normal key velocity, as a first guess (76); the band learns the real one as you play |
| `--bass-octave 0` | if the bass sounds an octave too high in Logic |
| `--input "port name"` | another keyboard |

## Logic

`Live Band.logicx` is a copy of *With Aaron v2* with the same sounds and mix and no regions. Turn a player up or down with its fader.

| Track | MIDI In Channel |
|---|---|
| Concert Grand - Aaron Playing | 1 (the Nord) |
| Coffee Shop Monstera (bass) | 2 |
| Speakeasy+ (brush kit) | 10 |
| Vigilante Brush Swirl | 11 |

If everything plays on one instrument, those channels are set to All, or you are in another project. The setting is in the Track inspector: press I and open the Track section. It is MIDI **In** Channel, not MIDI Out Channel.
All four tracks need their R button on. If one goes silent, click its R again.
Press Record in Logic to capture you and the band together.
If the band feels late, lower the buffer in **Settings > Audio > Devices**.
If Logic is closed, the band plays through a simple built-in synth.

## How it follows you

**At once**
- A note that stands out from what you have just been playing gets the kick with it. A really big one gets a crash too.
- Every band note is sent at a loudness that matches how you are playing at that moment.

**Inside the bar**
- Leave space and the drummer answers with your own last rhythm. Come back in and the drummer stops.
- A chord you hold is not space.

**From the next bar**
- **Touch**, compared with your own usual, sets how hard the band plays.
- **Attacks per bar** set how much it plays: the bass goes from two-feel to broken time to walking.
- **Off-beats** set the swing. Until you have played some, it suits the tempo.
- **Accents** you keep playing in the same place are joined by the kick, and often the bass.
- **Your left hand** low on the keys moves the bass higher.

**Over the form**
- Feels hold for a phrase. Fills lead into sections and land on the next downbeat.
- The energy builds before a new section and a little with every chorus.
- The bass plans its line three bars ahead and avoids repeating itself.

A `song.json` can fix the bass or drum feel for a section; where it does not, the band chooses.

## Limits

- The tempo does not follow you. Play to the count-in.
- It follows the chart, not the chords you actually play.
- 4/4 is what it was built for. 3/4 works but is plain.

## Code

`backend/engine/`: `player_window.py` listens, `style_reactive.py` decides, `bassist.py` and `drummer.py` play, `harmony.py` reads chords, `master_clock.py` keeps time.

Tests: `.venv/bin/python -m pytest -q backend`
