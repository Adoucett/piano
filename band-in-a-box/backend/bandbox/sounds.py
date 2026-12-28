"""The built-in sounds by number, as the sound file names them."""

SOUNDS: dict[str, dict[int, str]] = {
    "Piano": {0: "Grand Piano", 1: "Bright Grand Piano", 2: "Electric Grand Piano", 3: "Honky-Tonk Piano", 4: "Tine Electric Piano", 5: "FM Electric Piano", 6: "Harpsichord", 7: "Clavinet"},
    "Bells": {8: "Celeste", 9: "Glockenspiel", 10: "Music Box", 11: "Vibraphone", 12: "Marimba", 13: "Xylophone", 14: "Tubular Bells", 15: "Dulcimer"},
    "Organ": {16: "Tonewheel Organ", 17: "Percussive Organ", 18: "Rock Organ", 19: "Pipe Organ", 20: "Reed Organ", 21: "Accordion", 22: "Harmonica", 23: "Bandoneon"},
    "Guitar": {24: "Nylon Guitar", 25: "Steel Guitar", 26: "Jazz Guitar", 27: "Clean Guitar", 28: "Muted Guitar", 29: "Overdrive Guitar", 30: "Distortion Guitar", 31: "Guitar Harmonics"},
    "Bass": {32: "Acoustic Bass", 33: "Finger Bass", 34: "Pick Bass", 35: "Fretless Bass", 36: "Slap Bass 1", 37: "Slap Bass 2", 38: "Synth Bass 1", 39: "Synth Bass 2"},
    "Strings": {40: "Violin", 41: "Viola", 42: "Cello", 43: "Double Bass", 44: "Tremolo Strings", 45: "Pizzicato Strings", 46: "Orchestral Harp", 47: "Timpani"},
    "Voices": {48: "Fast Strings", 49: "Slow Strings", 50: "Synth Strings 1", 51: "Synth Strings 2", 52: "Concert Choir", 53: "Voice Oohs", 54: "Synth Voice", 55: "Orchestra Hit"},
    "Brass": {56: "Trumpet", 57: "Trombone", 58: "Tuba", 59: "Muted Trumpet", 60: "French Horns", 61: "Brass Section", 62: "Synth Brass 1", 63: "Synth Brass 2"},
    "Reeds": {64: "Soprano Sax", 65: "Alto Sax", 66: "Tenor Sax", 67: "Baritone Sax", 68: "Oboe", 69: "English Horn", 70: "Bassoon", 71: "Clarinet"},
    "Pipes": {72: "Piccolo", 73: "Flute", 74: "Recorder", 75: "Pan Flute", 76: "Bottle Blow", 77: "Shakuhachi", 78: "Whistle", 79: "Ocarina"},
    "Lead": {80: "Square Lead", 81: "Saw Lead", 82: "Synth Calliope", 83: "Chiffer Lead", 84: "Charang", 85: "Solo Vox", 86: "5th Saw Wave", 87: "Bass & Lead"},
    "Pad": {88: "Fantasia", 89: "Warm Pad", 90: "Polysynth", 91: "Space Voice", 92: "Bowed Glass", 93: "Metal Pad", 94: "Halo Pad", 95: "Sweep Pad"},
    "Atmosphere": {96: "Ice Rain", 97: "Soundtrack", 98: "Crystal", 99: "Atmosphere", 100: "Brightness", 101: "Goblin", 102: "Echo Drops", 103: "Star Theme"},
    "World": {104: "Sitar", 105: "Banjo", 106: "Shamisen", 107: "Koto", 108: "Kalimba", 109: "Bagpipes", 110: "Fiddle", 111: "Shenai"},
    "Percussion": {112: "Tinker Bell", 113: "Agogo", 114: "Steel Drums", 115: "Wood Block", 116: "Taiko Drum", 117: "Melodic Tom", 118: "Synth Drum", 119: "Reverse Cymbal"},
}
KITS: dict[int, str] = {0: "Standard 1", 1: "Standard 2", 2: "Standard 3", 8: "Room", 16: "Power", 24: "Electronic", 25: "808/909", 26: "Dance", 32: "Jazz", 40: "Brush"}
