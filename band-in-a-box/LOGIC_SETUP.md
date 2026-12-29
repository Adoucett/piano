# Wiring Band Box into Logic Pro, and the first play test

For the full band, every instrument on its own track, see `LOGIC_FULL_BAND.md`. This file covers the first four tracks.

Written for a desktop assistant that can drive the mouse and keyboard (this coding
agent cannot). Follow it in order. After each step there is a **Check** - confirm it
from the screen before moving on. If a Check fails twice, stop and report; do not
improvise changes to Logic.

## Status: Part A is done (28 December 2026)
Set, tested and saved in `Live Band.logicx`: the four channels, buffer 256 samples (applies to all of Logic; 128 was tried on 28 December and put back after Logic hung),
Nord input on.
- **Logic does not remember the R buttons.** Each time the project is opened, turn R on again for bass, brush kit and
  swirl, or the band is silent (step 4). R blinks while Logic is stopped; that is normal.
- The project also has a **Jazz Organ** track. Its channel was "All", so it would have played every band part; it is now 1.
  It is not armed. Select it to play organ from the Nord.
- Keep *Concert Grand* selected to play piano.
Start at step 4, then Part B. Aaron first played with it on 28 December.

## Rules, do not break these
- Work only in **`Live Band/Live Band.logicx`**. This is a region-free copy made for exactly this.
- **Never open, change or save** anything under `The Vigilante - Trio/` or `The Vigilante - Logic MIDI/`.
  Those are finished work. If a Vigilante project is open, leave it; switch to Live Band.
- Do not "Save As" over any existing project. A plain Save of `Live Band.logicx` is fine.
- Do not arm Record and hit the red Record button unless Aaron asks to capture a take.

## Already verified by the engine (you can trust this)
The band creates a virtual MIDI port named **`Live Band`**. A loopback test on this Mac
confirmed its notes arrive on the right channels:

| Band part | MIDI channel |
|---|---|
| Bass | 2 |
| Drums (brush kit) | 10 |
| Brush swirl | 11 |
| Aaron's piano (the Nord, into Logic for monitoring/recording) | 1 |

For the first session only bass and drums go to Logic; the other instruments use Band Box's
own sounds. So `Live Band.logicx` needs four tracks working: piano, bass, brush kit, swirl.

## Part A - Logic Pro

1. If Logic is not open, open **`Live Band/Live Band.logicx`** (double-click it in Finder).
   **Check:** the title bar reads "Live Band", and you see tracks named roughly
   *Concert Grand - Aaron Playing*, *Coffee Shop Monstera* (bass), *Speakeasy+* (brush kit),
   *Vigilante Brush Swirl*.
2. Select the first track. Press **I** to open the inspector and open the **Track** section.
   **Check:** you can see a "MIDI In" / "Channel" field for the track.
3. Set each track's **MIDI In Channel** (this is MIDI *In*, not Out):
   - *Concert Grand - Aaron Playing* -> **1**
   - *Coffee Shop Monstera* (bass) -> **2**
   - *Speakeasy+* (brush kit) -> **10**
   - *Vigilante Brush Swirl* -> **11**
   **Check:** each track shows its number. If any read "All", change them, or everything piles
   onto one instrument.
4. Turn on the **R** (record-enable / input monitoring) button on all four tracks so incoming
   MIDI reaches the instruments. **Check:** all four R buttons are lit.
5. **Logic Pro > Settings > Audio > Devices**: the **I/O Buffer Size** is 256 samples (8.4 ms output; 128 gives
   5.7 ms). Aaron chose 256 on 28 December, so ask before lowering it. **Check:** the setting is applied and audio did not error.
6. Confirm the Nord is an input: **Settings > MIDI > Inputs** (or just that the piano track
   plays when Aaron presses a key). **Check:** playing the Nord sounds the Concert Grand.

## Part B - start Band Box
7. In Finder, double-click **`BandBox.command`** (in the project root). A terminal window opens
   and a browser window titled **Band Box** appears. Keep the terminal open.
   **Check:** the Band Box page shows a song and "The band" with faders on the right.
8. The page's Piano panel should say it is listening to your piano, and near the mixer it should
   say **"In Logic: Bass, Drums"** once a Logic style is chosen (next step). If it says Logic is
   not open, bring Logic to the front once and wait a few seconds.

## Part C - make the band sound through Logic
9. On the Band Box page, choose a style that routes to Logic: **Medium Swing** (or Bebop,
   Ballad, Slow Swing, Jazz Waltz). Other styles play bass and drums on the built-in sounds.
   **Check:** the mixer strips for Bass and Drums show "Logic", not "Built-in".
10. Press **Space** (or the round play button). After a one-bar count-in the band plays.
    **Check:** you hear the upright bass and brush kit **from Logic's instruments** (watch the
    bass and brush-kit track meters move). If meters move but there is no sound, Part C step 4's
    R buttons or Logic's output device need attention.
11. Press **Space** again to stop (it plays a short ending), or **Esc** to cut off at once.

## Part D - the first play test (Aaron plays)
Do these with Aaron at the Nord. The point is whether it feels good, not whether meters move.
12. Pick **Changes > Modal & vamps > Dorian vamp**, or **Add a song** and type simple chords like
    `Dm11 | % | Ebmaj7#11 | %`. Keep the style on Medium Swing so bass and drums stay in Logic.
13. Around **125 BPM**. Suggested first setup: bass personality **Explorer**, drums **Partner**,
    other instruments off, **"Play to each other"** on.
14. Press Space and let Aaron play for a few minutes. Then try, one at a time:
    - **"Follow my chords (experimental)"** - the band should start playing the chords Aaron plays
      rather than the ones on the stand; the Listening panel shows "hearing X". Play roots in the left
      hand. A new chord is answered inside the bar, and a repeated sequence is learned.
    - **"Remember my ideas (experimental)"** - when Aaron repeats a rhythmic figure, bass and drums
      should lock onto it.
15. Press **K** to save the last five minutes as MIDI (it lands in `data/bandbox/takes/`). This is
    also the first real recording of Aaron to test Jam Mode against later.

## Report back to Aaron
- Does the trio sound convincing through Logic? Bass feel, brush time, do they swing together?
- Does "Follow my chords" track his harmony, or lag/guess wrong?
- Anything that broke the spell in the first fifteen minutes.

## Troubleshooting
- **Everything on one instrument:** a track's MIDI In Channel is "All" (Part A step 3).
- **Meters move, no sound:** R/monitoring off (step 4), or Logic's output device is wrong.
- **All sound stops, Band Box still counts:** Logic's sound engine has hung (seen once, 28 December, at 12:12; one of its
  audio threads was stuck reading a sampled instrument from disk). Band Box shows a red bar after about 12 seconds:
  "Use the built-in sounds" brings the band back at once. Then quit and reopen Logic, turn R on again (step 4), and
  click "Bass and drums back to Logic". It happened with the buffer at 128; it is 256 since.
- **The band feels late:** a smaller I/O buffer would help (step 5), but ask Aaron first.
- **"Another live band is already playing":** an old band process is still up; close the other
  terminal, or quit and relaunch `BandBox.command`.
- **No Logic piano:** "Logic piano off" is on in Band Box (M), or Concert Grand is not the selected track.
- **No piano:** the Nord is off or on another port; pick it in the Band Box Piano panel.
