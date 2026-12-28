import { useEffect, useState } from "react";
import {
  Play,
  Square,
  Loader2,
  Minus,
  Plus,
  Drum,
  Music2,
  Music4,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { StyleSelector } from "./StyleSelector";
import { VoicingSelector } from "./VoicingSelector";
import { usePlaybackStore } from "@/stores/playback";
import { rootToPc, spellPitchClass } from "@/lib/scales";
import { cn } from "@/lib/utils";
import type { StandardDetail } from "@/lib/api";

function transposeKeyName(key: string, semitones: number): string {
  if (!key) return key;
  // Strip a trailing "m" / "min" minor marker so rootToPc can resolve the
  // root; we re-append the suffix on the way out.
  const m = /^([A-G][b#]?)(m|min|maj|M|°|ø)?$/.exec(key.trim());
  if (!m) return key;
  const root = m[1];
  const suffix = m[2] ?? "";
  const pc = rootToPc(root);
  if (pc === null) return key;
  const newPc = ((pc + semitones) % 12 + 12) % 12;
  return spellPitchClass(newPc, root) + suffix;
}

interface NowPlayingHeaderProps {
  standard: StandardDetail | null;
  isPlaying: boolean;
  busy: boolean;
  loop: boolean;
  onLoopChange: (v: boolean) => void;
  onPlayToggle: () => void;
  onStyleChange: (s: string) => void;
  onVoicingChange: (v: string) => void;
  onBpmChange: (b: number) => void;
  onBpmCommit: (b: number) => Promise<void>;
  onTransposeChange: (delta: number) => void;
  onCountInChange: (n: number) => void;
  onMuteChange: (which: "drums" | "bass" | "piano") => void;
  className?: string;
}

/** The top "transport + now-playing" header of the Standards Player view.
 *  Two rows: title metadata + transport row. Updates live via the playback
 *  store (chord, scale, bar / beat, count-in). */
export function NowPlayingHeader({
  standard,
  isPlaying,
  busy,
  loop,
  onLoopChange,
  onPlayToggle,
  onStyleChange,
  onVoicingChange,
  onBpmChange,
  onBpmCommit,
  onTransposeChange,
  onCountInChange,
  onMuteChange,
  className,
}: NowPlayingHeaderProps) {
  const bpm = usePlaybackStore((s) => s.bpm);
  const style = usePlaybackStore((s) => s.style);
  const voicing = usePlaybackStore((s) => s.voicing);
  const currentChord = usePlaybackStore((s) => s.currentChord);
  const currentScaleRoot = usePlaybackStore((s) => s.currentScaleRoot);
  const currentScaleName = usePlaybackStore((s) => s.currentScaleName);
  const currentBar = usePlaybackStore((s) => s.currentBar);
  const currentBeat = usePlaybackStore((s) => s.currentBeat);
  const currentSection = usePlaybackStore((s) => s.currentSection);
  const transposeSemitones = usePlaybackStore((s) => s.transposeSemitones);
  const countInBars = usePlaybackStore((s) => s.countInBars);
  const mutes = usePlaybackStore((s) => s.mutes);
  const inCountIn = usePlaybackStore((s) => s.inCountIn);
  const countInBeat = usePlaybackStore((s) => s.countInBeat);
  const countInTotal = usePlaybackStore((s) => s.countInTotal);

  // Sync local BPM slider value to avoid jitter while dragging.
  const [bpmLocal, setBpmLocal] = useState(bpm);
  useEffect(() => {
    setBpmLocal(bpm);
  }, [bpm]);

  const displayKey = standard?.key ? transposeKeyName(standard.key, transposeSemitones) : "—";
  const transposeChipText =
    transposeSemitones === 0
      ? "0"
      : `${transposeSemitones > 0 ? "+" : ""}${transposeSemitones} (${displayKey})`;

  return (
    <div
      className={cn(
        "flex shrink-0 flex-col gap-3 border-b border-border bg-card/60 px-4 py-3",
        className,
      )}
    >
      {/* Row 1: title + metadata + live chord/scale ---------------------- */}
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="truncate text-2xl font-semibold leading-tight">
            {standard?.title ?? "Pick a standard"}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <span className="truncate text-sm text-muted-foreground">
              {standard?.composer || "—"}
            </span>
            {standard ? (
              <>
                <Badge variant="outline">{displayKey}</Badge>
                <Badge variant="secondary" className="capitalize">
                  {style}
                </Badge>
                <Badge variant="outline">
                  {standard.time_signature[0]}/{standard.time_signature[1]}
                </Badge>
                <Badge variant="outline">
                  {standard.parsed_bars?.length ?? standard.chord_count} bars
                </Badge>
              </>
            ) : null}
          </div>
        </div>

        <div className="flex flex-col items-end gap-1 text-right">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            {inCountIn ? `Count-in · ${countInBeat} / ${countInTotal}` : "Now playing"}
          </div>
          <div className="font-bravura text-4xl font-semibold leading-none text-amber-300 tabular-nums">
            {currentChord ?? "—"}
          </div>
          <div className="text-sm font-medium leading-none text-primary">
            {currentScaleRoot && currentScaleName
              ? `${currentScaleRoot} ${currentScaleName}`
              : "—"}
          </div>
          <div className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
            Bar {currentBar} · Beat {currentBeat.toFixed(1)}
            {currentSection ? ` · Section ${currentSection}` : ""}
          </div>
        </div>
      </div>

      {/* Row 2: transport ----------------------------------------------- */}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant={isPlaying ? "destructive" : "play"}
          size="lg"
          onClick={onPlayToggle}
          disabled={busy || !standard}
          className="min-w-[112px]"
        >
          {busy ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : isPlaying ? (
            <Square className="h-4 w-4" />
          ) : (
            <Play className="h-4 w-4" />
          )}
          {isPlaying ? "Stop" : "Play"}
        </Button>

        <div className="flex w-56 items-center gap-2 rounded-md border border-border bg-secondary/30 px-2 py-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Tempo
          </span>
          <Slider
            min={40}
            max={280}
            step={1}
            value={[bpmLocal]}
            onValueChange={(v) => {
              setBpmLocal(v[0]);
              onBpmChange(v[0]);
            }}
            onValueCommit={(v) => void onBpmCommit(v[0])}
            aria-label="Tempo"
            className="flex-1"
          />
          <span className="font-mono text-xs tabular-nums text-foreground">{bpmLocal}</span>
          <div className="flex flex-col">
            <button
              type="button"
              className="px-1 text-muted-foreground hover:text-foreground"
              onClick={() => {
                const next = Math.min(280, bpmLocal + 1);
                setBpmLocal(next);
                onBpmChange(next);
                void onBpmCommit(next);
              }}
              aria-label="Tempo up"
            >
              ▲
            </button>
            <button
              type="button"
              className="px-1 text-muted-foreground hover:text-foreground"
              onClick={() => {
                const next = Math.max(40, bpmLocal - 1);
                setBpmLocal(next);
                onBpmChange(next);
                void onBpmCommit(next);
              }}
              aria-label="Tempo down"
            >
              ▼
            </button>
          </div>
        </div>

        <StyleSelector value={style} onChange={onStyleChange} className="w-32" />
        <VoicingSelector value={voicing} onChange={onVoicingChange} className="w-56" />

        <div className="flex items-center gap-1 rounded-md border border-border bg-secondary/30 px-2 py-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Transpose
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => onTransposeChange(-1)}
            aria-label="Transpose down"
          >
            <Minus className="h-3.5 w-3.5" />
          </Button>
          <span className="min-w-[58px] text-center font-mono text-xs tabular-nums">
            {transposeChipText}
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => onTransposeChange(1)}
            aria-label="Transpose up"
          >
            <Plus className="h-3.5 w-3.5" />
          </Button>
        </div>

        <div className="flex items-center gap-2 rounded-md border border-border bg-secondary/30 px-2 py-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Count-in
          </span>
          <Select
            value={String(countInBars)}
            onValueChange={(v) => onCountInChange(parseInt(v, 10))}
          >
            <SelectTrigger className="h-7 w-[80px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="0">Off</SelectItem>
              <SelectItem value="1">1 bar</SelectItem>
              <SelectItem value="2">2 bars</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex items-center gap-2 rounded-md border border-border bg-secondary/30 px-2 py-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Loop
          </span>
          <Switch checked={loop} onCheckedChange={onLoopChange} aria-label="Loop" />
        </div>

        <div className="flex items-center gap-1 rounded-md border border-border bg-secondary/30 px-1.5 py-1">
          <MuteToggle
            label="Drums"
            on={!mutes.drums}
            onClick={() => onMuteChange("drums")}
            icon={<Drum className="h-3.5 w-3.5" />}
          />
          <MuteToggle
            label="Bass"
            on={!mutes.bass}
            onClick={() => onMuteChange("bass")}
            icon={<Music4 className="h-3.5 w-3.5" />}
          />
          <MuteToggle
            label="Piano"
            on={!mutes.piano}
            onClick={() => onMuteChange("piano")}
            icon={<Music2 className="h-3.5 w-3.5" />}
          />
        </div>
      </div>
    </div>
  );
}

function MuteToggle({
  label,
  on,
  onClick,
  icon,
}: {
  label: string;
  on: boolean;
  onClick: () => void;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex items-center gap-1 rounded px-2 py-1 text-[11px] uppercase tracking-wider transition-colors",
        on
          ? "bg-primary/20 text-primary"
          : "bg-transparent text-muted-foreground hover:bg-secondary/60",
      )}
      title={`${label} ${on ? "playing" : "muted"}`}
      aria-pressed={!on}
    >
      {icon}
      {label}
    </button>
  );
}
