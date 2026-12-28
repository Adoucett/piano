import { useEffect, useMemo, useState } from "react";
import { Loader2 } from "lucide-react";
import { Card } from "@/components/ui/card";
import { api, type VoicingPreviewEntry } from "@/lib/api";
import { usePlaybackStore } from "@/stores/playback";
import { cn } from "@/lib/utils";

interface ChordDiagramPanelProps {
  chord: string | null;
  onVoicingPick?: (id: string) => void;
  className?: string;
}

/** Right-rail "voicings for X" panel. Fetches /api/voicings/{chord} on
 *  every chord change and renders the 6 voicings as a stacked vertical
 *  list of mini-keyboard cards. Clicking a card swaps the live voicing. */
export function ChordDiagramPanel({ chord, onVoicingPick, className }: ChordDiagramPanelProps) {
  const [data, setData] = useState<{ chord: string; voicings: VoicingPreviewEntry[] } | null>(null);
  const [loading, setLoading] = useState(false);
  const activeStyle = usePlaybackStore((s) => s.voicing);

  useEffect(() => {
    if (!chord) {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    api
      .voicingsForChord(chord)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [chord]);

  return (
    <Card className={cn("flex flex-col gap-2 p-3", className)}>
      <div>
        <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
          Voicings for
        </div>
        <div className="font-bravura text-2xl font-semibold leading-none text-amber-300">
          {chord ?? "—"}
        </div>
      </div>
      {loading && !data ? (
        <div className="flex items-center gap-2 py-6 text-xs text-muted-foreground">
          <Loader2 className="h-3 w-3 animate-spin" />
          Loading voicings…
        </div>
      ) : !data ? (
        <div className="py-6 text-xs text-muted-foreground">
          Press play — voicings update on every chord change.
        </div>
      ) : (
        <div className="flex flex-col gap-1.5">
          {data.voicings.map((v) => {
            const isActive = v.id === activeStyle;
            return (
              <button
                key={v.id}
                type="button"
                onClick={() => onVoicingPick?.(v.id)}
                className={cn(
                  "flex flex-col items-stretch gap-1 rounded-md border bg-card/40 p-2 text-left transition-colors",
                  isActive
                    ? "border-amber-400/70 ring-1 ring-amber-400/40 bg-amber-400/5"
                    : "border-border hover:bg-secondary/60",
                )}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{v.label}</span>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {v.pitches.length} notes
                  </span>
                </div>
                <span className="text-[11px] leading-snug text-muted-foreground">
                  {v.description}
                </span>
                <MiniKeyboard pitches={v.pitches} />
              </button>
            );
          })}
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------------------
// MiniKeyboard — 24-key (2-octave) SVG keyboard centered on middle C (MIDI 60)
// ---------------------------------------------------------------------------

const MINI_LOW = 48; // C3
const MINI_HIGH = 72; // C5
const WHITE_PCS = new Set([0, 2, 4, 5, 7, 9, 11]);
const WHITE_W = 14;
const WHITE_H = 56;
const BLACK_W = 9;
const BLACK_H = 36;

interface MiniKey {
  pitch: number;
  isBlack: boolean;
  whiteIndex: number;
  pc: number;
}

function MiniKeyboard({ pitches, className }: { pitches: number[]; className?: string }) {
  const keys = useMemo(() => {
    const out: MiniKey[] = [];
    let wi = 0;
    for (let p = MINI_LOW; p <= MINI_HIGH; p++) {
      const pc = ((p % 12) + 12) % 12;
      const isBlack = !WHITE_PCS.has(pc);
      out.push({ pitch: p, isBlack, whiteIndex: isBlack ? -1 : wi, pc });
      if (!isBlack) wi++;
    }
    return out;
  }, []);

  const totalWhite = keys.filter((k) => !k.isBlack).length;
  const widthPx = totalWhite * WHITE_W;
  const pitchSet = useMemo(() => new Set(pitches), [pitches]);

  const blackXFor = (k: MiniKey): number => {
    for (let i = keys.indexOf(k) - 1; i >= 0; i--) {
      const prev = keys[i];
      if (!prev.isBlack) return prev.whiteIndex * WHITE_W + WHITE_W - BLACK_W / 2;
    }
    return 0;
  };

  return (
    <svg
      width={widthPx}
      height={WHITE_H}
      viewBox={`0 0 ${widthPx} ${WHITE_H}`}
      className={cn("block", className)}
      role="img"
      aria-label="Voicing mini-keyboard"
    >
      <g>
        {keys
          .filter((k) => !k.isBlack)
          .map((k) => {
            const x = k.whiteIndex * WHITE_W;
            const isVoiced = pitchSet.has(k.pitch);
            return (
              <rect
                key={k.pitch}
                x={x + 0.5}
                y={0}
                width={WHITE_W - 1}
                height={WHITE_H}
                rx={1.5}
                fill={isVoiced ? "hsl(174 72% 48%)" : "hsl(0 0% 92%)"}
                stroke="hsl(240 4% 18%)"
                strokeWidth={0.5}
              />
            );
          })}
      </g>
      <g>
        {keys
          .filter((k) => k.isBlack)
          .map((k) => {
            const x = blackXFor(k);
            const isVoiced = pitchSet.has(k.pitch);
            return (
              <rect
                key={k.pitch}
                x={x}
                y={0}
                width={BLACK_W}
                height={BLACK_H}
                rx={1}
                fill={isVoiced ? "hsl(174 80% 32%)" : "hsl(240 6% 8%)"}
                stroke="hsl(240 4% 14%)"
                strokeWidth={0.5}
              />
            );
          })}
      </g>
    </svg>
  );
}
