import { useEffect, useState } from "react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";

const FALLBACK_VOICINGS = [
  "rootless_a",
  "rootless_b",
  "drop_2",
  "quartal",
  "shell_2",
  "powell",
] as const;

const VOICING_LABELS: Record<string, string> = {
  rootless_a: "Rootless A · 3-5-7-9 (Bill Evans LH)",
  rootless_b: "Rootless B · the inversion of A",
  drop_2: "Drop 2 · close voicing, lush",
  quartal: "Quartal · stacked 4ths (McCoy)",
  shell_2: "Shell · just 3 + 7 (Powell LH)",
  powell: "Powell · LH octaves + shell",
};

export interface VoicingSelectorProps {
  value: string;
  onChange: (voicing: string) => void;
  disabled?: boolean;
  className?: string;
}

/** Voicing-style picker. Loads the available voicings from
 *  GET /api/playback/status; falls back to a hard-coded list. */
export function VoicingSelector({
  value,
  onChange,
  disabled,
  className,
}: VoicingSelectorProps) {
  const [voicings, setVoicings] = useState<string[]>(FALLBACK_VOICINGS.slice());

  useEffect(() => {
    let cancelled = false;
    api
      .playbackStatus()
      .then((s) => {
        if (cancelled) return;
        if (s.available_voicings && s.available_voicings.length > 0) {
          setVoicings(s.available_voicings);
        }
      })
      .catch(() => {
        /* keep fallback */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Select value={value} onValueChange={onChange} disabled={disabled}>
      <SelectTrigger className={className}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {voicings.map((v) => (
          <SelectItem key={v} value={v}>
            {VOICING_LABELS[v] ?? v}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
