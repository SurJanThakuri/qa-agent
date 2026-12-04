import { cn } from "@/lib/utils";
import type { Severity } from "@/lib/types";

export const SEVERITY_STYLES: Record<Severity, string> = {
  critical: "bg-red-500/15 text-red-700 dark:text-red-300 ring-red-500/30",
  major: "bg-orange-500/15 text-orange-700 dark:text-orange-300 ring-orange-500/30",
  minor: "bg-yellow-500/15 text-yellow-800 dark:text-yellow-200 ring-yellow-500/30",
  trivial: "bg-slate-500/15 text-slate-700 dark:text-slate-300 ring-slate-500/30",
};
export const SEVERITY_DOT: Record<Severity, string> = {
  critical: "bg-red-500",
  major: "bg-orange-500",
  minor: "bg-yellow-500",
  trivial: "bg-slate-400",
};

const base = "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset whitespace-nowrap";

export function SeverityBadge({ severity, className }: { severity: Severity; className?: string }) {
  return (
    <span className={cn(base, SEVERITY_STYLES[severity] ?? SEVERITY_STYLES.trivial, className)} data-severity={severity}>
      <span className={cn("size-1.5 rounded-full", SEVERITY_DOT[severity] ?? "bg-slate-400")} />
      {severity}
    </span>
  );
}

const STATUS: Record<string, string> = {
  queued: "bg-slate-500/15 text-slate-700 dark:text-slate-300 ring-slate-500/30",
  starting: "bg-sky-500/15 text-sky-700 dark:text-sky-300 ring-sky-500/30",
  running: "bg-sky-500/15 text-sky-700 dark:text-sky-300 ring-sky-500/30",
  cancelling: "bg-amber-500/15 text-amber-700 dark:text-amber-300 ring-amber-500/30",
  paused: "bg-amber-500/15 text-amber-700 dark:text-amber-300 ring-amber-500/30",
  awaiting_approval: "bg-violet-500/15 text-violet-700 dark:text-violet-300 ring-violet-500/30",
  completed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 ring-emerald-500/30",
  passed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 ring-emerald-500/30",
  failed: "bg-red-500/15 text-red-700 dark:text-red-300 ring-red-500/30",
  error: "bg-red-500/15 text-red-700 dark:text-red-300 ring-red-500/30",
  blocked: "bg-amber-500/15 text-amber-700 dark:text-amber-300 ring-amber-500/30",
  pending: "bg-slate-500/15 text-slate-600 dark:text-slate-300 ring-slate-500/30",
  cancelled: "bg-slate-500/15 text-slate-600 dark:text-slate-300 ring-slate-500/30",
  new: "bg-sky-500/15 text-sky-700 dark:text-sky-300 ring-sky-500/30",
  confirmed: "bg-orange-500/15 text-orange-700 dark:text-orange-300 ring-orange-500/30",
  dismissed: "bg-slate-500/15 text-slate-600 dark:text-slate-300 ring-slate-500/30",
  fixed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 ring-emerald-500/30",
};

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  const live = status === "running" || status === "starting";
  return (
    <span className={cn(base, STATUS[status] ?? STATUS.queued, className)} data-status={status}>
      {live && <span className="size-1.5 animate-pulse rounded-full bg-sky-500" />}
      {status.replace("_", " ")}
    </span>
  );
}

export function Tag({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center rounded bg-muted px-1.5 py-0.5 text-[11px] text-fg-muted ring-1 ring-inset ring-border", className)}>
      {children}
    </span>
  );
}

export function SeverityCounts({ counts }: { counts?: Partial<Record<Severity, number>> }) {
  const order: Severity[] = ["critical", "major", "minor", "trivial"];
  const any = order.some((s) => (counts?.[s] ?? 0) > 0);
  if (!any) return <span className="text-xs text-fg-muted">none</span>;
  return (
    <span className="inline-flex items-center gap-2">
      {order.map((s) =>
        (counts?.[s] ?? 0) > 0 ? (
          <span key={s} className="inline-flex items-center gap-1 text-xs tabular-nums" title={s}>
            <span className={cn("size-2 rounded-full", SEVERITY_DOT[s])} />
            {counts?.[s]}
          </span>
        ) : null,
      )}
    </span>
  );
}
