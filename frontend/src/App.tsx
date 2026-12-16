import { Route, Routes } from "react-router-dom";
import { ConnectionGate } from "@/components/ConnectionGate";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Layout } from "@/components/Layout";
import { OverviewPage } from "@/pages/Overview";
import { AppsPage } from "@/pages/Apps";
import { RunsPage } from "@/pages/Runs";
import { NewRunPage } from "@/pages/NewRun";
import { RunPage } from "@/pages/RunPage";
import { LiveRunView } from "@/pages/LiveRun";
import { FindingsPage } from "@/pages/Findings";
import { TestCasesPage } from "@/pages/TestCases";
import { ReportsPage } from "@/pages/Reports";
import { SettingsPage } from "@/pages/Settings";
import { EmptyState } from "@/components/states";
import { Link, useParams } from "react-router-dom";

function LiveRoute() {
  const { id } = useParams();
  return <LiveRunView runId={id!} />;
}

export function App() {
  return (
    <ErrorBoundary>
      <ConnectionGate />
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<OverviewPage />} />
          <Route path="apps" element={<AppsPage />} />
          <Route path="runs" element={<RunsPage />} />
          <Route path="runs/new" element={<NewRunPage />} />
          <Route path="runs/:id" element={<RunPage />} />
          <Route path="runs/:id/live" element={<LiveRoute />} />
          <Route path="findings" element={<FindingsPage />} />
          <Route path="test-cases" element={<TestCasesPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route
            path="*"
            element={<EmptyState title="Page not found" action={<Link className="text-accent underline" to="/">Go to overview</Link>} />}
          />
        </Route>
      </Routes>
    </ErrorBoundary>
  );
}
