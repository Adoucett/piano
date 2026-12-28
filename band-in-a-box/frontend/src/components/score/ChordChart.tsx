import { useMemo } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { cn } from "@/lib/utils";
import type { ParsedChord, ScaleMapEntry } from "@/lib/api";

/** A section/structural mark on the chord chart - matches the backend
 *  `SectionMark` dataclass shape. New in Phase 5. */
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
  /** 0-indexed source bar (matches `chords` array index). */
  bar: number;
  value: string;
  repeats?: number;
}

export interface ChordChartProps {
  /** Flat chord array (one chord per bar). For v2 multi-chord bars, pass
   *  ``bars`` instead — it carries every chord in every bar. ``chords``
   *  stays for backwards compatibility with single-chord-per-bar callers. */
  chords?: ParsedChord[];
  /** v2 per-bar chord lists. Each entry is the chord list for one source
   *  bar (length 1-4). When present, this takes priority over ``chords``
   *  and the cell renders side-by-side / stacked depending on count. */
  bars?: ParsedChord[][];
  /** Scale-map array, flat over all chords (same indexing as ``chords``
   *  when one-chord-per-bar). Used for the per-bar suggested-scale label. */
  scaleMap?: ScaleMapEntry[];
  /** 1-indexed currently-playing bar (highlighted in amber). For Phase 5
   *  this is the **source** bar (so a repeat through bar 3 lights bar 3
   *  every time). */
  currentBar?: number;
  /** v2: 0-indexed sub-bar chord position. Combined with ``currentBar``
   *  this highlights just the active sub-chord inside a multi-chord bar.
   *  Defaults to 0 (which lights the bar's downbeat chord). */
  currentChordIndexInBar?: number;
  /** Legacy prop: dictionary of `{1: "A", 17: "B"}` section labels. Kept
   *  for back-compat with the old CompSolo wiring. New code should pass
   *  `sections` instead. */
  sections?: Record<number, string> | SectionMark[];
  /** Bars per row when grouping (4 by default; the visual row stays
   *  responsive 2/3/4 across breakpoints). */
  barsPerRow?: number;
  /** Click handler (e.g. seek) - 1-indexed bar. */
  onBarClick?: (bar: number) => void;
  /** New explicit "seek" handler (1-indexed bar). When provided this is
   *  invoked on bar click in addition to (or instead of) ``onBarClick``. */
  onSeek?: (bar: number) => void;
  /** Whether to draw repeat barlines + ending brackets + jump arrows
   *  (defaults true). When false, render a clean grid. */
  jumpArrows?: boolean;
  /** Optional className for the outer wrapper. */
  className?: string;
}

// Rehearsal-letter chip colors. Used both for the row-header chip and
// the in-cell mini badge. Each letter gets a sticky color across the
// whole chart so the eye learns the form quickly.
const LETTER_CHIP_COLORS: Record<string, string> = {
  A: "bg-teal-500/30 text-teal-200 border-teal-400/50",
  B: "bg-amber-500/30 text-amber-200 border-amber-400/50",
  C: "bg-rose-500/30 text-rose-200 border-rose-400/50",
  D: "bg-violet-500/30 text-violet-200 border-violet-400/50",
  Verse: "bg-zinc-500/30 text-zinc-200 border-zinc-400/40",
  Intro: "bg-zinc-500/30 text-zinc-200 border-zinc-400/40",
  Outro: "bg-zinc-500/30 text-zinc-200 border-zinc-400/40",
};
function letterChipClass(letter: string | undefined): string {
  if (!letter) return "";
  return (
    LETTER_CHIP_COLORS[letter] ??
    "bg-zinc-700/40 text-zinc-200 border-zinc-500/40"
  );
}

interface ParsedSections {
  /** 0-indexed source bar -> rehearsal letter ("A", "B", ...). */
  letters: Record<number, string>;
  /** 0-indexed source bar -> ending value ("1", "2", ...). */
  endings: Record<number, string>;
  /** Set of 0-indexed source bars that start a repeat block. */
  openRepeats: Set<number>;
  /** Set of 0-indexed source bars that end a repeat block. */
  closeRepeats: Set<number>;
  /** Set of 0-indexed source bars carrying a coda mark (Q). */
  codaBars: Set<number>;
  /** 0-indexed bar of the segno (S), or null. */
  segnoBar: number | null;
  /** 0-indexed bar of Fine, or null. */
  fineBar: number | null;
  /** 0-indexed source bar -> raw staff text (D.C./D.S. annotations). */
  staffText: Record<number, string>;
}

