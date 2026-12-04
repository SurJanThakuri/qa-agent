import { useState } from "react";
import { Link } from "react-router-dom";
import { Play } from "lucide-react";
import { useApps, useRuns } from "@/lib/queries";
import { Card } from "@/components/ui/primitives";
import { Select } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { RunsTable } from "@/components/RunsTable";

export function RunsPage() {
  const [appId, setAppId] = useState("");
  const [status, setStatus] = useState("");
  const apps = useApps();
  const runs = useRuns({ app_id: appId || undefined, status: status || undefined });
  return (
    <div>
      <PageHeader
        title="Runs"
        description="Every exploratory, scripted and hybrid run — from the dashboard and the CLI."
        actions={
          <Button asChild>
            <Link to="/runs/new">
              <Play /> New run
            </Link>
          </Button>
        }
      />
      <div className="mb-3 flex gap-2">
        <Select aria-label="Filter by app" value={appId} onChange={(e) => setAppId(e.target.value)}>
          <option value="">All apps</option>
          {apps.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option>
          {["running", "paused", "completed", "failed", "cancelled", "error"].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </Select>
      </div>
      {runs.error ? (
        <ErrorState error={runs.error} onRetry={() => runs.refetch()} />
      ) : !runs.data ? (
        <LoadingRows />
      ) : runs.data.length === 0 ? (
        <EmptyState title="No runs" description="Start a run from the wizard or with `qa run` on the command line." />
      ) : (
        <Card>
          <RunsTable runs={runs.data} />
        </Card>
      )}
    </div>
  );
}
