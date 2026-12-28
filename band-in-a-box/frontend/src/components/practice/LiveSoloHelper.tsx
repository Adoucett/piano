import { useEffect, useMemo, useRef, useState } from "react";
import { Lock, LockOpen, Mic, MicOff, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { useMidiStore } from "@/stores/midi";
import { useSessionStore } from "@/stores/session";
import { api } from "@/lib/api";
import { rootToPc, scalePitchClasses } from "@/lib/scales";
import { filterByJudge } from "./HandModeToggle";

interface LiveSoloHelperProps {
  /** Called when the user hits "Send to chord changes". */
  onPipeProgression?: (text: string) => void;
}

/** Live solo helper: detects the chord from the held LH (or both hands,
 *  depending on judgeMode), looks up a recommended scale, and tints the
 *  global keyboard. "Lock" keeps the scale after release. */
export function LiveSoloHelper({ onPipeProgression }: LiveSoloHelperProps) {
  const [enabled, setEnabled] = useState(true);
  const [recording, setRecording] = useState(false);
  const [recorded, setRecorded] = useState<string[]>([]);
  const [chord, setChord] = useState<string | null>(null);
  const [scale, setScale] = useState<{ root: string; name: string; alt: string[] } | null>(null);

  const heldMap = useMidiStore((s) => s.held);
  const judgeMode = useSessionStore((s) => s.judgeMode);
  const setScaleHighlight = useSessionStore((s) => s.setScaleHighlight);
  const setScaleRoot = useSessionStore((s) => s.setScaleRoot);
  const soloLock = useSessionStore((s) => s.soloLock);
  const setSoloLock = useSessionStore((s) => s.setSoloLock);

  const heldKey = useMemo(() => {
    const lh = filterByJudge(Array.from(heldMap.keys()), judgeMode === "rh" ? "rh" : "lh");
    return lh.sort((a, b) => a - b).join(",");
  }, [heldMap, judgeMode]);

  const lastChordKey = useRef<string>("");

  // Debounced chord detect + scale fetch.
  useEffect(() => {
    if (!enabled) return;
    const pitches = heldKey ? heldKey.split(",").map((n) => parseInt(n, 10)) : [];
    if (pitches.length === 0) {
      if (!soloLock) {
        setChord(null);
      }
      return;
    }
    let cancelled = false;
    const t = setTimeout(async () => {
      try {
        const r = await api.chordDetect(pitches);
        if (cancelled || !r.symbol) return;
        if (r.symbol === lastChordKey.current) return;
        lastChordKey.current = r.symbol;
        setChord(r.symbol);
        if (recording) setRecorded((prev) => [...prev, r.symbol]);

        const s = await api.scaleForChord(r.symbol);
        if (cancelled) return;
        setScale({ root: s.root, name: s.scale, alt: s.alternatives });
        const pcs = scalePitchClasses(s.root, s.scale);
        if (pcs.length) {
          setScaleHighlight(pcs);
          const r2 = rootToPc(s.root);
          if (r2 !== null) setScaleRoot(r2);
        }
      } catch {
        /* ignore */
      }
    }, 10);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [heldKey, enabled, recording, soloLock, setScaleHighlight, setScaleRoot]);

  // Reset highlight when disabled.
  useEffect(() => {
    if (!enabled && !soloLock) {
      setScaleHighlight([]);
    }
  }, [enabled, soloLock, setScaleHighlight]);

  const handlePipe = () => {
    if (!recorded.length) return;
    const text = recorded.join(" | ");
    onPipeProgression?.(text);
    setRecorded([]);
    setRecording(false);
  };

  return (
    <Card className="h-full">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center justify-between text-base">
          Live solo helper
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">{enabled ? "On" : "Off"}</span>
            <Switch checked={enabled} onCheckedChange={setEnabled} />
          </div>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-muted-foreground">
          Holds in {judgeMode === "rh" ? "the right hand" : "the left hand"} are detected as a
          chord; the suggested scale tints the keyboard. Lock keeps it after release.
        </p>

        <div className="grid grid-cols-2 gap-3 rounded-md bg-secondary/30 p-3">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Chord</div>
            <div className="mt-1 font-bravura text-3xl font-semibold text-amber-300">
              {chord ?? "—"}
            </div>
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Scale</div>
            <div className="mt-1 text-lg text-primary">
              {scale ? `${scale.root} ${scale.name}` : "—"}
            </div>
            {scale && scale.alt.length ? (
              <div className="text-[10px] text-muted-foreground">
                Alt: {scale.alt.slice(0, 3).join(" · ")}
              </div>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={soloLock ? "default" : "outline"}
            size="sm"
            onClick={() => setSoloLock(!soloLock)}
            title="Persist the scale after release"
          >
            {soloLock ? <Lock className="h-4 w-4" /> : <LockOpen className="h-4 w-4" />}
            {soloLock ? "Locked" : "Lock"}
          </Button>
          <Button
            variant={recording ? "destructive" : "outline"}
            size="sm"
            onClick={() => setRecording((r) => !r)}
          >
            {recording ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            {recording ? "Stop recording" : "Record changes"}
          </Button>
          {recorded.length ? (
            <Button variant="play" size="sm" onClick={handlePipe} title="Send to Chord changes tab">
              <Send className="h-4 w-4" />
              Pipe ({recorded.length})
            </Button>
          ) : null}
        </div>

        {recorded.length ? (
          <div className="rounded-md bg-secondary/30 p-2 font-mono text-xs">
            {recorded.map((c, idx) => (
              <Badge key={idx} variant="outline" className="mr-1 font-bravura text-xs">
                {c}
              </Badge>
            ))}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
