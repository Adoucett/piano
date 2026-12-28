import { useEffect, useMemo, useRef, useState } from "react";
import {
  Play,
  Square,
  Loader2,
  GraduationCap,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  Volume2,
  VolumeX,
  Bell,
  BellOff,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { ScoreView } from "@/components/score/ScoreView";
import { PianoKeyboard } from "@/components/viz/PianoKeyboard";
import { HearAndPlay } from "./HearAndPlay";
import { useLessonStore } from "@/stores/lesson";
import { useSessionStore, type JudgeMode } from "@/stores/session";
import { useRepertoire } from "@/hooks/useApi";
import { subscribeMidiWs } from "@/hooks/useMidiWs";
import { api } from "@/lib/api";
import { filterByJudge } from "@/components/practice/HandModeToggle";

type LessonSubMode = "show_next" | "hear_play" | "free_play";

const MIDI_TO_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
function midiName(p: number): string {
  return `${MIDI_TO_NAME[p % 12]}${Math.floor(p / 12) - 1}`;
}

/** Phase 5: lesson mode redesigned as a two-pane layout (top score, bottom
 *  controls + readouts). Three sub-modes: Show next note (Synthesia-style),
 *  Hear & Play (ear training), and Free play with grading. The hand-mode
 *  toggle from `useSessionStore.judgeMode` filters incoming MIDI before
 *  posting to `/api/lesson/note-on`. */
export function LessonMode() {
  const { data: pieces, loading } = useRepertoire();
  const [pieceId, setPieceId] = useState<string>("bwv772");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [subMode, setSubMode] = useState<LessonSubMode>("show_next");
  const [buzzerOn, setBuzzerOn] = useState(true);
  const [chimeOn, setChimeOn] = useState(true);

  const lessonState = useLessonStore();
  const applyLesson = useLessonStore((s) => s.apply);
  const judgeMode = useSessionStore((s) => s.judgeMode);
  const setJudgeMode = useSessionStore((s) => s.setJudgeMode);

  // Container ref for the score view, used to flash played notes via DOM.
  // We thread it down through ScoreView's wrapper (the score view's own
  // internal container is queried by xml:id when the lesson advances).
  const scoreWrapRef = useRef<HTMLDivElement | null>(null);

  // Compute the current target xml:ids. Phase 5 stub: we don't yet have a
  // direct map from lesson step -> verovio xml:id, so we leave this empty
  // and rely on `.current-note` driven by getElementsAtTime. The container
  // ref still flashes correct/wrong notes by xml:id when lesson advances.
  const targetXmlIds = useMemo<string[]>(() => [], []);

  const handleLoad = async () => {
    if (!pieceId) return;
    setBusy(true);
    setError(null);
    try {
      const [packetRes, kern] = await Promise.all([
        api.getRepertoire(pieceId, "1-8"),
        api.getRepertoireKern(pieceId).catch(() => null),
      ]);
      const piece = packetRes.piece;
      lessonState.setKern(kern, piece.title);
      const r = await api.loadLesson(packetRes.packet);
      lessonState.apply({ ...r, meta: r.meta ?? null });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!pieces?.length || lessonState.kern || busy) return;
    if (!pieces.some((p) => p.id === pieceId)) {
      setPieceId(pieces[0].id);
      return;
    }
    void handleLoad();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pieces?.length, pieceId, lessonState.kern, busy]);

  const handleStart = async () => {
    setBusy(true);
    try {
      const r = await api.lessonReset();
      lessonState.apply(r);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleStop = async () => {
    try {
      const r = await api.lessonStop();
      lessonState.apply(r);
    } catch {
      /* ignore */
    }
  };

  const handleSkip = async () => {
    try {
      lessonState.apply(await api.lessonSkip());
    } catch {
      /* ignore */
    }
  };

  const handleBack = async () => {
    try {
      lessonState.apply(await api.lessonBack());
    } catch {
      /* ignore */
    }
  };

  // Forward note_on events from the WebSocket into the lesson engine,
  // applying the hand-mode filter. RH-only: only pitches >= 60 are graded;
  // LH-only: only pitches < 60. Free play mode skips the lesson POST and
  // shows running tally locally.
  useEffect(() => {
    if (!lessonState.active) return;
    const unsub = subscribeMidiWs((ev) => {
      const e = ev as { kind?: string; pitch?: number; velocity?: number };
      if (e.kind === "note_on" && (e.velocity ?? 0) > 0 && typeof e.pitch === "number") {
        const allowed = filterByJudge([e.pitch], judgeMode);
        if (allowed.length === 0) return;
        if (subMode === "hear_play") {
          // HearAndPlay component handles its own scoring.
          return;
        }
        api
          .lessonNoteOn(e.pitch)
          .then((r) => {
            applyLesson(r.state);
            const ok = r.result.correct || r.result.advanced;
            playLessonFeedback(ok ? "correct" : "wrong", { buzzerOn, chimeOn });
          })
          .catch(() => {
            /* ignore */
          });
      } else if (e.kind === "note_off" && typeof e.pitch === "number") {
        const allowed = filterByJudge([e.pitch], judgeMode);
        if (allowed.length === 0) return;
        api
          .lessonNoteOff(e.pitch)
          .then((r) => applyLesson(r))
          .catch(() => {
            /* ignore */
          });
      }
    });
    return unsub;
  }, [lessonState.active, judgeMode, subMode, applyLesson, buzzerOn, chimeOn]);

  const progressPct =
    lessonState.total_steps > 0
      ? (lessonState.current_idx / lessonState.total_steps) * 100
      : 0;

  const expectedDisplay = useMemo(() => {
    if (lessonState.expected_pitches.length === 0) return "—";
    const rh = lessonState.expected_pitches.filter((p) => p >= 60);
    const lh = lessonState.expected_pitches.filter((p) => p < 60);
    const parts: string[] = [];
    if (rh.length) parts.push(`RH ${rh.map(midiName).join(" + ")}`);
    if (lh.length) parts.push(`LH ${lh.map(midiName).join(" + ")}`);
    return parts.join("  ·  ") || "—";
  }, [lessonState.expected_pitches]);

  return (
    <div className="grid h-full w-full grid-rows-[3fr_2fr] gap-3 p-3">
      {/* ------- TOP PANE: score ----------------------------------------- */}
      <div ref={scoreWrapRef} className="min-h-0">
        <ScoreView
          source={
            lessonState.kern
              ? { kern: lessonState.kern, title: lessonState.title ?? undefined }
              : null
          }
          followBarStart={false}
          currentTimeMs={lessonState.current_time_ms ?? 0}
          targetXmlIds={targetXmlIds}
          highlightClass="current-note"
        />
      </div>

      {/* ------- BOTTOM PANE: controls + readouts ------------------------ */}
      <Card className="min-h-0">
        <CardContent className="grid h-full grid-cols-1 gap-3 p-3 lg:grid-cols-[2fr_1fr_1fr]">
          {/* Left column: piece picker, mode dropdown, transport */}
          <div className="flex min-w-0 flex-col gap-2">
            <div className="flex items-center gap-2 text-sm font-medium">
              <GraduationCap className="h-4 w-4" />
              Lesson
            </div>

            <Select value={pieceId} onValueChange={setPieceId} disabled={loading}>
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {pieces?.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.display}
                  </SelectItem>
                )) ?? null}
              </SelectContent>
            </Select>

            <div className="flex items-center gap-2">
              <Button onClick={handleLoad} variant="outline" size="sm" disabled={busy}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Load piece
              </Button>
              {lessonState.active ? (
                <Button onClick={handleStop} variant="destructive" size="sm">
                  <Square className="h-4 w-4" /> Stop
                </Button>
              ) : (
                <Button
                  onClick={handleStart}
                  variant="play"
                  size="sm"
                  disabled={!lessonState.kern}
                >
                  <Play className="h-4 w-4" /> Start
                </Button>
              )}
              <Button onClick={handleBack} variant="ghost" size="icon" disabled={!lessonState.active}>
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Button onClick={handleSkip} variant="ghost" size="icon" disabled={!lessonState.active}>
                <ChevronRight className="h-4 w-4" />
              </Button>
              <Button
                onClick={async () => {
                  try {
                    lessonState.apply(await api.lessonReset());
                  } catch {
                    /* ignore */
                  }
                }}
                variant="ghost"
                size="icon"
                disabled={!lessonState.active}
                title="Restart"
              >
                <RotateCcw className="h-4 w-4" />
              </Button>
            </div>

            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Mode
              </div>
              <Select value={subMode} onValueChange={(v) => setSubMode(v as LessonSubMode)}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="show_next">Show next note</SelectItem>
                  <SelectItem value="hear_play">Hear &amp; Play</SelectItem>
                  <SelectItem value="free_play">Free play with grading</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Hand mode
              </div>
              <Select value={judgeMode} onValueChange={(v) => setJudgeMode(v as JudgeMode)}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="both">Both hands graded</SelectItem>
                  <SelectItem value="rh">RH only · LH free to comp</SelectItem>
                  <SelectItem value="lh">LH only · RH free to comp</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Feedback
              </div>
              <div className="inline-flex items-center gap-0 overflow-hidden rounded-md border border-border bg-secondary/30">
                <FeedbackPill
                  active={buzzerOn}
                  onToggle={() => setBuzzerOn((b) => !b)}
                  label="Buzz"
                  onIcon={<Volume2 className="h-3.5 w-3.5" />}
                  offIcon={<VolumeX className="h-3.5 w-3.5" />}
                />
                <FeedbackPill
                  active={chimeOn}
                  onToggle={() => setChimeOn((b) => !b)}
                  label="Chime"
                  onIcon={<Bell className="h-3.5 w-3.5" />}
                  offIcon={<BellOff className="h-3.5 w-3.5" />}
                />
                <FeedbackPill
                  active={!buzzerOn && !chimeOn}
                  onToggle={() => {
                    setBuzzerOn(false);
                    setChimeOn(false);
                  }}
                  label="Silent"
                  onIcon={<VolumeX className="h-3.5 w-3.5" />}
                  offIcon={<VolumeX className="h-3.5 w-3.5" />}
                />
              </div>
            </div>

            {error ? (
              <div className="rounded-md bg-destructive/15 px-2 py-1 text-xs text-destructive">
                {error}
              </div>
            ) : null}
          </div>

          {/* Center column: next-target readout + counters */}
          <div className="flex min-w-0 flex-col justify-between gap-2">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Next target
              </div>
              <div className="font-bravura text-2xl font-semibold leading-tight text-amber-300">
                {expectedDisplay}
              </div>
              <div className="mt-1 text-[10px] uppercase tracking-wider text-muted-foreground">
                Bar {lessonState.current_bar} · Beat {lessonState.current_beat?.toFixed(1)}
              </div>
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-muted-foreground">
                <span>
                  {lessonState.current_idx + 1} / {Math.max(lessonState.total_steps, 1)}
                </span>
                <span>{Math.round(progressPct)}%</span>
              </div>
              <Progress value={progressPct} className="h-1.5" />
            </div>

            <div className="flex flex-wrap gap-2">
              <Badge variant="play">Hits {lessonState.hits}</Badge>
              <Badge variant="destructive">Misses {lessonState.misses}</Badge>
              <Badge variant="outline">Streak {lessonState.streak}</Badge>
              <Badge variant="outline" className="text-[10px]">
                {judgeMode === "both"
                  ? "Both hands graded"
                  : judgeMode === "rh"
                    ? "RH only — LH free to comp"
                    : "LH only — RH free to comp"}
              </Badge>
            </div>
            <PianoKeyboard
              targetPitches={lessonState.expected_pitches}
              heldVelocities={new Map(lessonState.held_correct.map((p) => [p, 96]))}
              compact
              className="rounded-md border border-border bg-background/70 p-2"
            />
          </div>

          {/* Right column: mode-specific panel (Hear & Play / etc.) */}
          <div className="min-w-0">
            {subMode === "hear_play" ? (
              <HearAndPlay active={lessonState.active} defaultPhraseSize={4} />
            ) : subMode === "free_play" ? (
              <div className="rounded-md border border-border bg-card/40 p-3 text-xs text-muted-foreground">
                Free play: the lesson engine still tracks expected pitches, but the
                score doesn&rsquo;t glow. Use the hits / misses counters to gauge
                accuracy. Switch back to <em>Show next note</em> for guided
                practice.
              </div>
            ) : (
              <div className="rounded-md border border-border bg-card/40 p-3 text-xs text-muted-foreground">
                Show next note: the score highlights the upcoming pitch in green and
                advances when you play it correctly. Wrong notes flash rose; correct
                notes flash teal.
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function playLessonFeedback(
  kind: "correct" | "wrong",
  opts: { buzzerOn: boolean; chimeOn: boolean },
): void {
  if (kind === "correct" && !opts.chimeOn) return;
  if (kind === "wrong" && !opts.buzzerOn) return;
  const AudioCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtor) return;
  const ctx = new AudioCtor();
  const start = ctx.currentTime + 0.01;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = kind === "correct" ? "sine" : "sawtooth";
  osc.frequency.value = kind === "correct" ? 880 : 140;
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(kind === "correct" ? 0.08 : 0.05, start + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + (kind === "correct" ? 0.16 : 0.22));
  osc.connect(gain).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + 0.25);
  window.setTimeout(() => void ctx.close(), 350);
}

function FeedbackPill({
  active,
  onToggle,
  label,
  onIcon,
  offIcon,
}: {
  active: boolean;
  onToggle: () => void;
  label: string;
  onIcon: React.ReactNode;
  offIcon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className={
        "flex items-center gap-1 px-2.5 py-1.5 text-[11px] uppercase tracking-wider transition-colors " +
        (active
          ? "bg-primary/20 text-primary"
          : "text-muted-foreground hover:bg-secondary/60")
      }
      aria-pressed={active}
    >
      {active ? onIcon : offIcon}
      {label}
    </button>
  );
}
