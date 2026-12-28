/** Mirrors backend/analysis/scales.py. Keep in sync if you add scales there. */

export const SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
export const FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];

export const ROOT_TO_PC: Record<string, number> = {
  C: 0, "B#": 0,
  "C#": 1, Db: 1,
  D: 2,
  "D#": 3, Eb: 3,
  E: 4, Fb: 4,
  F: 5, "E#": 5,
  "F#": 6, Gb: 6,
  G: 7,
  "G#": 8, Ab: 8,
  A: 9,
  "A#": 10, Bb: 10,
  B: 11, Cb: 11,
};

export const SCALE_INTERVALS: Record<string, number[]> = {
  "Major (Ionian)": [0, 2, 4, 5, 7, 9, 11],
  "Natural minor (Aeolian)": [0, 2, 3, 5, 7, 8, 10],
  Dorian: [0, 2, 3, 5, 7, 9, 10],
  Phrygian: [0, 1, 3, 5, 7, 8, 10],
  Lydian: [0, 2, 4, 6, 7, 9, 11],
  Mixolydian: [0, 2, 4, 5, 7, 9, 10],
  Locrian: [0, 1, 3, 5, 6, 8, 10],
  "Harmonic minor": [0, 2, 3, 5, 7, 8, 11],
  "Melodic minor (ascending)": [0, 2, 3, 5, 7, 9, 11],
  "Lydian dominant": [0, 2, 4, 6, 7, 9, 10],
  "Altered (super-Locrian)": [0, 1, 3, 4, 6, 8, 10],
  "Phrygian dominant": [0, 1, 4, 5, 7, 8, 10],
  "Whole tone": [0, 2, 4, 6, 8, 10],
  "Diminished (W-H)": [0, 2, 3, 5, 6, 8, 9, 11],
  "Diminished (H-W)": [0, 1, 3, 4, 6, 7, 9, 10],
  "Major pentatonic": [0, 2, 4, 7, 9],
  "Minor pentatonic": [0, 3, 5, 7, 10],
  Blues: [0, 3, 5, 6, 7, 10],
  Chromatic: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
};

export const SCALE_TYPES = Object.keys(SCALE_INTERVALS);
export const ROOT_NAMES = [
  "C", "Db", "C#", "D", "Eb", "D#", "E", "F", "Gb", "F#",
  "G", "Ab", "G#", "A", "Bb", "A#", "B",
];

export function rootToPc(root: string): number | null {
  const pc = ROOT_TO_PC[root];
  return pc === undefined ? null : pc;
}

/** Pitch-class set (0..11) for the named scale. */
export function scalePitchClasses(root: string, scale: string): number[] {
  const r = rootToPc(root);
  const intervals = SCALE_INTERVALS[scale];
  if (r === null || !intervals) return [];
  return intervals.map((i) => (r + i) % 12);
}

/** Display name; flats for "b" roots, sharps for "#" roots. */
export function spellPitchClass(pc: number, root?: string | null): string {
  pc = ((pc % 12) + 12) % 12;
  if (root && root.includes("b")) return FLAT_NAMES[pc];
  if (root && root.includes("#")) return SHARP_NAMES[pc];
  return SHARP_NAMES[pc];
}
