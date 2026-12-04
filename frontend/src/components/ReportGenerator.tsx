import { useState } from "react";
import { Download, Eye, FileText } from "lucide-react";
import { useGenerateReport, useReports } from "@/lib/queries";
import type { Report } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/primitives";
import { ErrorState } from "@/components/states";
import { formatDate } from "@/lib/utils";

export const REPORT_TYPES = [
  { id: "bug", label: "QA Bug Report" },
  { id: "execution", label: "Test Execution Report" },
  { id: "a11y", label: "Accessibility Audit" },
  { id: "release", label: "Release Readiness" },
];
export const reportLabel = (t: string) => REPORT_TYPES.find((r) => r.id === t)?.label ?? t;

export function ReportGenerator({ runId, onGenerated }: { runId: string; onGenerated?: (r: Report) => void }) {
  const [type, setType] = useState("bug");
  const [format, setFormat] = useState("html");
  const gen = useGenerateReport();
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Report type" htmlFor={`rt-${runId}`}>
          <Select id={`rt-${runId}`} value={type} onChange={(e) => setType(e.target.value)}>
            {REPORT_TYPES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Format" htmlFor={`rf-${runId}`}>
          <Select id={`rf-${runId}`} value={format} onChange={(e) => setFormat(e.target.value)}>
            <option value="html">HTML</option>
            <option value="md">Markdown</option>
            <option value="pdf">PDF</option>
          </Select>
        </Field>
        <Button onClick={() => gen.mutate({ runId, type, format }, { onSuccess: (r) => onGenerated?.(r) })} disabled={gen.isPending} data-testid="generate-report">
          <FileText /> {gen.isPending ? "Generating…" : "Generate"}
        </Button>
      </div>
      {gen.error && <ErrorState error={gen.error} />}
    </div>
  );
}

export function ReportList({ runId, onView }: { runId?: string; onView?: (r: Report) => void }) {
  const reports = useReports(runId);
  if (reports.error) return <ErrorState error={reports.error} />;
  if (!reports.data) return null;
  if (reports.data.length === 0) return <p className="text-xs text-fg-muted">No reports generated yet.</p>;
  return (
    <ul className="divide-y divide-border rounded-md border border-border" data-testid="report-list">
      {reports.data.map((r) => (
        <li key={r.id} className="flex items-center gap-2 px-3 py-2 text-sm">
          <FileText className="size-4 text-fg-muted" />
          <span className="font-medium">{reportLabel(r.type)}</span>
          <span className="rounded bg-muted px-1 font-mono text-[10px] uppercase">{r.format}</span>
          {!runId && <span className="font-mono text-xs text-fg-muted">{r.run_id}</span>}
          <span className="ml-auto text-xs text-fg-muted">{formatDate(r.created_at)}</span>
          {r.format === "html" && onView && (
            <Button size="sm" variant="ghost" onClick={() => onView(r)}>
              <Eye /> View
            </Button>
          )}
          <Button asChild size="sm" variant="ghost">
            <a href={`/api/reports/${r.id}/download`} download>
              <Download /> Download
            </a>
          </Button>
        </li>
      ))}
    </ul>
  );
}
