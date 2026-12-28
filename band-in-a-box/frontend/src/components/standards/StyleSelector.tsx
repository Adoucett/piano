import { useEffect, useState } from "react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";

const FALLBACK_STYLES = ["swing", "bossa", "latin", "funk", "ballad", "uptempo", "waltz"] as const;

export interface StyleSelectorProps {
  /** Currently-active style name. */
  value: string;
  /** Called with the new style name; should POST /api/playback/style {style}. */
  onChange: (style: string) => void;
  /** Disable while not playing. */
  disabled?: boolean;
  className?: string;
}

/** Backing-band style picker. Fetches the available styles from
 *  GET /api/playback/status (so the backend can extend without redeploying
 *  the frontend) and falls back to a hard-coded list. */
export function StyleSelector({ value, onChange, disabled, className }: StyleSelectorProps) {
  const [styles, setStyles] = useState<string[]>(FALLBACK_STYLES.slice());

  useEffect(() => {
    let cancelled = false;
    api
      .playbackStatus()
      .then((s) => {
        if (cancelled) return;
        if (s.available_styles && s.available_styles.length > 0) {
          setStyles(s.available_styles);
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
        {styles.map((s) => (
          <SelectItem key={s} value={s} className="capitalize">
            {s}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
