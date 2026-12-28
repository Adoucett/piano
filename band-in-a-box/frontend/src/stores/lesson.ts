import { create } from "zustand";

export interface LessonSnapshot {
  active: boolean;
  current_idx: number;
  total_steps: number;
  is_complete: boolean;
  hits: number;
  misses: number;
  streak: number;
  best_streak: number;
  expected_pitches: number[];
  held_correct: number[];
  current_bar: number;
  current_beat: number;
  current_time_ms?: number;
  /** Optional packet metadata (title, composer, etc). */
  meta?: Record<string, unknown> | null;
}

interface LessonState extends LessonSnapshot {
  /** Loaded source kern text for the score view. */
  kern: string | null;
  /** Title shown above the score. */
  title: string | null;

  apply: (snap: Partial<LessonSnapshot> & { meta?: Record<string, unknown> | null }) => void;
  setKern: (kern: string | null, title?: string | null) => void;
  reset: () => void;
}

const EMPTY: LessonSnapshot = {
  active: false,
  current_idx: 0,
  total_steps: 0,
  is_complete: false,
  hits: 0,
  misses: 0,
  streak: 0,
  best_streak: 0,
  expected_pitches: [],
  held_correct: [],
  current_bar: 1,
  current_beat: 1,
  current_time_ms: 0,
  meta: null,
};

export const useLessonStore = create<LessonState>((set) => ({
  ...EMPTY,
  kern: null,
  title: null,
  apply: (snap) => set((s) => ({ ...s, ...snap })),
  setKern: (kern, title) => set({ kern, title: title ?? null }),
  reset: () => set({ ...EMPTY, kern: null, title: null }),
}));
