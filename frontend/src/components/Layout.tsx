import { useEffect, useRef } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  AppWindow,
  Bug,
  FileText,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Moon,
  Play,
  Settings as SettingsIcon,
  ShieldAlert,
  Sun,
  Monitor,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useTheme } from "@/lib/theme";
import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/primitives";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, key: "o" },
  { to: "/apps", label: "Apps", icon: AppWindow, key: "a" },
  { to: "/runs", label: "Runs", icon: Play, key: "r" },
  { to: "/findings", label: "Findings", icon: Bug, key: "f" },
  { to: "/test-cases", label: "Test cases", icon: ListChecks, key: "t" },
  { to: "/reports", label: "Reports", icon: FileText, key: "p" },
  { to: "/settings", label: "Settings", icon: SettingsIcon, key: "s" },
];

function useGoShortcuts() {
  const navigate = useNavigate();
  const pending = useRef(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (pending.current) {
        pending.current = false;
        const item = NAV.find((n) => n.key === e.key);
        if (item) navigate(item.to);
        else if (e.key === "n") navigate("/runs/new");
        return;
      }
      if (e.key === "g") {
        pending.current = true;
        setTimeout(() => (pending.current = false), 1200);
      } else if (e.key === "n" && e.shiftKey) {
        navigate("/runs/new");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
}

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const next = theme === "light" ? "dark" : theme === "dark" ? "system" : "light";
  const Icon = theme === "light" ? Sun : theme === "dark" ? Moon : Monitor;
  return (
    <Button variant="ghost" size="icon" aria-label={`Theme: ${theme}. Switch to ${next}`} title={`Theme: ${theme}`} onClick={() => setTheme(next)}>
      <Icon />
    </Button>
  );
}

export function Layout() {
  useGoShortcuts();
  return (
    <div className="flex h-full flex-col">
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-accent px-3 py-2 text-sm text-accent-fg focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Skip to content
      </a>
      <div role="note" className="flex items-center justify-center gap-2 border-b border-amber-500/30 bg-amber-500/10 px-4 py-1.5 text-xs text-amber-800 dark:text-amber-200">
        <ShieldAlert className="size-3.5" />
        <span>
          <strong>Use against staging/test environments with test accounts only.</strong> QA Agent clicks, types and submits forms like a real user.
        </span>
      </div>
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-52 shrink-0 flex-col border-r border-border bg-panel">
          <div className="flex items-center gap-2 px-4 py-3.5">
            <div className="flex size-6 items-center justify-center rounded-md bg-accent text-accent-fg">
              <FlaskConical className="size-3.5" />
            </div>
            <span className="font-semibold tracking-tight">QA Agent</span>
          </div>
          <nav className="flex flex-col gap-0.5 px-2" aria-label="Main">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/"}
                className={({ isActive }) =>
                  cn(
                    "group flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm text-fg-muted hover:bg-muted hover:text-fg",
                    isActive && "bg-muted font-medium text-fg",
                  )
                }
              >
                <n.icon className="size-4" />
                <span className="flex-1">{n.label}</span>
                <span className="hidden group-hover:inline">
                  <Kbd>g {n.key}</Kbd>
                </span>
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto flex items-center justify-between border-t border-border px-3 py-2">
            <Button asChild size="sm">
              <NavLink to="/runs/new">
                <Play /> New run
              </NavLink>
            </Button>
            <ThemeToggle />
          </div>
        </aside>
        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 overflow-y-auto outline-none">
          <div className="mx-auto max-w-[1400px] px-6 py-5">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
