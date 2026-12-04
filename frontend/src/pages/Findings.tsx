import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bug, Search } from "lucide-react";
import { useApps, useFindings, useTriage } from "@/lib/queries";
import type { Finding } from "@/lib/types";
import { CATEGORIES, SEVERITIES } from "@/lib/types";
import { timeAgo } from "@/lib/utils";
import { Card, Input, Select } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { SeverityBadge, StatusBadge, Tag } from "@/components/badges";
import { FindingDetailSheet } from "@/components/FindingDetail";

export function FindingsPage() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const filters = {
    app_id: params.get("app_id") ?? undefined,
    severity: params.get("severity") ?? undefined,
    category: params.get("category") ?? undefined,
    status: params.get("status") ?? "new,confirmed",
  };
  const setFilter = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };
  const apps = useApps();
  const findings = useFindings(filters);
  const triage = useTriage();
  const [openId, setOpenId] = useState<string | null>(null);
  const shown = useMemo(
    () => (findings.data ?? []).filter((f) => !q || `${f.title} ${f.description}`.toLowerCase().includes(q.toLowerCase())),
    [findings.data, q],
  );
  const open: Finding | null = shown.find((f) => f.id === openId) ?? findings.data?.find((f) => f.id === openId) ?? null;

  return (
    <div>
      <PageHeader title="Findings" description="All bugs across runs. Dismissed findings become known non-issues for future runs of the app." />
      <div className="mb-3 flex flex-wrap gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-2 size-4 text-fg-muted" />
          <Input aria-label="Search findings" className="w-60 pl-7" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select aria-label="App" value={filters.app_id ?? ""} onChange={(e) => setFilter("app_id", e.target.value)}>
          <option value="">All apps</option>
          {apps.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Select aria-label="Severity" value={filters.severity ?? ""} onChange={(e) => setFilter("severity", e.target.value)}>
          <option value="">Any severity</option>
          <option value="major+">Major and above</option>
          {SEVERITIES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </Select>
        <Select aria-label="Category" value={filters.category ?? ""} onChange={(e) => setFilter("category", e.target.value)}>
          <option value="">Any category</option>
          {CATEGORIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </Select>
        <Select aria-label="Status" value={filters.status} onChange={(e) => setFilter("status", e.target.value)}>
          <option value="new,confirmed">Open</option>
          <option value="new">New</option>
          <option value="confirmed">Confirmed</option>
          <option value="dismissed">Dismissed</option>
          <option value="fixed">Fixed</option>
          <option value="new,confirmed,dismissed,fixed">All</option>
        </Select>
      </div>
      {findings.error ? (
        <ErrorState error={findings.error} onRetry={() => findings.refetch()} />
      ) : !findings.data ? (
        <LoadingRows rows={6} />
      ) : shown.length === 0 ? (
        <EmptyState icon={<Bug className="size-6" />} title="No findings match" description="Try other filters, or start a run to find bugs." />
      ) : (
        <Card>
          <table className="w-full table-fixed text-sm" data-testid="findings-table">
            <thead className="text-left text-xs text-fg-muted">
              <tr className="border-b border-border">
                <th className="w-24 px-3 py-2 font-medium">Severity</th>
                <th className="px-3 py-2 font-medium">Finding</th>
                <th className="w-32 px-3 py-2 font-medium">Category</th>
                <th className="w-28 px-3 py-2 font-medium">Status</th>
                <th className="w-24 px-3 py-2 font-medium">Found</th>
                <th className="w-56 px-3 py-2 text-right font-medium">Triage</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((f) => (
                <tr key={f.id} className="border-b border-border last:border-0 hover:bg-muted/60">
                  <td className="px-3 py-2">
                    <SeverityBadge severity={f.severity} />
                  </td>
                  <td className="max-w-0 px-3 py-2">
                    <button className="block w-full cursor-pointer truncate text-left font-medium hover:underline" onClick={() => setOpenId(f.id)}>
                      {f.title}
                    </button>
                    <span className="text-xs text-fg-muted">
                      {f.app_name} · {f.screen_name || f.url} · {Math.round(f.confidence * 100)}% {f.source === "llm-judgment" ? "AI judgment" : "deterministic"}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <Tag>{f.category}</Tag>
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge status={f.status} />
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-xs text-fg-muted">{timeAgo(f.created_at)}</td>
                  <td className="whitespace-nowrap px-3 py-2 text-right">
                    <Button size="sm" variant="ghost" onClick={() => triage.mutate({ id: f.id, status: "confirmed" })} disabled={f.status === "confirmed"}>
                      Confirm
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => triage.mutate({ id: f.id, status: "dismissed" })} disabled={f.status === "dismissed"}>
                      Dismiss
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => triage.mutate({ id: f.id, status: "fixed" })} disabled={f.status === "fixed"}>
                      Fixed
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <FindingDetailSheet finding={open} onClose={() => setOpenId(null)} />
    </div>
  );
}
