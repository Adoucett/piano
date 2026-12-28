import { useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Search, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ChordChart } from "@/components/score/ChordChart";
import { NowPlayingHeader } from "./NowPlayingHeader";
import { ChordDiagramPanel } from "./ChordDiagramPanel";
import { useStandards, useStandard } from "@/hooks/useApi";
import { useBrowserBackingTrack } from "@/hooks/useBrowserBackingTrack";
import { useSessionStore } from "@/stores/session";
import { usePlaybackStore } from "@/stores/playback";
import { api, type StandardDetail, type StandardSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

const STYLE_OPTIONS = ["all", "swing", "bossa", "latin", "funk", "ballad", "uptempo", "waltz"] as const;

/** Flagship Standards Player view. Three-region grid:
 *
 *    | SongRail | ChartArea | RightRail |
 *
 *  - Song rail (240px): virtualized 1460-row catalog list + filters.
 *  - Chart area (flex-1): NowPlayingHeader on top, ChordChart below.
 *  - Right rail (320px): SoloHelperRail (top) + ChordDiagramPanel (bottom).
 *
 *  The 88-key strip lives below in App.tsx — this component never owns it. */
export function PlayerView() {
  const activeStandard = useSessionStore((s) => s.activeStandard);
  const setActiveStandard = useSessionStore((s) => s.setActiveStandard);

  const playing = usePlaybackStore((s) => s.playing);
  const setPlaying = usePlaybackStore((s) => s.setPlaying);
  const setBpm = usePlaybackStore((s) => s.setBpm);
  const setStyle = usePlaybackStore((s) => s.setStyle);
  const setVoicing = usePlaybackStore((s) => s.setVoicing);
  const bpm = usePlaybackStore((s) => s.bpm);
  const styleName = usePlaybackStore((s) => s.style);
  const voicing = usePlaybackStore((s) => s.voicing);
  const transposeSemitones = usePlaybackStore((s) => s.transposeSemitones);
  const setTransposeSemitones = usePlaybackStore((s) => s.setTransposeSemitones);
  const countInBars = usePlaybackStore((s) => s.countInBars);
  const setCountInBars = usePlaybackStore((s) => s.setCountInBars);
  const mutes = usePlaybackStore((s) => s.mutes);
  const setMute = usePlaybackStore((s) => s.setMute);
  const currentBar = usePlaybackStore((s) => s.currentBar);
  const currentChordIndexInBar = usePlaybackStore((s) => s.currentChordIndexInBar);
  const currentChord = usePlaybackStore((s) => s.currentChord);
  const currentVoicingPitches = usePlaybackStore((s) => s.currentVoicingPitches);
  const setCurrentChord = usePlaybackStore((s) => s.setCurrentChord);
  const setCurrentVoicing = usePlaybackStore((s) => s.setCurrentVoicing);
  const browserBacking = usePlaybackStore((s) => s.browserBackingEnabled);
  const setBrowserBacking = usePlaybackStore((s) => s.setBrowserBackingEnabled);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loop, setLoop] = useState(true);
  const [railOpen, setRailOpen] = useState(true);
  useBrowserBackingTrack({
    standard: activeStandard,
    playing,
    bpm,
    currentBar,
    mutes,
    enabled: browserBacking,
  });

  // Side-effect: when the active standard changes, sync tempo + style.
  useEffect(() => {
    if (!activeStandard) return;
    if (activeStandard.bpm) setBpm(activeStandard.bpm);
    if (activeStandard.style) setStyle(activeStandard.style as never);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeStandard?.slug]);

  // --------------------------------------------------------------------
  // Play / stop helpers
  // --------------------------------------------------------------------
  const buildPlayRequest = (s: StandardDetail) => {
    const ts = `${s.time_signature[0]}/${s.time_signature[1]}`;
    const beatsPerChord = s.time_signature[0];
    const base = {
      bpm,
      beats_per_chord: beatsPerChord,
      time_signature: ts,
      style: styleName || s.style || "swing",
      loop,
      ireal_style: s.style || undefined,
      voicing_style: voicing,
      transpose: transposeSemitones,
      count_in_bars: countInBars,
    };
    if (s.parsed_bars?.length) {
      return {
        ...base,
        bars: s.parsed_bars.map((bar) => bar.map((c) => c.display)),
        sections: s.sections,
      };
    }
    if (s.parsed_chords?.length) {
      return {
        ...base,
        chords: s.parsed_chords.map((c) => c.display),
        sections: s.sections,
      };
    }
    return { ...base, chord_string: s.chord_string };
  };

  const handlePlayToggle = async () => {
    if (!activeStandard) return;
    setBusy(true);
    setError(null);
    try {
      if (playing) {
        await api.stop();
        setPlaying(false);
        setBrowserBacking(false);
      } else {
        const requestPayload = buildPlayRequest(activeStandard);
        const res = await api.play(requestPayload);
        if (res.error === "soundfont_missing") {
          setError(res.message ?? "SoundFont missing — downloading.");
          setBrowserBacking(true);
          setPlaying(true);
        } else {
          setBrowserBacking(res.audio_live === false);
          setPlaying(true);
          // Push mute state in case the user changed it before play.
          if (mutes.drums || mutes.bass || mutes.piano) {
            try {
              await api.setMute(mutes);
            } catch {
              /* ignore */
            }
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBrowserBacking(true);
      setPlaying(true);
    } finally {
      setBusy(false);
    }
  };

  const handleStyleChange = async (next: string) => {
    setStyle(next as never);
    if (playing) {
      try {
        await api.setStyle(next);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    }
  };

  const handleVoicingChange = async (next: string) => {
    setVoicing(next);
    if (playing) {
      try {
        await api.setVoicing(next);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    }
  };

  const handleTransposeChange = async (delta: number) => {
    const next = Math.max(-12, Math.min(12, transposeSemitones + delta));
    setTransposeSemitones(next);
    if (playing) {
      try {
        await api.setTranspose(next);
      } catch {
        /* ignore */
      }
    }
  };

  const handleCountInChange = (n: number) => {
    setCountInBars(n);
  };

  const handleMuteChange = async (which: "drums" | "bass" | "piano") => {
    const next = { ...mutes, [which]: !mutes[which] };
    setMute({ [which]: next[which] });
    try {
      await api.setMute({ [which]: next[which] });
    } catch {
      /* ignore — backend echoes mute state */
    }
  };

  const handleSeek = async (bar: number) => {
    if (!playing) {
      const chord = activeStandard?.parsed_bars?.[bar - 1]?.[0] ?? activeStandard?.parsed_chords?.[bar - 1];
      if (!chord) return;
      setCurrentChord(chord.display);
      try {
        const v = await api.voicingsForChord(chord.display);
        const active = v.voicings.find((x) => x.id === voicing) ?? v.voicings[0];
        if (active) {
          setCurrentVoicing(active.id, active.pitches);
          playChordPreview(active.pitches);
        }
      } catch {
        /* ignore */
      }
      return;
    }
    try {
      // Backend `bar` is 0-indexed source bar; the chart is 1-indexed.
      await api.seek(Math.max(0, bar - 1));
    } catch {
      /* ignore */
    }
  };

  const handlePickVoicing = async (id: string) => {
    setVoicing(id);
    if (playing) {
      try {
        await api.setVoicing(id);
      } catch {
        /* ignore */
      }
    }
  };

  const handlePickStandard = (s: StandardDetail) => {
    setActiveStandard(s);
    if (s.bpm) setBpm(s.bpm);
    if (s.style) setStyle(s.style as never);
  };

  // --------------------------------------------------------------------
  // Section labels (heuristic if backend didn't supply marks)
  // --------------------------------------------------------------------
  const sections = useMemo(() => {
    const arr = activeStandard?.sections;
    if (arr && arr.length > 0) return arr;
    const barCount = activeStandard?.parsed_bars?.length ?? activeStandard?.chord_count ?? 0;
    const out: Record<number, string> = {};
    if (barCount >= 8) {
      out[1] = "A";
      if (barCount > 16) out[17] = "B";
      if (barCount > 32) out[33] = "C";
    }
    return out;
  }, [activeStandard?.sections, activeStandard?.parsed_bars, activeStandard?.chord_count]);

  return (
    <div
      className={cn(
        "grid h-full w-full min-h-0 gap-2 p-2",
        railOpen ? "grid-cols-[240px_minmax(0,1fr)_280px]" : "grid-cols-[44px_minmax(0,1fr)_280px]",
      )}
    >
      <SongRail
        railOpen={railOpen}
        onToggleRail={() => setRailOpen((v) => !v)}
        activeSlug={activeStandard?.slug ?? null}
        onPick={handlePickStandard}
      />

      <Card className="flex min-h-0 min-w-0 flex-col overflow-hidden">
        <NowPlayingHeader
          standard={activeStandard}
          isPlaying={playing}
          busy={busy}
          loop={loop}
          onLoopChange={setLoop}
          onPlayToggle={handlePlayToggle}
          onStyleChange={handleStyleChange}
          onVoicingChange={handleVoicingChange}
          onBpmChange={setBpm}
          onBpmCommit={async (b) => {
            if (playing) {
              try {
                await api.setTempo(b);
              } catch {
                /* ignore */
              }
            }
          }}
          onTransposeChange={handleTransposeChange}
          onCountInChange={handleCountInChange}
          onMuteChange={handleMuteChange}
        />
        {error ? (
          <div className="border-b border-destructive/30 bg-destructive/15 px-3 py-1 text-xs text-destructive">
            {error}
          </div>
        ) : null}
        <div className="min-h-0 flex-1 overflow-hidden">
          {activeStandard ? (
            <ChordChart
              bars={activeStandard.parsed_bars}
              chords={activeStandard.parsed_chords}
              scaleMap={activeStandard.scale_map}
              currentBar={currentBar}
              currentChordIndexInBar={currentChordIndexInBar}
              sections={sections}
              barsPerRow={4}
              onSeek={handleSeek}
            />
          ) : (
            <div className="grid h-full place-items-center text-sm text-muted-foreground">
              Pick a standard from the rail to load its chart.
            </div>
          )}
        </div>
      </Card>

      <div className="min-h-0 overflow-y-auto scrollbar-thin">
        <ChordDiagramPanel chord={currentChord} onVoicingPick={handlePickVoicing} />
      </div>

      {/* Mirror current voicing pitches into the global keyboard strip's
          highlight ring. The KeyboardStrip in App.tsx reads from the same
          store; this effect just keeps both stores in sync (already done in
          useMidiWs side-fetch; this is a belt-and-braces). */}
      <PlayerKeyboardSync pitches={currentVoicingPitches} />
    </div>
  );
}

function playChordPreview(pitches: number[]): void {
  const AudioCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtor || pitches.length === 0) return;
  const ctx = new AudioCtor();
  void ctx.resume();
  const start = ctx.currentTime + 0.02;
  for (const pitch of pitches) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.value = 440 * Math.pow(2, (pitch - 69) / 12);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(0.06, start + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + 1.2);
    osc.connect(gain).connect(ctx.destination);
    osc.start(start);
    osc.stop(start + 1.25);
  }
  window.setTimeout(() => void ctx.close(), 1500);
}

/** Stash the current voicing pitches into the global keyboard via the
 *  playback store. (The KeyboardStrip in App.tsx reads from the store.) */
function PlayerKeyboardSync({ pitches }: { pitches: number[] }) {
  // No-op render; the pitches are already in the playback store, so the
  // strip-keyboard subscriber picks them up directly. We keep this
  // component as a place to hang any future Standards-mode-only effects.
  void pitches;
  return null;
}

// ---------------------------------------------------------------------------
// SongRail
// ---------------------------------------------------------------------------

interface SongRailProps {
  railOpen: boolean;
  onToggleRail: () => void;
  activeSlug: string | null;
  onPick: (s: StandardDetail) => void;
}

function SongRail({ railOpen, onToggleRail, activeSlug, onPick }: SongRailProps) {
  const { data: standards, loading } = useStandards();
  const [search, setSearch] = useState("");
  const [keyFilter, setKeyFilter] = useState("all");
  const [styleFilter, setStyleFilter] = useState("all");
  const [pendingSlug, setPendingSlug] = useState<string | null>(null);
  const { data: pendingStandard } = useStandard(pendingSlug);

  useEffect(() => {
    if (pendingStandard && pendingSlug && pendingStandard.slug === pendingSlug) {
      onPick(pendingStandard);
      setPendingSlug(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingStandard?.slug]);

  const allKeys = useMemo(() => {
    if (!standards) return ["all"];
    const keys = new Set<string>();
    for (const s of standards) if (s.key) keys.add(s.key);
    return ["all", ...Array.from(keys).sort()];
  }, [standards]);

  const filtered = useMemo(() => {
    if (!standards) return [];
    const q = search.trim().toLowerCase();
    return standards.filter((s) => {
      if (keyFilter !== "all" && s.key !== keyFilter) return false;
      if (styleFilter !== "all" && (s.style ?? "").toLowerCase() !== styleFilter) return false;
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        (s.composer ?? "").toLowerCase().includes(q)
      );
    });
  }, [standards, search, keyFilter, styleFilter]);

  const parentRef = useRef<HTMLDivElement>(null);
  const rowVirtualizer = useVirtualizer({
    count: filtered.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 44,
    overscan: 16,
  });

  if (!railOpen) {
    return (
      <Card className="flex flex-col items-center justify-between gap-2 p-1 py-2">
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={onToggleRail}
          title="Open song rail"
          aria-label="Open song rail"
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
        <div className="rotate-180 text-[10px] uppercase tracking-wider text-muted-foreground [writing-mode:vertical-rl]">
          Songs · {filtered.length}
        </div>
        <div />
      </Card>
    );
  }

  return (
    <Card className="flex min-h-0 flex-col gap-2 overflow-hidden p-2">
      <div className="flex items-center gap-1">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search…"
            className="h-8 pl-7 text-xs"
            aria-label="Search standards"
          />
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={onToggleRail}
          title="Collapse song rail"
          aria-label="Collapse song rail"
        >
          <ChevronLeft className="h-4 w-4" />
        </Button>
      </div>
      <div className="flex gap-1">
        <Select value={keyFilter} onValueChange={setKeyFilter}>
          <SelectTrigger className="h-7 flex-1 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {allKeys.map((k) => (
              <SelectItem key={k} value={k}>
                {k === "all" ? "All keys" : k}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={styleFilter} onValueChange={setStyleFilter}>
          <SelectTrigger className="h-7 flex-1 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {STYLE_OPTIONS.map((s) => (
              <SelectItem key={s} value={s}>
                {s === "all" ? "All styles" : s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div
        ref={parentRef}
        className="flex-1 overflow-y-auto scrollbar-thin rounded-md border border-border"
        style={{ contain: "strict" }}
      >
        {loading ? (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Loading…
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-3 text-xs text-muted-foreground">No matches.</div>
        ) : (
          <div
            style={{ height: rowVirtualizer.getTotalSize(), position: "relative", width: "100%" }}
          >
            {rowVirtualizer.getVirtualItems().map((vi) => {
              const s: StandardSummary = filtered[vi.index];
              const isActive = s.slug === activeSlug;
              const isPending = s.slug === pendingSlug;
              return (
                <button
                  key={s.slug}
                  type="button"
                  onClick={() => setPendingSlug(s.slug)}
                  className={cn(
                    "absolute left-0 top-0 flex w-full flex-col items-stretch gap-0.5 border-b border-border/40 px-2 py-1.5 text-left transition-colors",
                    isActive ? "bg-primary/15 text-foreground" : "hover:bg-secondary/60",
                  )}
                  style={{ height: `${vi.size}px`, transform: `translateY(${vi.start}px)` }}
                >
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-xs font-medium">{s.title}</span>
                    {isPending && !isActive ? (
                      <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-[10px] text-muted-foreground">
                      {s.composer || "—"}
                    </span>
                    {s.key ? (
                      <Badge variant="outline" className="px-1 py-0 font-mono text-[9px]">
                        {s.key}
                      </Badge>
                    ) : null}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
      <div className="text-[10px] text-muted-foreground">
        {filtered.length.toLocaleString()} / {standards?.length.toLocaleString() ?? 0}
      </div>
    </Card>
  );
}
