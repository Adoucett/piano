import { useEffect, useRef, useState } from "react";
import { useMidiStore } from "@/stores/midi";
import { cn } from "@/lib/utils";

interface PianoRollProps {
  /** Pitch range to render, default A0..C8. */
  minPitch?: number;
  maxPitch?: number;
  /** Window length in seconds. */
  windowSeconds?: number;
  height?: number;
  className?: string;
}

/**
 * Scrolling SVG piano roll. Reads the recent note buffer from `useMidiStore`
 * and renders the last `windowSeconds` of activity. The right edge is "now";
 * notes scroll left as time passes.
 */
export function PianoRoll({
  minPitch = 21,
  maxPitch = 108,
  windowSeconds = 8,
  height = 160,
  className,
}: PianoRollProps) {
  const rollEvents = useMidiStore((s) => s.rollEvents);
  const pruneRoll = useMidiStore((s) => s.pruneRoll);

  const [now, setNow] = useState(() => performance.now());
  const ref = useRef<number | null>(null);

  useEffect(() => {
    const tick = () => {
      setNow(performance.now());
      ref.current = requestAnimationFrame(tick);
    };
    ref.current = requestAnimationFrame(tick);
    return () => {
      if (ref.current) cancelAnimationFrame(ref.current);
    };
  }, []);

  // Prune the buffer every second to avoid unbounded growth.
  useEffect(() => {
    const id = setInterval(() => {
      pruneRoll(performance.now() - windowSeconds * 1000 - 1000);
    }, 1000);
    return () => clearInterval(id);
  }, [pruneRoll, windowSeconds]);

  const windowMs = windowSeconds * 1000;
  const start = now - windowMs;

  const width = 800; // virtual; SVG scales via viewBox
  const pitchSpan = maxPitch - minPitch + 1;
  const rowH = height / pitchSpan;

  return (
    <div className={cn("rounded-md border border-border bg-card overflow-hidden", className)}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="block w-full"
        style={{ height }}
        role="img"
        aria-label="MIDI piano roll"
      >
        {/* Pitch grid - every C */}
        {Array.from({ length: pitchSpan }, (_, i) => {
          const pitch = minPitch + i;
          if (pitch % 12 !== 0) return null;
          const y = (maxPitch - pitch) * rowH;
          return (
            <line
              key={pitch}
              x1={0}
              x2={width}
              y1={y}
              y2={y}
              stroke="hsl(240 4% 18%)"
              strokeWidth={0.5}
            />
          );
        })}

        {rollEvents.map((ev, idx) => {
          const t0 = ev.t;
          const t1 = ev.offT ?? now;
          if (t1 < start) return null;
          const x0 = ((Math.max(t0, start) - start) / windowMs) * width;
          const x1 = ((Math.min(t1, now) - start) / windowMs) * width;
          if (ev.pitch < minPitch || ev.pitch > maxPitch) return null;
          const y = (maxPitch - ev.pitch) * rowH;
          const h = Math.max(2, rowH - 1);
          const lit = ev.offT === null;
          const fill = lit
            ? `hsl(160 84% ${50 + Math.min(20, ev.velocity / 6)}%)`
            : `hsl(174 72% 56% / ${0.4 + Math.min(0.4, ev.velocity / 200)})`;
          return (
            <rect
              key={idx}
              x={x0}
              y={y}
              width={Math.max(1, x1 - x0)}
              height={h}
              rx={1}
              fill={fill}
            />
          );
        })}

        {/* Now-line */}
        <line
          x1={width - 1}
          x2={width - 1}
          y1={0}
          y2={height}
          stroke="hsl(43 96% 56%)"
          strokeWidth={1}
        />
      </svg>
    </div>
  );
}
