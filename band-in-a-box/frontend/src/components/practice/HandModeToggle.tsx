import { useSessionStore, type JudgeMode } from "@/stores/session";
import { cn } from "@/lib/utils";

const MODES: { id: JudgeMode; label: string; hint: string }[] = [
  { id: "both", label: "Both hands", hint: "Score every note." },
  { id: "rh", label: "RH only", hint: "Pitch ≥ 60 only." },
  { id: "lh", label: "LH only", hint: "Pitch < 60 only." },
];

export interface HandModeToggleProps {
  className?: string;
}

/** Segmented control mounted at the top of Practice mode. Stored in
 *  `useSessionStore.judgeMode`; consumed by the live grader to filter
 *  which hand's notes count. */
export function HandModeToggle({ className }: HandModeToggleProps) {
  const judgeMode = useSessionStore((s) => s.judgeMode);
  const setJudgeMode = useSessionStore((s) => s.setJudgeMode);

  return (
    <div
      className={cn(
        "inline-flex items-center gap-0.5 rounded-md border border-border bg-secondary/40 p-0.5",
        className,
      )}
      role="radiogroup"
      aria-label="Hand mode"
    >
      {MODES.map((m) => {
        const active = m.id === judgeMode;
        return (
          <button
            key={m.id}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => setJudgeMode(m.id)}
            title={m.hint}
            className={cn(
              "min-h-[36px] rounded-sm px-3 text-xs font-medium transition-colors",
              active
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-secondary hover:text-foreground",
            )}
          >
            {m.label}
          </button>
        );
      })}
    </div>
  );
}

/** Filter held pitches by judgeMode. Returns only the pitches that should
 *  be graded against the current scale. */
export function filterByJudge(pitches: number[], judge: JudgeMode): number[] {
  if (judge === "both") return pitches;
  if (judge === "rh") return pitches.filter((p) => p >= 60);
  return pitches.filter((p) => p < 60);
}
