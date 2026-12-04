import { Link } from "react-router-dom";
import type { Run } from "@/lib/types";
import { SeverityCounts, StatusBadge, Tag } from "@/components/badges";
import { duration, timeAgo, usd } from "@/lib/utils";

const MODE: Record<string, string> = { explore: "Exploratory", scripted: "Scripted", hybrid: "Hybrid" };

export function RunsTable({ runs, compact = false }: { runs: Run[]; compact?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-fg-muted">
          <tr className="border-b border-border">
            <th className="px-3 py-2 font-medium">Run</th>
            <th className="px-3 py-2 font-medium">Status</th>
            {!compact && <th className="px-3 py-2 font-medium">Mode</th>}
            <th className="px-3 py-2 font-medium">Findings</th>
            {!compact && <th className="px-3 py-2 font-medium">Steps</th>}
            {!compact && <th className="px-3 py-2 font-medium">Cost</th>}
            <th className="px-3 py-2 font-medium">Duration</th>
            <th className="px-3 py-2 font-medium">Started</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} className="border-b border-border last:border-0 hover:bg-muted/60">
              <td className="px-3 py-2">
                <Link to={`/runs/${r.id}`} className="font-medium hover:underline">
                  {r.app_name ?? "app"}
                </Link>
                <span className="ml-2 font-mono text-xs text-fg-muted">{r.id}</span>
                <div className="mt-0.5 flex gap-1">
                  <Tag>{r.platform}</Tag>
                  {compact && <Tag>{MODE[r.mode]}</Tag>}
                  {r.source === "cli" && <Tag>cli</Tag>}
                </div>
              </td>
              <td className="px-3 py-2">
                <StatusBadge status={r.status} />
              </td>
              {!compact && <td className="px-3 py-2 text-fg-muted">{MODE[r.mode]}</td>}
              <td className="px-3 py-2">
                <SeverityCounts counts={r.finding_counts} />
              </td>
              {!compact && <td className="px-3 py-2 tabular-nums">{r.stats?.steps ?? 0}</td>}
              {!compact && <td className="px-3 py-2 tabular-nums">{usd(r.stats?.cost_usd)}</td>}
              <td className="px-3 py-2 tabular-nums text-fg-muted">{duration(r.started_at, r.finished_at)}</td>
              <td className="px-3 py-2 text-fg-muted">{timeAgo(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
