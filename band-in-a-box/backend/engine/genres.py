"""The 32 styles the band can play, each with its own instruments and parts.

``bass=None`` or ``drums=None`` means the jazz players, who improvise their line;
otherwise a written groove from :mod:`groove`. Sound numbers are General MIDI.
"""
from __future__ import annotations

from dataclasses import dataclass

from .groove import BassGroove, DrumGroove, Part

GRAND, EP, FM_EP, CLAV, VIBES = 0, 4, 5, 7, 11
ORGAN, PERC_ORGAN, ROCK_ORGAN, ACCORDION, HARMONICA = 16, 17, 18, 21, 22
NYLON, STEEL, JAZZ_GTR, CLEAN, MUTED, DRIVE = 24, 25, 26, 27, 28, 29
UPRIGHT, FINGER, PICK, FRETLESS, SLAP, SYNTH_BASS, SYNTH_BASS_2, TUBA = 32, 33, 34, 35, 36, 38, 39, 58
STRINGS, SLOW_STRINGS, OOHS, TRUMPET, TROMBONE, MUTED_TPT, BRASS = 48, 49, 53, 56, 57, 59, 61
TENOR, BARI, CLARINET, FLUTE, WARM_PAD, POLY, BANJO, FIDDLE = 66, 67, 71, 73, 89, 90, 105, 110
STANDARD, ROOM, POWER, ELECTRONIC, TR808, DANCE, JAZZ_KIT, BRUSH = 0, 8, 16, 24, 25, 26, 32, 40


@dataclass(frozen=True)
class Genre:
    id: str
    name: str
    family: str
    about: str
    bpm: int
    colour: str
    low: int = 40                # tempo range that suits it
    high: int = 300
    meter: int | None = None     # None: whatever the tune is in
    swing: float | None = None   # None: by tempo
    straight: bool = False       # keeps its own swing, whatever the player's
    swing_sixteenths: bool = False
    floor: float = 0.2           # never plays softer than this
    kit: int = JAZZ_KIT
    bass_sound: int = UPRIGHT
    bass_feel: str = "auto"
    drum_feel: str = "auto"
    bass: BassGroove | None = None
    drums: DrumGroove | None = None
    parts: tuple[Part, ...] = ()
    logic: bool = False          # its bass and drums suit the Live Band project in Logic


# ----- chord rhythms used by several styles, in eighths over two bars -----------
COMP = (
    "x-......|......x-",
    "x-.x....|........",
    "...x....|.x......",
    ".x....x-|........",
    "x..x....|..x..x..",
    ".x..x...|.x....A-",
    "..x..x..|.x..x...",
    ".x.x..x.|.x..x..A",
)
FOUR = ("x.x.x.x.", "x.X.x.X.")
PAD = ("x-------",)


def piano(name="Piano", program=GRAND, patterns=COMP, slot="keys", **k) -> Part:
    k = dict(voicing="rootless", low=53, high=72, level=-6, pan=50, on=False) | k
    return Part(slot, name, program, patterns, **k)


def guitar(name="Guitar", program=JAZZ_GTR, patterns=COMP, **k) -> Part:
    k = dict(voicing="shell", low=50, high=71, level=-6, pan=84, strum=5.0) | k
    return Part("guitar", name, program, patterns, **k)


def green(**k) -> Part:
    return guitar("Rhythm guitar", JAZZ_GTR, FOUR, **(dict(length=0.42, strum=6.0, level=-13) | k))


def pad(name="Strings", program=SLOW_STRINGS, **k) -> Part:
    k = dict(patterns=PAD, voicing="seventh", low=55, high=77, level=-14, length=1.0) | k
    return Part("pad", name, program, **k)


def lead(name, program, patterns, **k) -> Part:
    k = dict(voicing="rootless", low=60, high=80, level=-4, pan=74, rests=0.45, from_heat=0.4) | k
    return Part("lead", name, program, patterns, **k)


def perc(name, *patterns, **k) -> Part:
    k = dict(steps=4, level=-4, pan=40) | k
    return Part("perc", name, 0, patterns, **k)


STABS = ("........|...x....", "...x-...|........", ".x......|...x..X.", "..x..X..|......X-", ".x.x..X.|....x.X.")

CONGAS = ({"conga_mute": "..o. ..x. ..o. ..o.", "conga": ".... .... .... x.x."},
          {"conga_mute": "o.o. o.x. o.o. o...", "conga": ".... .... .... x.x.", "tumba": ".... .... ...o ...."},
          {"conga_mute": "oooo o.x. oooo o...", "conga": ".... .... .... x.x.", "tumba": ".... .... ..x. ...o"})
