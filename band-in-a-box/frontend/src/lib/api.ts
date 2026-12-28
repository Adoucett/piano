/**
 * Typed REST client for the NordLM backend.
 *
 * BASE_URL defaults to `''` so requests go relative (which works in
 * production, where the backend serves the frontend bundle). In dev,
 * Vite proxies `/api` + `/ws` to the backend on :8000, so relative URLs
 * keep working there too.
 *
 * You can override with `VITE_API_URL=http://127.0.0.1:8000` if you
 * want to point at a non-local backend.
 */

export const BASE_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export type TimeSignature = [number, number];

// ---------------------------------------------------------------------------
// Standards
// ---------------------------------------------------------------------------

export interface StandardSummary {
  slug: string;
  title: string;
  composer: string;
  key: string;
  style: string;
  time_signature: TimeSignature;
  chord_count: number;
  bpm: number | null;
  /** Bar count if the catalog provides it (== chord_count for most). */
  bar_count?: number | null;
}

export interface ParsedChord {
  raw: string;
  root: string;
  quality: string;
  bass: string | null;
  display: string;
}

export interface ScaleMapEntry {
  chord: string;
  root: string;
  quality: string;
  bass: string | null;
  scale: string;
  scale_root: string;
  scale_name: string;
  alternatives: string[];
}

/** Phase 5: structural section mark on the chart (open/close repeat,
 *  rehearsal letter, ending, coda, segno, fermata, D.S./D.C. staff text). */
export interface SectionMark {
  kind:
    | "rehearsal_letter"
    | "open_repeat"
    | "close_repeat"
    | "ending"
    | "segno"
    | "coda"
    | "fermata"
    | "double_bar"
    | "final_bar"
    | "staff_text";
  bar: number;
  value: string;
  repeats?: number;
}

export interface StandardDetail extends StandardSummary {
  progression: string;
  scale_map: ScaleMapEntry[];
  /** Flat list of every chord across every bar (v2: bars are
   *  `string[][]` server-side so this is the flattened view). Existing
   *  flat-iteration callers keep working. */
  parsed_chords: ParsedChord[];
  /** v2: per-bar parsed chords. Each entry is the chord list for one
   *  source bar (length 1-4). Use this to render multi-chord bars
   *  (mid-bar ii-V's) inside a single chart cell. */
  parsed_bars: ParsedChord[][];
  /** v2: raw measures shape, list-of-lists of chord display strings. */
  measures: string[][];
  unique_chord_count: number;
  /** Phase 5: parsed iRealPro section marks (repeats / endings / coda / D.S.). */
  sections?: SectionMark[];
  /** Phase 5: raw iRealPro chord_string. Pass to /play to enable form-aware
   *  playback (the master clock walks repeats, endings, coda jumps). */
  chord_string?: string;
}

// ---------------------------------------------------------------------------
// Repertoire
// ---------------------------------------------------------------------------

export interface RepertoireEntry {
  id: string;
  piece_id: string;
  title: string;
  composer: string;
  set_name: string | null;
  catalog: string | null;
  key: string | null;
  display: string;
  cached: boolean;
}

// ---------------------------------------------------------------------------
// Analysis
// ---------------------------------------------------------------------------

export interface ChordDetectResult {
  symbol: string;
  bass: string | null;
}

export interface ScaleForChordResult {
  chord: string;
  root: string;
  scale: string;
  alternatives: string[];
}

// ---------------------------------------------------------------------------
// Playback
// ---------------------------------------------------------------------------

export interface PlayRequest {
  /** Either a parsed array or a raw "Cm7 | F7 | ..." string. */
  chords?: string[] | string;
  /** v2 multi-chord-per-bar shape: each entry is the chord list for one
   *  source bar (length 1-4). Preferred over `chords` for jazz standards
   *  so the master clock actually plays every chord in a mid-bar ii-V. */
  bars?: string[][];
  bpm?: number;
  beats_per_chord?: number;
  time_signature?: string;
  style?: string;
  loop?: boolean;
  /** Phase 5: pass the raw iRealPro chord_string and the backend builds a
   *  SongForm so the master clock walks repeats/endings/coda/D.S. */
  chord_string?: string;
  /** Phase 5: optional pre-parsed section marks (used when `chord_string`
   *  isn't available but the frontend wants form-aware playback anyway). */
  sections?: SectionMark[];
  /** iRealPro style (e.g. "Medium Swing") - used when `style` is omitted. */
  ireal_style?: string;
  /** Optional voicing style. One of rootless_a, rootless_b, drop_2, quartal,
   *  shell_2, powell. Omit to pick the per-style default (drop_2 for
   *  ballads, quartal for funk, rootless_a for everything else). */
  voicing_style?: string;
  /** Live transpose (semitones, -12..12). Shifts every piano+bass pitch
   *  and re-spells chord display strings in bar_start / chord_change. */
  transpose?: number;
  /** Bars of silent count-in clicks before the form starts (0..2). Each
   *  beat emits a `count_in` WS event with the running beat number. */
  count_in_bars?: number;
}

