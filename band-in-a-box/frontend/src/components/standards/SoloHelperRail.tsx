import { useMemo } from "react";
import { Lightbulb } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { usePlaybackStore } from "@/stores/playback";
import { useSessionStore } from "@/stores/session";
import { cn } from "@/lib/utils";

const DEGREE_LABELS = ["1", "b2", "2", "b3", "3", "4", "#4", "5", "b6", "6", "b7", "7"];

// Pitch-class indices for each name. Returns null if unparseable.
const NAME_TO_PC: Record<string, number> = {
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

function nameToPc(name: string): number | null {
  const pc = NAME_TO_PC[name];
  return pc === undefined ? null : pc;
}

/** Right-rail "solo with" panel. Shows the current scale, scale tones as
 *  chips (with guide-tone + color-tone borders), alternative scales as
 *  badges, and the coaching tip. Drives off of useSessionStore which the
 *  WS handler fills on every chord_change. */
export function SoloHelperRail({ className }: { className?: string }) {
  const scaleRoot = usePlaybackStore((s) => s.currentScaleRoot);
  const scaleName = usePlaybackStore((s) => s.currentScaleName);
  const scaleTones = useSessionStore((s) => s.scaleTones);
  const guideTones = useSessionStore((s) => s.guideTones);
  const colorTones = useSessionStore((s) => s.colorTones);
  const alternatives = useSessionStore((s) => s.scaleAlternatives);
  const coachingTip = useSessionStore((s) => s.coachingTip);

  const rootPc = useMemo(() => (scaleRoot ? nameToPc(scaleRoot) : null), [scaleRoot]);
  const guideSet = useMemo(() => new Set(guideTones), [guideTones]);
  const colorSet = useMemo(() => new Set(colorTones), [colorTones]);

  return (
    <Card className={cn("flex flex-col gap-3 p-3", className)}>
      <div>
        <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
          Solo with
        </div>
        <div className="text-2xl font-semibold leading-tight text-primary">
          {scaleRoot && scaleName ? `${scaleRoot} ${scaleName}` : "—"}
        </div>
      </div>

      {scaleTones.length > 0 ? (
        <div>
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Scale tones
          </div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {scaleTones.map((tone, idx) => {
              const tonePc = nameToPc(tone);
              const degree =
                tonePc !== null && rootPc !== null
                  ? DEGREE_LABELS[((tonePc - rootPc) % 12 + 12) % 12]
                  : String(idx + 1);
              const isGuide = guideSet.has(tone);
              const isColor = colorSet.has(tone);
              return (
                <div
                  key={`${tone}-${idx}`}
                  className={cn(
                    "flex min-w-[42px] flex-col items-center rounded-md border px-2 py-1",
                    isGuide
                      ? "border-primary/80 bg-primary/15 text-primary"
                      : isColor
                        ? "border-amber-400/70 bg-amber-400/10 text-amber-200"
                        : "border-border bg-secondary/40 text-foreground",
                  )}
                  title={`${tone} · ${degree}`}
                >
                  <span className="font-bravura text-sm font-semibold leading-none">
                    {tone}
                  </span>
                  <span className="mt-0.5 font-mono text-[10px] leading-none text-muted-foreground">
                    {degree}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}

      {alternatives.length > 0 ? (
        <div>
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Try also
          </div>
          <div className="mt-1 flex flex-wrap gap-1">
            {alternatives.map((alt, idx) => (
              <Badge key={`${alt}-${idx}`} variant="outline" className="text-[11px]">
                {alt}
              </Badge>
            ))}
          </div>
        </div>
      ) : null}

      {coachingTip ? (
        <div className="rounded-md border border-amber-400/30 bg-amber-400/5 p-2 text-xs leading-relaxed text-amber-100/90">
          <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-amber-300">
            <Lightbulb className="h-3 w-3" />
            Coaching tip
          </div>
          {coachingTip}
        </div>
      ) : null}
    </Card>
  );
}
