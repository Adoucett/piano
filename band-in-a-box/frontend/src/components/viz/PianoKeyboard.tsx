import { useMemo, useEffect, useState } from "react";
import { motion } from "framer-motion";
import { midiToPitchClass, degreeLabel } from "@/lib/utils";
import { cn } from "@/lib/utils";

/** Constants for an 88-key keyboard. */
const LOWEST = 21; // A0
const HIGHEST = 108; // C8
const WHITE_KEY_PCS = new Set([0, 2, 4, 5, 7, 9, 11]);
const WHITE_W = 28; // px
const WHITE_H = 168;
const BLACK_W = 18;
const BLACK_H = 108;

interface PianoKeyboardProps {
  /** MIDI pitch -> velocity (0..127). Black-keys are tinted with velocity. */
  heldVelocities?: Map<number, number>;
  /** Pitch classes 0..11 to tint as "in scale". */
  scaleHighlight?: number[];
  /** Concrete MIDI pitches that should glow as the "play me next" target. */
  targetPitches?: number[];
  /** MIDI pitches the backing band's current voicing plays. These get a
   *  separate amber outline ring (distinct from the lesson-target glow
   *  and the held-velocity color). Used in the Standards Player view so
   *  the user can see EXACTLY which keys the band is voicing right now. */
  voicingPitches?: number[];
  /** Increment to flash the wrong-note overlay. Each change triggers one flash. */
  wrongFlash?: number;
  /** Root of the scale, used for the degree label overlay. */
  scaleRoot?: number | null;
  /** Optional className for the outer SVG wrapper. */
  className?: string;
  /** Compact (top-strip) mode renders a half-height keyboard. */
  compact?: boolean;
  /** MIDI range (inclusive) within which to draw scale-degree text labels.
   *  Defaults to ``[60, 84]`` (C4..C6). Outside this range only the root (1)
   *  and 5th (5) get labels — keeps the keyboard from looking like a
   *  flashcard. */
  degreeLabelRange?: [low: number, high: number];
}

interface KeyInfo {
  pitch: number;
  isBlack: boolean;
  /** Index into the row of white keys (only meaningful when !isBlack). */
  whiteIndex: number;
  /** Pitch class. */
  pc: number;
}

/**
 * 88-key SVG keyboard. Pure SVG, no canvas. Pitches lifted in from the
 * WebSocket midi store get tinted; in-scale pitch classes get a teal background;
 * target pitches get an amber glow; wrong-note overlay flashes briefly.
 */
