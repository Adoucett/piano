import { useMemo, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { Copy, Save, Trash2, Circle, Play, Square, ChevronUp, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PianoRoll } from "@/components/viz/PianoRoll";
import { usePlaybackStore, type RecordedMidiEvent } from "@/stores/playback";
import { api } from "@/lib/api";
import { midiToName } from "@/lib/utils";

export function RecorderPanel() {
  const recordEnabled = usePlaybackStore((s) => s.recordEnabled);
  const recordedEvents = usePlaybackStore((s) => s.recordedEvents);
  const clearRecording = usePlaybackStore((s) => s.clearRecording);
  const bpm = usePlaybackStore((s) => s.bpm);
  const timeSignature = usePlaybackStore((s) => s.timeSignature);
  const [status, setStatus] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [playing, setPlaying] = useState(false);
  const playbackCtx = useRef<AudioContext | null>(null);

  const packet = useMemo(() => buildChatMidiPacket(recordedEvents, bpm, timeSignature), [recordedEvents, bpm, timeSignature]);
  const text = useMemo(() => JSON.stringify(packet, null, 2), [packet]);

  const noteOnCount = recordedEvents.filter((e) => e.kind === "note_on" && (e.velocity ?? 0) > 0).length;
  const showRoll = expanded || recordEnabled || recordedEvents.length > 0;

  return (
    <section className="border-t border-border bg-card/70 px-3 py-2">
      <div className="mb-2 flex items-center gap-2">
        <Badge variant={recordEnabled ? "destructive" : "outline"} className="gap-1">
          <Circle className={recordEnabled ? "h-2.5 w-2.5 fill-current" : "h-2.5 w-2.5"} />
          {recordEnabled ? "Recording" : "Recorder"}
        </Badge>
        <span className="text-xs text-muted-foreground">
          {noteOnCount > 0
            ? `${noteOnCount} notes · ${formatMs(packet.meta.duration_ms)}`
            : "Press Record to capture MIDI"}
        </span>
        {status ? <span className="text-xs text-muted-foreground">{status}</span> : null}
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto"
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronUp className="h-3.5 w-3.5" />}
          {expanded ? "Hide" : "Show"}
        </Button>
      </div>

      {showRoll ? (
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_460px]">
        <div className="min-w-0">
          <PianoRoll height={132} windowSeconds={12} className="bg-background/70" />
        </div>

        <div className="flex min-h-0 flex-col gap-2">
          <div className="flex items-center gap-2">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
              ChatMIDI transcription
            </div>
            <Button
              variant={playing ? "destructive" : "play"}
              size="sm"
              disabled={recordedEvents.length === 0}
              onClick={() => {
                if (playing) {
                  stopLocalPlayback(playbackCtx);
                  setPlaying(false);
                } else {
                  playPacketLocally(packet, playbackCtx, () => setPlaying(false));
                  setPlaying(true);
                }
              }}
            >
              {playing ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {playing ? "Stop" : "Play"}
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="ml-auto"
              disabled={recordedEvents.length === 0}
              onClick={async () => {
                await navigator.clipboard?.writeText(text).catch(() => undefined);
                setStatus("Copied");
              }}
            >
              <Copy className="h-3.5 w-3.5" />
              Copy
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={recordedEvents.length === 0}
              onClick={async () => {
                const title = `Capture ${new Date().toLocaleString()}`;
                await api.saveRecording(title, packet as unknown as Record<string, unknown>);
                setStatus("Saved to Library");
              }}
            >
              <Save className="h-3.5 w-3.5" />
              Save
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={clearRecording} title="Clear capture">
              <Trash2 className="h-3.5 w-3.5 text-destructive" />
            </Button>
          </div>
          <textarea
            readOnly
            value={packet.abc}
            className="h-28 resize-none rounded-md border border-border bg-background/80 p-2 font-mono text-xs text-foreground"
            aria-label="ABC notation preview"
          />
        </div>
      </div>
      ) : null}
    </section>
  );
}

interface BuiltPacket {
  meta: {
    tempo_bpm: number;
    time_signature: string;
    duration_ms: number;
    note_count: number;
    captured_freeform: boolean;
  };
  abc: string;
  melody: Array<{ bar: number; beat: number; p: string; d_q: number; v: string }>;
  chords: Array<{ bar: number; beat: number; symbol: string; voicing: string[]; dur_q: number; dyn: string }>;
  raw_events: Array<{ t_ms: number; p: number; on: boolean; v: number }>;
}

function buildChatMidiPacket(
  events: RecordedMidiEvent[],
  bpm: number,
  timeSignature: string,
): BuiltPacket {
  const beatsPerBar = parseInt((timeSignature || "4/4").split("/")[0], 10) || 4;
  const msPerBeat = 60000 / Math.max(20, bpm);
  const rawEvents = events
    .filter((e) => (e.kind === "note_on" || e.kind === "note_off") && typeof e.pitch === "number")
    .map((e) => ({
      t_ms: e.tMs,
      p: e.pitch as number,
      on: e.kind === "note_on" && (e.velocity ?? 0) > 0,
      v: e.velocity ?? 0,
    }));

  const notes = pairNotes(rawEvents, msPerBeat, beatsPerBar);
  const durationMs = rawEvents.length ? Math.max(...rawEvents.map((e) => e.t_ms)) : 0;
  const melody = notes.map((n) => ({
    bar: n.bar,
    beat: n.beat,
    p: midiToName(n.pitch, true),
    d_q: n.durQ,
    v: velocityToDynamic(n.velocity),
  }));

  return {
    meta: {
      tempo_bpm: bpm,
      time_signature: timeSignature,
      duration_ms: durationMs,
      note_count: notes.length,
      captured_freeform: true,
    },
    abc: buildAbc(notes, bpm, timeSignature),
    melody,
    chords: buildChordMarkers(notes),
    raw_events: rawEvents,
  };
}

