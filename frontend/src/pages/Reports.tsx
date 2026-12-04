import { useState } from "react";
import { useRuns } from "@/lib/queries";
import type { Report } from "@/lib/types";
import { TERMINAL } from "@/lib/types";
import { timeAgo } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle, Field, Select } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { ReportGenerator, ReportList, reportLabel } from "@/components/ReportGenerator";

export function ReportsPage() {
  const runs = useRuns();
  const [runId, setRunId] = useState("");
  const [viewing, setViewing] = useState<Report | null>(null);
  const finished = (runs.data ?? []).filter((r) => TERMINAL.includes(r.status));
  const effective = runId || finished[0]?.id || "";
  return (
    <div>
      <PageHeader
        title="Reports"
        description="QA Bug Report, Test Execution, Accessibility Audit and Release Readiness — as HTML, Markdown or PDF."
      />
      {runs.error ? (
        <ErrorState error={runs.error} />
      ) : !runs.data ? (
        <LoadingRows />
      ) : finished.length === 0 ? (
        <EmptyState title="No finished runs" description="Reports are generated from completed runs." />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[420px_minmax(0,1fr)]">
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Generate</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <Field label="Run" htmlFor="report-run">
                  <Select id="report-run" value={effective} onChange={(e) => setRunId(e.target.value)}>
                    {finished.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.app_name} · {r.mode} · {r.status} · {timeAgo(r.created_at)} ({r.id})
                      </option>
                    ))}
                  </Select>
                </Field>
                {effective && <ReportGenerator runId={effective} onGenerated={(r) => r.format === "html" && setViewing(r)} />}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>All reports</CardTitle>
              </CardHeader>
              <CardContent>
                <ReportList onView={setViewing} />
              </CardContent>
            </Card>
          </div>
          <Card className="flex min-h-[600px] flex-col">
            <CardHeader>
              <CardTitle>{viewing ? reportLabel(viewing.type) : "Preview"}</CardTitle>
              {viewing && <span className="font-mono text-xs text-fg-muted">{viewing.filename}</span>}
            </CardHeader>
            {viewing ? (
              <iframe title="Report preview" src={`/api/reports/${viewing.id}/view`} className="w-full flex-1 rounded-b-lg bg-white" data-testid="report-iframe" />
            ) : (
              <CardContent>
                <EmptyState title="Nothing to preview" description="Generate an HTML report or pick one from the list." />
              </CardContent>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
