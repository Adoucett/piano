import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api, type AppConfig, type MidiPorts } from "@/lib/api";
import { useSessionStore } from "@/stores/session";

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (b: boolean) => void;
}

const NONE_VALUE = "__none__";

export function SettingsDialog({ open, onOpenChange }: SettingsDialogProps) {
  const [cfg, setCfg] = useState<AppConfig | null>(null);
  const [ports, setPorts] = useState<MidiPorts>({ inputs: [], outputs: [] });
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    Promise.all([api.getConfig(), api.midiPorts().catch(() => ({ inputs: [], outputs: [] }))])
      .then(([c, p]) => {
        if (cancelled) return;
        setCfg(c);
        setPorts(p);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  const handleSave = async () => {
    if (!cfg) return;
    setSaving(true);
    setError(null);
    try {
      const next = await api.putConfig(cfg);
      setCfg(next);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const update = <K extends keyof AppConfig>(key: K, value: AppConfig[K]) => {
    setCfg((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Settings</DialogTitle>
          <DialogDescription>MIDI ports, transpose, and the LLM prompt preamble.</DialogDescription>
        </DialogHeader>

        {loading || !cfg ? (
          <div className="flex h-24 items-center justify-center">
            <Loader2 className="h-4 w-4 animate-spin" />
          </div>
        ) : (
          <div className="space-y-3 py-2">
            <Field label="MIDI input">
              <Select
                value={cfg.midi_in_port ?? NONE_VALUE}
                onValueChange={(v) => update("midi_in_port", v === NONE_VALUE ? null : v)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="No input" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VALUE}>(none)</SelectItem>
                  {ports.inputs.map((p) => (
                    <SelectItem key={p} value={p}>
                      {p}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            <Field label="MIDI output">
              <Select
                value={cfg.midi_out_port ?? NONE_VALUE}
                onValueChange={(v) => update("midi_out_port", v === NONE_VALUE ? null : v)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="No output" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VALUE}>(none)</SelectItem>
                  {ports.outputs.map((p) => (
                    <SelectItem key={p} value={p}>
                      {p}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            <Field label={`Transpose · ${cfg.transpose_semitones} semitones`}>
              <Slider
                min={-12}
                max={12}
                step={1}
                value={[cfg.transpose_semitones]}
                onValueChange={(v) => update("transpose_semitones", v[0])}
              />
            </Field>

            <Field label="Soundfont path">
              <Input
                value={cfg.soundfont_path ?? ""}
                onChange={(e) => update("soundfont_path", e.target.value || null)}
                placeholder="(auto)"
              />
            </Field>

            <Field label="Prompt preamble">
              <textarea
                value={cfg.prompt_preamble}
                onChange={(e) => update("prompt_preamble", e.target.value)}
                className="h-28 w-full resize-y rounded-md border border-input bg-background p-2 font-mono text-xs leading-relaxed focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                placeholder="Enter custom system prompt for the LLM workflow…"
              />
            </Field>

            {error ? (
              <div className="rounded-md bg-destructive/15 px-2 py-1 text-xs text-destructive">{error}</div>
            ) : null}
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleSave} disabled={saving || !cfg}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      {children}
    </label>
  );
}

/** Trigger card used by the Settings mode in the SideNav. */
export function SettingsModeStage() {
  const setMode = useSessionStore((s) => s.setMode);
  const [open, setOpen] = useState(true);
  return (
    <div className="grid h-full place-items-center p-6">
      <SettingsDialog
        open={open}
        onOpenChange={(b) => {
          setOpen(b);
          if (!b) setMode("standards");
        }}
      />
    </div>
  );
}
