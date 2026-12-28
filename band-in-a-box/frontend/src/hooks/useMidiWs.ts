import { useCallback, useEffect, useRef } from "react";
import { api, wsUrl } from "@/lib/api";
import { useMidiStore, type MidiEvent } from "@/stores/midi";
import { usePlaybackStore } from "@/stores/playback";
import { useSessionStore } from "@/stores/session";
import { rootToPc, scalePitchClasses } from "@/lib/scales";

interface BarStartEvent {
  kind: "bar_start";
  /** 0-indexed global form bar from the master clock. */
  bar: number;
  chord: string;
  scale_root: string;
  scale_name: string;
  /** Phase 5: 0-indexed source bar (matches chart index, stays stable
   *  through repeats). */
  source_bar?: number;
  section_label?: string;
  ending?: string;
  coda?: boolean;
  fine?: boolean;
}

/** v2: emitted at every chord transition — once at the start of every
 *  bar (chord_index_in_bar=0) PLUS once per sub-bar chord change in a
 *  multi-chord bar. The frontend uses this to update the scale highlight
 *  on the keyboard and the active-chord cell in the chord chart. */
interface ChordChangeEvent {
  kind: "chord_change";
  bar: number;
  beat_offset: number;
  chord: string;
  scale_root: string;
  scale_name: string;
  chord_index_in_bar: number;
  chord_count_in_bar: number;
  source_bar?: number;
  section_label?: string;
  ending?: string;
}

interface CountInEvent {
  kind: "count_in";
  /** 1-indexed beat (1..total). */
  beat: number;
  /** Total beats in the count-in (n_bars * beats_per_bar). */
  total: number;
}

type IncomingEvent = MidiEvent | BarStartEvent | ChordChangeEvent | CountInEvent;

// Module-level: cache the last chord we side-fetched for so we don't
// re-hit /api/coaching + /api/voicings every sub-bar when the chord
// hasn't actually changed (multi-chord bars also re-fire chord_change
// for repeats of the same symbol).
let _lastFetchedChord: string | null = null;
let _coachingDebounce: ReturnType<typeof setTimeout> | null = null;
function _scheduleChordSideFetches(chord: string): void {
  if (!chord || chord === _lastFetchedChord) return;
  _lastFetchedChord = chord;
  if (_coachingDebounce) clearTimeout(_coachingDebounce);
  _coachingDebounce = setTimeout(() => {
    _coachingDebounce = null;
    api
      .coachChord(chord)
      .then((c) => {
        useSessionStore.getState().setCoaching({
          tip: c.tip,
          alternatives: c.alternatives,
          guideTones: c.guide_tones,
          colorTones: c.color_tones,
          scaleTones: c.scale_tones,
        });
      })
      .catch(() => {
        /* coaching is best-effort */
      });
    api
      .voicingsForChord(chord)
      .then((v) => {
        const pb = usePlaybackStore.getState();
        const active = v.voicings.find((x) => x.id === pb.voicing) ?? v.voicings[0];
        if (active) {
          pb.setCurrentVoicing(active.id, active.pitches);
        }
      })
      .catch(() => {
        /* voicings are best-effort */
      });
  }, 40);
}

/** Fan-out subscribers for raw WebSocket messages, used by feature-specific
 *  hooks (e.g. useScoreFollow listens for bar_start in lesson mode). */
type WsListener = (msg: IncomingEvent) => void;
const listeners = new Set<WsListener>();

export function subscribeMidiWs(fn: WsListener): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/**
 * Connect to /ws/midi. Auto-reconnects with exponential backoff (capped at 5s).
 * Updates the global `useMidiStore` so any consumer can read the held-note set,
 * scrolling roll buffer, and last event. Returns `sendMidi` to push outgoing
 * commands (note_on / note_off / sustain / cc) back to the backend.
 */
