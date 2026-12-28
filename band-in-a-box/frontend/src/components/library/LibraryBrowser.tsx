import { useEffect, useState, useCallback } from "react";
import { Loader2, Trash2, Play, Library as LibraryIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { api, type LibraryEntry } from "@/lib/api";

export function LibraryBrowser() {
  const [entries, setEntries] = useState<LibraryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.listLibrary();
      setEntries(r.entries);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const handleDelete = async (filename: string) => {
    setBusy(filename);
    try {
      await api.deleteRecording(filename);
      setEntries((arr) => arr.filter((e) => e.filename !== filename));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const handleLoad = async (filename: string) => {
    setBusy(filename);
    try {
      const r = await api.loadRecording(filename);
      // For now we just dump a friendly message; full playback wiring
      // happens in Phase 5 when the library writeback round-trips through
      // the master clock.
      console.info("loaded recording", filename, r.packet);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex h-full w-full flex-col p-3">
      <Card className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <CardHeader className="flex flex-row items-center gap-2 py-3">
          <LibraryIcon className="h-5 w-5 text-primary" />
          <div className="flex flex-col gap-0">
            <CardTitle className="text-lg leading-tight">Library</CardTitle>
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Saved recordings
            </span>
          </div>
          <Button variant="outline" size="sm" onClick={refresh} className="ml-auto">
            Refresh
          </Button>
        </CardHeader>
        <CardContent className="min-h-0 flex-1 overflow-y-auto scrollbar-thin">
          {loading ? (
            <div className="flex h-32 items-center justify-center text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
            </div>
          ) : error ? (
            <div className="text-sm text-destructive">{error}</div>
          ) : entries.length === 0 ? (
            <div className="text-sm text-muted-foreground">No saved recordings.</div>
          ) : (
            <ul className="divide-y divide-border/60">
              {entries.map((e) => (
                <li
                  key={e.filename}
                  className="flex items-center gap-2 py-2 first:pt-0 last:pb-0"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">{e.title}</div>
                    <div className="truncate text-xs text-muted-foreground">
                      {e.saved_at}
                      {e.bpm ? ` · ${e.bpm} bpm` : ""}
                      {e.bar_count ? ` · ${e.bar_count} bars` : ""}
                    </div>
                  </div>
                  {e.duration_ms ? (
                    <Badge variant="outline">
                      {(e.duration_ms / 1000).toFixed(1)}s
                    </Badge>
                  ) : null}
                  <Button
                    size="icon"
                    variant="ghost"
                    onClick={() => handleLoad(e.filename)}
                    disabled={busy === e.filename}
                    title="Load recording"
                  >
                    <Play className="h-4 w-4" />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    onClick={() => handleDelete(e.filename)}
                    disabled={busy === e.filename}
                    title="Delete recording"
                  >
                    <Trash2 className="h-4 w-4 text-destructive" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
