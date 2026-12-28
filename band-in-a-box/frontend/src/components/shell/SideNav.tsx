import {
  BookOpen,
  Dumbbell,
  GraduationCap,
  Library,
  Music2,
  Settings,
  type LucideIcon,
} from "lucide-react";
import { useSessionStore, type AppMode } from "@/stores/session";
import { cn } from "@/lib/utils";

interface SideNavItem {
  id: AppMode;
  label: string;
  icon: LucideIcon;
  shortcut?: string;
}

const ITEMS: SideNavItem[] = [
  { id: "standards", label: "Standards", icon: Music2, shortcut: "1" },
  { id: "practice", label: "Practice", icon: Dumbbell, shortcut: "2" },
  { id: "lesson", label: "Lesson", icon: GraduationCap, shortcut: "3" },
  { id: "repertoire", label: "Repertoire", icon: BookOpen, shortcut: "4" },
  { id: "library", label: "Library", icon: Library, shortcut: "5" },
  { id: "settings", label: "Settings", icon: Settings, shortcut: "," },
];

interface SideNavProps {
  className?: string;
}

export function SideNav({ className }: SideNavProps) {
  const mode = useSessionStore((s) => s.mode);
  const setMode = useSessionStore((s) => s.setMode);

  return (
    <nav
      className={cn(
        "flex h-full w-16 lg:w-56 flex-col border-r border-border bg-card/50 py-3",
        className,
      )}
      aria-label="Main navigation"
    >
      <div className="px-3 lg:px-4 pb-2 mb-2 border-b border-border">
        <div className="flex items-center gap-2">
          <div className="h-8 w-8 rounded-md bg-gradient-to-br from-primary to-target flex items-center justify-center font-bold text-zinc-950">
            N
          </div>
          <div className="hidden lg:block">
            <div className="text-sm font-semibold">NordLM</div>
            <div className="text-[10px] text-muted-foreground tracking-wider uppercase">
              v0.2
            </div>
          </div>
        </div>
      </div>
      <ul className="flex-1 px-2 space-y-1">
        {ITEMS.map((item) => {
          const Icon = item.icon;
          const active = mode === item.id;
          return (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => setMode(item.id)}
                title={item.label}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "w-full flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors",
                  "min-h-[44px]",
                  active
                    ? "bg-secondary text-secondary-foreground"
                    : "text-muted-foreground hover:bg-secondary/70 hover:text-foreground",
                )}
              >
                <Icon className="h-5 w-5 shrink-0" />
                <span className="hidden lg:inline">{item.label}</span>
                {item.shortcut ? (
                  <span className="ml-auto hidden lg:inline text-[10px] text-muted-foreground tabular-nums">
                    {item.shortcut}
                  </span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
