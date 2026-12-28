import { useEffect, useMemo } from "react";
import { TopBar } from "@/components/shell/TopBar";
import { SideNav } from "@/components/shell/SideNav";
import { NowPlaying } from "@/components/shell/NowPlaying";
import { StatusBar } from "@/components/shell/StatusBar";
import { PianoKeyboard } from "@/components/viz/PianoKeyboard";
import { ChordReadout } from "@/components/viz/ChordReadout";
import { PlayerView } from "@/components/standards/PlayerView";
import { PracticeMode } from "@/components/practice/PracticeMode";
import { LessonMode } from "@/components/lesson/LessonMode";
import { RepertoireBrowser } from "@/components/repertoire/RepertoireBrowser";
import { LibraryBrowser } from "@/components/library/LibraryBrowser";
import { RecorderPanel } from "@/components/recording/RecorderPanel";
import { SettingsModeStage } from "@/components/settings/SettingsDialog";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useSessionStore } from "@/stores/session";
import { usePlaybackStore } from "@/stores/playback";
import { useMidiStore } from "@/stores/midi";
import { useMidiWs } from "@/hooks/useMidiWs";
import { useWebAudioClick } from "@/hooks/useWebAudioClick";

/**
 * NordLM v0.2 application shell. Three-pane layout (TopBar + SideNav + main).
 *   - TopBar: transport, tempo, click toggle, MIDI indicator
 *   - SideNav: mode switcher
 *   - NowPlaying: current song / chord / bar / beat (sits between TopBar and main)
 *   - Main stage: routes by `mode`
 *   - StatusBar: bottom strip
 */
export default function App() {
  useMidiWs(); // single connection per app lifetime
  const mode = useSessionStore((s) => s.mode);
  const setMode = useSessionStore((s) => s.setMode);
  const clickEnabled = usePlaybackStore((s) => s.clickEnabled);
  const bpm = usePlaybackStore((s) => s.bpm);
  const ts = usePlaybackStore((s) => s.timeSignature);

  const heldMap = useMidiStore((s) => s.held);
  const heldArr = useMemo(() => Array.from(heldMap.keys()), [heldMap]);

  // Sample-accurate Web Audio click.
  const beatsPerBar = parseInt((ts || "4/4").split("/")[0], 10) || 4;
  useWebAudioClick({ enabled: clickEnabled, bpm, beatsPerBar, preset: "click", volume: 0.5 });

  // Keyboard shortcuts.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement | null)?.tagName === "INPUT" ||
          (e.target as HTMLElement | null)?.tagName === "TEXTAREA") return;
      if (e.code === "Space") {
        e.preventDefault();
        document.querySelector<HTMLButtonElement>("[data-global-play]")?.click();
      } else if (e.key === "1") setMode("standards");
      else if (e.key === "2") setMode("practice");
      else if (e.key === "3") setMode("lesson");
      else if (e.key === "4") setMode("repertoire");
      else if (e.key === "5") setMode("library");
      else if (e.key === ",") setMode("settings");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setMode]);

  return (
    <TooltipProvider delayDuration={120}>
      <div className="flex h-screen w-screen flex-col bg-background text-foreground">
        <TopBar />
        <div className="flex min-h-0 flex-1">
          <SideNav />
          <div className="flex min-w-0 flex-1 flex-col">
            <NowPlaying />
            <main className="relative min-h-0 flex-1 overflow-hidden">
              <ModeStage mode={mode} />
            </main>
            <RecorderPanel />
            <KeyboardStrip heldArr={heldArr} />
          </div>
        </div>
        <StatusBar />
      </div>
    </TooltipProvider>
  );
}

function ModeStage({ mode }: { mode: ReturnType<typeof useSessionStore.getState>["mode"] }) {
  if (mode === "standards") return <PlayerView />;
  if (mode === "practice") return <PracticeMode />;
  if (mode === "lesson") return <LessonMode />;
  if (mode === "repertoire") return <RepertoireBrowser />;
  if (mode === "library") return <LibraryBrowser />;
  if (mode === "settings") return <SettingsModeStage />;
  return null;
}

function KeyboardStrip({ heldArr }: { heldArr: number[] }) {
  const heldMap = useMidiStore((s) => s.held);
  const scaleHighlight = useSessionStore((s) => s.scaleHighlight);
  const scaleRoot = useSessionStore((s) => s.scaleRoot);
  const mode = useSessionStore((s) => s.mode);
  const voicingPitches = usePlaybackStore((s) => s.currentVoicingPitches);
  // The amber voicing-outline only makes sense in Standards mode where the
  // backing band is actually playing those pitches; the other tabs use
  // the keyboard for their own purposes (scale practice, lesson targets).
  const showVoicing = mode === "standards";
  return (
    <div className="flex flex-col border-t border-border bg-card/40">
      <div className="px-3 pt-2 pb-1 flex items-center justify-between">
        <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
          Keyboard {heldArr.length > 0 ? `· ${heldArr.length} held` : ""}
          {showVoicing && voicingPitches.length > 0 ? (
            <span className="ml-2 text-amber-300/80">· band voicing</span>
          ) : null}
        </div>
        <ChordReadout compact />
      </div>
      <PianoKeyboard
        heldVelocities={heldMap}
        scaleHighlight={scaleHighlight}
        scaleRoot={scaleRoot ?? null}
        voicingPitches={showVoicing ? voicingPitches : undefined}
        compact
        className="px-2 pb-2"
      />
    </div>
  );
}

