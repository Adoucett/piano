import { useEffect, useRef } from "react";
import type { VerovioInstance } from "@/lib/verovio";
import { subscribeMidiWs } from "@/hooks/useMidiWs";

interface UseScoreFollowOptions {
  /** verovio toolkit ref. Live highlighting is skipped if null. */
  toolkit: VerovioInstance | null;
  /** Container that holds the rendered SVG. CSS class applied via DOM. */
  container: HTMLElement | null;
  /** Smoothly scroll the highlighted note into view. */
  autoScroll?: boolean;
  /** Currently-elapsed time in milliseconds (driven by playback or test). */
  currentTimeMs?: number;
  /** When true, listen on the WebSocket bar_start events to advance time. */
  followBarStart?: boolean;
  /** Override class for the highlight (defaults to "current-note"). */
  highlightClass?: string;
  /** Phase 5: lesson target — explicit xml:ids tagged as the upcoming note(s).
   *  Independent of `currentTimeMs` so we can advance on user input. */
  targetXmlIds?: string[];
}

/** Live note-highlighting hook with three driving sources:
 *
 *  1. `currentTimeMs` (declarative): re-runs whenever it changes — paints
 *     the active note(s) in `highlightClass` (typically `.current-note`).
 *  2. WebSocket `bar_start` events (when `followBarStart`): translate the
 *     1-indexed bar to a millisecond offset and call `getElementsAtTime`.
 *  3. `targetXmlIds` (Phase 5 lesson): paints the listed elements with
 *     `.target-note` so the user sees the next pitch to play, and scrolls
 *     the first target into view. Independent of playback time.
 */
export function useScoreFollow({
  toolkit,
  container,
  autoScroll = true,
  currentTimeMs,
  followBarStart = false,
  highlightClass = "current-note",
  targetXmlIds,
}: UseScoreFollowOptions): void {
  const lastIdsRef = useRef<string[]>([]);
  const lastTargetIdsRef = useRef<string[]>([]);

  useEffect(() => {
    if (!toolkit || !container) return;
    if (typeof currentTimeMs !== "number") return;
    applyHighlight(toolkit, container, currentTimeMs, lastIdsRef, highlightClass, autoScroll);
  }, [toolkit, container, currentTimeMs, highlightClass, autoScroll]);

  useEffect(() => {
    if (!toolkit || !container || !followBarStart) return;
    const unsub = subscribeMidiWs((ev) => {
      if ((ev as { kind?: string }).kind !== "bar_start") return;
      const bar = (ev as { bar: number }).bar;
      const tMs = bar * 500;
      applyHighlight(toolkit, container, tMs, lastIdsRef, highlightClass, autoScroll);
    });
    return unsub;
  }, [toolkit, container, followBarStart, highlightClass, autoScroll]);

  // Target-note highlight (lesson mode).
  useEffect(() => {
    if (!container) return;
    const ids = targetXmlIds ?? [];
    // Clear previous targets
    for (const id of lastTargetIdsRef.current) {
      const el = container.querySelector(`#${cssEscape(id)}`);
      if (el) el.classList.remove("target-note");
    }
    let firstEl: Element | null = null;
    for (const id of ids) {
      const el = container.querySelector(`#${cssEscape(id)}`);
      if (el) {
        el.classList.add("target-note");
        if (!firstEl) firstEl = el;
      }
    }
    lastTargetIdsRef.current = ids;
    if (autoScroll && firstEl) {
      try {
        firstEl.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch {
        /* ignore */
      }
    }
  }, [container, targetXmlIds, autoScroll]);
}

function applyHighlight(
  toolkit: VerovioInstance,
  container: HTMLElement,
  ms: number,
  lastIdsRef: { current: string[] },
  cls: string,
  autoScroll: boolean,
): void {
  let result: { notes?: string[]; chords?: string[] } | null = null;
  try {
    result = toolkit.getElementsAtTime(ms);
  } catch {
    return;
  }
  if (!result) return;
  const ids = [...(result.notes ?? []), ...(result.chords ?? [])];

  for (const id of lastIdsRef.current) {
    const el = container.querySelector(`#${cssEscape(id)}`);
    if (el) el.classList.remove(cls);
  }
  let firstEl: Element | null = null;
  for (const id of ids) {
    const el = container.querySelector(`#${cssEscape(id)}`);
    if (el) {
      el.classList.add(cls);
      if (!firstEl) firstEl = el;
    }
  }
  lastIdsRef.current = ids;

  if (autoScroll && firstEl) {
    try {
      firstEl.scrollIntoView({ behavior: "smooth", block: "center" });
    } catch {
      /* ignore */
    }
  }
}

/** Briefly flash a set of xml:ids with a one-shot CSS class (e.g.
 *  `played-correct` / `played-wrong`). Removes the class after `holdMs`.
 *  Exposed as a standalone helper so the lesson-mode grader can call it
 *  on every keypress without going through the hook. */
export function flashScoreNotes(
  container: HTMLElement | null,
  xmlIds: string[],
  cls: "played-correct" | "played-wrong",
  holdMs = 600,
): void {
  if (!container || xmlIds.length === 0) return;
  const els: Element[] = [];
  for (const id of xmlIds) {
    const el = container.querySelector(`#${cssEscape(id)}`);
    if (el) {
      el.classList.add(cls);
      els.push(el);
    }
  }
  if (els.length === 0) return;
  window.setTimeout(() => {
    for (const el of els) el.classList.remove(cls);
  }, holdMs);
}

function cssEscape(id: string): string {
  if (typeof CSS !== "undefined" && typeof CSS.escape === "function") return CSS.escape(id);
  return id.replace(/[^a-zA-Z0-9_-]/g, (c) => `\\${c}`);
}
