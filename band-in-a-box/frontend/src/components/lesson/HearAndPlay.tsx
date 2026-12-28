import { useCallback, useEffect, useRef, useState } from "react";
import { Play, Loader2, Headphones } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { useMidiStore } from "@/stores/midi";
import { subscribeMidiWs } from "@/hooks/useMidiWs";

interface PreviewStep {
  t_ms: number;
  pitches: number[];
}

export interface HearAndPlayProps {
  /** Whether a lesson is loaded; when false the play button is disabled. */
  active: boolean;
  /** When set, every set of expected pitches is reported back with the
   *  count of correct presses so the parent can show a final score. */
  onPhraseScored?: (correct: number, total: number, missed: number[]) => void;
  /** Initial phrase length. */
  defaultPhraseSize?: number;
}

/** Hear & Play sub-mode. The user clicks "Play next phrase"; the backend
 *  emits the upcoming N steps over the WebSocket (note_on / note_off via
 *  the master Nord output). The component listens for those events,
 *  shows them on the in-memory note set, and starts a "Your turn" window
 *  where the user echos the phrase back. Mistakes are tracked locally and
 *  reported up. */
export function HearAndPlay({
  active,
  onPhraseScored,
  defaultPhraseSize = 4,
}: HearAndPlayProps) {
  const [phraseSize, setPhraseSize] = useState(defaultPhraseSize);
  const [busy, setBusy] = useState(false);
  const [phrase, setPhrase] = useState<PreviewStep[] | null>(null);
  const [stepIdx, setStepIdx] = useState(0);
  const [mode, setMode] = useState<"idle" | "listening" | "playing">("idle");
  const [score, setScore] = useState<{ correct: number; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const expectedCountsRef = useRef<Map<number, number>>(new Map());
  const correctRef = useRef(0);
  const missedRef = useRef<number[]>([]);
  const totalRef = useRef(0);
  const timersRef = useRef<number[]>([]);

  const setLastEvent = useMidiStore((s) => s.setLastEvent);

  const reset = useCallback(() => {
    timersRef.current.forEach((id) => window.clearTimeout(id));
    timersRef.current = [];
    setPhrase(null);
    setStepIdx(0);
    setMode("idle");
    setScore(null);
    expectedCountsRef.current = new Map();
    correctRef.current = 0;
    missedRef.current = [];
    totalRef.current = 0;
  }, []);

  const playPhrase = useCallback(async () => {
    if (!active || busy) return;
    setBusy(true);
    setError(null);
    setScore(null);
    try {
      const res = await api.lessonPreview(phraseSize);
      if (res.steps.length === 0) {
        setError("Lesson is complete — restart to hear it again.");
        setBusy(false);
        return;
      }
      setPhrase(res.steps);
      setStepIdx(0);
      setMode("listening");
      timersRef.current.forEach((id) => window.clearTimeout(id));
      timersRef.current = [];
      api
        .lessonPlayPreview(phraseSize)
        .then((preview) => {
          if (!preview.has_midi_output) playPreviewAudio(res.steps);
        })
        .catch(() => {
          playPreviewAudio(res.steps);
        });
      let nowOffset = 0;
      const t0 = res.steps[0].t_ms;
      res.steps.forEach((step, i) => {
        const delay = step.t_ms - t0 - nowOffset;
        nowOffset += delay;
        timersRef.current.push(
          window.setTimeout(() => {
            setStepIdx(i);
          }, Math.max(0, step.t_ms - t0)),
        );
      });
      const totalMs = res.steps[res.steps.length - 1].t_ms - t0 + 600;
      timersRef.current.push(
        window.setTimeout(() => {
          const flat: number[] = [];
          for (const s of res.steps) flat.push(...s.pitches);
          expectedCountsRef.current = countPitches(flat);
          correctRef.current = 0;
          missedRef.current = [];
          totalRef.current = flat.length;
          setMode("playing");
          timersRef.current.push(
            window.setTimeout(() => {
              finishScoring();
            }, Math.max(2000, phraseSize * 1500)),
          );
        }, totalMs),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [active, busy, phraseSize]);

  const finishScoring = useCallback(() => {
    if (totalRef.current === 0) {
      setMode("idle");
      return;
    }
    const correct = correctRef.current;
    const total = totalRef.current;
    const missed = missedRef.current;
    setScore({ correct, total });
    setMode("idle");
    onPhraseScored?.(correct, total, missed);
    expectedCountsRef.current = new Map();
  }, [onPhraseScored]);

  // While in "playing" mode, listen for note_on events and tally hits.
  useEffect(() => {
    if (mode !== "playing") return;
    const unsub = subscribeMidiWs((ev) => {
      const e = ev as { kind?: string; pitch?: number; velocity?: number };
      if (e.kind !== "note_on" || (e.velocity ?? 0) === 0 || typeof e.pitch !== "number") return;
      setLastEvent({ kind: "note_on", pitch: e.pitch, velocity: e.velocity });
      const remaining = expectedCountsRef.current.get(e.pitch) ?? 0;
      if (remaining > 0) {
        correctRef.current += 1;
        if (remaining === 1) expectedCountsRef.current.delete(e.pitch);
        else expectedCountsRef.current.set(e.pitch, remaining - 1);
        if (remainingCount(expectedCountsRef.current) === 0) {
          // All hit - finish scoring early.
          missedRef.current = [];
          finishScoring();
        }
      } else {
        missedRef.current.push(e.pitch);
      }
    });
    return unsub;
  }, [mode, finishScoring, setLastEvent]);

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Headphones className="h-4 w-4 text-muted-foreground" />
        <span className="text-sm font-medium">Hear &amp; Play</span>
        <Badge variant="outline" className="ml-auto text-[10px]">
          {mode === "listening" ? "Listening" : mode === "playing" ? "Your turn" : "Idle"}
        </Badge>
      </div>

      <div className="grid grid-cols-[1fr_auto] items-end gap-3">
        <div className="space-y-1">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Phrase length · {phraseSize}
          </div>
          <Slider
            min={1}
            max={32}
            step={1}
            value={[phraseSize]}
            onValueChange={(v) => setPhraseSize(v[0])}
            aria-label="Phrase length"
            disabled={mode !== "idle"}
          />
        </div>
        <Button
          onClick={() => {
            if (mode === "idle") playPhrase();
            else reset();
          }}
          variant={mode === "idle" ? "play" : "outline"}
          size="sm"
          disabled={!active || busy}
        >
          {busy ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Play className="h-4 w-4" />
          )}
          {mode === "idle" ? "Play next phrase" : "Reset"}
        </Button>
      </div>

      {phrase && mode !== "idle" ? (
        <div className="rounded-md border border-border bg-card/40 p-2">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            {mode === "listening" ? `Step ${stepIdx + 1} / ${phrase.length}` : "Now repeat it"}
          </div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {phrase.map((s, i) => (
              <span
                key={i}
                className={
                  i === stepIdx && mode === "listening"
                    ? "rounded-sm bg-amber-400/15 px-1.5 py-0.5 font-mono text-[10px] text-amber-200"
                    : "rounded-sm bg-secondary/50 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                }
                title={s.pitches.map((p) => `pitch ${p}`).join(", ")}
              >
                {s.pitches.join("·") || "—"}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {score ? (
        <div className="rounded-md border border-border bg-card/40 p-2 text-xs">
          <span className="font-mono">
            {score.correct} / {score.total} correct
          </span>{" "}
          <span className="text-muted-foreground">
            ({score.total ? Math.round((score.correct / score.total) * 100) : 0}%)
          </span>
        </div>
      ) : null}

      {error ? (
        <div className="rounded-md bg-destructive/15 px-2 py-1 text-xs text-destructive">{error}</div>
      ) : null}
    </div>
  );
}

function countPitches(pitches: number[]): Map<number, number> {
  const out = new Map<number, number>();
  for (const pitch of pitches) out.set(pitch, (out.get(pitch) ?? 0) + 1);
  return out;
}

function remainingCount(counts: Map<number, number>): number {
  let total = 0;
  for (const n of counts.values()) total += n;
  return total;
}

function playPreviewAudio(steps: PreviewStep[]): void {
  const AudioCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtor || steps.length === 0) return;
  const ctx = new AudioCtor();
  void ctx.resume();
  const t0 = steps[0].t_ms;
  const startAt = ctx.currentTime + 0.04;
  for (const step of steps) {
    const when = startAt + Math.max(0, step.t_ms - t0) / 1000;
    for (const pitch of step.pitches) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.value = 440 * Math.pow(2, (pitch - 69) / 12);
      gain.gain.setValueAtTime(0.0001, when);
      gain.gain.exponentialRampToValueAtTime(0.08, when + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, when + 0.42);
      osc.connect(gain).connect(ctx.destination);
      osc.start(when);
      osc.stop(when + 0.45);
    }
  }
  window.setTimeout(() => void ctx.close(), Math.max(1000, steps[steps.length - 1].t_ms - t0 + 1200));
}
