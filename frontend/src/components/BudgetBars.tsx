import { Progress } from "@/components/ui/primitives";
import type { Budget } from "@/lib/types";
import { pct, usd } from "@/lib/utils";

function tone(p: number): "accent" | "warn" | "danger" {
  return p >= 95 ? "danger" : p >= 75 ? "warn" : "accent";
}

export function BudgetBars({ budget }: { budget: Partial<Budget> }) {
  const rows = [
    {
      key: "steps",
      label: "Steps",
      value: `${budget.steps ?? 0} / ${budget.max_steps ?? "—"}`,
      p: pct(budget.steps ?? 0, budget.max_steps ?? 0),
    },
    {
      key: "time",
      label: "Time",
      value: `${(budget.minutes ?? 0).toFixed(1)} / ${budget.max_minutes ?? "—"} min`,
      p: pct(budget.minutes ?? 0, budget.max_minutes ?? 0),
    },
    {
      key: "cost",
      label: "Cost",
      value: `${usd(budget.cost_usd)} / ${usd(budget.max_cost_usd)}`,
      p: pct(budget.cost_usd ?? 0, budget.max_cost_usd ?? 0),
    },
  ];
  return (
    <div className="space-y-2.5" data-testid="budget-bars">
      {rows.map((r) => (
        <div key={r.key}>
          <div className="mb-1 flex justify-between text-xs">
            <span className="text-fg-muted">{r.label}</span>
            <span className="tabular-nums" data-testid={`budget-${r.key}`}>
              {r.value}
            </span>
          </div>
          <Progress value={r.p} tone={tone(r.p)} label={`${r.label} budget used`} />
        </div>
      ))}
      <div className="flex justify-between pt-1 text-xs">
        <span className="text-fg-muted">Screens discovered</span>
        <span className="tabular-nums" data-testid="budget-screens">
          {budget.screens ?? 0}
          {budget.screens_total ? <span className="text-fg-muted"> ({budget.screens_total} known)</span> : null}
        </span>
      </div>
    </div>
  );
}