export function useMidiWs(): {
  sendMidi: (ev: MidiEvent) => void;
} {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const closedRef = useRef(false);
  const retryRef = useRef(0);

  const setConnection = useMidiStore((s) => s.setConnection);
  const noteOn = useMidiStore((s) => s.noteOn);
  const noteOff = useMidiStore((s) => s.noteOff);
  const pushRoll = useMidiStore((s) => s.pushRoll);
  const endRoll = useMidiStore((s) => s.endRoll);
  const setLastEvent = useMidiStore((s) => s.setLastEvent);

  const connect = useCallback(() => {
    closedRef.current = false;
    setConnection("connecting");

    let ws: WebSocket;
    try {
      ws = new WebSocket(wsUrl("/ws/midi"));
    } catch (err) {
      console.warn("WS construction failed", err);
      setConnection("error");
      scheduleReconnect();
      return;
    }
    wsRef.current = ws;

    ws.onopen = () => {
      retryRef.current = 0;
      setConnection("open");
    };

    ws.onclose = () => {
      setConnection("closed");
      if (!closedRef.current) scheduleReconnect();
    };

    ws.onerror = () => {
      setConnection("error");
    };

    ws.onmessage = (msg) => {
      let ev: IncomingEvent;
      try {
        ev = JSON.parse(msg.data as string);
      } catch {
        return;
      }
      // Always dispatch to extra listeners, even before storing.
      for (const fn of listeners) {
        try {
          fn(ev);
        } catch (err) {
          console.warn("ws listener error", err);
        }
      }
      const now = performance.now();
      if (ev.kind === "bar_start") {
        const pb = usePlaybackStore.getState();
        // Phase 5: prefer the form's source_bar so the chart highlight stays
        // stable through repeats. Convert to 1-indexed for UI consumption.
        const sourceBar1 = (ev.source_bar ?? ev.bar) + 1;
        const globalBar1 = ev.bar + 1;
        pb.setBarStart({
          bar: globalBar1,
          sourceBar: sourceBar1,
          section: ev.section_label ?? null,
          ending: ev.ending ?? null,
        });
        // NB: the current chord + scale + scale highlight all update on the
        // companion `chord_change` event that fires at beat_offset=0 of the
        // same bar (plus once more for every mid-bar sub-chord). Keeping the
        // bar_start handler tight avoids "snap to first chord then jump"
        // flicker in multi-chord bars.
        return;
      }
      if (ev.kind === "chord_change") {
        const pb = usePlaybackStore.getState();
        const sess = useSessionStore.getState();
        pb.setCurrentChord(ev.chord);
        pb.setCurrentScale(ev.scale_root, ev.scale_name);
        pb.setChordChange({
          chordIndexInBar: ev.chord_index_in_bar,
          chordCountInBar: ev.chord_count_in_bar,
        });
        const pcs = scalePitchClasses(ev.scale_root, ev.scale_name);
        if (pcs.length > 0) sess.setScaleHighlight(pcs);
        const r = rootToPc(ev.scale_root);
        if (r !== null) sess.setScaleRoot(r);
        // Side-fetch coaching + voicings preview (debounced).
        _scheduleChordSideFetches(ev.chord);
        return;
      }
      if (ev.kind === "count_in") {
        const pb = usePlaybackStore.getState();
        if (ev.beat >= ev.total) {
          // Last beat: clear after a short tail so the UI still shows
          // "4 / 4" briefly before the form starts.
          pb.setCountIn({ beat: ev.beat, total: ev.total });
          setTimeout(() => usePlaybackStore.getState().setCountIn(null), 250);
        } else {
          pb.setCountIn({ beat: ev.beat, total: ev.total });
        }
        return;
      }
      setLastEvent(ev as MidiEvent);
      if (ev.kind === "note_on") {
        const pitch = ev.pitch ?? 0;
        const vel = ev.velocity ?? 0;
        usePlaybackStore.getState().addRecordedEvent(
          { kind: "note_on", pitch, velocity: vel, channel: ev.channel },
          now,
        );
        if (vel === 0) {
          noteOff(pitch);
          endRoll(pitch, now);
        } else {
          noteOn(pitch, vel);
          pushRoll(pitch, vel, now);
        }
      } else if (ev.kind === "note_off") {
        const pitch = ev.pitch ?? 0;
        usePlaybackStore.getState().addRecordedEvent(
          { kind: "note_off", pitch, channel: ev.channel },
          now,
        );
        noteOff(pitch);
        endRoll(pitch, now);
      } else if (ev.kind === "sustain" || ev.kind === "cc") {
        usePlaybackStore.getState().addRecordedEvent(ev, now);
      }
    };
  }, [setConnection, noteOn, noteOff, pushRoll, endRoll, setLastEvent]);

  const scheduleReconnect = useCallback(() => {
    if (reconnectTimer.current) return;
    const wait = Math.min(5000, 250 * Math.pow(2, retryRef.current++));
    reconnectTimer.current = setTimeout(() => {
      reconnectTimer.current = null;
      connect();
    }, wait);
  }, [connect]);

  useEffect(() => {
    connect();
    return () => {
      closedRef.current = true;
      if (reconnectTimer.current) {
        clearTimeout(reconnectTimer.current);
        reconnectTimer.current = null;
      }
      try {
        wsRef.current?.close();
      } catch {
        /* noop */
      }
    };
  }, [connect]);

  const sendMidi = useCallback((ev: MidiEvent) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    try {
      ws.send(JSON.stringify(ev));
    } catch (err) {
      console.warn("WS send failed", err);
    }
  }, []);

  return { sendMidi };
}
