import { useEffect, useRef, useState, useCallback } from "react";
import { ZoomIn, ZoomOut, Loader2, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  createVerovioToolkit,
  DEFAULT_VEROVIO_OPTIONS,
  detectVerovioInputFrom,
  type VerovioInstance,
} from "@/lib/verovio";
import { useScoreFollow } from "./useScoreFollow";

export type ScoreSource =
  | { kern: string; title?: string }
  | { musicxml: string; title?: string }
  | { abc: string; title?: string }
  | { url: string; title?: string };

export interface ScoreViewProps {
  source: ScoreSource | null;
  /** Live time in milliseconds — drives the per-note highlight. */
  currentTimeMs?: number;
  /** When true, hook the WebSocket bar_start events into the highlight. */
  followBarStart?: boolean;
  /** Class for the active note overlay; consumed by index.css. */
  highlightClass?: string;
  /** Extra CSS class on the outer div. */
  className?: string;
  /** Optional reset key — change to force-reload the score. */
  reloadKey?: string | number;
  /** Phase 5: explicit list of verovio xml:ids to highlight as the lesson
   *  target (the next note(s) to play). Adds the `.target-note` class to
   *  those SVG elements and auto-scrolls them into view. Independent of
   *  `currentTimeMs` so the hook can advance on user input rather than
   *  playback time. */
  targetXmlIds?: string[];
}

/**
 * verovio.js-driven score viewer. Loads kern/musicxml/abc, renders to SVG,
 * supports zoom + page nav + click-drag pan, and exposes a hook that
 * highlights the current note from playback time.
 */
export function ScoreView({
  source,
  currentTimeMs,
  followBarStart,
  highlightClass = "current-note",
  className,
  reloadKey,
  targetXmlIds,
}: ScoreViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const toolkitRef = useRef<VerovioInstance | null>(null);
  const [pageCount, setPageCount] = useState(1);
  const [pageNum, setPageNum] = useState(1);
  const [zoom, setZoom] = useState(60);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Pan via click-drag.
  const dragRef = useRef<{ x: number; y: number; sl: number; st: number } | null>(null);

  const renderPage = useCallback(
    (page: number) => {
      const tk = toolkitRef.current;
      const c = containerRef.current;
      if (!tk || !c) return;
      try {
        const svg = tk.renderToSVG(page);
        c.innerHTML = svg;
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [],
  );

  // Load source.
  useEffect(() => {
    let cancelled = false;
    if (!source) return;
    setLoading(true);
    setError(null);

    const ensureToolkit = async () => {
      if (toolkitRef.current) return toolkitRef.current;
      const tk = await createVerovioToolkit(DEFAULT_VEROVIO_OPTIONS);
      toolkitRef.current = tk;
      return tk;
    };

    (async () => {
      try {
        const tk = await ensureToolkit();
        let data: string;
        if ("kern" in source) data = source.kern;
        else if ("musicxml" in source) data = source.musicxml;
        else if ("abc" in source) data = source.abc;
        else if ("url" in source) {
          const res = await fetch(source.url);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          data = await res.text();
        } else throw new Error("unknown source");

        if (cancelled) return;
        const inputFrom = detectVerovioInputFrom(data);
        tk.setOptions({ ...DEFAULT_VEROVIO_OPTIONS, inputFrom });
        const ok = tk.loadData(data);
        if (!ok) throw new Error(`verovio could not parse the ${inputFrom} score`);
        setPageCount(tk.getPageCount());
        setPageNum(1);
        renderPage(1);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, reloadKey]);

  // Apply zoom on the inner SVG element.
  useEffect(() => {
    const c = containerRef.current;
    if (!c) return;
    const svg = c.querySelector("svg");
    if (svg) {
      svg.setAttribute(
        "style",
        `transform-origin: top left; transform: scale(${zoom / 100}); display:block;`,
      );
    }
  }, [zoom, pageNum]);

  // Re-render on page change.
  useEffect(() => {
    if (toolkitRef.current) renderPage(pageNum);
  }, [pageNum, renderPage]);

  // Hook: live highlighting + target-note (Phase 5 lesson follow).
  useScoreFollow({
    toolkit: toolkitRef.current,
    container: containerRef.current,
    currentTimeMs,
    followBarStart,
    highlightClass,
    targetXmlIds,
  });

  // Click-drag pan.
  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    dragRef.current = { x: e.clientX, y: e.clientY, sl: el.scrollLeft, st: el.scrollTop };
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const el = e.currentTarget;
    el.scrollLeft = d.sl - (e.clientX - d.x);
    el.scrollTop = d.st - (e.clientY - d.y);
  };
  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    e.currentTarget.releasePointerCapture(e.pointerId);
    dragRef.current = null;
  };

  // Cleanup on unmount.
  useEffect(() => {
    return () => {
      try {
        toolkitRef.current?.destroy();
      } catch {
        /* ignore */
      }
      toolkitRef.current = null;
    };
  }, []);

  return (
    <div className={cn("relative flex h-full flex-col overflow-hidden rounded-md border border-border bg-white text-zinc-950", className)}>
      <div className="flex items-center gap-2 border-b border-zinc-200 bg-zinc-50 px-2 py-1.5">
        {source && "title" in source && source.title ? (
          <span className="truncate text-sm font-medium" title={source.title}>
            {source.title}
          </span>
        ) : (
          <span className="text-sm text-zinc-500">Score</span>
        )}
        <div className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            disabled={pageNum <= 1}
            onClick={() => setPageNum((n) => Math.max(1, n - 1))}
            title="Previous page"
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="font-mono text-xs tabular-nums text-zinc-500">
            {pageNum} / {pageCount}
          </span>
          <Button
            variant="ghost"
            size="icon"
            disabled={pageNum >= pageCount}
            onClick={() => setPageNum((n) => Math.min(pageCount, n + 1))}
            title="Next page"
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
          <div className="mx-2 h-4 w-px bg-border" />
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setZoom((z) => Math.max(40, z - 10))}
            title="Zoom out"
          >
            <ZoomOut className="h-4 w-4" />
          </Button>
          <span className="w-10 text-center font-mono text-xs tabular-nums text-zinc-700">{zoom}%</span>
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setZoom((z) => Math.min(200, z + 10))}
            title="Zoom in"
          >
            <ZoomIn className="h-4 w-4" />
          </Button>
        </div>
      </div>
      <div
        ref={containerRef}
        className={cn(
          "score-view-svg relative min-h-0 flex-1 overflow-auto scrollbar-thin bg-white",
          "cursor-grab active:cursor-grabbing select-none",
          loading ? "opacity-50" : "",
        )}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        aria-label="Score"
      />
      {loading ? (
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin" />
        </div>
      ) : null}
      {error ? (
        <div className="border-t border-border bg-destructive/10 px-3 py-1.5 text-xs text-destructive">
          {error}
        </div>
      ) : null}
    </div>
  );
}
