import { create } from "zustand";

export type StyleName =
  | "swing"
  | "bossa"
  | "latin"
  | "funk"
  | "ballad"
  | "uptempo"
  | "waltz";

export interface RecordedMidiEvent {
  kind: "note_on" | "note_off" | "sustain" | "cc";
  tMs: number;
  pitch?: number;
  velocity?: number;
  channel?: number;
  controller?: number;
  value?: number;
  pressed?: boolean;
}

interface PlaybackState {
  playing: boolean;
  bpm: number;
  style: StyleName;
  voicing: string;
  timeSignature: string; // e.g. "4/4"
  currentChord: string | null;
  /** Server-suggested scale root spelling for the live chord, e.g. "C", "Eb". */
  currentScaleRoot: string | null;
  /** Server-suggested scale name for the live chord, e.g. "Dorian". */
  currentScaleName: string | null;
  currentBar: number; // 1-indexed; this is the SOURCE bar (the bar in the
                      // chord chart) so the highlight stays put through
                      // repeats. The form's GLOBAL bar lives in `globalBar`.
  currentBeat: number; // 1-indexed
  /** Phase 5: 1-indexed global form bar from the master clock (counts up
   *  through repeats; useful for "playing for X bars" UIs). */
  globalBar: number;
  /** Phase 5: optional rehearsal-letter label at the current bar. */
  currentSection: string | null;
  /** Phase 5: "1" / "2" / null when in 1st / 2nd ending. */
  currentEnding: string | null;
  /** v2: which chord within the current bar is active (0-indexed).
   *  Always 0 for single-chord bars; for multi-chord bars this counts up
   *  as the master clock walks the sub-bar chords. */
  currentChordIndexInBar: number;
  /** v2: how many chords are in the current source bar (1-4). */
  currentChordCountInBar: number;
  /** Live transpose (semitones, -12..12) used for the next /play call AND
   *  POST /api/playback/transpose mid-play. */
  transposeSemitones: number;
  /** Count-in bars sent in the next /play call (0..2). */
  countInBars: number;
  /** Per-instrument mute toggled via POST /api/playback/mute. */
  mutes: { drums: boolean; bass: boolean; piano: boolean };
  /** MIDI pitches currently played by the backing band's piano voicing.
   *  Updated on every chord_change via /api/voicings/{chord} fetch. */
  currentVoicingPitches: number[];
  /** Voicing id that produced those pitches (for highlighting the
   *  active card in the right rail). */
  currentVoicingStyle: string | null;
  /** True while the master clock is running the count-in. */
  inCountIn: boolean;
  /** 1..N during count-in; 0 when not counting. */
  countInBeat: number;
  /** Total count-in beats (n_bars * beats_per_bar). */
  countInTotal: number;
  clickEnabled: boolean;
  recordEnabled: boolean;
  browserBackingEnabled: boolean;
  recordStartedAt: number | null;
  recordedEvents: RecordedMidiEvent[];

  setPlaying: (p: boolean) => void;
  setBpm: (bpm: number) => void;
  setStyle: (s: StyleName) => void;
  setVoicing: (v: string) => void;
  setTimeSignature: (ts: string) => void;
  setCurrentChord: (c: string | null) => void;
  setCurrentScale: (root: string | null, name: string | null) => void;
  setCurrentPosition: (bar: number, beat: number) => void;
  /** Update the source bar / global bar / section label / ending in one go. */
  setBarStart: (info: {
    bar: number;
    sourceBar?: number;
    section?: string | null;
    ending?: string | null;
  }) => void;
  /** v2: update the active sub-bar chord index + chord count. Called by
   *  the WS handler on every `chord_change` event from the master clock. */
  setChordChange: (info: {
    chordIndexInBar: number;
    chordCountInBar: number;
  }) => void;
  setTransposeSemitones: (s: number) => void;
  setCountInBars: (n: number) => void;
  setMute: (m: Partial<{ drums: boolean; bass: boolean; piano: boolean }>) => void;
  setCurrentVoicing: (style: string | null, pitches: number[]) => void;
  setCountIn: (info: { beat: number; total: number } | null) => void;
  setClickEnabled: (b: boolean) => void;
  setRecordEnabled: (b: boolean) => void;
  setBrowserBackingEnabled: (b: boolean) => void;
  startRecording: (now: number) => void;
  stopRecording: () => void;
  clearRecording: () => void;
  addRecordedEvent: (ev: Omit<RecordedMidiEvent, "tMs">, now: number) => void;
}

