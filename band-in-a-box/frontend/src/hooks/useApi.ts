import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  type StandardSummary,
  type StandardDetail,
  type RepertoireEntry,
  type ScaleForChordResult,
} from "@/lib/api";

type AsyncState<T> = {
  data: T | null;
  loading: boolean;
  error: Error | null;
};

function useAsync<T>(fn: () => Promise<T>, deps: React.DependencyList): AsyncState<T> {
  const [state, setState] = useState<AsyncState<T>>({
    data: null,
    loading: true,
    error: null,
  });

  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn()
      .then((data) => {
        if (!cancelled) setState({ data, loading: false, error: null });
      })
      .catch((error: unknown) => {
        if (!cancelled)
          setState({
            data: null,
            loading: false,
            error: error instanceof Error ? error : new Error(String(error)),
          });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return state;
}

export function useStandards(): AsyncState<StandardSummary[]> {
  const r = useAsync(() => api.listStandards().then((d) => d.standards), []);
  return r;
}

export function useStandard(slug: string | null | undefined): AsyncState<StandardDetail> {
  return useAsync(
    () => (slug ? api.getStandard(slug) : Promise.resolve(null as unknown as StandardDetail)),
    [slug],
  );
}

export function useRepertoire(): AsyncState<RepertoireEntry[]> {
  return useAsync(() => api.listRepertoire().then((d) => d.pieces), []);
}

/**
 * Debounced wrapper around `POST /api/analysis/scale-for-chord`. Pass null/empty
 * chord to clear. Fires at most once per `delayMs` to avoid spamming the backend
 * while a chord is being voiced.
 */
export function useAnalysisScale(chord: string | null, delayMs = 120): ScaleForChordResult | null {
  const [result, setResult] = useState<ScaleForChordResult | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inflight = useRef(0);

  useEffect(() => {
    if (timer.current) {
      clearTimeout(timer.current);
      timer.current = null;
    }
    if (!chord) {
      setResult(null);
      return;
    }
    const my = ++inflight.current;
    timer.current = setTimeout(() => {
      timer.current = null;
      api
        .scaleForChord(chord)
        .then((r) => {
          if (inflight.current === my) setResult(r);
        })
        .catch(() => {
          /* ignore */
        });
    }, delayMs);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [chord, delayMs]);

  return result;
}

/** Debounced chord-detect call. Returns the latest detected chord symbol or null. */
export function useChordDetect(pitches: number[], delayMs = 80): string | null {
  const [symbol, setSymbol] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inflight = useRef(0);

  // Stable key for the held set; sort to be order-independent.
  const key = pitches.length === 0 ? "" : pitches.slice().sort((a, b) => a - b).join(",");

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (!key) {
      setSymbol(null);
      return;
    }
    const my = ++inflight.current;
    timer.current = setTimeout(() => {
      timer.current = null;
      api
        .chordDetect(key.split(",").map((n) => parseInt(n, 10)))
        .then((r) => {
          if (inflight.current === my) setSymbol(r.symbol || null);
        })
        .catch(() => {
          /* ignore */
        });
    }, delayMs);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [key, delayMs]);

  return symbol;
}

/** Imperative POSTers - useful for buttons. */
export function usePlaybackActions() {
  const play = useCallback((req: Parameters<typeof api.play>[0]) => api.play(req), []);
  const stop = useCallback(() => api.stop(), []);
  const setTempo = useCallback((bpm: number) => api.setTempo(bpm), []);
  return { play, stop, setTempo };
}
