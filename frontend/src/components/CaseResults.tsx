import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { artifactUrl } from "@/lib/api";
import type { CaseResult } from "@/lib/types";
import { StatusBadge } from "@/components/badges";

export function CaseResults({ runId, cases }: { runId: string; cases: CaseResult[] }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const counts = cases.reduce<Record<string, number>>((acc, c) => ((acc[c.status] = (acc[c.status] ?? 0) + 1), acc), {});
  return (
    <div className="space-y-3" data-testid="case-results">
      <div className="flex gap-3 text-sm">
        {["passed", "failed", "blocked", "error"].map((s) => (
          <span key={s} className="flex items-center gap-1.5">
            <StatusBadge status={s} /> <span className="tabular-nums">{counts[s] ?? 0}</span>
          </span>
        ))}
      </div>
      <div className="overflow-hidden rounded-md border border-border">
        {cases.map((c) => {
          const isOpen = open[c.case_id] ?? (c.status !== "passed" || cases.length <= 3);
          return (
            <div key={c.case_id} className="border-b border-border last:border-0">
              <button
                className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left hover:bg-muted/60"
                onClick={() => setOpen((o) => ({ ...o, [c.case_id]: !isOpen }))}
                aria-expanded={isOpen}
              >
                {isOpen ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                <span className="font-mono text-xs text-fg-muted">{c.case_id}</span>
                <span className="flex-1 truncate text-sm font-medium">{c.title}</span>
                {c.explore_steps > 0 && <span className="text-xs text-fg-muted">+{c.explore_steps} explore steps</span>}
                <span className="text-xs tabular-nums text-fg-muted">{c.duration_s.toFixed(1)}s</span>
                <StatusBadge status={c.status} />
              </button>
              {isOpen && (
                <table className="w-full text-sm">
                  <tbody>
                    {c.items.map((it) => (
                      <tr key={it.index} className="border-t border-border align-top" data-testid="case-item">
                        <td className="w-8 px-3 py-2 font-mono text-xs text-fg-muted">{it.index}</td>
                        <td className="w-16 py-2 text-xs text-fg-muted">{it.kind === "step" ? "Step" : "Expect"}</td>
                        <td className="py-2 pr-3">
                          <p>{it.text}</p>
                          {it.evidence && <p className="mt-0.5 text-xs text-fg-muted">{it.evidence}</p>}
                        </td>
                        <td className="w-24 py-2">
                          <StatusBadge status={it.status} />
                        </td>
                        <td className="w-32 py-2 pr-3">
                          {it.screenshot && (
                            <a href={artifactUrl(runId, it.screenshot)} target="_blank" rel="noreferrer">
                              <img
                                src={artifactUrl(runId, it.screenshot)}
                                alt={`Evidence for item ${it.index}`}
                                className="h-16 w-28 rounded border border-border object-cover object-top"
                                loading="lazy"
                              />
                            </a>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {isOpen && c.error && <p className="border-t border-border px-3 py-2 text-xs text-red-600">{c.error}</p>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
