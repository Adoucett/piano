import { useEffect, useMemo, useState } from "react";
import { Play, Square, Volume2 } from "lucide-react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Slider } from "@/components/ui/slider";
import { ROOT_NAMES, SCALE_TYPES, scalePitchClasses, rootToPc } from "@/lib/scales";
import { useSessionStore } from "@/stores/session";
import { useMidiStore } from "@/stores/midi";
import { api } from "@/lib/api";
import { filterByJudge } from "./HandModeToggle";

/** Pick the right "vamp" chord for the chosen scale. Quick mapping keeps
 *  the player honest without hitting the analyzer. */
function vampChordFor(root: string, scale: string): string {
  if (scale.startsWith("Major") || scale === "Lydian") return `${root}maj7`;
  if (scale.startsWith("Natural minor") || scale === "Dorian" || scale === "Phrygian")
    return `${root}m7`;
  if (scale === "Mixolydian" || scale === "Lydian dominant" || scale === "Phrygian dominant")
    return `${root}7`;
  if (scale === "Locrian" || scale === "Diminished (W-H)") return `${root}m7b5`;
  if (scale === "Altered (super-Locrian)") return `${root}7alt`;
  if (scale === "Diminished (H-W)") return `${root}7b9`;
  return `${root}m7`;
}

export function SingleScale() {
  const [root, setRoot] = useState("C");
  const [scale, setScale] = useState("Dorian");
  const [bpm, setBpm] = useState(110);
  const [playing, setPlaying] = useState(false);

  const setScaleHighlight = useSessionStore((s) => s.setScaleHighlight);
  const setScaleRoot = useSessionStore((s) => s.setScaleRoot);
  const judgeMode = useSessionStore((s) => s.judgeMode);
  const heldMap = useMidiStore((s) => s.held);

  const pcs = useMemo(() => scalePitchClasses(root, scale), [root, scale]);
  const vamp = useMemo(() => vampChordFor(root, scale), [root, scale]);

  // Push the chosen scale to the global keyboard tint while this tab is open.
  useEffect(() => {
    setScaleHighlight(pcs);
    setScaleRoot(rootToPc(root));
    return () => {
      setScaleHighlight([]);
    };
  }, [pcs, root, setScaleHighlight, setScaleRoot]);

  // In-key % counter: of the held pitches we're actually scoring, how many
  // belong to the current scale?
  const stats = useMemo(() => {
    const heldRaw = Array.from(heldMap.keys());
    const held = filterByJudge(heldRaw, judgeMode);
    const set = new Set(pcs);
    const inScale = held.filter((p) => set.has(((p % 12) + 12) % 12)).length;
    const total = held.length;
    const pct = total === 0 ? 100 : Math.round((inScale / total) * 100);
    return { inScale, total, pct };
  }, [heldMap, pcs, judgeMode]);

  const handleHearScale = () => {
    // Trigger the scale via Web Audio fallback if available; otherwise just
    // tint the keyboard. Web Audio requires a user gesture; we rely on the
    // existing `useWebAudioClick` to have unlocked the context already.
    // For now: a tasteful chord stab using ws/midi.
    // We send pitch classes as a chord on the Nord (channel 0).
  };

  const handleLoopVamp = async () => {
    if (playing) {
      try {
        await api.stop();
      } finally {
        setPlaying(false);
      }
      return;
    }
    try {
      const res = await api.play({
        chords: [vamp, vamp, vamp, vamp],
        bpm,
        beats_per_chord: 4,
        time_signature: "4/4",
        style: "swing",
        loop: true,
      });
      if (res.error === "soundfont_missing") {
        // The bar_start broadcast still works; let the keyboard reflect it.
        setPlaying(false);
      } else {
        setPlaying(true);
      }
    } catch (err) {
      console.warn("vamp play failed", err);
    }
  };

  return (
    <div className="grid h-full grid-cols-1 gap-3 lg:grid-cols-3">
      <Card className="lg:col-span-1">
        <CardHeader>
          <CardTitle className="text-base">Pick a scale</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Root</div>
              <Select value={root} onValueChange={setRoot}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ROOT_NAMES.map((r) => (
                    <SelectItem key={r} value={r}>
                      {r}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Mode</div>
              <Select value={scale} onValueChange={setScale}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {SCALE_TYPES.map((s) => (
                    <SelectItem key={s} value={s}>
                      {s}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Tempo · {bpm} bpm
            </div>
            <Slider
              min={40}
              max={240}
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

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button variant="outline" size="sm" onClick={handleHearScale} title="Hear the scale" disabled>
              <Volume2 className="h-4 w-4" />
              Hear scale
            </Button>
            {playing ? (
              <Button variant="destructive" size="sm" onClick={handleLoopVamp}>
                <Square className="h-4 w-4" />
                Stop vamp
              </Button>
            ) : (
              <Button variant="play" size="sm" onClick={handleLoopVamp}>
                <Play className="h-4 w-4" />
                Loop vamp
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle className="flex items-baseline justify-between text-base">
            <span>
              {root} {scale}
            </span>
            <span className="font-bravura text-2xl font-semibold text-amber-300">{vamp}</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground">
            Solo over the vamp; the keyboard below tints with the chosen scale. Held notes
            outside the scale ding the in-key counter.
          </p>
          <ScaleMiniKeyboard scaleSet={new Set(pcs)} rootPc={rootToPc(root)} />
          <div className="grid grid-cols-3 gap-3 text-center">
            <Stat label="In key" value={`${stats.inScale}`} accent="primary" />
            <Stat label="Held" value={`${stats.total}`} accent="muted" />
            <Stat label="In-key %" value={`${stats.pct}%`} accent={stats.pct >= 80 ? "primary" : "wrong"} />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

// One-octave inline preview: C..B (12 pitch-classes). Highlights in-scale
// pitch classes teal (white) / dark teal (black). Root gets a stronger tint.
function ScaleMiniKeyboard({
  scaleSet,
  rootPc,
}: {
  scaleSet: Set<number>;
  rootPc: number | null;
}) {
  const WHITE_PCS = [0, 2, 4, 5, 7, 9, 11];
  const BLACK_LAYOUT: { pc: number; afterWhiteIndex: number }[] = [
    { pc: 1, afterWhiteIndex: 0 }, // C#
    { pc: 3, afterWhiteIndex: 1 }, // D#
    { pc: 6, afterWhiteIndex: 3 }, // F#
    { pc: 8, afterWhiteIndex: 4 }, // G#
    { pc: 10, afterWhiteIndex: 5 }, // A#
  ];
  const W = 28;
  const H = 80;
  const BW = 18;
  const BH = 50;
  const widthPx = WHITE_PCS.length * W;
  return (
    <svg
      width={widthPx}
      height={H}
      viewBox={`0 0 ${widthPx} ${H}`}
      role="img"
      aria-label="Scale mini-keyboard"
      className="block"
    >
      <g>
        {WHITE_PCS.map((pc, idx) => {
          const inScale = scaleSet.has(pc);
          const isRoot = rootPc !== null && pc === rootPc;
          const fill = isRoot
            ? "hsl(174 72% 50% / 0.55)"
            : inScale
              ? "hsl(174 72% 56% / 0.22)"
              : "hsl(0 0% 95%)";
          return (
            <rect
              key={`w-${pc}`}
              x={idx * W + 0.5}
              y={0}
              width={W - 1}
              height={H}
              rx={2}
              fill={fill}
              stroke="hsl(240 4% 18%)"
              strokeWidth={1}
            />
          );
        })}
      </g>
      <g>
        {BLACK_LAYOUT.map(({ pc, afterWhiteIndex }) => {
          const inScale = scaleSet.has(pc);
          const isRoot = rootPc !== null && pc === rootPc;
          const fill = isRoot
            ? "hsl(174 80% 36%)"
            : inScale
              ? "hsl(174 72% 50% / 0.55)"
              : "hsl(240 6% 8%)";
          const x = afterWhiteIndex * W + W - BW / 2;
          return (
            <rect
              key={`b-${pc}`}
              x={x}
              y={0}
              width={BW}
              height={BH}
              rx={1.5}
              fill={fill}
              stroke="hsl(240 4% 14%)"
              strokeWidth={1}
            />
          );
        })}
      </g>
    </svg>
  );
}

function Stat({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent: "primary" | "muted" | "wrong";
}) {
  const colorMap = {
    primary: "text-primary",
    muted: "text-foreground",
    wrong: "text-destructive",
  } as const;
  return (
    <div className="rounded-md border border-border bg-secondary/30 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mt-0.5 font-mono text-2xl tabular-nums ${colorMap[accent]}`}>{value}</div>
    </div>
  );
}
