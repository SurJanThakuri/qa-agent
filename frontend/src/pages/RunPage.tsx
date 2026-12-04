import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { FileArchive, FileVideo, Radio, ScrollText } from "lucide-react";
import { artifactUrl } from "@/lib/api";
import { useRun, useRunFindings, useRunSteps } from "@/lib/queries";
import type { Finding, Report } from "@/lib/types";
import { TERMINAL } from "@/lib/types";
import { duration, formatDate, usd } from "@/lib/utils";
import { LiveRunView } from "@/pages/LiveRun";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, ErrorState, LoadingRows } from "@/components/states";
import { SeverityBadge, SeverityCounts, StatusBadge, Tag } from "@/components/badges";
import { FindingDetailSheet } from "@/components/FindingDetail";
import { CaseResults } from "@/components/CaseResults";
import { StepReplay } from "@/components/StepReplay";
import { ReportGenerator, ReportList, reportLabel } from "@/components/ReportGenerator";
import { Modal } from "@/components/ui/sheet";

export function RunPage() {
  const { id } = useParams();
  const run = useRun(id);
  if (run.error) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  if (!run.data)
    return (
      <div className="space-y-3">
        <Skeleton className="h-10 w-1/3" />
        <Skeleton className="h-96" />
      </div>
    );
  if (!TERMINAL.includes(run.data.status)) return <LiveRunView runId={id!} />;
  return <RunDetail runId={id!} />;
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="mt-0.5 text-base font-semibold tabular-nums">{value}</p>
    </div>
  );
}

export function RunDetail({ runId }: { runId: string }) {
  const run = useRun(runId);
  const steps = useRunSteps(runId);
  const findings = useRunFindings(runId);
  const [open, setOpen] = useState<Finding | null>(null);
  const [viewing, setViewing] = useState<Report | null>(null);
  const r = run.data!;
  const s = r.stats ?? {};
  const art = r.artifacts ?? {};
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-lg font-semibold">{r.app_name}</h1>
        <StatusBadge status={r.status} />
        <Tag>{r.platform}</Tag>
        <Tag>{r.mode}</Tag>
        <span className="font-mono text-xs text-fg-muted">{r.id}</span>
        <div className="ml-auto flex gap-2">
          <Button asChild size="sm" variant="outline">
            <Link to={`/runs/${runId}/live`}>
              <Radio /> Live view
            </Link>
          </Button>
          <Button asChild size="sm" variant="outline">
            <Link to={`/runs/new?app=${r.app_id}`}>Run again</Link>
          </Button>
        </div>
      </div>
      {r.error && <ErrorState error={r.error} />}
      <Card>
        <CardContent className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-7">
          <Stat label="Steps" value={s.steps ?? 0} />
          <Stat label="Duration" value={duration(r.started_at, r.finished_at)} />
          <Stat label="Cost" value={usd(s.cost_usd)} />
          <Stat label="Screens" value={s.screens ?? 0} />
          <Stat label="Findings" value={<SeverityCounts counts={r.finding_counts} />} />
          <Stat label="Agent" value={<span className="text-sm">{r.model || r.llm}</span>} />
          <Stat label="Started" value={<span className="text-sm">{formatDate(r.started_at)}</span>} />
        </CardContent>
        {(r.summary || r.stop_reason || r.charter) && (
          <div className="space-y-1 border-t border-border px-4 py-3 text-sm">
            {r.charter && (
              <p>
                <span className="text-fg-muted">Charter: </span>
                {r.charter}
              </p>
            )}
            {r.summary && (
              <p>
                <span className="text-fg-muted">Summary: </span>
                {r.summary}
              </p>
            )}
            {r.stop_reason && (
              <p className="text-xs text-fg-muted">Stopped because: {r.stop_reason}</p>
            )}
            {(s.suppressed_known ?? 0) > 0 && <p className="text-xs text-fg-muted">{s.suppressed_known} known non-issues suppressed.</p>}
          </div>
        )}
      </Card>
      <Tabs defaultValue={r.case_results?.length ? "cases" : "findings"}>
        <TabsList>
          <TabsTrigger value="findings">Findings ({findings.data?.length ?? "…"})</TabsTrigger>
          {r.case_results?.length > 0 && <TabsTrigger value="cases">Test results</TabsTrigger>}
          <TabsTrigger value="replay">Step replay</TabsTrigger>
          <TabsTrigger value="artifacts">Artifacts & reports</TabsTrigger>
        </TabsList>
        <TabsContent value="findings">
          {findings.error ? (
            <ErrorState error={findings.error} />
          ) : !findings.data ? (
            <LoadingRows />
          ) : findings.data.length === 0 ? (
            <EmptyState title="No findings" description="No bugs were detected in this run." />
          ) : (
            <Card>
              <ul className="divide-y divide-border" data-testid="run-findings">
                {findings.data.map((f) => (
                  <li key={f.id}>
                    <button className="flex w-full cursor-pointer items-center gap-3 px-3 py-2 text-left hover:bg-muted/60" onClick={() => setOpen(f)}>
                      <SeverityBadge severity={f.severity} />
                      <span className="flex-1 truncate text-sm">{f.title}</span>
                      <Tag>{f.category}</Tag>
                      <StatusBadge status={f.status} />
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </TabsContent>
        <TabsContent value="cases">
          <CaseResults runId={runId} cases={r.case_results ?? []} />
        </TabsContent>
        <TabsContent value="replay">
          {steps.data ? <StepReplay runId={runId} steps={steps.data} /> : <LoadingRows />}
        </TabsContent>
        <TabsContent value="artifacts" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Artifacts</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {art.video && (
                <video controls src={artifactUrl(runId, art.video)} className="max-h-96 w-full rounded-md border border-border bg-black" />
              )}
              <div className="flex flex-wrap gap-2">
                {art.video && (
                  <Button asChild size="sm" variant="outline">
                    <a href={artifactUrl(runId, art.video)} download>
                      <FileVideo /> {art.video}
                    </a>
                  </Button>
                )}
                {art.har && (
                  <Button asChild size="sm" variant="outline">
                    <a href={artifactUrl(runId, art.har)} download>
                      <FileArchive /> {art.har}
                    </a>
                  </Button>
                )}
                {art.logcat && (
                  <Button asChild size="sm" variant="outline">
                    <a href={artifactUrl(runId, art.logcat)} download>
                      <ScrollText /> {art.logcat}
                    </a>
                  </Button>
                )}
                {!art.video && !art.har && !art.logcat && <p className="text-xs text-fg-muted">No artifacts recorded.</p>}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Reports</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <ReportGenerator runId={runId} onGenerated={(rep) => rep.format === "html" && setViewing(rep)} />
              <ReportList runId={runId} onView={setViewing} />
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
      <FindingDetailSheet finding={open} onClose={() => setOpen(null)} />
      <ReportViewer report={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}

export function ReportViewer({ report, onClose }: { report: Report | null; onClose: () => void }) {
  return (
    <Modal className="max-w-5xl" open={!!report} onOpenChange={(o) => !o && onClose()} title={report ? reportLabel(report.type) : ""}>
      {report && (
        <div className="-mx-5 -mb-5">
          <iframe title="Report preview" src={`/api/reports/${report.id}/view`} className="h-[70vh] w-full border-t border-border bg-white" />
        </div>
      )}
    </Modal>
  );
}
