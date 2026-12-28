"""Fader positions (0-127) and overall gain of each style on the built-in sounds.

Measured, not guessed: every part was rendered alone and its loudness (ITU-R
BS.1770) set against the bass and drums; ``gain`` keeps the loudest playing just
under clipping. Logic is not touched by any of this.
"""

BALANCE: dict[str, dict[str, float]] = {
    "medium-swing": {"gain": 2.43, "bass": 71, "drums": 120, "guitar": 67, "keys": 76, "lead": 60},
    "jazz-waltz": {"gain": 2.33, "bass": 76, "drums": 120, "keys": 74, "guitar": 83},
    "latin-swing": {"gain": 1.66, "bass": 71, "drums": 120, "keys": 74, "guitar": 84, "perc": 76},
    "gypsy": {"gain": 1.58, "bass": 89, "drums": 71, "guitar": 120, "lead": 97, "pad": 82},
    "jazz-funk": {"gain": 1.25, "bass": 81, "drums": 91, "keys": 85, "guitar": 120, "lead": 72, "perc": 72},
    "motown": {"gain": 1.13, "bass": 82, "drums": 103, "guitar": 120, "keys": 85, "pad": 72, "perc": 105, "lead": 81},
    "salsa": {"gain": 1.49, "bass": 83, "drums": 120, "keys": 87, "lead": 91, "perc": 93},
    "rock": {"gain": 0.9, "bass": 113, "drums": 114, "guitar": 120, "keys": 99, "pad": 78},
    "bebop": {"gain": 2.29, "bass": 67, "drums": 120, "keys": 83, "guitar": 86},
    "bossa": {"gain": 1.47, "bass": 81, "drums": 120, "guitar": 97, "keys": 88, "pad": 64, "lead": 90, "perc": 77},
    "hard-bop": {"gain": 1.29, "bass": 73, "drums": 120, "keys": 74, "lead": 87},
    "big-band": {"gain": 2.93, "bass": 52, "drums": 120, "guitar": 61, "keys": 60, "lead": 57, "pad": 57},
    "funk": {"gain": 0.9, "bass": 91, "drums": 106, "guitar": 120, "keys": 80, "lead": 87},
    "gospel": {"gain": 1.32, "bass": 96, "drums": 118, "keys": 85, "keys2": 85, "pad": 72, "perc": 120},
    "afrobeat": {"gain": 1.53, "bass": 76, "drums": 90, "guitar": 120, "keys": 79, "lead": 62, "perc": 67},
    "pop-ballad": {"gain": 1.61, "bass": 65, "drums": 120, "guitar": 94, "pad": 55, "keys": 79},
    "ballad": {"gain": 2.18, "bass": 85, "drums": 120, "guitar": 101, "keys": 79, "pad": 53},
    "samba": {"gain": 1.02, "bass": 77, "drums": 120, "guitar": 97, "keys": 82, "perc": 81},
    "soul-jazz": {"gain": 1.18, "bass": 81, "drums": 120, "keys": 81, "guitar": 94, "lead": 78},
    "new-orleans": {"gain": 1.6, "bass": 120, "drums": 89, "guitar": 68, "keys": 83, "lead": 91},
    "neo-soul": {"gain": 1.65, "bass": 73, "drums": 120, "keys": 79, "guitar": 117, "pad": 55, "perc": 90},
    "slow-blues": {"gain": 1.27, "bass": 92, "drums": 120, "guitar": 108, "keys": 86, "keys2": 95},
    "reggae": {"gain": 1.15, "bass": 104, "drums": 112, "guitar": 120, "keys": 94, "lead": 75},
    "disco": {"gain": 1.13, "bass": 93, "drums": 95, "guitar": 120, "pad": 88, "keys": 96, "perc": 92},
    "slow-swing": {"gain": 2.52, "bass": 71, "drums": 120, "guitar": 60, "keys": 67, "lead": 100},
    "afro-cuban": {"gain": 1.48, "bass": 80, "drums": 120, "keys": 86, "lead": 84, "perc": 77},
    "modal": {"gain": 2.77, "bass": 54, "drums": 120, "keys": 57, "pad": 43},
    "even-eighths": {"gain": 1.57, "bass": 63, "drums": 120, "keys": 67, "guitar": 104, "pad": 58},
    "lofi": {"gain": 1.62, "bass": 91, "drums": 120, "keys": 115, "lead": 102, "pad": 75},
    "shuffle": {"gain": 1.18, "bass": 93, "drums": 102, "guitar": 120, "keys": 98, "lead": 99},
    "country": {"gain": 1.9, "bass": 78, "drums": 120, "guitar": 92, "lead": 64, "keys": 89},
    "house": {"gain": 1.3, "bass": 102, "drums": 92, "keys": 120, "pad": 81, "perc": 89},
}
