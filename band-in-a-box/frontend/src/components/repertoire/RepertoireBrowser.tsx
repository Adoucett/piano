import { useEffect, useMemo, useState } from "react";
import { Search, Loader2, GraduationCap } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ScoreView } from "@/components/score/ScoreView";
import { useRepertoire } from "@/hooks/useApi";
import { useSessionStore } from "@/stores/session";
import { useLessonStore } from "@/stores/lesson";
import { api } from "@/lib/api";

export function RepertoireBrowser() {
  const { data: pieces, loading, error } = useRepertoire();
  const [search, setSearch] = useState("");
  const [composer, setComposer] = useState("all");
  const [setName, setSetName] = useState("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [bars, setBars] = useState("1-4");
  const [kern, setKern] = useState<string | null>(null);
  const [kernLoading, setKernLoading] = useState(false);
  const [kernError, setKernError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const setMode = useSessionStore((s) => s.setMode);
  const lesson = useLessonStore();

  const composers = useMemo(() => {
    if (!pieces) return ["all"];
    return ["all", ...Array.from(new Set(pieces.map((p) => p.composer))).sort()];
  }, [pieces]);

  const setNames = useMemo(() => {
    if (!pieces) return ["all"];
    const filtered = composer === "all" ? pieces : pieces.filter((p) => p.composer === composer);
    return ["all", ...Array.from(new Set(filtered.map((p) => p.set_name).filter(Boolean) as string[])).sort()];
  }, [pieces, composer]);

  useEffect(() => {
    setSetName("all");
  }, [composer]);

  const filtered = useMemo(() => {
    if (!pieces) return [];
    const q = search.trim().toLowerCase();
    return pieces.filter((p) => {
      if (composer !== "all" && p.composer !== composer) return false;
      if (setName !== "all" && p.set_name !== setName) return false;
      if (!q) return true;
      return (
        p.title.toLowerCase().includes(q) ||
        (p.catalog ?? "").toLowerCase().includes(q) ||
        (p.key ?? "").toLowerCase().includes(q)
      );
    });
  }, [pieces, search, composer, setName]);

  const handleSelect = async (id: string) => {
    setSelected(id);
    setKern(null);
    setKernError(null);
    setKernLoading(true);
    try {
      const text = await api.getRepertoireKern(id);
      setKern(text);
    } catch (err) {
      setKernError(err instanceof Error ? err.message : String(err));
    } finally {
      setKernLoading(false);
    }
  };

  const handleStartLesson = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const packet = await api.getRepertoire(selected, bars);
      const r = await api.loadLesson(packet.packet);
      const piece = packet.piece;
      if (kern) lesson.setKern(kern, piece.title);
      lesson.apply({ ...r, meta: r.meta ?? null });
      setMode("lesson");
    } catch (err) {
      setKernError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid h-full grid-cols-1 gap-3 p-3 lg:grid-cols-[360px_1fr]">
      <Card className="flex min-h-0 flex-col overflow-hidden">
        <CardHeader className="space-y-2 pb-2">
          <CardTitle className="text-base">Repertoire</CardTitle>
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search title, catalog, key…"
                className="pl-9"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Select value={composer} onValueChange={setComposer}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {composers.map((c) => (
                  <SelectItem key={c} value={c}>
                    {c === "all" ? "All composers" : c}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={setName} onValueChange={setSetName}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {setNames.map((s) => (
                  <SelectItem key={s} value={s}>
                    {s === "all" ? "All sets" : s}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <Separator />
        <CardContent className="min-h-0 flex-1 overflow-y-auto scrollbar-thin p-2">
          {loading ? (
            <div className="flex h-32 items-center justify-center text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
            </div>
          ) : error ? (
            <div className="p-4 text-sm text-destructive">{error.message}</div>
          ) : filtered.length === 0 ? (
            <div className="p-4 text-sm text-muted-foreground">No matches.</div>
          ) : (
            <div className="flex flex-col gap-1.5">
              {filtered.map((p) => {
                const isSelected = selected === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => handleSelect(p.id)}
                    className={
                      "group flex gap-2 rounded-md border p-2 text-left transition-colors " +
                      (isSelected
                        ? "border-primary/60 bg-primary/15 text-foreground"
                        : "border-border bg-card/40 hover:border-primary/40 hover:bg-secondary/40")
                    }
                  >
                    <div className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-secondary/50">
                      <GraduationCap className="h-4 w-4 text-muted-foreground group-hover:text-primary" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{p.title}</div>
                      <div className="truncate text-[11px] text-muted-foreground">
                        {p.composer}
                      </div>
                      <div className="mt-1 flex items-center gap-1.5 text-[10px] text-muted-foreground">
                        {p.catalog ? <span className="font-mono">{p.catalog}</span> : null}
                        {p.key ? (
                          <Badge variant="outline" className="px-1 py-0 font-mono text-[9px]">
                            {p.key}
                          </Badge>
                        ) : null}
                        {p.set_name ? (
                          <span className="truncate">· {p.set_name}</span>
                        ) : null}
                      </div>
                    </div>
                    {p.cached ? (
                      <Badge variant="outline" className="shrink-0 self-start text-[9px]">
                        cached
                      </Badge>
                      ) : null}
                  </button>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="flex min-h-0 flex-col overflow-hidden">
        <CardHeader className="flex flex-row items-center gap-2 space-y-0 py-2">
          <CardTitle className="text-sm">Preview</CardTitle>
          <div className="ml-auto flex items-center gap-2">
            <Input
              value={bars}
              onChange={(e) => setBars(e.target.value)}
              className="w-20 font-mono"
              placeholder="1-4"
              aria-label="Bar range"
            />
            <Button
              variant="play"
              onClick={handleStartLesson}
              disabled={!selected || busy}
              size="sm"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <GraduationCap className="h-4 w-4" />
              )}
              Start lesson
            </Button>
          </div>
        </CardHeader>
        <CardContent className="min-h-0 flex-1 p-2">
          {selected ? (
            kernError ? (
              <div className="text-sm text-destructive">{kernError}</div>
            ) : kernLoading || !kern ? (
              <div className="flex h-32 items-center justify-center text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
              </div>
            ) : (
              <ScoreView source={{ kern, title: selected }} className="h-full" />
            )
          ) : (
            <div className="grid h-full place-items-center text-sm text-muted-foreground">
              Pick a piece to preview the score.
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
