import { create } from "zustand";
import type { StandardDetail } from "@/lib/api";

export type AppMode = "standards" | "practice" | "lesson" | "repertoire" | "library" | "settings";
export type JudgeMode = "both" | "rh" | "lh";

/** True when the Standards mode has transitioned to the full ChordChart play view. */
export type StandardsView = "browser" | "playing";

interface SessionState {
  mode: AppMode;
  setMode: (mode: AppMode) => void;

  /** Sub-view within Standards mode: list browser vs the full PlayingView. */
  standardsView: StandardsView;
  setStandardsView: (v: StandardsView) => void;

  /** The currently-loaded standard (or null). */
  activeStandard: StandardDetail | null;
  setActiveStandard: (s: StandardDetail | null) => void;

  /** Optional scale-root pitch class (0..11) used for piano-keyboard highlighting. */
  scaleRoot: number | null;
  setScaleRoot: (root: number | null) => void;

  /** Pitch-class set (0..11) the keyboard tints as "in scale". */
  scaleHighlight: number[];
  setScaleHighlight: (highlight: number[]) => void;

  /** Practice judging mode: "both" hands, "rh" only, or "lh" only. */
  judgeMode: JudgeMode;
  setJudgeMode: (j: JudgeMode) => void;

  /** Live solo helper "lock" toggle - keep the scale after release. */
  soloLock: boolean;
  setSoloLock: (b: boolean) => void;

  /** Coaching tip for the current chord (one-line player-friendly text). */
  coachingTip: string;
  /** Alternative scales suggested by /api/coaching/chord. */
  scaleAlternatives: string[];
  /** Guide-tone note names (3 + 7 family) for the current chord. */
  guideTones: string[];
  /** Color-tone note names (9 / 13 / etc.) for the current chord. */
  colorTones: string[];
  /** Scale-tone note names (root through 7) for the current chord. */
  scaleTones: string[];
  /** Update all coaching fields in one shot. */
  setCoaching: (info: {
    tip: string;
    alternatives: string[];
    guideTones: string[];
    colorTones: string[];
    scaleTones: string[];
  }) => void;
}

export const useSessionStore = create<SessionState>((set) => ({
  mode: "standards",
  setMode: (mode) => set({ mode }),
  standardsView: "browser",
  setStandardsView: (standardsView) => set({ standardsView }),
  activeStandard: null,
  setActiveStandard: (s) => set({ activeStandard: s }),
  scaleRoot: null,
  setScaleRoot: (root) => set({ scaleRoot: root }),
  scaleHighlight: [],
  setScaleHighlight: (highlight) => set({ scaleHighlight: highlight }),
  judgeMode: "both",
  setJudgeMode: (judgeMode) => set({ judgeMode }),
  soloLock: false,
  setSoloLock: (soloLock) => set({ soloLock }),
  coachingTip: "",
  scaleAlternatives: [],
  guideTones: [],
  colorTones: [],
  scaleTones: [],
  setCoaching: ({ tip, alternatives, guideTones, colorTones, scaleTones }) =>
    set({
      coachingTip: tip,
      scaleAlternatives: alternatives,
      guideTones,
      colorTones,
      scaleTones,
    }),
}));