const EMPTY_PARSED: ParsedSections = {
  letters: {},
  endings: {},
  openRepeats: new Set(),
  closeRepeats: new Set(),
  codaBars: new Set(),
  segnoBar: null,
  fineBar: null,
  staffText: {},
};

function parseSections(
  sections: Record<number, string> | SectionMark[] | undefined,
): ParsedSections {
  if (!sections) return EMPTY_PARSED;
  // Legacy dict form: {1:"A",17:"B"} - 1-indexed bar -> letter.
  if (!Array.isArray(sections)) {
    const letters: Record<number, string> = {};
    for (const [k, v] of Object.entries(sections)) {
      letters[Number(k) - 1] = v;
    }
    return { ...EMPTY_PARSED, letters };
  }
  const out: ParsedSections = {
    letters: {},
    endings: {},
    openRepeats: new Set(),
    closeRepeats: new Set(),
    codaBars: new Set(),
    segnoBar: null,
    fineBar: null,
    staffText: {},
  };
  for (const m of sections) {
    switch (m.kind) {
      case "rehearsal_letter":
        if (out.letters[m.bar] === undefined) out.letters[m.bar] = m.value;
        break;
      case "ending":
        out.endings[m.bar] = m.value;
        break;
      case "open_repeat":
        out.openRepeats.add(m.bar);
        break;
      case "close_repeat":
        out.closeRepeats.add(m.bar);
        break;
      case "coda":
        out.codaBars.add(m.bar);
        break;
      case "segno":
        if (out.segnoBar === null) out.segnoBar = m.bar;
        break;
      case "staff_text":
        if (m.value === "Fine") out.fineBar = m.bar;
        else out.staffText[m.bar] = m.value;
        break;
      default:
        break;
    }
  }
  return out;
}

/** iRealPro-style chord chart: bars rendered as a responsive grid.
 *
 * Phase 5: when `sections` is a structured array of `SectionMark` (matching
 * the new backend payload), the chart renders rehearsal-letter chips,
 * open/close repeat barlines (`|:` / `:|`), 1st/2nd ending brackets, segno
 * + coda glyphs, Fine / D.S. / D.C. annotations.
 *
 * All non-breaking: pass an empty/undefined `sections` and you get the
 * Phase 3 grid back exactly.
 */
