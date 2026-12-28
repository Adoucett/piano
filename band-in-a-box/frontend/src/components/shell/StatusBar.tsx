import { Circle, Activity, Mic } from "lucide-react";
import { useMidiStore } from "@/stores/midi";
import { usePlaybackStore } from "@/stores/playback";
import { cn } from "@/lib/utils";

interface StatusBarProps {
  className?: string;
}

/** Bottom strip: MIDI port + recording status + bun/vite info. */
export function StatusBar({ className }: StatusBarProps) {
  const connection = useMidiStore((s) => s.connection);
  const inputPort = useMidiStore((s) => s.inputPort);
  const outputPort = useMidiStore((s) => s.outputPort);
  const recordEnabled = usePlaybackStore((s) => s.recordEnabled);

  const dotColor =
    connection === "open"
      ? "bg-playstate"
      : connection === "error"
        ? "bg-wrong"
        : "bg-muted-foreground";

  return (
    <footer
      className={cn(
        "flex h-7 w-full items-center justify-between border-t border-border bg-card/60 px-3 text-[11px] text-muted-foreground",
        className,
      )}
      aria-label="Status"
    >
      <div className="flex items-center gap-3">
        <span className="flex items-center gap-1.5">
          <span
            className={cn("h-1.5 w-1.5 rounded-full", dotColor)}
            aria-hidden
          />
          <Activity className="h-3 w-3" />
          <span>{connection}</span>
        </span>
        <span>
          in: <span className="text-foreground/80">{inputPort ?? "—"}</span>
        </span>
        <span>
          out: <span className="text-foreground/80">{outputPort ?? "—"}</span>
        </span>
      </div>
      <div className="flex items-center gap-3">
        {recordEnabled ? (
          <span className="flex items-center gap-1 text-wrong">
            <Mic className="h-3 w-3" />
            <Circle className="h-2 w-2 fill-current" />
            Recording
          </span>
        ) : null}
        <span className="text-muted-foreground/70">NordLM v0.2</span>
      </div>
    </footer>
  );
}
