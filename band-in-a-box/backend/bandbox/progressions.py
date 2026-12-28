"""Common progressions to practise, written in C (or C minor); the app moves them
to any key. Each is (name, group, style, bars, what it is for)."""
from __future__ import annotations

P = tuple[str, str, str, str, str]

PROGRESSIONS: tuple[P, ...] = (
    # ----- 2-5-1 -----
    ("2-5-1 major", "2-5-1", "medium-swing", "Dm7 | G7 | Cmaj7 | Cmaj7", "The one everything else is made of."),
    ("2-5-1 minor", "2-5-1", "medium-swing", "Dm7b5 | G7b9 | Cm6 | Cm6", "Half-diminished to a dark five."),
    ("2-5-1 in one bar", "2-5-1", "bebop", "Dm7 G7 | Cmaj7", "Two beats a chord: keep it simple."),
    ("2-5-1-6", "2-5-1", "medium-swing", "Dm7 | G7 | Cmaj7 | A7b9", "The six leads straight back to the two."),
    ("Long 2-5-1", "2-5-1", "bebop", "Dm7 | Dm7 | G7 | G7 | Cmaj7 | Cmaj7 | Cmaj7 | Cmaj7", "Two bars each, for long lines."),
    ("2-5-1 altered", "2-5-1", "medium-swing", "Dm9 | G7alt | Cmaj9 | Cmaj9", "All the tension on the five."),
    ("2-5-1 tritone sub", "2-5-1", "medium-swing", "Dm7 | Db7#11 | Cmaj7 | Cmaj7", "Bass falls by half steps."),
    ("2-5-1 sus", "2-5-1", "even-eighths", "Dm9 | G9sus | Cmaj9 | Cmaj9", "Open and modern."),
    ("Backdoor 2-5", "2-5-1", "medium-swing", "Fm7 | Bb7 | Cmaj7 | Cmaj7", "Home by the back door."),
    ("Major then minor 2-5-1", "2-5-1", "medium-swing", "Dm7 | G7 | Cmaj7 | Fmaj7 | Bm7b5 | E7b9 | Am6 | Am6", "Autumn Leaves country."),
    ("2-5s down in whole steps", "2-5-1", "medium-swing", "Dm7 | G7 | Cmaj7 | Cmaj7 | Cm7 | F7 | Bbmaj7 | Bbmaj7 | Bbm7 | Eb7 | Abmaj7 | Abmaj7", "How High the Moon."),
    ("2-5s down in half steps", "2-5-1", "bebop", "Em7 A7 | Ebm7 Ab7 | Dm7 G7 | Cmaj7", "Chromatic side-slip into home."),
    ("2-5 chain", "2-5-1", "bebop", "F#m7b5 B7b9 | Em7 A7 | Dm7 G7 | Cmaj7", "Falling fifths, two a bar."),
    # ----- turnarounds -----
    ("1-6-2-5", "Turnarounds", "medium-swing", "Cmaj7 A7 | Dm7 G7", "The standard turnaround."),
    ("3-6-2-5", "Turnarounds", "medium-swing", "Em7 A7 | Dm7 G7", "The same, without landing."),
    ("1-6-2-5, a bar each", "Turnarounds", "medium-swing", "Cmaj7 | Am7 | Dm7 | G7", "Room to breathe."),
    ("Diminished walk-up", "Turnarounds", "medium-swing", "Cmaj7 C#dim7 | Dm7 D#dim7 | Em7 A7 | Dm7 G7", "Ain't Misbehavin'."),
    ("Lady Bird turnaround", "Turnarounds", "medium-swing", "Cmaj7 Eb7 | Abmaj7 Db7", "Tadd Dameron's."),
    ("Tritone turnaround", "Turnarounds", "medium-swing", "Cmaj7 Eb7 | D7 Db7", "Dominants down by half steps."),
    ("Coltrane turnaround", "Turnarounds", "bebop", "Cmaj7 Eb7 | Abmaj7 B7 | Emaj7 G7 | Cmaj7", "Major thirds, fast."),
    ("Minor turnaround", "Turnarounds", "medium-swing", "Cm6 Am7b5 | Dm7b5 G7b9", "One-six-two-five in minor."),
    ("Descending turnaround", "Turnarounds", "slow-swing", "Cmaj7 Bb7 | A7 Ab7 | G7 | G7", "Slides home."),
    # ----- blues -----
    ("Jazz blues", "Blues", "medium-swing", "C7 | F7 | C7 | Gm7 C7 | F7 | F#dim7 | C7 | A7b9 | Dm7 | G7 | C7 A7 | Dm7 G7", "The jam-session blues."),
    ("Basic blues", "Blues", "shuffle", "C7 | C7 | C7 | C7 | F7 | F7 | C7 | C7 | G7 | F7 | C7 | G7", "Three chords and the truth."),
    ("Quick-change blues", "Blues", "slow-blues", "C7 | F7 | C7 | C7 | F7 | F7 | C7 | C7 | G7 | F7 | C7 F7 | C7 G7", "Four chord in bar two."),
    ("Minor blues", "Blues", "hard-bop", "Cm7 | Cm7 | Cm7 | Cm7 | Fm7 | Fm7 | Cm7 | Cm7 | Ab7 | G7#9 | Cm7 | Cm7", "Mr. P.C. shape."),
    ("Minor blues with 2-5", "Blues", "medium-swing", "Cm7 | Fm7 | Cm7 | Cm7 | Fm7 | Fm7 | Cm7 | Cm7 | Dm7b5 | G7b9 | Cm7 | Dm7b5 G7b9", "A little sweeter."),
    ("Bird blues", "Blues", "bebop", "Cmaj7 | Bm7b5 E7b9 | Am7 D7 | Gm7 C7 | F7 | Fm7 Bb7 | Em7 A7 | Ebm7 Ab7 | Dm7 | G7 | Cmaj7 A7 | Dm7 G7", "Parker's blues, a change every two beats."),
    ("8-bar blues", "Blues", "slow-blues", "C7 | G7 | F7 | F7 | C7 | G7 | C7 F7 | C7 G7", "Key to the Highway shape."),
    ("Waltz blues", "Blues", "jazz-waltz", "Cm7 | Cm7 | Cm7 | Cm7 | Fm7 | Fm7 | Cm7 | Cm7 | D7#9 | Db7#11 | Cm7 | Cm7", "Footprints territory."),
    # ----- rhythm changes and bridges -----
    ("Rhythm changes A", "Rhythm changes", "bebop", "Cmaj7 A7 | Dm7 G7 | Em7 A7 | Dm7 G7 | C7 | F7 Fm6 | Em7 A7 | Dm7 G7", "The first eight."),
    ("Rhythm changes bridge", "Rhythm changes", "bebop", "E7 | E7 | A7 | A7 | D7 | D7 | G7 | G7", "Dominants round the circle."),
    ("Rhythm changes, whole", "Rhythm changes", "bebop",
     "Cmaj7 A7 | Dm7 G7 | Em7 A7 | Dm7 G7 | C7 | F7 Fm6 | Em7 A7 | Dm7 G7 | Cmaj7 A7 | Dm7 G7 | Em7 A7 | Dm7 G7 | C7 | F7 Fm6 | Dm7 G7 | Cmaj7 | "
     "E7 | E7 | A7 | A7 | D7 | D7 | G7 | G7 | Cmaj7 A7 | Dm7 G7 | Em7 A7 | Dm7 G7 | C7 | F7 Fm6 | Dm7 G7 | Cmaj7", "All 32 bars."),
    ("Montgomery-Ward bridge", "Rhythm changes", "medium-swing", "Gm7 | C7 | Fmaj7 | Fmaj7 | Am7 | D7 | Dm7 | G7", "The other bridge: to four, then to five."),
    ("Honeysuckle bridge", "Rhythm changes", "medium-swing", "C7 | C7 | Fmaj7 | Fmaj7 | D7 | D7 | G7 | G7", "Up a fourth, up a tone."),
    # ----- cycles and Coltrane -----
    ("Circle of dominants", "Cycles", "medium-swing", "C7 | F7 | Bb7 | Eb7 | Ab7 | Db7 | F#7 | B7 | E7 | A7 | D7 | G7", "All twelve sevenths."),
    ("Circle of fourths, diatonic", "Cycles", "medium-swing", "Cmaj7 | Fmaj7 | Bm7b5 | Em7 | Am7 | Dm7 | G7 | Cmaj7", "Every chord in the key."),
    ("Minor cycle", "Cycles", "bossa", "Cm7 | Fm7 | Bb7 | Ebmaj7 | Abmaj7 | Dm7b5 | G7b9 | Cm6", "Fly Me to the Moon in minor."),
    ("Giant Steps cycle", "Cycles", "bebop", "Bmaj7 D7 | Gmaj7 Bb7 | Ebmaj7 | Am7 D7 | Gmaj7 Bb7 | Ebmaj7 F#7 | Bmaj7 | Fm7 Bb7", "Three keys a major third apart."),
    ("Countdown 2-5-1", "Cycles", "bebop", "Dm7 Eb7 | Abmaj7 B7 | Emaj7 G7 | Cmaj7", "A 2-5-1 taken through Coltrane's thirds."),
    ("Minor-third 2-5s", "Cycles", "even-eighths", "Dm7 G7 | Fm7 Bb7 | Abm7 Db7 | Bm7 E7", "Same shape, four keys."),
    ("Major sevenths in minor thirds", "Cycles", "modal", "Cmaj7 | Ebmaj7 | Gbmaj7 | Amaj7", "Floating, no fives."),
    # ----- modal and vamps -----
    ("Dorian vamp", "Modal & vamps", "modal", "Cm7 | Cm7 | F7/C | F7/C", "One minor sound."),
    ("So What", "Modal & vamps", "modal", " | ".join(["Dm7"] * 16 + ["Ebm7"] * 8 + ["Dm7"] * 8), "16 of D, 8 of E flat, 8 of D."),
    ("Lydian vamp", "Modal & vamps", "even-eighths", "Cmaj7#11 | Cmaj7#11 | D/C | D/C", "Bright and unresolved."),
    ("Mixolydian vamp", "Modal & vamps", "soul-jazz", "C7 | Bb/C | F/C | C7", "Freddie's kitchen."),
    ("Phrygian vamp", "Modal & vamps", "afro-cuban", "Cm7 | Dbmaj7/C | Cm7 | Dbmaj7/C", "Half step above the root."),
    ("Maiden sus", "Modal & vamps", "even-eighths", "Am9/D | Am9/D | Cm9/F | Cm9/F", "Suspended chords that never land."),
    ("Funk vamp", "Modal & vamps", "jazz-funk", "Cm7 | F7 | Cm7 | F7", "Chameleon's two chords."),
    ("One-chord funk", "Modal & vamps", "funk", "C9 | C9 | C9 | C9", "Stay there and mean it."),
    # ----- latin -----
    ("Bossa A", "Latin", "bossa", "Cmaj7 | Cmaj7 | D7 | D7 | Dm7 | Db7#11 | Cmaj7 | Db7#11", "Ipanema's first eight, in C."),
    ("Blue Bossa shape", "Latin", "bossa", "Cm7 | Cm7 | Fm7 | Fm7 | Dm7b5 | G7b9 | Cm7 | Cm7 | Ebm7 | Ab7 | Dbmaj7 | Dbmaj7 | Dm7b5 | G7b9 | Cm7 | Dm7b5 G7b9", "Minor, up a half step, and back."),
    ("Montuno 1-4-5-4", "Latin", "salsa", "C | F | G7 | F", "Guantanamera's cousins."),
    ("Montuno minor", "Latin", "salsa", "Cm7 | Fm7 G7", "Two bars, all night."),
    ("Andalusian cadence", "Latin", "latin-swing", "Cm | Bb7 | Abmaj7 | G7b9", "Down to the five."),
    # ----- ballads and standards -----
    ("Line cliche, minor", "Standards", "ballad", "Cm | Cmmaj7 | Cm7 | Cm6", "One voice moves, the rest wait."),
    ("Line cliche, major", "Standards", "ballad", "C | Cmaj7 | C7 | F Fm6", "And the four turns minor."),
    ("Autumn A", "Standards", "medium-swing", "Fm7 | Bb7 | Ebmaj7 | Abmaj7 | Dm7b5 | G7b9 | Cm6 | Cm6", "Relative major, then minor."),
    ("Four to minor four", "Standards", "ballad", "Cmaj7 | C7 | Fmaj7 | Fm6 Bb7 | Em7 | A7b9 | Dm7 | G7", "The melancholy turn."),
    ("Stella opening", "Standards", "ballad", "F#m7b5 | B7b9 | Dm7 | G7 | Gm7 | C7 | Fmaj7 | Bb7", "Starts anywhere but home."),
    ("Sunny Side opening", "Standards", "medium-swing", "Cmaj7 | E7 | Fmaj7 | G7 | Am7 | D7 | Dm7 | G7", "Three-major does the lifting."),
    # ----- soul, gospel, pop -----
    ("1-5-6-4", "Pop & soul", "pop-ballad", "C | G | Am | F", "Half the radio."),
    ("6-4-1-5", "Pop & soul", "house", "Am7 | Fmaj7 | C | G", "The other half."),
    ("Doo-wop 1-6-4-5", "Pop & soul", "gospel", "C | Am | F | G7", "Fifties slow dance."),
    ("4-3-2-1 soul", "Pop & soul", "neo-soul", "Fmaj9 | Em7 | Dm9 | Cmaj9", "Falling, softly."),
    ("Royal road 4-5-3-6", "Pop & soul", "disco", "Fmaj7 | G7 | Em7 | Am7", "Endless lift."),
    ("Neo-soul 2-3-4", "Pop & soul", "neo-soul", "Dm9 | Em7 | Fmaj9 | Em7 A7#9", "Loop it at midnight."),
    ("Just the Two", "Pop & soul", "neo-soul", "Fmaj7 E7 | Am7 | Fmaj7 E7 | Am7 Gm7 C7", "Smooth four-three-six."),
    ("Gospel walk-up", "Pop & soul", "gospel", "C C/E | F F#dim7 | C/G A7 | D7 G7", "Straight up the aisle."),
    ("Mixolydian rock", "Pop & soul", "rock", "C | Bb | F | C", "One, flat seven, four."),
    ("Creep changes", "Pop & soul", "pop-ballad", "C | E | F | Fm", "Major three, minor four."),
)
