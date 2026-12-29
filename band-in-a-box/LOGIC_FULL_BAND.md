# Build the full band in Logic

For Claude Desktop, driving the mouse and keyboard on Aaron's Mac. Band Box, the app that plays the
band, already sends each instrument to its own MIDI port and channel. Your job is to build the tracks
that listen to them. The goal: every row in the table below has a working track in `Full Band.logicx`.

If a check fails twice, note it, go on to the next track, and report it at the end.

## Rules
- Work only in `Live Band/Full Band.logicx`. It is a copy made for this.
- Do not change or save `Live Band.logicx`, the Backup project beside it, or anything under `The Vigilante - Trio/` or
  `The Vigilante - Logic MIDI/`. If Logic asks whether to save changes to `Live Band.logicx`, stop and ask Aaron.
- Do not press the red Record button in the control bar. Do not change the audio buffer (256).
- Do not edit code or Band Box's settings files.
- The sound check makes sound. Ask Aaron before the first one, and do not run one while he is playing.

## 1. Open the project
1. In Band Box (`http://127.0.0.1:8765`), make sure the band is stopped. If the page does not load, double-click
   `BandBox.command` in the project folder.
2. Open `http://127.0.0.1:8765/soundcheck.html` in a browser and keep it open. It should say "Ready. The three MIDI ports are open."
3. Open `Full Band.logicx`. **Check:** the title bar says "Full Band", not "Live Band".
4. Show the Library (Y) and the Inspector (I), and open the Track section of the Inspector.

## 2. The tracks
Five tracks exist already. Keep their sounds and faders:

| Existing track | What to do |
|---|---|
| Concert Grand - Aaron Playing | Leave it as it is: Aaron's Nord plays it. MIDI In Channel 1. |
| Coffee Shop Monstera | This is Upright Bass. Set port and channel from the table. |
| Speakeasy+ | This is Brush Kit. Set port and channel from the table. |
| Vigilante Brush Swirl | This is Brush Swirl. Set port and channel. It is a custom sound: do not load a patch on it. |
| Jazz Organ | Set port and channel from the table (the channel changes from 1 to 14). |

Add a software instrument track for every other row.

| # | Track name | MIDI Input | MIDI In Channel | Sound |
|---|---|---|---|---|
| 1 | Concert Grand - Aaron Playing | Live Band | 1 | Studio Grand |
| 2 | Upright Bass | Live Band | 2 | Coffee Shop Monstera |
| 3 | Band Piano | Live Band | 3 | Steinway Grand Piano |
| 4 | Jazz Guitar | Live Band | 4 | Sampler: Warm Electric |
| 5 | Strings | Live Band | 5 | Studio Strings |
| 6 | Vibraphone | Live Band | 6 | Vibraphone |
| 7 | Rhodes | Live Band | 7 | Classic Suitcase Mk IV |
| 8 | Percussion | Live Band | 8 | Latin |
| 9 | Nylon Guitar | Live Band | 9 | Classical Acoustic Guitar |
| 10 | Brush Kit | Live Band | 10 | Speakeasy+ |
| 11 | Brush Swirl | Live Band | 11 | Vigilante Brush Swirl |
| 12 | Electric Bass | Live Band | 12 | Vintage Soul |
| 13 | Stick Kit | Live Band | 13 | Bluebird |
| 14 | Jazz Organ | Live Band | 14 | Jazz Organ |
| 15 | Horn Section | Live Band | 15 | Strivers' Row |
| 16 | Warm Pad | Live Band | 16 | Classic Analog Pad |
| 17 | Clean Guitar | Live Band 2 | 1 | Sampler: Vintage Strat |
| 18 | Steel Guitar | Live Band 2 | 2 | Acoustic Guitar |
| 19 | Tenor Sax | Live Band 2 | 3 | Studio Tenor Sax 1 |
| 20 | Trumpet | Live Band 2 | 4 | Studio Trumpet 1 |
| 21 | Clarinet | Live Band 2 | 5 | Clarinet Solo |
| 22 | Flute | Live Band 2 | 6 | Flute Solo |
| 23 | Choir | Live Band 2 | 7 | Gospel Ensemble |
| 24 | Clavinet | Live Band 2 | 8 | 70s Funk Clav |
| 25 | Synth Bass | Live Band 2 | 9 | Deep Synth Bass |
| 26 | Drum Machine | Live Band 2 | 10 | Roland TR-909 |
| 27 | Drive Guitar | Live Band 2 | 11 | Hard Rock |
| 28 | Accordion | Live Band 2 | 12 | Tango Accordion |
| 29 | Fiddle | Live Band 2 | 13 | Sampler: Irish Fiddle |
| 30 | Trombone | Live Band 2 | 14 | Studio Trombone 1 |
| 31 | Old Upright Piano | Live Band 2 | 15 | Vintage Upright |
| 32 | Marimba | Live Band 2 | 16 | Marimba |
| 33 | Banjo | Live Band 3 | 1 | Sampler: Bluegrass Banjo |
| 34 | Tuba | Live Band 3 | 2 | Tuba |
| 35 | Wurlitzer | Live Band 3 | 3 | Wurlitzer Classic |
| 36 | Alto Sax | Live Band 3 | 4 | Studio Alto Sax 1 |

