import { Link } from "react-router-dom";
import { Bot, Play, KeyRound } from "lucide-react";
import { useOverview } from "@/lib/queries";
import { Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { RunsTable } from "@/components/RunsTable";
import { SEVERITY_DOT } from "@/components/badges";
import { SEVERITIES } from "@/lib/types";
import { cn } from "@/lib/utils";

function Stat({ label, value, to }: { label: string; value: React.ReactNode; to?: string }) {
  const body = (
    <Card className="px-4 py-3 transition-colors hover:bg-muted/40">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
    </Card>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

function PassRateTrend({ data }: { data: { date: string; passed: number; total: number; pass_rate: number | null }[] }) {
  if (!data.length)
    return <p className="py-8 text-center text-xs text-fg-muted">Run scripted test cases to see a pass-rate trend.</p>;
  return (
    <div className="flex h-40 items-end gap-2" role="img" aria-label="Pass rate per day">
      {data.map((d) => {
        const rate = d.pass_rate ?? 0;
        return (
          <div key={d.date} className="flex flex-1 flex-col items-center gap-1" title={`${d.date}: ${d.passed}/${d.total} passed`}>
            <span className="text-[10px] tabular-nums text-fg-muted">{Math.round(rate * 100)}%</span>
            <div className="flex h-28 w-full max-w-10 items-end rounded bg-muted">
              <div
                className={cn("w-full rounded", rate >= 0.9 ? "bg-emerald-500" : rate >= 0.6 ? "bg-amber-500" : "bg-red-500")}
                style={{ height: `${Math.max(4, rate * 100)}%` }}
              />
            </div>
            <span className="text-[10px] text-fg-muted">{d.date.slice(5)}</span>
          </div>
        );
      })}
    </div>
  );
}

export function OverviewPage() {
  const q = useOverview();
  const d = q.data;
  return (
    <div>
      <PageHeader
        title="Overview"
        description="Recent runs, open bugs and test health."
        actions={
          <Button asChild>
            <Link to="/runs/new">
              <Play /> New run
            </Link>
          </Button>
        }
      />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {d && !d.settings.api_key_present && !d.settings.openrouter_key_present && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-border bg-panel px-3 py-2 text-xs text-fg-muted">
          <KeyRound className="size-3.5" />
          No AI API key configured — runs use the offline heuristic explorer (deterministic oracles only). Add an Anthropic or OpenRouter key to let the agent think.
          <Link to="/settings" className="ml-auto text-accent hover:underline">
            Settings
          </Link>
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {d ? (
          <>
            <Stat label="Apps" value={d.totals.apps} to="/apps" />
            <Stat label="Runs" value={d.totals.runs} to="/runs" />
            <Stat label="Active runs" value={d.totals.active_runs} to="/runs" />
            <Stat label="Open findings" value={d.totals.open_findings} to="/findings" />
          </>
        ) : (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[74px]" />)
        )}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Recent runs</CardTitle>
            <Link to="/runs" className="text-xs text-accent hover:underline">
              All runs
            </Link>
          </CardHeader>
          <CardContent className="p-0">
            {!d ? (
              <div className="p-4">
                <LoadingRows />
              </div>
            ) : d.recent_runs.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  icon={<Bot className="size-6" />}
                  title="No runs yet"
                  description="Add an app and start an exploratory run to see QA Agent in action."
                  action={
                    <Button asChild size="sm">
                      <Link to="/runs/new">Start a run</Link>
                    </Button>
                  }
                />
              </div>
            ) : (
              <RunsTable runs={d.recent_runs} compact />
            )}
          </CardContent>
        </Card>
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Open findings by severity</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {!d ? (
                <LoadingRows rows={4} />
              ) : (
                SEVERITIES.map((s) => {
                  const n = d.open_findings_by_severity[s] ?? 0;
                  const max = Math.max(1, ...Object.values(d.open_findings_by_severity));
                  return (
                    <Link key={s} to={`/findings?severity=${s}`} className="flex items-center gap-2 text-sm hover:opacity-80">
                      <span className="w-14 capitalize text-fg-muted">{s}</span>
                      <div className="h-2 flex-1 rounded bg-muted">
                        <div className={cn("h-2 rounded", SEVERITY_DOT[s])} style={{ width: `${(n / max) * 100}%` }} />
                      </div>
                      <span className="w-6 text-right tabular-nums">{n}</span>
                    </Link>
                  );
                })
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Pass rate trend</CardTitle>
            </CardHeader>
            <CardContent>{d ? <PassRateTrend data={d.pass_rate_trend} /> : <Skeleton className="h-40" />}</CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
