import { useMemo } from "react";
import { useMidiStore } from "@/stores/midi";
import { useAnalysisScale, useChordDetect } from "@/hooks/useApi";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface ChordReadoutProps {
  /** When true, the readout collapses to one-line. */
  compact?: boolean;
}

/**
 * Live chord readout. Detects the currently-held chord (debounced) and shows
 * its symbol + suggested scale. Uses the centralized midi store so any change
 * to the held-note set drives a re-render.
 */
export function ChordReadout({ compact = false }: ChordReadoutProps) {
  const held = useMidiStore((s) => s.held);
  const pitches = useMemo(() => Array.from(held.keys()), [held]);

  const symbol = useChordDetect(pitches);
  const scale = useAnalysisScale(symbol);

  if (compact) {
    return (
      <div className="flex items-baseline gap-3">
        <span className="font-bravura text-2xl font-semibold tabular-nums">
          {symbol ?? "—"}
        </span>
        <span className="text-sm text-scale">{scale?.scale ?? ""}</span>
      </div>
    );
  }

  return (
    <Card className="w-full">
      <CardHeader className="pb-2">
        <CardTitle className="text-xs uppercase tracking-wider text-muted-foreground">
          Chord
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        <div className="font-bravura text-4xl font-semibold tabular-nums leading-none">
          {symbol ?? "—"}
        </div>
        <div className="text-lg text-scale">{scale?.scale ?? "\u00A0"}</div>
        {scale?.alternatives && scale.alternatives.length > 0 ? (
          <div className="text-xs text-muted-foreground">
            Alt: {scale.alternatives.slice(0, 3).join(" · ")}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
