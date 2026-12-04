import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Pause, Play, ShieldQuestion, Square, Wifi, WifiOff } from "lucide-react";
import { api, artifactUrl } from "@/lib/api";
import { useRunControl } from "@/lib/queries";
import { useRunStream } from "@/lib/useRunStream";
import type { Finding } from "@/lib/types";
import { TERMINAL } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { BudgetBars } from "@/components/BudgetBars";
import { ScreenshotView } from "@/components/ScreenshotView";
import { StepTimeline } from "@/components/StepTimeline";
import { AppMapGraph } from "@/components/AppMapGraph";
import { SeverityBadge, StatusBadge, Tag } from "@/components/badges";
import { FindingDetailSheet } from "@/components/FindingDetail";
import { UiTreeView } from "@/components/UiTreeView";
import { ErrorState } from "@/components/states";

const SEV_ORDER = { critical: 0, major: 1, minor: 2, trivial: 3 };

export function LiveRunView({ runId }: { runId: string }) {
  const st = useRunStream(runId);
  const control = useRunControl(runId);
  const [selected, setSelected] = useState<number | null>(null);
  const [showTree, setShowTree] = useState(false);
  const [openFinding, setOpenFinding] = useState<Finding | null>(null);
  const approve = useMutation({
    mutationFn: ({ id, approved }: { id: string; approved: boolean }) =>
      api(`/api/runs/${runId}/approvals/${id}`, { method: "POST", json: { approved } }),
  });

  const run = st.run;
  const live = !!run && !TERMINAL.includes(run.status);
  const actionSteps = st.steps.filter((s) => !s.is_reset);
  const follow = selected === null;
  const current = useMemo(() => {
    if (selected !== null) return st.steps.find((s) => s.index === selected) ?? null;
    for (let i = st.steps.length - 1; i >= 0; i--) if (st.steps[i].screenshot) return st.steps[i];
    return null;
  }, [selected, st.steps]);
  const findings = [...st.findings].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || b.created_at - a.created_at);

  if (st.error) return <ErrorState error={st.error} />;
  if (!run)
    return (
      <div className="space-y-3">
        <Skeleton className="h-10 w-1/3" />
        <Skeleton className="h-[480px] w-full" />
      </div>
    );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-lg font-semibold">{run.app_name}</h1>
            <StatusBadge status={run.status} />
            <Tag>{run.platform}</Tag>
            <Tag>{run.mode}</Tag>
            <span className="font-mono text-xs text-fg-muted">{run.id}</span>
          </div>
          <p className="truncate text-xs text-fg-muted">
            {run.charter || (run.mode === "explore" ? "Default charter: explore the whole app" : run.test_case_ids.join(", "))}
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <span className="flex items-center gap-1 text-xs text-fg-muted" title={st.connected ? "Live updates connected" : "Disconnected"}>
            {st.connected ? <Wifi className="size-3.5 text-emerald-500" /> : <WifiOff className="size-3.5" />}
            {st.connected ? "live" : "offline"}
          </span>
          {live && (
            <>
              {run.status === "paused" ? (
                <Button size="sm" variant="outline" onClick={() => control.mutate("resume")} disabled={control.isPending}>
                  <Play /> Resume
                </Button>
              ) : (
                <Button size="sm" variant="outline" onClick={() => control.mutate("pause")} disabled={control.isPending}>
                  <Pause /> Pause
                </Button>
              )}
              <Button size="sm" variant="destructive" onClick={() => control.mutate("cancel")} disabled={control.isPending}>
                <Square /> Stop
              </Button>
            </>
          )}
          {!live && (
            <Button asChild size="sm" variant="outline">
              <Link to={`/runs/${runId}`}>Run summary</Link>
            </Button>
          )}
        </div>
      </div>
      {control.error && <ErrorState error={control.error} />}
      {st.approvals.map((a) => (
        <div key={a.id} role="alertdialog" aria-label="Approval required" className="flex flex-wrap items-center gap-3 rounded-lg border border-violet-500/40 bg-violet-500/10 px-4 py-3">
          <ShieldQuestion className="size-5 text-violet-600" />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-medium">Approval needed: {a.description}</p>
            <p className="text-xs text-fg-muted">
              Matched destructive keyword “{a.keyword}” on {a.screen}. The run is paused until you decide.
            </p>
          </div>
          <Button size="sm" variant="success" onClick={() => approve.mutate({ id: a.id, approved: true })}>
            Approve
          </Button>
          <Button size="sm" variant="outline" onClick={() => approve.mutate({ id: a.id, approved: false })}>
            Deny
          </Button>
        </div>
      ))}
      {run.error && <ErrorState error={run.error} />}
      <div className="grid gap-3 xl:grid-cols-[300px_minmax(0,1fr)_300px] lg:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="order-2 flex max-h-[calc(100vh-180px)] flex-col xl:order-1">
          <CardHeader>
            <CardTitle>Timeline</CardTitle>
            <span className="text-xs text-fg-muted">{actionSteps.length} steps</span>
          </CardHeader>
          <div className="min-h-0 flex-1 overflow-y-auto scrollbar-thin">
            <StepTimeline steps={st.steps} selected={current?.index ?? null} onSelect={setSelected} follow={follow} />
          </div>
          {!follow && (
            <button className="cursor-pointer border-t border-border py-1.5 text-xs text-accent hover:bg-muted" onClick={() => setSelected(null)}>
              Follow latest step
            </button>
          )}
        </Card>
        <div className="order-1 min-w-0 space-y-3 xl:order-2">
          <Card className="p-3">
            <ScreenshotView
              src={current?.screenshot ? artifactUrl(runId, current.screenshot) : null}
              element={current?.element}
              alt={current ? `Screen at step ${current.index}` : "No screenshot yet"}
            />
            {current && (
              <div className="mt-3 space-y-1 text-sm">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-fg-muted">#{current.index}</span>
                  <span className="font-medium">{current.description}</span>
                  <span className="ml-auto truncate text-xs text-fg-muted">{current.url}</span>
                </div>
                {current.reasoning && <p className="text-xs text-fg-muted">Why: {current.reasoning}</p>}
                <div className="flex gap-3 pt-1 text-xs text-fg-muted">
                  <span>{(current.duration_ms / 1000).toFixed(1)}s</span>
                  <span>{current.tokens_in + current.tokens_out} tokens</span>
                  <button className="cursor-pointer text-accent hover:underline" onClick={() => setShowTree((v) => !v)}>
                    {showTree ? "Hide UI tree" : "Show UI tree"}
                  </button>
                </div>
                {showTree && <UiTreeView runId={runId} index={current.index} highlight={current.element?.id} />}
              </div>
            )}
          </Card>
          {st.log.length > 0 && (
            <Card className="px-3 py-2 text-xs">
              {st.log.slice(-3).map((l, i) => (
                <p key={i} className={l.level === "warning" ? "text-amber-700 dark:text-amber-300" : "text-fg-muted"}>
                  {l.message}
                </p>
              ))}
            </Card>
          )}
        </div>
        <div className="order-3 space-y-3">
          <Card>
            <CardHeader>
              <CardTitle>Budget</CardTitle>
            </CardHeader>
            <CardContent>
              <BudgetBars budget={st.budget} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Findings</CardTitle>
              <span className="text-xs tabular-nums text-fg-muted" data-testid="live-finding-count">
                {findings.length}
              </span>
            </CardHeader>
            <div className="max-h-80 overflow-y-auto scrollbar-thin" data-testid="live-findings">
              {findings.length === 0 ? (
                <p className="px-3 py-6 text-center text-xs text-fg-muted">No bugs detected yet.</p>
              ) : (
                <ul className="divide-y divide-border">
                  {findings.map((f) => (
                    <li key={f.id}>
                      <button className="flex w-full cursor-pointer flex-col gap-1 px-3 py-2 text-left hover:bg-muted" onClick={() => setOpenFinding(f)}>
                        <span className="flex items-center gap-1.5">
                          <SeverityBadge severity={f.severity} />
                          <span className="text-[11px] text-fg-muted">{f.category}</span>
                          {f.source === "llm-judgment" && <span className="text-[10px] text-fg-muted">AI</span>}
                        </span>
                        <span className="line-clamp-2 text-xs">{f.title}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>App map</CardTitle>
              <span className="text-xs text-fg-muted">{st.graph?.nodes.length ?? 0} screens</span>
            </CardHeader>
            <CardContent className="p-2">
              <AppMapGraph graph={st.graph} current={current?.fingerprint} />
            </CardContent>
          </Card>
        </div>
      </div>
      <FindingDetailSheet finding={openFinding} onClose={() => setOpenFinding(null)} />
    </div>
  );
}