export const usePlaybackStore = create<PlaybackState>((set) => ({
  playing: false,
  bpm: 120,
  style: "swing",
  voicing: "rootless_a",
  timeSignature: "4/4",
  currentChord: null,
  currentScaleRoot: null,
  currentScaleName: null,
  currentBar: 1,
  currentBeat: 1,
  globalBar: 1,
  currentSection: null,
  currentEnding: null,
  currentChordIndexInBar: 0,
  currentChordCountInBar: 1,
  transposeSemitones: 0,
  countInBars: 0,
  mutes: { drums: false, bass: false, piano: true },
  currentVoicingPitches: [],
  currentVoicingStyle: null,
  inCountIn: false,
  countInBeat: 0,
  countInTotal: 0,
  clickEnabled: false,
  recordEnabled: false,
  browserBackingEnabled: false,
  recordStartedAt: null,
  recordedEvents: [],

  setPlaying: (p) => set({ playing: p }),
  setBpm: (bpm) => set({ bpm }),
  setStyle: (style) => set({ style }),
  setVoicing: (voicing) => set({ voicing }),
  setTimeSignature: (timeSignature) => set({ timeSignature }),
  setCurrentChord: (c) => set({ currentChord: c }),
  setCurrentScale: (currentScaleRoot, currentScaleName) =>
    set({ currentScaleRoot, currentScaleName }),
  setCurrentPosition: (bar, beat) => set({ currentBar: bar, currentBeat: beat }),
  setBarStart: ({ bar, sourceBar, section, ending }) =>
    set((s) => ({
      globalBar: bar,
      currentBar: sourceBar !== undefined ? sourceBar : bar,
      currentSection: section ?? s.currentSection,
      currentEnding: ending ?? null,
    })),
  setChordChange: ({ chordIndexInBar, chordCountInBar }) =>
    set({
      currentChordIndexInBar: chordIndexInBar,
      currentChordCountInBar: chordCountInBar,
    }),
  setTransposeSemitones: (s) =>
    set({ transposeSemitones: Math.max(-12, Math.min(12, Math.round(s))) }),
  setCountInBars: (n) => set({ countInBars: Math.max(0, Math.min(2, Math.round(n))) }),
  setMute: (m) =>
    set((s) => ({ mutes: { ...s.mutes, ...m } })),
  setCurrentVoicing: (style, pitches) =>
    set({ currentVoicingStyle: style, currentVoicingPitches: pitches }),
  setCountIn: (info) =>
    set(
      info === null
        ? { inCountIn: false, countInBeat: 0, countInTotal: 0 }
        : { inCountIn: true, countInBeat: info.beat, countInTotal: info.total },
    ),
  setClickEnabled: (b) => set({ clickEnabled: b }),
  setRecordEnabled: (b) => set({ recordEnabled: b }),
  setBrowserBackingEnabled: (b) => set({ browserBackingEnabled: b }),
  startRecording: (now) =>
    set({ recordEnabled: true, recordStartedAt: now, recordedEvents: [] }),
  stopRecording: () => set({ recordEnabled: false, recordStartedAt: null }),
  clearRecording: () => set({ recordedEvents: [], recordStartedAt: null, recordEnabled: false }),
  addRecordedEvent: (ev, now) =>
    set((s) => {
      if (!s.recordEnabled || s.recordStartedAt === null) return s;
      return {
        recordedEvents: [
          ...s.recordedEvents,
          { ...ev, tMs: Math.max(0, Math.round(now - s.recordStartedAt)) },
        ],
      };
    }),
}));