// ---------------------------------------------------------------------------
// Coaching + voicing previews
// ---------------------------------------------------------------------------

export interface CoachingTip {
  chord: string;
  kind: "maj" | "min" | "dom" | "m7b5" | "dim7" | "sus" | "aug";
  root: string;
  scale: string;
  scale_root: string;
  scale_name: string;
  guide_tones: string[];
  color_tones: string[];
  scale_tones: string[];
  alternatives: string[];
  tip: string;
  common_substitution: string;
}

export interface VoicingPreviewEntry {
  id: string;
  label: string;
  pitches: number[];
  description: string;
}

export interface VoicingPreviewResponse {
  chord: string;
  voicings: VoicingPreviewEntry[];
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

export interface AppConfig {
  midi_in_port: string | null;
  midi_out_port: string | null;
  soundfont_path: string | null;
  last_bpm: number;
  last_quant: string;
  last_time_signature: string;
  transpose_semitones: number;
  click_sound: string;
  click_volume: number;
  prompt_preamble: string;
  saved_preambles: Record<string, string>;
}

// ---------------------------------------------------------------------------
// Library
// ---------------------------------------------------------------------------

export interface LibraryEntry {
  filename: string;
  title: string;
  saved_at: string;
  path: string;
  display: string;
  bpm: number | null;
  bar_count: number | null;
  duration_ms: number | null;
}

// ---------------------------------------------------------------------------
// Fetch helpers
// ---------------------------------------------------------------------------

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status} ${path}: ${text}`);
  }
  return (await res.json()) as T;
}

export interface PlaybackStatus {
  playing: boolean;
  bpm: number | null;
  style: string | null;
  current_voicing?: string | null;
  bar_idx: number | null;
  transpose?: number;
  mute?: { drums: boolean; bass: boolean; piano: boolean };
  soundfont: string | null;
  soundfont_downloading: boolean;
  available_styles: string[];
  available_voicings?: string[];
  fluid_live: boolean;
}

export interface MidiPorts {
  inputs: string[];
  outputs: string[];
}

export interface LessonState {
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
  meta?: Record<string, unknown> | null;
}

export interface LessonNoteResult {
  result: {
    correct: boolean;
    advanced: boolean;
    completed: boolean;
    expected: number[];
    held: number[];
  };
  state: LessonState;
}

export const api = {
  // Standards
  listStandards: () =>
    http<{ count: number; standards: StandardSummary[] }>("/api/standards"),
  getStandard: (slug: string) =>
    http<StandardDetail>(`/api/standards/${encodeURIComponent(slug)}`),

  // Repertoire
  listRepertoire: () =>
    http<{ count: number; pieces: RepertoireEntry[] }>("/api/repertoire"),
  getRepertoire: (id: string, bars?: string) =>
    http<{ piece: RepertoireEntry; bars: number[] | null; packet: Record<string, unknown> }>(
      `/api/repertoire/${encodeURIComponent(id)}${bars ? `?bars=${encodeURIComponent(bars)}` : ""}`,
    ),
  scoreSvgUrl: (id: string, bars?: string) =>
    `${BASE_URL}/api/repertoire/${encodeURIComponent(id)}/score.svg${bars ? `?bars=${encodeURIComponent(bars)}` : ""}`,
  getRepertoireKern: async (id: string): Promise<string> => {
    const res = await fetch(`${BASE_URL}/api/repertoire/${encodeURIComponent(id)}/source.kern`);
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`HTTP ${res.status}: ${text}`);
    }
    return res.text();
  },

  // Analysis
  chordDetect: (pitches: number[]) =>
    http<ChordDetectResult>("/api/analysis/chord-detect", {
      method: "POST",
      body: JSON.stringify({ pitches }),
    }),
  scaleForChord: (chord: string) =>
    http<ScaleForChordResult>("/api/analysis/scale-for-chord", {
      method: "POST",
      body: JSON.stringify({ chord }),
    }),
  parseProgression: (text: string) =>
    http<{ count: number; chords: ScaleMapEntry[] }>(
      "/api/analysis/parse-progression",
      { method: "POST", body: JSON.stringify({ text }) },
    ),

  // Playback
  play: (req: PlayRequest) =>
    http<{
      playing: boolean;
      style: string;
      bpm: number;
      time_signature?: string;
      chord_count: number;
      soundfont?: string | null;
      soundfont_status?: string;
      audio_live?: boolean;
      error?: string;
      downloading?: boolean;
      message?: string;
    }>("/api/playback/play", {
      method: "POST",
      body: JSON.stringify(req),
    }),
  stop: () =>
    http<{ playing: boolean }>("/api/playback/stop", { method: "POST" }),
  setTempo: (bpm: number) =>
    http<{ bpm: number; playing: boolean }>("/api/playback/tempo", {
      method: "POST",
      body: JSON.stringify({ bpm }),
    }),
  setStyle: (style: string) =>
    http<{ style: string; playing: boolean }>("/api/playback/style", {
      method: "POST",
      body: JSON.stringify({ style }),
    }),
  setVoicing: (style: string) =>
    http<{ voicing_style: string; playing: boolean }>("/api/playback/voicing", {
      method: "POST",
      body: JSON.stringify({ style }),
    }),
  setTranspose: (semitones: number) =>
    http<{ transpose: number; playing: boolean }>("/api/playback/transpose", {
      method: "POST",
      body: JSON.stringify({ semitones }),
    }),
  setMute: (mute: { drums?: boolean; bass?: boolean; piano?: boolean }) =>
    http<{ mute: { drums: boolean; bass: boolean; piano: boolean }; playing: boolean }>(
      "/api/playback/mute",
      { method: "POST", body: JSON.stringify(mute) },
    ),
  seek: (bar: number) =>
    http<{ bar: number; playing: boolean }>("/api/playback/seek", {
      method: "POST",
      body: JSON.stringify({ bar }),
    }),
  playbackStatus: () => http<PlaybackStatus>("/api/playback/status"),

  // Coaching + voicing previews
  coachChord: (chord: string) =>
    http<CoachingTip>(`/api/coaching/chord/${encodeURIComponent(chord)}`),
  voicingsForChord: (chord: string) =>
    http<VoicingPreviewResponse>(`/api/voicings/${encodeURIComponent(chord)}`),

  // Lesson
  loadLesson: (packet: Record<string, unknown>) =>
    http<LessonState & { meta?: Record<string, unknown> | null }>(
      "/api/lesson/load",
      { method: "POST", body: JSON.stringify({ packet }) },
    ),
  lessonNoteOn: (pitch: number) =>
    http<LessonNoteResult>("/api/lesson/note-on", {
      method: "POST",
      body: JSON.stringify({ pitch }),
    }),
  lessonNoteOff: (pitch: number) =>
    http<LessonState>("/api/lesson/note-off", {
      method: "POST",
      body: JSON.stringify({ pitch }),
    }),
  lessonStop: () => http<LessonState>("/api/lesson/stop", { method: "POST" }),
  lessonReset: () => http<LessonState>("/api/lesson/reset", { method: "POST" }),
  lessonSkip: () => http<LessonState>("/api/lesson/skip", { method: "POST" }),
  lessonBack: () => http<LessonState>("/api/lesson/back", { method: "POST" }),
  lessonState: () => http<LessonState>("/api/lesson/state"),
  lessonPreview: (count: number) =>
    http<{
      count: number;
      steps: { t_ms: number; pitches: number[] }[];
    }>(`/api/lesson/preview?count=${encodeURIComponent(String(count))}`),
  lessonPlayPreview: (count: number) =>
    http<{
      count: number;
      has_midi_output: boolean;
      steps: { t_ms: number; pitches: number[] }[];
    }>("/api/lesson/play-preview", {
      method: "POST",
      body: JSON.stringify({ count }),
    }),

  // Config
  getConfig: () => http<AppConfig>("/api/config"),
  putConfig: (patch: Partial<AppConfig>) =>
    http<AppConfig>("/api/config", { method: "PUT", body: JSON.stringify(patch) }),

  // MIDI
  midiPorts: () => http<MidiPorts>("/api/midi/ports"),

  // Library
  listLibrary: () =>
    http<{ count: number; entries: LibraryEntry[] }>("/api/library"),
  saveRecording: (title: string, packet: Record<string, unknown>) =>
    http<LibraryEntry>("/api/library", {
      method: "POST",
      body: JSON.stringify({ title, packet }),
    }),
  loadRecording: (filename: string) =>
    http<{ filename: string; packet: Record<string, unknown> }>(
      `/api/library/${encodeURIComponent(filename)}`,
    ),
  deleteRecording: (filename: string) =>
    http<{ deleted: string }>(`/api/library/${encodeURIComponent(filename)}`, {
      method: "DELETE",
    }),
};

/** Resolve the WebSocket URL for /ws/midi, respecting VITE_API_URL. */
export function wsUrl(path: string): string {
  if (BASE_URL) {
    const u = new URL(BASE_URL);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    u.pathname = path;
    return u.toString();
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}