export function ChordChart({
  chords,
  bars,
  scaleMap,
  currentBar,
  currentChordIndexInBar = 0,
  sections,
  barsPerRow = 4,
  onBarClick,
  onSeek,
  jumpArrows = true,
  className,
}: ChordChartProps) {
  // Normalize input into a list-of-bars (each bar = list of ParsedChord).
  // Callers that still pass the flat ``chords`` array get one chord per bar.
  const allBars: ParsedChord[][] = useMemo(() => {
    if (bars && bars.length > 0) return bars;
    if (chords && chords.length > 0) return chords.map((c) => [c]);
    return [];
  }, [bars, chords]);

  // Map each bar's first chord back to its position in the flat scale_map
  // (server-side scale_map is built off the flat chord list, so the offset
  // for bar B is the sum of chord counts in bars 0..B-1).
  const scaleStartIdxPerBar: number[] = useMemo(() => {
    const out: number[] = [];
    let running = 0;
    for (const bar of allBars) {
      out.push(running);
      running += bar.length;
    }
    return out;
  }, [allBars]);

  const rows = useMemo(() => {
    const out: ParsedChord[][][] = [];
    for (let i = 0; i < allBars.length; i += barsPerRow) {
      out.push(allBars.slice(i, i + barsPerRow));
    }
    return out;
  }, [allBars, barsPerRow]);

  const parsed = useMemo(() => parseSections(sections), [sections]);

  if (allBars.length === 0) {
    return (
      <div className="grid h-full place-items-center text-sm text-muted-foreground">
        No chord chart loaded.
      </div>
    );
  }

  return (
    <div
      data-chart-scroll="true"
      className={cn(
        "h-full overflow-y-auto scrollbar-thin px-3 py-2",
        "[--bpr:2] sm:[--bpr:3] md:[--bpr:4]",
        className,
      )}
    >
      {rows.map((row, rowIdx) => {
        const startBarIdx0 = rowIdx * barsPerRow; // 0-indexed first bar in row
        const labelBar0 = findFirstLabeledBar(parsed.letters, startBarIdx0, startBarIdx0 + row.length);
        return (
          <div key={rowIdx} className="mb-3">
            {labelBar0 !== null ? (
              <div className="mb-1 flex items-center gap-2 px-1">
                <span
                  className={cn(
                    "inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold uppercase tracking-wider",
                    letterChipClass(parsed.letters[labelBar0]),
                  )}
                >
                  {parsed.letters[labelBar0]}
                </span>
              </div>
            ) : null}
            <div
              className="grid gap-2"
              style={{ gridTemplateColumns: `repeat(var(--bpr), minmax(0, 1fr))` }}
            >
              {row.map((barChords, j) => {
                const bar0 = startBarIdx0 + j;
                const bar1 = bar0 + 1;
                const isCurrent = currentBar === bar1;
                const isNext = currentBar !== undefined && bar1 === currentBar + 1;
                // Scale label uses the bar's first chord's scale entry.
                const scale = scaleMap?.[scaleStartIdxPerBar[bar0] ?? bar0];
                const cellFlags: BarCellFlags = {
                  letter: parsed.letters[bar0],
                  ending: parsed.endings[bar0],
                  openRepeat: parsed.openRepeats.has(bar0),
                  closeRepeat: parsed.closeRepeats.has(bar0),
                  coda: parsed.codaBars.has(bar0),
                  segno: parsed.segnoBar === bar0,
                  fine: parsed.fineBar === bar0,
                  staffText: parsed.staffText[bar0],
                  jumpArrows,
                };
                return (
                  <BarCell
                    key={bar1}
                    bar={bar1}
                    chords={barChords.map((c) => c.display)}
                    scale={scale ? `${scale.scale_root} ${scale.scale_name}` : null}
                    isCurrent={isCurrent}
                    activeChordIdx={isCurrent ? currentChordIndexInBar : -1}
                    isNext={isNext}
                    flags={cellFlags}
                    onClick={
                      onBarClick || onSeek
                        ? () => {
                            onBarClick?.(bar1);
                            onSeek?.(bar1);
                          }
                        : undefined
                    }
                  />
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function findFirstLabeledBar(
  letters: Record<number, string>,
  fromBar0: number,
  toBar0: number,
): number | null {
  for (let b = fromBar0; b < toBar0; b++) {
    if (letters[b]) return b;
  }
  return null;
}

interface BarCellFlags {
  letter?: string;
  ending?: string;
  openRepeat?: boolean;
  closeRepeat?: boolean;
  coda?: boolean;
  segno?: boolean;
  fine?: boolean;
  staffText?: string;
  jumpArrows?: boolean;
}

interface BarCellProps {
  bar: number;
  /** All chord display strings in this bar (length 1-4). */
  chords: string[];
  scale?: string | null;
  isCurrent?: boolean;
  /** 0-indexed active chord within the bar. -1 means "no active chord"
   *  (cell isn't the current bar). When the cell IS current, this picks
   *  which sub-chord glows amber. */
  activeChordIdx?: number;
  isNext?: boolean;
  flags?: BarCellFlags;
  onClick?: () => void;
}

function BarCell({
  bar,
  chords,
  scale,
  isCurrent,
  activeChordIdx = -1,
  isNext,
  flags,
  onClick,
}: BarCellProps) {
  const showLeftBar = flags?.openRepeat;
  const showRightBar = flags?.closeRepeat;
  const showEnding = !!flags?.ending;
  const n = chords.length || 1;
  // Sub-chord cells get smaller text + tighter spacing so 2-4 chord bars
  // stay legible at the same bar-cell width as single-chord bars.
  const chordTextClass =
    n >= 4 ? "text-sm" : n === 3 ? "text-base" : n === 2 ? "text-xl" : "text-2xl";

  return (
    <motion.button
      type="button"
      onClick={() => {
        onClick?.();
      }}
      data-bar={bar}
      data-current={isCurrent ? "true" : undefined}
      ref={(el) => {
        if (el && isCurrent) {
          requestAnimationFrame(() => {
            try {
              el.scrollIntoView({ behavior: "smooth", block: "start" });
              // Nudge so the active bar lands in the TOP THIRD of the
              // scroll container (instead of right at the top), giving
              // a few bars of look-ahead context.
              setTimeout(() => {
                try {
                  const scroller = el.closest('[data-chart-scroll="true"]') as
                    | HTMLElement
                    | null;
                  if (!scroller) return;
                  const rect = scroller.getBoundingClientRect();
                  const offset = rect.height / 3;
                  scroller.scrollBy({ top: -offset, behavior: "smooth" });
                } catch {
                  /* ignore */
                }
              }, 60);
            } catch {
              /* ignore */
            }
          });
        }
      }}
      className={cn(
        "relative flex min-h-[88px] flex-col items-center justify-center rounded-md border bg-card/60 px-3 py-3",
        "transition-all duration-200",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        showLeftBar && "border-l-4 border-l-primary",
        showRightBar && "border-r-4 border-r-primary",
        isCurrent
          ? "border-amber-400 bg-amber-400/10 text-amber-50 shadow-[0_0_18px_-2px_rgba(251,191,36,0.55)]"
          : isNext
            ? "border-amber-500/40 text-foreground"
            : "border-border text-foreground hover:bg-secondary/50",
      )}
    >
      {/* Bar number */}
      <span className="absolute left-1.5 top-1 font-mono text-[10px] tabular-nums text-muted-foreground">
        {bar}
      </span>

      {/* Ending bracket "1." / "2." */}
      {showEnding ? (
        <span className="absolute left-1.5 top-1.5 z-10 -translate-y-1/2 rounded-sm border border-amber-500/60 bg-background/80 px-1 font-mono text-[9px] font-semibold text-amber-200">
          {flags!.ending}.
        </span>
      ) : null}

      {/* Segno / Coda glyphs (top-right) */}
      {flags?.segno ? (
        <span className="absolute right-1.5 top-1 font-mono text-[11px] text-amber-300" title="Segno">
          𝄋
        </span>
      ) : null}
      {flags?.coda ? (
        <span className="absolute right-1.5 top-1 font-mono text-[11px] text-amber-300" title="Coda">
          𝄌
        </span>
      ) : null}
      {flags?.fine ? (
        <span className="absolute right-1.5 bottom-1 font-mono text-[9px] uppercase tracking-wider text-rose-300" title="Fine">
          Fine
        </span>
      ) : null}

      <div
        className={cn(
          "flex items-baseline gap-1.5 leading-none",
          n >= 3 && "gap-1",
        )}
      >
        <AnimatePresence mode="popLayout">
          {chords.length > 0 ? (
            chords.map((chord, idx) => {
              const isActive = isCurrent && activeChordIdx === idx;
              const dim = isCurrent && activeChordIdx >= 0 && !isActive;
              return (
                <motion.span
                  key={`${chord}-${idx}`}
                  initial={{ opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.18 }}
                  className={cn(
                    "font-bravura font-semibold leading-none",
                    chordTextClass,
                    isActive
                      ? "text-amber-300"
                      : isCurrent
                        ? dim
                          ? "text-amber-100/60"
                          : "text-amber-200"
                        : "text-foreground",
                  )}
                >
                  {chord}
                  {idx < chords.length - 1 ? (
                    <span className="ml-1 text-muted-foreground" aria-hidden>
                      ·
                    </span>
                  ) : null}
                </motion.span>
              );
            })
          ) : (
            <motion.span
              key="empty"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.18 }}
              className={cn(
                "font-bravura text-2xl font-semibold leading-none",
                isCurrent ? "text-amber-300" : "text-foreground",
              )}
            >
              —
            </motion.span>
          )}
        </AnimatePresence>
      </div>
      {scale ? (
        <span
          className={cn(
            "mt-1 truncate text-[10px] uppercase tracking-wider",
            isCurrent ? "text-amber-200/80" : "text-muted-foreground",
          )}
          title={scale}
        >
          {scale}
        </span>
      ) : null}

      {flags?.staffText ? (
        <span
          className="mt-1 max-w-full truncate text-[9px] italic text-muted-foreground"
          title={flags.staffText}
        >
          {flags.staffText}
        </span>
      ) : null}

      {showRightBar && flags?.jumpArrows ? (
        <span
          aria-hidden
          className="absolute -right-1 top-1/2 -translate-y-1/2 font-mono text-xs text-primary"
        >
          :|
        </span>
      ) : null}
      {showLeftBar && flags?.jumpArrows ? (
        <span
          aria-hidden
          className="absolute -left-1 top-1/2 -translate-y-1/2 font-mono text-xs text-primary"
        >
          |:
        </span>
      ) : null}
    </motion.button>
  );
}
