import { Play, Square, Circle, Disc3, Activity, Volume2, VolumeX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { usePlaybackStore } from "@/stores/playback";
import { useMidiStore } from "@/stores/midi";
import { useSessionStore } from "@/stores/session";
import { usePlaybackActions } from "@/hooks/useApi";
import { api, type StandardDetail } from "@/lib/api";
import { cn } from "@/lib/utils";

interface TopBarProps {
  className?: string;
}

/**
 * Global transport bar - always visible across the app.
 *   Left:   Play / Stop / Record
 *   Middle: BPM display + slider
 *   Right:  Click toggle, MIDI status indicator
 */
export function TopBar({ className }: TopBarProps) {
  const playing = usePlaybackStore((s) => s.playing);
  const setPlaying = usePlaybackStore((s) => s.setPlaying);
  const bpm = usePlaybackStore((s) => s.bpm);
  const setBpm = usePlaybackStore((s) => s.setBpm);
  const style = usePlaybackStore((s) => s.style);
  const voicing = usePlaybackStore((s) => s.voicing);
  const transposeSemitones = usePlaybackStore((s) => s.transposeSemitones);
  const countInBars = usePlaybackStore((s) => s.countInBars);
  const mutes = usePlaybackStore((s) => s.mutes);
  const setBrowserBacking = usePlaybackStore((s) => s.setBrowserBackingEnabled);
  const clickEnabled = usePlaybackStore((s) => s.clickEnabled);
  const setClickEnabled = usePlaybackStore((s) => s.setClickEnabled);
  const recordEnabled = usePlaybackStore((s) => s.recordEnabled);
  const startRecording = usePlaybackStore((s) => s.startRecording);
  const stopRecording = usePlaybackStore((s) => s.stopRecording);
  const activeStandard = useSessionStore((s) => s.activeStandard);

  const connection = useMidiStore((s) => s.connection);

  const { stop, setTempo } = usePlaybackActions();

  const handlePlayToggle = async () => {
    if (playing) {
      await handleStop();
      return;
    }
    if (!activeStandard) return;
    try {
      const res = await api.play(
        buildTopBarPlayRequest(
          activeStandard,
          bpm,
          style,
          voicing,
          transposeSemitones,
          countInBars,
        ),
      );
      if (!res.error) {
        setBrowserBacking(res.audio_live === false);
        setPlaying(true);
        if (mutes.drums || mutes.bass || mutes.piano) {
          await api.setMute(mutes).catch(() => undefined);
        }
      } else {
        setBrowserBacking(true);
        setPlaying(true);
      }
    } catch {
      setBrowserBacking(true);
      setPlaying(false);
    }
  };

  const handleRecordToggle = () => {
    if (recordEnabled) {
      stopRecording();
    } else {
      startRecording(performance.now());
    }
  };

  const handleStop = async () => {
    setPlaying(false);
    setBrowserBacking(false);
    try {
      await stop();
    } catch {
      /* ignore */
    }
  };

  const handleTempoCommit = async (v: number[]) => {
    const next = v[0];
    setBpm(next);
    if (playing) {
      try {
        await setTempo(next);
      } catch {
        /* ignore */
      }
    }
  };

  const wsLabel = {
    open: "MIDI",
    connecting: "MIDI…",
    closed: "Reconnecting…",
    error: "MIDI error",
    idle: "MIDI",
  }[connection];

  const wsVariant: React.ComponentProps<typeof Badge>["variant"] =
    connection === "open" ? "scale" : connection === "error" ? "destructive" : "secondary";

  return (
    <header
      className={cn(
        "flex h-14 w-full items-center gap-3 border-b border-border bg-card/80 px-3 backdrop-blur",
        className,
      )}
    >
      {/* Transport */}
      <div className="flex items-center gap-1.5">
        <Button
          size="icon"
          variant={playing ? "secondary" : "play"}
          onClick={handlePlayToggle}
          disabled={!playing && !activeStandard}
          data-global-play
          title="Play / Pause (Space)"
          aria-label={playing ? "Pause" : "Play"}
        >
          {playing ? <Disc3 className="h-5 w-5 animate-spin" /> : <Play className="h-5 w-5" />}
        </Button>
        <Button
          size="icon"
          variant="outline"
          onClick={handleStop}
          title="Stop (S)"
          aria-label="Stop"
        >
          <Square className="h-4 w-4" />
        </Button>
        <Button
          size="icon"
          variant={recordEnabled ? "destructive" : "outline"}
          onClick={handleRecordToggle}
          title="Record (R)"
          aria-label="Record"
        >
          <Circle className={cn("h-4 w-4", recordEnabled && "fill-current")} />
        </Button>
      </div>

      <Separator orientation="vertical" className="h-6" />

      {/* Tempo */}
      <div className="flex flex-1 items-center gap-3 max-w-[480px]">
        <div className="font-mono text-sm tabular-nums w-12 text-right">{bpm}</div>
        <div className="text-[10px] uppercase tracking-wider text-muted-foreground">bpm</div>
        <Slider
          min={40}
          max={260}
          step={1}
          value={[bpm]}
          onValueChange={(v) => setBpm(v[0])}
          onValueCommit={handleTempoCommit}
          className="flex-1"
          aria-label="Tempo"
        />
      </div>

      <Separator orientation="vertical" className="h-6" />

      {/* Click + MIDI indicator */}
      <div className="flex items-center gap-3 pr-1">
        <div className="flex items-center gap-2">
          {clickEnabled ? (
            <Volume2 className="h-4 w-4 text-muted-foreground" />
          ) : (
            <VolumeX className="h-4 w-4 text-muted-foreground" />
          )}
          <span className="text-xs text-muted-foreground">Click</span>
          <Switch checked={clickEnabled} onCheckedChange={setClickEnabled} />
        </div>
        <Badge variant={wsVariant} className="gap-1">
          <Activity className="h-3 w-3" />
          {wsLabel}
        </Badge>
      </div>
    </header>
  );
}

function buildTopBarPlayRequest(
  s: StandardDetail,
  bpm: number,
  style: string,
  voicing: string,
  transposeSemitones: number,
  countInBars: number,
): Parameters<typeof api.play>[0] {
  const ts = `${s.time_signature[0]}/${s.time_signature[1]}`;
  const base = {
    bpm,
    beats_per_chord: s.time_signature[0],
    time_signature: ts,
    style: style || s.style || "swing",
    loop: true,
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
}