function pairNotes(
  rawEvents: Array<{ t_ms: number; p: number; on: boolean; v: number }>,
  msPerBeat: number,
  beatsPerBar: number,
) {
  const open = new Map<number, { t: number; v: number }>();
  const notes: Array<{ pitch: number; velocity: number; t: number; durMs: number; durQ: number; bar: number; beat: number }> = [];
  for (const ev of rawEvents) {
    if (ev.on) {
      open.set(ev.p, { t: ev.t_ms, v: ev.v || 80 });
    } else {
      const start = open.get(ev.p);
      if (!start) continue;
      open.delete(ev.p);
      const beatPos = start.t / msPerBeat;
      notes.push({
        pitch: ev.p,
        velocity: start.v,
        t: start.t,
        durMs: Math.max(40, ev.t_ms - start.t),
        durQ: roundQ(Math.max(0.25, (ev.t_ms - start.t) / msPerBeat)),
        bar: Math.floor(beatPos / beatsPerBar) + 1,
        beat: roundQ((beatPos % beatsPerBar) + 1),
      });
    }
  }
  return notes.sort((a, b) => a.t - b.t || a.pitch - b.pitch);
}

function buildAbc(
  notes: Array<{ pitch: number; t: number; durQ: number }>,
  bpm: number,
  timeSignature: string,
): string {
  const header = [`X:1`, `T:Live Capture`, `M:${timeSignature}`, `L:1/16`, `Q:1/4=${bpm}`, `K:C`];
  if (notes.length === 0) return `${header.join("\n")}\nz4 |`;
  const tokens = notes.slice(0, 256).map((n) => `${abcPitch(n.pitch)}${abcDur(n.durQ)}`);
  return `${header.join("\n")}\n${tokens.join(" ")} |`;
}

function buildChordMarkers(
  notes: Array<{ pitch: number; velocity: number; t: number; durQ: number; bar: number; beat: number }>,
) {
  const groups = new Map<number, typeof notes>();
  for (const n of notes) {
    const key = Math.round(n.t / 80);
    groups.set(key, [...(groups.get(key) ?? []), n]);
  }
  return Array.from(groups.values())
    .filter((group) => new Set(group.map((n) => n.pitch)).size >= 3)
    .map((group) => {
      const pitches = Array.from(new Set(group.map((n) => n.pitch))).sort((a, b) => a - b);
      return {
        bar: group[0].bar,
        beat: group[0].beat,
        symbol: pitches.map((p) => midiToName(p, true).replace(/\d+$/, "")).join("-"),
        voicing: pitches.map((p) => midiToName(p, true)),
        dur_q: Math.max(...group.map((n) => n.durQ)),
        dyn: velocityToDynamic(Math.round(group.reduce((sum, n) => sum + n.velocity, 0) / group.length)),
      };
    });
}

function abcPitch(pitch: number): string {
  const pc = pitch % 12;
  const name = ["C", "^C", "D", "_E", "E", "F", "^F", "G", "_A", "A", "_B", "B"][pc];
  const octave = Math.floor(pitch / 12) - 1;
  if (octave >= 5) return name.toLowerCase() + "'".repeat(octave - 5);
  if (octave === 4) return name;
  return name + ",".repeat(Math.max(0, 4 - octave));
}

function abcDur(durQ: number): string {
  const sixteenths = Math.max(1, Math.round(durQ * 4));
  return sixteenths === 1 ? "" : String(sixteenths);
}

function velocityToDynamic(v: number): string {
  if (v >= 110) return "ff";
  if (v >= 90) return "f";
  if (v >= 68) return "mf";
  if (v >= 48) return "mp";
  return "p";
}

function roundQ(n: number): number {
  return Math.round(n * 1000) / 1000;
}

function formatMs(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

function playPacketLocally(
  packet: BuiltPacket,
  ctxRef: MutableRefObject<AudioContext | null>,
  onDone: () => void,
): void {
  stopLocalPlayback(ctxRef);
  const AudioCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtor) {
    onDone();
    return;
  }
  const ctx = new AudioCtor();
  ctxRef.current = ctx;
  void ctx.resume();
  const starts = new Map<number, { t: number; v: number }>();
  const startAt = ctx.currentTime + 0.03;
  let lastMs = 0;
  for (const ev of packet.raw_events) {
    lastMs = Math.max(lastMs, ev.t_ms);
    if (ev.on) {
      starts.set(ev.p, { t: ev.t_ms, v: ev.v || 80 });
    } else {
      const s = starts.get(ev.p);
      if (!s) continue;
      starts.delete(ev.p);
      playTone(ctx, ev.p, startAt + s.t / 1000, Math.max(0.05, (ev.t_ms - s.t) / 1000), s.v);
    }
  }
  window.setTimeout(() => {
    stopLocalPlayback(ctxRef);
    onDone();
  }, lastMs + 800);
}

function stopLocalPlayback(ctxRef: MutableRefObject<AudioContext | null>): void {
  const ctx = ctxRef.current;
  ctxRef.current = null;
  if (ctx) void ctx.close();
}

function playTone(ctx: AudioContext, pitch: number, start: number, dur: number, velocity: number): void {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = "triangle";
  osc.frequency.value = 440 * Math.pow(2, (pitch - 69) / 12);
  const level = Math.max(0.02, Math.min(0.16, velocity / 900));
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(level, start + 0.008);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(gain).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + dur + 0.03);
}
