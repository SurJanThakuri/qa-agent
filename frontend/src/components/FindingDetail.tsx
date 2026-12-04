import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Check, CheckCheck, Clipboard, ExternalLink, Send, X } from "lucide-react";
import { api, artifactUrl } from "@/lib/api";
import { useExporters, useTriage } from "@/lib/queries";
import type { ExportResult, Finding } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { ScreenshotView } from "@/components/ScreenshotView";
import { SeverityBadge, StatusBadge, Tag } from "@/components/badges";
import { ErrorState } from "@/components/states";

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1.5">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">{title}</h3>
      {children}
    </section>
  );
}

export function TriageButtons({ finding, size = "sm" }: { finding: Finding; size?: "sm" | "default" }) {
  const triage = useTriage();
  const go = (status: Finding["status"]) => triage.mutate({ id: finding.id, status });
  return (
    <div className="flex flex-wrap gap-1.5">
      <Button size={size} variant={finding.status === "confirmed" ? "default" : "outline"} onClick={() => go("confirmed")} disabled={triage.isPending}>
        <Check /> Confirm
      </Button>
      <Button
        size={size}
        variant={finding.status === "dismissed" ? "default" : "outline"}
        onClick={() => go("dismissed")}
        disabled={triage.isPending}
        title="False positive — future runs of this app will treat it as a known non-issue"
      >
        <X /> Dismiss
      </Button>
      <Button size={size} variant={finding.status === "fixed" ? "default" : "outline"} onClick={() => go("fixed")} disabled={triage.isPending}>
        <CheckCheck /> Mark fixed
      </Button>
      {finding.status !== "new" && (
        <Button size={size} variant="ghost" onClick={() => go("new")} disabled={triage.isPending}>
          Reopen
        </Button>
      )}
    </div>
  );
}

export function FindingDetailSheet({ finding, onClose }: { finding: Finding | null; onClose: () => void }) {
  const exporters = useExporters();
  const [copied, setCopied] = useState(false);
  const [exportRes, setExportRes] = useState<ExportResult | null>(null);
  const copy = useMutation({
    mutationFn: async (id: string) => {
      const { markdown } = await api<{ markdown: string }>(`/api/findings/${id}/markdown`);
      await navigator.clipboard.writeText(markdown);
      return markdown;
    },
    onSuccess: () => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    },
  });
  const exp = useMutation({
    mutationFn: ({ id, target }: { id: string; target: string }) => api<ExportResult>(`/api/findings/${id}/export/${target}`, { method: "POST" }),
    onSuccess: setExportRes,
  });
  const f = finding;
  return (
    <Sheet
      open={!!f}
      onOpenChange={(o) => {
        if (!o) {
          setExportRes(null);
          exp.reset();
          onClose();
        }
      }}
      title={f?.title ?? ""}
      description={
        f ? (
          <span className="flex flex-wrap items-center gap-1.5">
            <SeverityBadge severity={f.severity} />
            <Tag>{f.category}</Tag>
            <StatusBadge status={f.status} />
            <span>
              {Math.round(f.confidence * 100)}% · {f.source}
              {f.occurrences > 1 ? ` · seen ${f.occurrences}×` : ""}
            </span>
          </span>
        ) : undefined
      }
    >
      {f && (
        <div className="space-y-5">
          <TriageButtons finding={f} />
          {f.evidence?.screenshot && (
            <ScreenshotView
              src={artifactUrl(f.run_id, f.evidence.screenshot)}
              element={
                f.evidence.element && typeof f.evidence.element === "object" && "bounds" in (f.evidence.element as object)
                  ? (f.evidence.element as never)
                  : null
              }
            />
          )}
          {f.description && (
            <Block title="Description">
              <p className="whitespace-pre-wrap text-sm">{f.description}</p>
            </Block>
          )}
          {(f.expected || f.actual) && (
            <div className="grid grid-cols-2 gap-3">
              <Block title="Expected">
                <p className="text-sm">{f.expected || "—"}</p>
              </Block>
              <Block title="Actual">
                <p className="text-sm">{f.actual || "—"}</p>
              </Block>
            </div>
          )}
          {f.repro_steps?.length > 0 && (
            <Block title="Steps to reproduce">
              <ol className="space-y-0.5 text-sm">
                {f.repro_steps.map((s, i) => (
                  <li key={i} className="font-mono text-xs">
                    {s}
                  </li>
                ))}
              </ol>
            </Block>
          )}
          {(f.evidence?.request || f.evidence?.log_excerpt) && (
            <Block title="Evidence">
              {f.evidence.request && <p className="font-mono text-xs">{f.evidence.request}</p>}
              {f.evidence.log_excerpt && (
                <pre className="max-h-48 overflow-auto rounded-md bg-muted p-2 font-mono text-[11px] whitespace-pre-wrap">{f.evidence.log_excerpt}</pre>
              )}
            </Block>
          )}
          {f.wcag && f.wcag.length > 0 && (
            <Block title="WCAG">
              <div className="flex gap-1">
                {f.wcag.map((w) => (
                  <Tag key={w}>{w}</Tag>
                ))}
              </div>
            </Block>
          )}
          {f.environment && Object.keys(f.environment).length > 0 && (
            <Block title="Environment">
              <dl className="grid grid-cols-[120px_1fr] gap-y-0.5 text-xs">
                {Object.entries(f.environment)
                  .filter(([, v]) => v)
                  .map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-fg-muted">{k.replace(/_/g, " ")}</dt>
                      <dd className="break-all">{String(v)}</dd>
                    </div>
                  ))}
              </dl>
            </Block>
          )}
          <Block title="Share">
            <div className="flex flex-wrap gap-1.5">
              <Button size="sm" variant="outline" onClick={() => copy.mutate(f.id)}>
                <Clipboard /> {copied ? "Copied!" : "Copy as bug report"}
              </Button>
              {exporters.data?.map((e) => (
                <Button
                  key={e.name}
                  size="sm"
                  variant="outline"
                  disabled={exp.isPending}
                  title={e.stub ? "Stub exporter — shows the payload it would send" : e.configured ? "" : "Not configured (see README)"}
                  onClick={() => exp.mutate({ id: f.id, target: e.name })}
                >
                  <Send /> {e.name === "github" ? "GitHub issue" : e.name.charAt(0).toUpperCase() + e.name.slice(1)}
                  {e.stub && <span className="text-[10px] text-fg-muted">stub</span>}
                </Button>
              ))}
            </div>
            {copy.error && <ErrorState error={copy.error} />}
            {exp.error && <ErrorState error={exp.error} />}
            {exportRes && (
              <div className="rounded-md border border-border p-2 text-xs">
                <p>
                  {exportRes.message}
                  {exportRes.url && (
                    <a href={exportRes.url} target="_blank" rel="noreferrer" className="ml-1 inline-flex items-center gap-0.5 text-accent">
                      open <ExternalLink className="size-3" />
                    </a>
                  )}
                </p>
                {exportRes.payload && (
                  <pre className="mt-1 max-h-40 overflow-auto rounded bg-muted p-2 font-mono text-[11px] whitespace-pre-wrap">
                    {JSON.stringify(exportRes.payload, null, 2)}
                  </pre>
                )}
              </div>
            )}
          </Block>
          <p className="text-xs text-fg-muted">
            Found in run{" "}
            <Link to={`/runs/${f.run_id}`} className="font-mono text-accent hover:underline">
              {f.run_id}
            </Link>
            {f.step_index ? ` at step ${f.step_index}` : ""} · oracle {f.oracle || "—"}
          </p>
        </div>
      )}
    </Sheet>
  );
}
