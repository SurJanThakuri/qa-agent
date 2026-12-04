import { useEffect, useRef } from "react";
import { AlertTriangle, RotateCcw, XCircle } from "lucide-react";
import type { Step } from "@/lib/types";
import { cn } from "@/lib/utils";

export function StepTimeline({
  steps,
  selected,
  onSelect,
  follow,
}: {
  steps: Step[];
  selected: number | null;
  onSelect: (index: number) => void;
  follow: boolean;
}) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (follow) endRef.current?.scrollIntoView({ block: "nearest" });
  }, [steps.length, follow]);
  if (steps.length === 0)
    return <p className="px-3 py-6 text-center text-xs text-fg-muted">Waiting for the first step…</p>;
  return (
    <ol className="divide-y divide-border" aria-label="Steps" data-testid="step-timeline">
      {steps.map((s) => (
        <li key={s.index}>
          <button
            type="button"
            onClick={() => onSelect(s.index)}
            aria-current={selected === s.index ? "true" : undefined}
            className={cn(
              "flex w-full cursor-pointer gap-2 px-3 py-2 text-left hover:bg-muted/70",
              selected === s.index && "bg-muted",
            )}
            data-testid="step-item"
          >
            <span className="mt-0.5 w-6 shrink-0 text-right font-mono text-[11px] tabular-nums text-fg-muted">{s.index}</span>
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-1 text-[13px]">
                {s.is_reset && <RotateCcw className="size-3 text-fg-muted" />}
                {!s.ok && <XCircle className="size-3 shrink-0 text-red-500" />}
                <span className={cn("truncate", !s.ok && "text-fg-muted")}>{s.description || "—"}</span>
              </span>
              {s.reasoning && <span className="line-clamp-2 block text-xs text-fg-muted">{s.reasoning}</span>}
              {s.error && <span className="block truncate text-xs text-red-600 dark:text-red-400">{s.error}</span>}
              {s.oracle_hits?.length > 0 && (
                <span className="mt-0.5 flex flex-col gap-0.5">
                  {s.oracle_hits.slice(0, 3).map((h, i) => (
                    <span key={i} className="flex items-center gap-1 truncate text-[11px] text-orange-700 dark:text-orange-300">
                      <AlertTriangle className="size-3 shrink-0" />
                      <span className="truncate">{h}</span>
                    </span>
                  ))}
                </span>
              )}
              <span className="mt-0.5 flex gap-2 text-[10px] text-fg-muted">
                {s.screen_name && <span className="truncate">{s.screen_name}</span>}
                {s.phase !== "explore" && <span>{s.phase}</span>}
                {s.checklist_item ? <span>item {s.checklist_item}</span> : null}
              </span>
            </span>
          </button>
        </li>
      ))}
      <div ref={endRef} />
    </ol>
  );
}
