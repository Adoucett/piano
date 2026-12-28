import { useSessionStore } from "@/stores/session";
import { usePlaybackStore } from "@/stores/playback";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

interface NowPlayingProps {
  className?: string;
}

/**
 * Always-visible header (between TopBar and main stage) showing the current
 * song, chord, scale, bar/beat. Empty when nothing is loaded.
 */
export function NowPlaying({ className }: NowPlayingProps) {
  const active = useSessionStore((s) => s.activeStandard);
  const playing = usePlaybackStore((s) => s.playing);
  const currentChord = usePlaybackStore((s) => s.currentChord);
  const bar = usePlaybackStore((s) => s.currentBar);
  const beat = usePlaybackStore((s) => s.currentBeat);
  const bpm = usePlaybackStore((s) => s.bpm);
  const style = usePlaybackStore((s) => s.style);

  if (!active && !currentChord) {
    return (
      <section
        className={cn(
          "flex h-16 items-center justify-between gap-4 border-b border-border bg-background px-4",
          className,
        )}
      >
        <div className="text-sm text-muted-foreground">
          Nothing loaded — pick a standard or piece to begin.
        </div>
        <Badge variant="outline">Idle</Badge>
      </section>
    );
  }

  return (
    <section
      className={cn(
        "flex h-16 items-center gap-6 border-b border-border bg-background/80 px-4",
        className,
      )}
      aria-label="Now playing"
    >
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-3 truncate">
          <div className="truncate text-lg font-semibold leading-none">
            {active?.title ?? "—"}
          </div>
          <div className="truncate text-sm text-muted-foreground">
            {active?.composer ?? ""}
          </div>
        </div>
        <div className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
          {active ? (
            <>
              <span>{active.key}</span>
              <span>·</span>
              <span className="capitalize">{active.style || style}</span>
              <span>·</span>
              <span>
                {active.time_signature[0]}/{active.time_signature[1]}
              </span>
              <span>·</span>
              <span>{active.chord_count} bars</span>
            </>
          ) : null}
        </div>
      </div>

      <div className="flex items-baseline gap-6">
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Chord</div>
          <div className="font-bravura text-2xl font-semibold leading-none text-target tabular-nums">
            {currentChord ?? "—"}
          </div>
        </div>
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Bar · Beat</div>
          <div className="font-mono text-2xl leading-none tabular-nums">
            {bar}<span className="text-muted-foreground">.</span>{beat}
          </div>
        </div>
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Tempo</div>
          <div className="font-mono text-2xl leading-none tabular-nums">{bpm}</div>
        </div>
        <Badge variant={playing ? "play" : "outline"} className="self-center">
          {playing ? "Playing" : "Stopped"}
        </Badge>
      </div>
    </section>
  );
}
