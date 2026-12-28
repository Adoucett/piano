import { create } from "zustand";

export type WsConnectionState = "idle" | "connecting" | "open" | "closed" | "error";

export interface MidiEvent {
  kind: "note_on" | "note_off" | "sustain" | "cc";
  pitch?: number;
  velocity?: number;
  channel?: number;
  controller?: number;
  value?: number;
  pressed?: boolean;
  t_perf?: number;
}

export interface MidiNoteOn {
  pitch: number;
  velocity: number;
  t: number;
}

/** Per-pitch active notes, the most recent ~8 seconds of activity for the roll, and
 *  the live transport-detector chord readout. */
interface MidiState {
  connection: WsConnectionState;
  setConnection: (s: WsConnectionState) => void;

  inputPort: string | null;
  outputPort: string | null;
  setPorts: (input: string | null, output: string | null) => void;

  /** Pitches currently held down, with velocity. */
  held: Map<number, number>;
  noteOn: (pitch: number, velocity: number) => void;
  noteOff: (pitch: number) => void;
  allOff: () => void;

  /** Recent note-on events for the scrolling piano roll. */
  rollEvents: { pitch: number; velocity: number; t: number; offT: number | null }[];
  pushRoll: (pitch: number, velocity: number, t: number) => void;
  endRoll: (pitch: number, t: number) => void;
  pruneRoll: (cutoff: number) => void;

  lastEvent: MidiEvent | null;
  setLastEvent: (ev: MidiEvent) => void;
}

export const useMidiStore = create<MidiState>((set) => ({
  connection: "idle",
  setConnection: (s) => set({ connection: s }),
  inputPort: null,
  outputPort: null,
  setPorts: (input, output) => set({ inputPort: input, outputPort: output }),

  held: new Map(),
  noteOn: (pitch, velocity) =>
    set((s) => {
      const m = new Map(s.held);
      m.set(pitch, velocity);
      return { held: m };
    }),
  noteOff: (pitch) =>
    set((s) => {
      if (!s.held.has(pitch)) return s;
      const m = new Map(s.held);
      m.delete(pitch);
      return { held: m };
    }),
  allOff: () => set({ held: new Map() }),

  rollEvents: [],
  pushRoll: (pitch, velocity, t) =>
    set((s) => ({
      rollEvents: [...s.rollEvents, { pitch, velocity, t, offT: null }],
    })),
  endRoll: (pitch, t) =>
    set((s) => {
      // Close the most-recent open event for this pitch.
      const next = s.rollEvents.slice();
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].pitch === pitch && next[i].offT === null) {
          next[i] = { ...next[i], offT: t };
          break;
        }
      }
      return { rollEvents: next };
    }),
  pruneRoll: (cutoff) =>
    set((s) => ({
      rollEvents: s.rollEvents.filter((e) => (e.offT ?? e.t) >= cutoff),
    })),

  lastEvent: null,
  setLastEvent: (ev) => set({ lastEvent: ev }),
}));