For each new track:
1. Track > New Software Instrument Track.
2. Load the sound. Type its name in the Library's search field and pick the exact match. Some are under Legacy.
   Where the table says **Sampler:**, the sound is a sampler instrument, not a patch: put the Sampler plug-in in the
   track's instrument slot, then find that name in the preset menu at the top of the Sampler window.
3. Name the track as in the table. Loading a patch can rename it, so do this after step 2.
4. In the Inspector's Track section set **MIDI Input** and **MIDI In Channel**. Use MIDI *In* Channel, not MIDI Out Channel.
   Loading a patch can reset these, so check them last. A track left on "All" plays everybody's notes.
5. Turn on the track's **R** button.
6. Save (Command-S) after every few tracks.

If a sound is not installed, use the nearest one of the same instrument and report which. Do not start a large download without asking Aaron.

**Do this first:** build only Clean Guitar (Live Band 2) and test it as in section 3. Then quit Band Box (it may have no window: run
`pkill -INT -f "backend.bandbox$"` in Terminal and wait five seconds), start it again with `BandBox.command`, reload the sound check page and test it once more. If Logic has lost the MIDI Input, stop and
report it: that has to be fixed in the code before you build the rest.

## 3. Test each track
On the sound check page press **Play** in that instrument's row. It plays for six seconds. In Logic:
- that track's meter moves, and
- no other band track's meter moves. The selected track may also respond; if so, select another and try again.

Then tick **Works** on the page. Ticks are lost if the page is reloaded, so keep your own list too.
Leave unticked anything that failed.

## 4. Finish
1. Save, close and reopen `Full Band.logicx`. Note which R buttons Logic forgot, and turn them on again. On one track, also try
   leaving the **I** (Input Monitoring) button on instead of R, and note whether it survives reopening and lets the track sound.
2. Open Activity Monitor and note Logic's CPU use with all tracks armed and the band stopped.
3. On the sound check page press **Use the ticked tracks in the band**. Only ticked tracks are used; the rest of the band
   keeps its built-in sounds, so nothing goes silent.
4. In Band Box choose Medium Swing, then Bossa, then Funk. With Aaron's go-ahead play each for about 20 seconds.
   **Check:** the mixer strips say "Logic" and the meters of those tracks move.

## Report back
- Which rows work, which do not, and any sound you replaced.
- Whether MIDI Input survived restarting Band Box, and what happened to R and I on reopening.
- Logic's CPU use, and any overload message or dropout.
- For Aaron's ears, since meters cannot show it: does each bass sound in the right octave (the sound check plays low E),
  do the drum sounds match (kick, snare, ride or hi-hat), and which instruments are too loud or too soft?