export function PianoKeyboard({
  heldVelocities,
  scaleHighlight,
  targetPitches,
  voicingPitches,
  wrongFlash,
  scaleRoot,
  className,
  compact = false,
  degreeLabelRange = [60, 84],
}: PianoKeyboardProps) {
  const keys = useMemo(() => {
    const out: KeyInfo[] = [];
    let whiteCount = 0;
    for (let p = LOWEST; p <= HIGHEST; p++) {
      const pc = midiToPitchClass(p);
      const black = !WHITE_KEY_PCS.has(pc);
      out.push({ pitch: p, isBlack: black, whiteIndex: black ? -1 : whiteCount, pc });
      if (!black) whiteCount++;
    }
    return out;
  }, []);

  const totalWhite = keys.filter((k) => !k.isBlack).length; // 52
  const widthPx = totalWhite * WHITE_W;
  const heightPx = compact ? Math.round(WHITE_H * 0.6) : WHITE_H;
  const whiteH = compact ? Math.round(WHITE_H * 0.6) : WHITE_H;
  const blackH = compact ? Math.round(BLACK_H * 0.6) : BLACK_H;

  const scaleSet = useMemo(() => new Set(scaleHighlight ?? []), [scaleHighlight]);
  const targetSet = useMemo(() => new Set(targetPitches ?? []), [targetPitches]);
  const voicingSet = useMemo(() => new Set(voicingPitches ?? []), [voicingPitches]);

  // Per-pitch flash counter increment retains the most recent ID we've
  // flashed; bumping `wrongFlash` toggles the global flash overlay opacity.
  const [flashStamp, setFlashStamp] = useState(0);
  useEffect(() => {
    if (typeof wrongFlash === "number") setFlashStamp(wrongFlash);
  }, [wrongFlash]);

  /** Black-key x is computed off the previous white key. */
  const blackXFor = (key: KeyInfo): number => {
    // Find the preceding white key.
    for (let i = keys.indexOf(key) - 1; i >= 0; i--) {
      const k = keys[i];
      if (!k.isBlack) {
        return k.whiteIndex * WHITE_W + WHITE_W - BLACK_W / 2;
      }
    }
    return 0;
  };

  const [labelLo, labelHi] = degreeLabelRange;

  const renderKey = (k: KeyInfo) => {
    const held = heldVelocities?.get(k.pitch);
    const inScale = scaleSet.has(k.pc);
    const isTarget = targetSet.has(k.pitch);
    const isVoiced = voicingSet.has(k.pitch);

    // Tonic (degree 1) gets a much stronger tint so the player can spot the
    // scale's "home" instantly across all 88 keys; other in-scale degrees
    // get a subtle wash that doesn't drown the keyboard.
    const isRoot =
      scaleRoot !== null &&
      scaleRoot !== undefined &&
      inScale &&
      k.pc === ((scaleRoot % 12) + 12) % 12;

    if (!k.isBlack) {
      const x = k.whiteIndex * WHITE_W;
      const fill = held
        ? `hsl(160 84% ${50 + Math.min(20, held / 6)}%)`
        : "hsl(0 0% 97%)";

      // Degree label rules: only render text for in-scale notes, and only
      // - the root ("1") and the fifth ("5") across the whole keyboard, or
      // - any in-scale degree inside [degreeLabelRange] (defaults to C4-C6).
      const inLabelRange = k.pitch >= labelLo && k.pitch <= labelHi;
      const degreeOffset =
        scaleRoot !== null && scaleRoot !== undefined ? k.pc - scaleRoot : null;
      const degreeMod =
        degreeOffset !== null ? ((degreeOffset % 12) + 12) % 12 : null;
      const isFifth = degreeMod === 7;
      const showDegree =
        scaleRoot !== null &&
        scaleRoot !== undefined &&
        inScale &&
        (inLabelRange || isRoot || isFifth);

      return (
        <g key={k.pitch}>
          <rect
            x={x + 0.5}
            y={0}
            width={WHITE_W - 1}
            height={whiteH}
            rx={2}
            ry={2}
            fill={fill}
            stroke={isRoot ? "hsl(174 72% 32%)" : inScale ? "hsl(174 60% 42%)" : "hsl(240 4% 18%)"}
            strokeWidth={1}
          />
          {inScale ? (
            <rect
              x={x + 5}
              y={whiteH - 18}
              width={WHITE_W - 10}
              height={isRoot ? 4 : 2}
              rx={1}
              fill={isRoot ? "hsl(174 72% 36%)" : "hsl(174 60% 42%)"}
            />
          ) : null}
          {isVoiced ? (
            <rect
              x={x + 1.5}
              y={1}
              width={WHITE_W - 3}
              height={whiteH - 2}
              rx={2.5}
              fill="none"
              stroke="hsl(43 96% 56%)"
              strokeWidth={2}
              opacity={0.85}
            />
          ) : null}
          {isTarget ? (
            <motion.rect
              x={x + 1.5}
              y={whiteH - 14}
              width={WHITE_W - 3}
              height={10}
              rx={2}
              fill="hsl(43 96% 56%)"
              initial={{ opacity: 0.6 }}
              animate={{ opacity: [0.6, 1, 0.6] }}
              transition={{ duration: 1.2, repeat: Infinity }}
            />
          ) : null}
          {showDegree ? (
            <text
              x={x + WHITE_W / 2}
              y={whiteH - 6}
              textAnchor="middle"
              className={cn(
                "pointer-events-none select-none text-[9px] font-medium",
                isRoot ? "fill-teal-900" : "fill-zinc-700",
              )}
            >
              {degreeLabel(k.pc - scaleRoot!)}
            </text>
          ) : null}
          {/* C labels — stay subtle; the only per-octave landmark we keep. */}
          {k.pc === 0 ? (
            <text
              x={x + WHITE_W / 2}
              y={whiteH - 20}
              textAnchor="middle"
              className="fill-zinc-400 text-[8px] pointer-events-none select-none"
            >
              {`C${Math.floor(k.pitch / 12) - 1}`}
            </text>
          ) : null}
        </g>
      );
    }

    const x = blackXFor(k);
    const fill = held
      ? `hsl(160 84% ${40 + Math.min(20, held / 6)}%)`
      : "hsl(240 6% 8%)";
    return (
      <g key={k.pitch}>
        <rect
          x={x}
          y={0}
          width={BLACK_W}
          height={blackH}
          rx={1.5}
          ry={1.5}
          fill={fill}
          stroke="hsl(240 4% 14%)"
          strokeWidth={1}
        />
        {inScale ? (
          <circle
            cx={x + BLACK_W / 2}
            cy={blackH - 10}
            r={isRoot ? 3.5 : 2.5}
            fill={isRoot ? "hsl(174 72% 56%)" : "hsl(174 60% 48%)"}
            stroke="hsl(0 0% 98%)"
            strokeWidth={0.8}
          />
        ) : null}
        {isVoiced ? (
          <rect
            x={x + 1}
            y={1}
            width={BLACK_W - 2}
            height={blackH - 2}
            rx={1.5}
            fill="none"
            stroke="hsl(43 96% 56%)"
            strokeWidth={1.5}
            opacity={0.9}
          />
        ) : null}
        {isTarget ? (
          <motion.rect
            x={x + 1.5}
            y={blackH - 12}
            width={BLACK_W - 3}
            height={8}
            rx={1.5}
            fill="hsl(43 96% 56%)"
            initial={{ opacity: 0.6 }}
            animate={{ opacity: [0.6, 1, 0.6] }}
            transition={{ duration: 1.2, repeat: Infinity }}
          />
        ) : null}
      </g>
    );
  };

  return (
    <div className={cn("relative overflow-x-auto scrollbar-thin", className)}>
      <svg
        width={widthPx}
        height={heightPx}
        viewBox={`0 0 ${widthPx} ${heightPx}`}
        className="block"
        role="img"
        aria-label="88-key piano keyboard"
      >
        <g>{keys.filter((k) => !k.isBlack).map(renderKey)}</g>
        <g>{keys.filter((k) => k.isBlack).map(renderKey)}</g>
      </svg>
      <motion.div
        key={flashStamp}
        initial={{ opacity: flashStamp > 0 ? 0.5 : 0 }}
        animate={{ opacity: 0 }}
        transition={{ duration: 0.25 }}
        className="pointer-events-none absolute inset-0 bg-wrong"
      />
    </div>
  );
}
