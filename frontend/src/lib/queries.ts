import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type {
  AppRow,
  Credential,
  DoctorCheck,
  ExporterInfo,
  Finding,
  Overview,
  Report,
  Run,
  Settings,
  Step,
  Suite,
  TestCaseRow,
} from "@/lib/types";
import { TERMINAL } from "@/lib/types";

export const useOverview = () =>
  useQuery({ queryKey: ["overview"], queryFn: () => api<Overview>("/api/overview"), refetchInterval: 5000 });

export const useApps = () => useQuery({ queryKey: ["apps"], queryFn: () => api<AppRow[]>("/api/apps") });

export const useRuns = (params: { app_id?: string; status?: string } = {}) => {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
  return useQuery({
    queryKey: ["runs", params],
    queryFn: () => api<Run[]>(`/api/runs${qs ? `?${qs}` : ""}`),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => !TERMINAL.includes(r.status)) ? 3000 : false),
  });
};

export const useRun = (id: string | undefined) =>
  useQuery({
    queryKey: ["run", id],
    queryFn: () => api<Run>(`/api/runs/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && !TERMINAL.includes(q.state.data.status) ? 3000 : false),
  });

export const useRunSteps = (id: string | undefined) =>
  useQuery({ queryKey: ["run", id, "steps"], queryFn: () => api<Step[]>(`/api/runs/${id}/steps`), enabled: !!id });

export const useRunFindings = (id: string | undefined) =>
  useQuery({ queryKey: ["findings", { run_id: id }], queryFn: () => api<Finding[]>(`/api/runs/${id}/findings`), enabled: !!id });

export const useFindings = (params: Record<string, string | undefined>) => {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
  return useQuery({ queryKey: ["findings", params], queryFn: () => api<Finding[]>(`/api/findings${qs ? `?${qs}` : ""}`) });
};

export const useExporters = () =>
  useQuery({ queryKey: ["exporters"], queryFn: () => api<ExporterInfo[]>("/api/findings/exporters"), staleTime: 60_000 });

export const useTestCases = () => useQuery({ queryKey: ["test-cases"], queryFn: () => api<TestCaseRow[]>("/api/test-cases") });
export const useSuites = () => useQuery({ queryKey: ["suites"], queryFn: () => api<Suite[]>("/api/suites") });

export const useCredentials = (appId: string | undefined, enabled = true) =>
  useQuery({
    queryKey: ["credentials", appId],
    queryFn: () => api<Credential[]>(`/api/apps/${appId}/credentials`),
    enabled: !!appId && enabled,
  });

export const useReports = (runId?: string) =>
  useQuery({
    queryKey: ["reports", runId ?? "all"],
    queryFn: () => api<Report[]>(`/api/reports${runId ? `?run_id=${runId}` : ""}`),
  });

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/api/settings") });
export const useDoctor = () => useQuery({ queryKey: ["doctor"], queryFn: () => api<DoctorCheck[]>("/api/doctor"), staleTime: 30_000 });

export function useTriage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status, note }: { id: string; status: Finding["status"]; note?: string }) =>
      api<Finding>(`/api/findings/${id}`, { method: "PATCH", json: { status, note } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["findings"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
}

export function useRunControl(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: "pause" | "resume" | "cancel") => api<Run>(`/api/runs/${runId}/${action}`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["run", runId] }),
  });
}

export function useGenerateReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, type, format }: { runId: string; type: string; format: string }) =>
      api<Report>(`/api/runs/${runId}/reports`, { method: "POST", json: { type, format } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reports"] }),
  });
}
