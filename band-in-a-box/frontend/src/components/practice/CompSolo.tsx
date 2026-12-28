import { useEffect, useMemo, useState } from "react";
import { Play, Square, Loader2, FileSearch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Slider } from "@/components/ui/slider";
import { Separator } from "@/components/ui/separator";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ChordChart } from "@/components/score/ChordChart";
import { api, type ScaleMapEntry, type ParsedChord } from "@/lib/api";
import { usePlaybackStore } from "@/stores/playback";
import { StyleSelector } from "@/components/standards/StyleSelector";
import { VoicingSelector } from "@/components/standards/VoicingSelector";
import { cn } from "@/lib/utils";

const DEFAULT_PROG = "Cm7 | F7 | BbMaj7 | EbMaj7 | Am7b5 | D7 | Gm7 | Gm7";

export interface CompSoloProps {
  /** Optional preloaded text (e.g. from the LiveSoloHelper "record changes"). */
  initialText?: string;
}

export function CompSolo({ initialText }: CompSoloProps) {
  const [text, setText] = useState(initialText ?? DEFAULT_PROG);
  const [bpm, setBpm] = useState(110);
  const [ts, setTs] = useState("4/4");
  const [beatsPerChord, setBeatsPerChord] = useState(4);
  const [analysis, setAnalysis] = useState<ScaleMapEntry[] | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeErr, setAnalyzeErr] = useState<string | null>(null);

  const playing = usePlaybackStore((s) => s.playing);
  const setPlaying = usePlaybackStore((s) => s.setPlaying);
  const style = usePlaybackStore((s) => s.style);
  const setStyle = usePlaybackStore((s) => s.setStyle);
  const voicing = usePlaybackStore((s) => s.voicing);
  const setVoicing = usePlaybackStore((s) => s.setVoicing);
  const currentBar = usePlaybackStore((s) => s.currentBar);
  const currentChord = usePlaybackStore((s) => s.currentChord);
  const currentScaleRoot = usePlaybackStore((s) => s.currentScaleRoot);
  const currentScaleName = usePlaybackStore((s) => s.currentScaleName);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setAnalyzeErr(null);
    try {
      const r = await api.parseProgression(text);
      setAnalysis(r.chords);
    } catch (err) {
      setAnalyzeErr(err instanceof Error ? err.message : String(err));
      setAnalysis(null);
    } finally {
      setAnalyzing(false);
    }
  };

  // Re-analyze whenever initialText changes (LiveSoloHelper has piped one in).
  useEffect(() => {
    if (initialText && initialText !== text) {
      setText(initialText);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialText]);

  const parsedChords: ParsedChord[] = useMemo(() => {
    if (!analysis) return [];
    return analysis.map((row) => ({
      raw: row.chord,
      root: row.root,
      quality: row.quality,
      bass: row.bass,
      display: row.chord,
    }));
  }, [analysis]);

  const handlePlay = async () => {
    if (playing) {
      await api.stop();
      setPlaying(false);
      return;
    }
    if (!analysis) {
      await handleAnalyze();
    }
    try {
      await api.play({
        chords: text,
        bpm,
        beats_per_chord: beatsPerChord,
        time_signature: ts,
        style,
        loop: true,
        voicing_style: voicing,
      });
      setPlaying(true);
    } catch (err) {
      console.warn("play failed", err);
    }
  };

  return (
    <div className="grid h-full grid-cols-1 gap-3 lg:grid-cols-[360px_1fr]">
      <Card className="lg:row-span-2">
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Chord changes</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            spellCheck={false}
            className={cn(
              "h-32 w-full resize-none rounded-md border border-input bg-background p-2 font-mono text-xs leading-relaxed",
              "focus:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            )}
            placeholder="Cm7 | F7 | BbMaj7 | ..."
          />

          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Time sig</div>
              <Select value={ts} onValueChange={setTs}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {["4/4", "3/4", "2/4", "6/8", "12/8"].map((t) => (
                    <SelectItem key={t} value={t}>
                      {t}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Style</div>
              <StyleSelector value={style} onChange={(v) => setStyle(v as typeof style)} />
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Voicing</div>
            <VoicingSelector
              value={voicing}
              onChange={async (v) => {
                setVoicing(v);
                if (playing) {
                  try {
                    await api.setVoicing(v);
                  } catch {
                    /* ignore */
                  }
                }
              }}
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Tempo · {bpm} bpm
              </div>
              <Slider
                min={40}
                max={280}
                step={1}
                value={[bpm]}
                onValueChange={(v) => setBpm(v[0])}
                onValueCommit={async (v) => {
                  if (playing) {
                    try {
                      await api.setTempo(v[0]);
                    } catch {
                      /* ignore */
                    }
                  }
                }}
                aria-label="Tempo"
              />
            </div>
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                Beats / chord
              </div>
              <Slider
                min={1}
                max={8}
                step={1}
                value={[beatsPerChord]}
                onValueChange={(v) => setBeatsPerChord(v[0])}
                aria-label="Beats per chord"
              />
              <div className="text-center font-mono text-xs tabular-nums">{beatsPerChord}</div>
            </div>
          </div>

          <Separator />

          <div className="flex flex-wrap gap-2">
            <Button onClick={handleAnalyze} variant="outline" size="sm" disabled={analyzing}>
              {analyzing ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileSearch className="h-4 w-4" />}
              Analyze
            </Button>
            {playing ? (
              <Button onClick={handlePlay} variant="destructive" size="sm">
                <Square className="h-4 w-4" />
                Stop
              </Button>
            ) : (
              <Button onClick={handlePlay} variant="play" size="sm">
                <Play className="h-4 w-4" />
                Loop changes
              </Button>
            )}
          </div>

          {analyzeErr ? (
            <div className="rounded-md bg-destructive/15 px-2 py-1 text-xs text-destructive">
              {analyzeErr}
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card className="flex min-h-0 flex-col">
        <CardHeader className="shrink-0 border-b border-border py-2">
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm">Chart</CardTitle>
            <div className="flex items-baseline gap-3">
              <div>
                <div className="text-[9px] uppercase tracking-wider text-muted-foreground">Chord</div>
                <div className="font-bravura text-xl font-semibold text-amber-300">
                  {currentChord ?? "—"}
                </div>
              </div>
              <div>
                <div className="text-[9px] uppercase tracking-wider text-muted-foreground">Scale</div>
                <div className="text-sm text-primary">
                  {currentScaleRoot && currentScaleName
                    ? `${currentScaleRoot} ${currentScaleName}`
                    : "—"}
                </div>
              </div>
              <Badge variant={playing ? "play" : "outline"}>
                {playing ? "Playing" : "Stopped"}
              </Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent className="min-h-0 flex-1 p-0">
          <ChordChart
            chords={parsedChords}
            scaleMap={analysis ?? undefined}
            currentBar={currentBar}
            barsPerRow={4}
          />
        </CardContent>
      </Card>

      <Card className="flex min-h-0 flex-col lg:row-start-2 lg:col-start-2">
        <CardHeader className="py-2">
          <CardTitle className="text-sm">Scales by chord</CardTitle>
        </CardHeader>
        <CardContent className="overflow-y-auto scrollbar-thin">
          {analysis ? (
            <ul className="divide-y divide-border/60 rounded-md bg-secondary/30">
              {analysis.map((row, idx) => (
                <li key={idx} className="flex items-center justify-between px-2 py-1.5 text-xs">
                  <span className="font-bravura font-medium">{row.chord}</span>
                  <span className="truncate text-primary" title={`${row.scale_root} ${row.scale_name}`}>
                    {row.scale_root} {row.scale_name}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="text-sm text-muted-foreground">Click Analyze to see suggested scales.</div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