SHAKER = ({"shaker": "x.o. x.o. x.o. x.o."}, {"shaker": "xoxo xoxo xoxo xoxo"})

_ALL = (
    # ======================= jazz =======================
    Genre("medium-swing", "Medium Swing", "Jazz", "The house trio. Walks, comps and listens.", 138, "#E8A33D", 90, 210,
          kit=BRUSH, logic=True, parts=(green(on=False), piano(), lead("Vibes", VIBES, STABS, on=False))),
    Genre("bebop", "Up-Tempo Bop", "Jazz", "Burning ride cymbal, four to the floor bass.", 232, "#E4572E", 180, 320,
          bass_feel="walk", drum_feel="ride", floor=0.3, logic=True,
          parts=(piano(patterns=COMP[:5]), guitar(on=False, patterns=COMP[:4]))),
    Genre("ballad", "Ballad", "Jazz", "Brushes, long notes and a lot of air.", 62, "#5C7AEA", 44, 90,
          kit=BRUSH, bass_feel="two", drum_feel="brushes", logic=True,
          parts=(guitar(on=False, patterns=("x-------", "x---..x-"), strum=16, level=-12), piano(patterns=("x-------", "x---x---")), pad())),
    Genre("slow-swing", "Slow Swing", "Jazz", "Greasy, behind the beat, half a drink in.", 88, "#B5651D", 66, 112,
          kit=BRUSH, swing=0.66, logic=True, parts=(green(), piano(), lead("Muted trumpet", MUTED_TPT, STABS[:3], voicing="shell", on=False))),
    Genre("jazz-waltz", "Jazz Waltz", "Jazz", "Three in a bar, rolling. Turns any tune into a waltz.", 150, "#4FB0AE", 90, 220, meter=3,
          kit=BRUSH, logic=True, parts=(
              piano(patterns=("x-....|...x..", ".x....|x-....", ".x.x..|...x..", ".x..x.|.x.x.."), meter=3),
              guitar(patterns=("x-....|......", ".x....|...x..", ".x.x..|.x...."), meter=3, on=False))),
    Genre("bossa", "Bossa Nova", "Jazz", "Nylon guitar, rim clicks, Ipanema at dusk.", 132, "#2FA37C", 100, 170, swing=0.5, straight=True,
          floor=0.3, kit=BRUSH,
          bass=BassGroove(("R-----5- 5-----R-", "R-----5r 5-----A-", "R--r--5r 5--r--A-")),
          drums=DrumGroove((
              {"kick": "x.....o. x.....o.", "rim": "x..... x. ....x...|....x... x.....x.", "hat": "o.o.o.o.o.o.o.o."},
              {"kick": "x.....o. x.....o.", "rim": "x.....x. ....x...|....x... x.....x.", "hat": "xoxoxoxoxoxoxoxo", "pedal": "....o.......o..."},
          ), crash=False),
          parts=(Part("guitar", "Nylon guitar", NYLON, ("x..x..x.|..x..x..", "x..x..x.|.x..x..A", "x.xx..x.|.x..x.xA"), "rootless", 50, 69,
                      level=-4, pan=84, strum=7),
                 piano(), pad(on=False), lead("Flute", FLUTE, ("x---.... |........", "....x---|--......"), voicing="octave", on=False),
                 perc("Shaker", *SHAKER))),
    Genre("samba", "Samba", "Jazz", "Two-feel surdo, tamborim, carnival underneath.", 208, "#F2C14E", 150, 250, swing=0.5, straight=True,
          floor=0.38, kit=JAZZ_KIT,
          bass=BassGroove(("R--r5--5", "R--55--r", "R--r5-5A"), steps=2),
          drums=DrumGroove((
              {"kick": "x..ox..o", "rim": "x.x..x.x|.x.x..x.", "hat": "xoxoxoxo", "pedal": "..x...x."},
              {"kick": "x..ox..o", "snare": "oooXooXo|oXooXooX", "ride": "x.x.x.x.", "pedal": "..x...x."},
          ), steps=2),
          parts=(guitar("Nylon guitar", NYLON, ("x.x..x.x|.x.x..x.", "x.xx.x.x|.x.xx.x."), voicing="rootless", length=0.6),
                 piano(patterns=("x.x..x..|.x.x..x.",)),
                 perc("Batucada", {"surdo": "o...X...", "shaker": "xoxoxoxo"},
                      {"surdo": "o...X...", "shaker": "xoxoxoxo", "agogo_hi": "x..x....|x..x....", "agogo_lo": ".....x.x|.....xx."}, steps=2))),
    Genre("afro-cuban", "Afro-Cuban Jazz", "Jazz", "Tumbao, cascara and a proper montuno.", 188, "#D7263D", 130, 230, swing=0.5, straight=True,
          floor=0.4, kit=JAZZ_KIT,
          bass=BassGroove(("...5--A-", "R..5--A-", "...5..A-"), steps=2),
          drums=DrumGroove((
              {"kick": "...x....", "rim": "x..x...x|..x.x...", "pedal": "..x...x.", "ride": "x.x.x.x."},
              {"kick": "...x....", "rim": "x..x...x|..x.x...", "bell": "x.xx.xx.|x.xx.x.x", "pedal": "..x...x."},
          ), steps=2),
          parts=(Part("keys", "Montuno piano", GRAND, ("X.xx.x.x|.x.x.x.x", "X.x0.x.2|.x.1.x.x"), "seventh", 55, 76, level=-2, pan=50, length=0.7),
                 lead("Horns", BRASS, STABS, on=False),
                 perc("Congas and bell", {"conga_mute": "o.x.o...", "conga": "......xx", "cowbell": "x...x..."},
                      {"conga_mute": "ooxoo...", "conga": "......xx", "tumba": "...o....", "cowbell": "x.x.xxx.|x.xxx.x."}, steps=2))),
    Genre("latin-swing", "Latin / Swing", "Jazz", "Mambo bell over a jazz bass. Night in Tunisia land.", 176, "#C73E1D", 130, 240, swing=0.56,
          floor=0.32, bass=BassGroove(("R--5--8-", "R--5-.A-", "R-.5r.A-"), steps=2),
          drums=DrumGroove((
              {"kick": "x..o....", "ride": "x.xox.xo", "rim": "......x.", "pedal": "..x...x."},
              {"kick": "x..x..o.", "bell": "x.xx.xx.", "tom1": "......x.|......xx", "snare": "..o.....", "pedal": "..x...x."},
          ), steps=2),
          parts=(piano(patterns=("x..x....|x..x....", ".x.x..x.|.x.x..x.")), guitar(on=False), perc("Congas", *({k: v for k, v in c.items()} for c in CONGAS), on=False))),
    Genre("hard-bop", "Hard Bop Shuffle", "Jazz", "Blakey press rolls, backbeat, church on Sunday.", 126, "#9B2226", 96, 170, swing=0.67, straight=True,
          floor=0.4, bass_feel="walk",
          drums=DrumGroove((
              {"kick": "o..o..o..o..", "ride": "x.xx.xx.xx.x", "snare": "...X.....X..", "pedal": "...x.....x.."},
              {"kick": "x..o..x..o..", "ride": "x.xX.xx.xX.x", "snare": "..oX.o..oX.o", "pedal": "...x.....x.."},
          ), steps=3),
          parts=(piano(patterns=COMP[2:]), lead("Two horns", TENOR, STABS, voicing="shell", low=55, high=74, rests=0.35))),
    Genre("soul-jazz", "Soul Jazz Organ", "Jazz", "Greasy Hammond, guitar chanks, deep pocket.", 118, "#7B2D8B", 84, 150, swing=0.64,
          floor=0.38, bass_feel="walk", bass_sound=ORGAN,
          drums=DrumGroove((
              {"kick": "x.....o..o..", "ride": "x.xx.xx.xx.x", "rim": ".........x..", "pedal": "...x.....x.."},
              {"kick": "x....ox..o..", "ride": "x.xx.xx.xx.x", "snare": "..?X.....X.?", "pedal": "...x.....x.."},
          ), steps=3),
          parts=(Part("keys", "Hammond", ORGAN, ("x-------|------x-", "x--x----|..x-..x-", ".x-.x---|.x..x-A-"), "rootless", 55, 74, level=-10, pan=50, length=1.0),
                 guitar(patterns=("..x...x.", "..x..xx.", "..x...x.|..x..xx."), length=0.35, level=-8), lead("Tenor sax", TENOR, STABS, voicing="shell", on=False))),
    Genre("modal", "Modal", "Jazz", "One chord, a wide sky, a drummer who rolls.", 160, "#3D5A80", 110, 230, floor=0.3,
          drum_feel="ride", parts=(piano(patterns=("x-------|--------", "x--x----|--------", "...x----|.x--x---"), voicing="rootless", length=1.0), pad(on=False))),
    Genre("gypsy", "Gypsy Jazz", "Jazz", "No drums needed: la pompe on two guitars.", 196, "#8A5A44", 130, 280, swing=0.62, floor=0.38,
          kit=BRUSH, bass_feel="two", drum_feel="brushes", 
          parts=(Part("guitar", "La pompe", STEEL, ("x.X.x.X.", "x.X.x.Xo"), "seventh", 45, 67, level=-2, pan=80, strum=7, length=0.4),
                 lead("Clarinet", CLARINET, ("x---....|........", "..x-x---|........"), voicing="octave", low=65, high=80, on=False),
                 pad("Accordion", ACCORDION, on=False))),
    Genre("big-band", "Big Band", "Jazz", "Basie: quarter notes, shout choruses, brass on the ands.", 158, "#D4A017", 110, 230, floor=0.42, bass_feel="walk", drum_feel="ride",
          parts=(green(), piano(patterns=COMP[:4]),
                 lead("Brass section", BRASS, STABS, rests=0.3, high=79),
                 pad("Saxes", TENOR, voicing="rootless", low=50, high=68, patterns=("x-------|....x---", "x---x---|--......")))),
    Genre("new-orleans", "New Orleans", "Jazz", "Second line: buzzing snare, tuba, a parade.", 184, "#00798C", 120, 230, swing=0.58, straight=True,
          floor=0.45, kit=STANDARD, bass_sound=TUBA,
          bass=BassGroove(("R.5.R.5.", "R.5.3.5.", "R.5.R-3a"), steps=2, centre=34),
          drums=DrumGroove((
              {"kick": "x..x..x.|x...x...", "snare": "x.oxo.xo|o.xoxox.", "pedal": "..x...x."},
              {"kick": "x..x..x.|x..x..x.", "snare": "XoxXoxXo|oxXoxoXx", "cowbell": "x.x.x.x.", "pedal": "..x...x."},
          ), steps=2),
          parts=(Part("guitar", "Banjo", BANJO, FOUR, "seventh", 50, 69, level=-6, pan=84, strum=5, length=0.4),
                 piano("Barrelhouse piano", 3, COMP[2:]),
                 lead("Trombone and clarinet", TROMBONE, STABS, voicing="shell", low=50, high=67, on=True))),
    Genre("even-eighths", "Even 8ths", "Jazz", "ECM air: open cymbals, straight time, space.", 126, "#7FB7BE", 80, 180, swing=0.5, straight=True, floor=0.25,
          bass=BassGroove(("R-----5-", "R--5--8-", "R--R-5-a"), steps=2), bass_sound=UPRIGHT,
          drums=DrumGroove((
              {"ride": "x.oxo.x.", "kick": "x....o..", "pedal": "..o...o."},
              {"ride": "x.xoxox.|xox.xoxo", "kick": "x..o..x.|...x.o..", "rim": "......x.|...x....", "pedal": "..x...x."},
          ), steps=2),
          parts=(piano(patterns=("x-------|--------", "x--x----|--..x---"), length=1.0), guitar("Clean guitar", CLEAN, ("0-2-3-2-|1-3-2-1-", "0.2.3.1.|2.3.1.2."), voicing="rootless", level=-10, on=True),
                 pad("Pad", WARM_PAD))),
    # ======================= groove =======================
    Genre("jazz-funk", "Jazz Funk", "Groove", "Headhunters: clavinet, slap and sixteenths.", 98, "#EF6F6C", 78, 124, swing=0.55, straight=True, swing_sixteenths=True, floor=0.45,
          kit=ROOM, bass_sound=FINGER,
          bass=BassGroove(("R--. ..R- ..8. 7-.a", "R-.x ..R. .x8. 7.a.", "R.xR .x8. x.R. 7.8a")),
          drums=DrumGroove((
              {"kick": "x... ..x. ..x. ....", "snare": ".... X... .... X...", "hat": "x.x. x.x. x.x. x.x."},
              {"kick": "x..x ..x. .x.. ..?.", "snare": ".?.. X..o .o.. X..o", "hat": "xoxo xoxo xoxo xoo.", "open": ".... .... .... ..x."},
              {"kick": "x..x .... .xx. ...x", "snare": ".o.. X..o .o.o X.oo", "hat": "XoxoXoxoXoxoXox.", "open": ".... .... .... ...x"})),
          parts=(Part("keys", "Clavinet", CLAV, ("..x. .... ..x. x...", "x.xx ..x. .xx. ..x.", "0.xx .2x. 1xx. .3x."), "shell", 52, 70, steps=4, level=-6, pan=48, length=0.6),
                 guitar("Funk guitar", MUTED, ("..x. ..x. ..x. ..x.", "x.xx .xx. x.xx .xx."), voicing="triad", steps=4, length=0.4),
                 lead("Horn section", BRASS, ("........|...x..x.", "x..x....|........", "..x..x..|....X-.."), on=False),
                 perc("Congas", *CONGAS, on=False))),
    Genre("funk", "Funk", "Groove", "On the one. Tight as a drum, obviously.", 106, "#FF7F11", 88, 126, swing=0.5, straight=True, floor=0.5,
          kit=STANDARD, bass_sound=FINGER,
          bass=BassGroove(("R... ..R. ..5. 7.8.", "R..R ..8. .xR. 57a.", "R.xR ..8x .xR. 7.8a")),
          drums=DrumGroove((
              {"kick": "X..x .... ..x. ....", "snare": ".... X... .... X...", "hat": "x.x. x.x. x.x. x.x."},
              {"kick": "X.x. ..x. ..x. .x..", "snare": ".... X..o .o.. X...", "hat": "xoxo xoxo xoxo xoxo"},
              {"kick": "X.x. ...o ..xx ....", "snare": "...o X..o .o.o X..o", "hat": "XoxoXoxoXoxoXox.", "open": ".... .... .... ..x."})),
          parts=(guitar("Chank guitar", MUTED, ("..x. .... ..x. ....", "x.xx .xxx x.xx .xx.", "xxXx xxXx xxXx xXxx"), voicing="triad", low=57, high=74, steps=4, length=0.4),
                 Part("keys", "Organ", PERC_ORGAN, ("x--- .... .... ....", "..x- .... ..x- ...."), "seventh", 57, 74, steps=4, level=-10),
                 lead("Horn section", BRASS, ("x.......|........", "..x..x..|........", "........|x.xX.x..")))),
    Genre("neo-soul", "Neo-Soul", "Groove", "Drunk hats, fat Rhodes, late snare.", 82, "#A26769", 64, 100, swing=0.6, straight=True, swing_sixteenths=True, floor=0.38,
          kit=ROOM, bass_sound=FINGER,
          bass=BassGroove(("R--- ...R .-5- ..a.", "R--. ..xR --7. 5.a.", "R-.x .R8. x.R- 7.a.")),
          drums=DrumGroove((
              {"kick": "x... ...x ..x. ....", "rim": ".... x... .... x...", "hat": "x.o. x.o. x.o. x.o."},
              {"kick": "x..o ...x ..x. .?..", "snare": ".... X..? .?.. X...", "hat": "xoxo xoxo xoxo xo.o", "open": ".... .... .... ..o."}), crash=False),
          parts=(Part("keys", "Rhodes", EP, ("x------- --------", "x---..x- --------", "x--..x-- ..x-..A-"), "rootless", 52, 72, steps=4, level=-6, pan=52, strum=9, length=1.0),
                 guitar("Clean guitar", CLEAN, ("....0.2.3.......", "..x.....2.3.1..."), voicing="rootless", low=60, high=79, steps=4, level=-10, rests=0.35),
                 pad("Voices", OOHS, on=False), perc("Shaker", *SHAKER, on=False))),
    Genre("lofi", "Lo-Fi Hip-Hop", "Groove", "Dusty loop, rainy window, two a.m.", 78, "#8D86C9", 62, 94, swing=0.62, straight=True, swing_sixteenths=True, floor=0.3,
          kit=TR808, bass_sound=UPRIGHT,
          bass=BassGroove(("R------- ..5-..a-", "R-----R- ..5---a-")),
          drums=DrumGroove((
              {"kick": "x... .... ..x. ....", "snare": ".... x... .... x...", "hat": "o.o. o.o. o.o. o.o."},
              {"kick": "x..x .... ..x. ...?", "snare": ".... x... .... x..?", "hat": "x.o. x.oo x.o. x.o."}), crash=False),
          parts=(Part("keys", "Dusty Rhodes", EP, ("x---------------", "x-----x---------", "x-----..x-..x---"), "rootless", 53, 71, steps=4, level=-10, strum=14, length=1.0),
                 lead("Vibes", VIBES, ("0---....2---....", "....2-3-....1---"), steps=4, rests=0.5, from_heat=0.0), pad("Pad", WARM_PAD, on=False))),
    Genre("motown", "Motown", "Groove", "Tambourine, melodic bass, snare on all four.", 122, "#F7B538", 96, 142, swing=0.54, straight=True, floor=0.5,
          kit=STANDARD, bass_sound=FINGER,
          bass=BassGroove(("R.RR5.8.", "R-R35.7a", "R.R35R7a"), steps=2),
          drums=DrumGroove((
              {"kick": "x...x...", "snare": "..X...X.", "hat": "x.x.x.x."},
              {"kick": "x..xx...", "snare": "x.X.x.X.", "hat": "xoxoxoxo"}), steps=2),
          parts=(guitar("Backbeat guitar", CLEAN, ("..x...x.",), voicing="triad", low=60, high=77, length=0.3), piano("Piano", GRAND, ("x.x.x.x.", "x.xxx.xx"), voicing="triad", low=55, high=74, length=0.6, on=True),
                 pad("Strings", STRINGS), perc("Tambourine", {"tamb": "o.x.o.x."}, {"tamb": "ooxoooxo"}, steps=2), lead("Horns", BRASS, STABS, on=False))),
    Genre("gospel", "Gospel 12/8", "Groove", "Rolling triplets, organ swells, hands in the air.", 72, "#B6465F", 54, 96, floor=0.45, swing=0.667, straight=True,
          kit=ROOM, bass_sound=FINGER,
          bass=BassGroove(("R-- --5 R-- --a", "R-R --5 8-7 5-a"), steps=3),
          drums=DrumGroove((
              {"kick": "x....ox.....", "snare": "...X.....X..", "hat": "xoxxoxxoxxox"},
              {"kick": "x.x..xx.x...", "snare": "...X.o..oX.o", "ride": "xxxxxxxxxxxx", "pedal": "...x.....x.."}), steps=3),
          parts=(Part("keys", "Hammond", ORGAN, PAD, "seventh", 55, 76, level=-8, length=1.0), piano("Church piano", GRAND, slot="keys2", patterns= ("x--x--x--x--", "x.xx.xx.xx.x"), steps=3, voicing="triad", low=57, high=76),
                 pad("Choir", OOHS), perc("Tambourine", {"tamb": "o..x..o..x.."}, {"tamb": "o.ox.oo.ox.o"}, steps=3, on=False))),
    Genre("slow-blues", "Slow Blues 12/8", "Groove", "Last set, nobody leaving.", 58, "#1D4E89", 44, 80, floor=0.35, swing=0.667, straight=True,
          kit=ROOM, bass_sound=FINGER,
          bass=BassGroove(("R-- --5 R-- 5-a", "R-R 3-- 5-- 7-a", "R-R 3-3 5-5 7-a"), steps=3),
          drums=DrumGroove((
              {"kick": "x.....x.....", "rim": "...x.....x..", "hat": "xooxooxooxoo"},
              {"kick": "x....xx.x...", "snare": "...X.....X.o", "ride": "xooxooxooxoo", "pedal": "...x.....x.."}), steps=3),
          parts=(guitar("Guitar", CLEAN, ("......x-....", "..x...x-x...", "x-x...x-x..."), steps=3, voicing="rootless"), Part("keys", "Organ", ORGAN, PAD, "rootless", 55, 74, level=-14, length=1.0),
                 piano("Blues piano", GRAND, slot="keys2", patterns= ("xxxxxxxxxxxx", "x.xx.xx.xx.x"), steps=3, low=58, high=76, level=-14, length=0.7))),
    Genre("shuffle", "Chicago Shuffle", "Groove", "Boogie bass, harp wailing, beer on the floor.", 124, "#386FA4", 92, 160, floor=0.45, swing=0.667, straight=True,
          kit=STANDARD, bass_sound=FINGER,
          bass=BassGroove(("R-.3-.5-.7-.", "R-R3-35-57-7"), steps=3),
          drums=DrumGroove((
              {"kick": "x..x..x..x..", "snare": "...X.....X..", "hat": "x.xx.xx.xx.x"},
              {"kick": "x.ox..x.ox..", "snare": "o.oX.oo.oX.o", "ride": "x.xx.xx.xx.x"}), steps=3),
          parts=(guitar("Rhythm guitar", CLEAN, ("x.xx.xx.xx.x",), steps=3, voicing="power", low=45, high=62, length=0.5), piano("Barrelhouse", 3, COMP[2:], voicing="seventh"),
                 lead("Harmonica", HARMONICA, ("x-----..|........", "..x-x---|........"), voicing="shell", on=False))),
    # ======================= world & songs =======================
    Genre("salsa", "Salsa", "World", "Son clave, bongo bell, montuno all night.", 196, "#E63946", 160, 230, swing=0.5, straight=True, floor=0.5,
          kit=STANDARD, bass_sound=UPRIGHT, bass=BassGroove(("...5--A-", "...5-.A-", "R..5--A-"), steps=2),
          drums=DrumGroove(({"timbale_hi": "x.xx.x.x|x.x.xx.x", "pedal": "..x...x."},
                            {"cowbell": "X.xxX.xx|X.xxX.xx", "timbale_hi": "......x.|...x....", "kick": "...x....", "pedal": "..x...x."}), steps=2),
          parts=(Part("keys", "Montuno piano", GRAND, ("X.xx.x.x|.x.x.x.x", "X.x0.x.2|.x.1.x.x"), "seventh", 55, 76, pan=50, length=0.7),
                 lead("Trombones", TROMBONE, STABS, voicing="shell", low=50, high=67),
                 perc("Congas, clave, bongo bell", {"conga_mute": "o.x.o...", "conga": "......xx", "claves": "..x.x...|x..x..x."},
                      {"conga_mute": "ooxoo...", "conga": "......xx", "claves": "..x.x...|x..x..x.", "guiro": "x.xxx.xx"}, steps=2))),
    Genre("afrobeat", "Afrobeat", "World", "Tony Allen drums, chicken guitar, horns for days.", 112, "#588157", 94, 132, swing=0.52, straight=True, floor=0.45,
          kit=ROOM, bass_sound=FINGER,
          bass=BassGroove(("R.R. ..5. 7.R. ....", "R.R. .5.7 ..R. 5.a.")),
          drums=DrumGroove((
              {"kick": "x... ..x. ..x. ..x.", "snare": ".... ..o. .... x..o", "hat": "x.xx x.xx x.xx x.xx"},
              {"kick": "x..x ..x. ..x. .x..", "snare": "..o. .o.x ..o. x..o", "hat": "xoxxxoxxxoxxxoxx", "open": ".... ..x. .... ...."})),
          parts=(guitar("Tenor guitar", MUTED, ("0.2. 1.2. 0.2. 3.1.", "0.21 .20. 1.23 .21."), voicing="seventh", low=57, high=74, steps=4, length=0.6), Part("keys", "Organ", PERC_ORGAN, ("..x. ..x. ..x. ..x.",), "rootless", 55, 72, steps=4, level=-12, length=0.5),
                 lead("Horns", BRASS, ("x--x--x-|........", "..x..x..|x---....")), perc("Shekere and congas", *CONGAS))),
    Genre("reggae", "Reggae One Drop", "World", "Nothing on one. Everything on three.", 76, "#2A9D8F", 60, 96, swing=0.56, straight=True, floor=0.4,
          kit=ROOM, bass_sound=FINGER, 
          bass=BassGroove(("..R-R-5-", "R-.R5-..|..R-3-5-", "R-RR..5a"), steps=2, centre=31),
          drums=DrumGroove(({"kick": "....X...", "rim": "....X...", "hat": "x.xox.xo"},
                            {"kick": "....X...", "snare": "....X..?", "hat": "xoxoxoxo", "open": ".......o"}), steps=2),
          parts=(guitar("Skank guitar", CLEAN, ("..x...x.",), voicing="triad", low=57, high=74, length=0.3, level=0), Part("keys", "Bubble organ", PERC_ORGAN, (".x.x.x.x",), "triad", 55, 70, level=-10, length=0.4),
                 lead("Horns", BRASS, STABS[:3], on=False))),
    Genre("country", "Country Train", "World", "Train beat, pedal steel, boots.", 148, "#BC6C25", 100, 220, swing=0.53, straight=True, floor=0.4,
          kit=BRUSH, bass=BassGroove(("R...5...", "R...5.3a"), steps=2),
          drums=DrumGroove(({"kick": "x...x...", "snare": "ooXoooXo", "pedal": "..x...x."}, {"kick": "x..ox...", "snare": "oxXoxoXx", "pedal": "..x...x."}), steps=2),
          parts=(guitar("Acoustic guitar", STEEL, ("..x...x.", "..xx..xx", "o.xoo.xo"), voicing="triad", low=50, high=71, strum=9), lead("Fiddle", FIDDLE, ("x-------|........", "....x---|x---...."), voicing="octave", low=67, high=80, on=False),
                 piano("Honky-tonk", 3, ("..x...x.",), voicing="triad"))),
    # ======================= pop & club =======================
    Genre("rock", "Rock", "Pop & club", "Eighths, backbeat, volume.", 124, "#C1121F", 90, 170, swing=0.5, straight=True, floor=0.55,
          kit=POWER, bass_sound=PICK, bass=BassGroove(("R-R-R-R-", "RRRRRRRR", "RRRRRR5a"), steps=2),
          drums=DrumGroove(({"kick": "X...x...", "snare": "..X...X.", "hat": "x.x.x.x."}, {"kick": "X..xx...", "snare": "..X...X.", "hat": "xoxoxoxo"},
                            {"kick": "X.xxx..x", "snare": "..X...X.", "ride": "x.x.x.x."}), steps=2),
          parts=(guitar("Drive guitar", DRIVE, ("x-------", "xxxxxxxx", "X.xxX.xx"), voicing="power", low=40, high=57, level=-6, length=0.8), Part("keys", "Rock organ", ROCK_ORGAN, PAD, "triad", 57, 74, level=-14, on=False), pad(on=False))),
    Genre("pop-ballad", "Pop Ballad", "Pop & club", "Big chorus energy, lighters optional.", 74, "#6D9DC5", 56, 96, swing=0.5, straight=True, floor=0.35,
          kit=ROOM, bass_sound=FINGER, bass=BassGroove(("R-------", "R--R--5-", "R--RR-5a"), steps=2),
          drums=DrumGroove(({"kick": "x.......", "rim": "....x...", "hat": "x.x.x.x."}, {"kick": "x..xx...|x....x..", "snare": "..X...X.", "hat": "xoxoxoxo"}), steps=2),
          parts=(guitar("Picked guitar", STEEL, ("01232123", "0.2.1.2."), voicing="triad", low=52, high=72, level=-8, length=1.5), pad(), piano("Piano", GRAND, ("x-------", "x-x-x-x-"), voicing="triad", length=1.0))),
    Genre("disco", "Disco", "Pop & club", "Four on the floor, octaves, strings, glitter.", 118, "#D81E9B", 106, 132, swing=0.5, straight=True, floor=0.55,
          kit=DANCE, bass_sound=FINGER, bass=BassGroove(("R.8.R.8.", "R.8.R.8a", "R88.R88a"), steps=2),
          drums=DrumGroove(({"kick": "X.X.X.X.", "snare": "..X...X.", "hat": "x.x.x.x.", "open": ".x.x.x.x"}, {"kick": "X.X.X.X.", "snare": "..X...X.", "clap": "..x...x.", "hat": "x.x.x.x.", "open": ".X.X.X.X"}), steps=2),
          parts=(guitar("Chic guitar", CLEAN, ("..xx ..x. ..xx ..x.", "x.xx .xxx x.xx .xx."), voicing="triad", low=59, high=76, steps=4, length=0.35), pad("Strings", STRINGS, patterns=("x-------", "x---x-x-")),
                 Part("keys", "Electric piano", FM_EP, ("x--x--x-",), "seventh", 55, 72, level=-10), perc("Congas", *CONGAS))),
    Genre("house", "Deep House", "Pop & club", "Warm chords, off-beat hats, dawn.", 122, "#3A86FF", 112, 130, swing=0.55, straight=True, swing_sixteenths=True, floor=0.5,
          kit=ELECTRONIC, bass_sound=SYNTH_BASS, bass=BassGroove(("..R. ..R. ..R. ..5.", "R..R ..R. ..8. R.7.")),
          drums=DrumGroove(({"kick": "X...X...X...X...", "open": "..x...x...x...x."}, {"kick": "X...X...X...X...", "clap": "....X.......X...", "open": "..x...x...x...x.", "hat": "xo.oxo.oxo.oxo.o"})),
          parts=(Part("keys", "Chord stabs", FM_EP, ("x.....x.....x...", "...x..x....x..x."), "rootless", 53, 72, steps=4, level=-4, length=0.8), pad("Pad", WARM_PAD), perc("Shaker", *SHAKER))),
)

GENRES: dict[str, Genre] = {g.id: g for g in _ALL}
DEFAULT = "medium-swing"

# iReal style names, to the genre that plays them.
FOR_STYLE = {
    "Medium Swing": "medium-swing", "Medium Up Swing": "medium-swing", "Medium Slow": "slow-swing", "Slow Swing": "slow-swing",
    "Up Tempo Swing": "bebop", "Ballad": "ballad", "Waltz": "jazz-waltz", "Bossa Nova": "bossa", "Latin": "afro-cuban",
    "Latin-Swing": "latin-swing", "Samba": "samba", "Afro": "latin-swing", "Calypso": "samba", "Even 8ths": "even-eighths",
    "Even 16ths": "jazz-funk", "Funk": "jazz-funk", "Rock Pop": "pop-ballad", "Slow Rock": "gospel",
}
TEMPO_FOR_STYLE = {"Medium Swing": 138, "Medium Up Swing": 172, "Medium Slow": 104, "Slow Swing": 88, "Up Tempo Swing": 224,
                   "Ballad": 64, "Waltz": 150, "Slow Rock": 72, "Latin": 176}
