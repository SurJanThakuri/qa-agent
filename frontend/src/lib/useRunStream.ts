import { useEffect, useReducer, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { wsUrl } from "@/lib/api";
import type { Approval, Budget, CaseResult, Finding, Graph, Run, Step } from "@/lib/types";

export interface StreamState {
  connected: boolean;
  run: Run | null;
  steps: Step[];
  findings: Finding[];
  graph: Graph | null;
  budget: Partial<Budget>;
  approvals: Approval[];
  cases: CaseResult[];
  log: { level: string; message: string; at: number }[];
  error: string | null;
}

export type StreamEvent = { type: string; [k: string]: any };

export const initialStream: StreamState = {
  connected: false,
  run: null,
  steps: [],
  findings: [],
  graph: null,
  budget: {},
  approvals: [],
  cases: [],
  log: [],
  error: null,
};

/** Pure reducer for run-stream events (unit-tested). */
export function streamReducer(state: StreamState, ev: StreamEvent): StreamState {
  switch (ev.type) {
    case "connected":
      return { ...state, connected: true, error: null };
    case "disconnected":
      return { ...state, connected: false };
    case "snapshot": {
      const run = ev.run as Run;
      return {
        ...state,
        run,
        steps: ev.steps ?? [],
        findings: ev.findings ?? [],
        graph: ev.app_map ?? null,
        budget: { ...(run.stats ?? {}), ...run.budgets, ...pickBudget(run) },
        approvals: run.pending_approvals ?? [],
        cases: run.case_results ?? [],
      };
    }
    case "step": {
      const step = ev.step as Step;
      const steps = state.steps.some((s) => s.index === step.index)
        ? state.steps.map((s) => (s.index === step.index ? step : s))
        : [...state.steps, step];
      return { ...state, steps, budget: ev.budget ? { ...state.budget, ...ev.budget } : state.budget };
    }
    case "finding":
    case "finding_updated": {
      const f = ev.finding as Finding;
      const exists = state.findings.some((x) => x.id === f.id);
      const findings = exists
        ? state.findings.map((x) => (x.id === f.id ? { ...x, ...f } : x))
        : [...state.findings, { ...f, status: f.status ?? "new" }];
      return { ...state, findings };
    }
    case "status":
      return state.run ? { ...state, run: { ...state.run, status: ev.status } } : state;
    case "approval_request":
      return { ...state, approvals: [...state.approvals.filter((a) => a.id !== ev.request.id), ev.request] };
    case "approval_resolved":
      return { ...state, approvals: state.approvals.filter((a) => a.id !== ev.id) };
    case "case_result":
      return { ...state, cases: [...state.cases.filter((c) => c.case_id !== ev.result.case_id), ev.result] };
    case "app_map":
      return { ...state, graph: ev.graph };
    case "artifacts":
      return state.run ? { ...state, run: { ...state.run, artifacts: { ...ev, type: undefined } as any } } : state;
    case "log":
      return { ...state, log: [...state.log.slice(-49), { level: ev.level, message: ev.message, at: Date.now() }] };
    case "run_finished":
      return state.run
        ? { ...state, run: { ...state.run, status: ev.status, error: ev.error ?? null, summary: ev.summary ?? state.run.summary, active: false } }
        : state;
    case "error":
      return { ...state, error: ev.message };
    default:
      return state;
  }
}

function pickBudget(run: Run): Partial<Budget> {
  const s = run.stats ?? {};
  return {
    steps: s.steps ?? 0,
    max_steps: s.max_steps ?? run.budgets?.max_steps,
    minutes: s.minutes ?? 0,
    max_minutes: s.max_minutes ?? run.budgets?.max_minutes,
    cost_usd: s.cost_usd ?? 0,
    max_cost_usd: s.max_cost_usd ?? run.budgets?.max_cost_usd,
    screens: s.screens,
    screens_total: s.screens_total,
  };
}

/** Subscribe to /api/ws/runs/{id}; reconnects with backoff while the run is live. */
export function useRunStream(runId: string | undefined): StreamState {
  const [state, dispatch] = useReducer(streamReducer, initialStream);
  const qc = useQueryClient();
  const finished = useRef(false);

  useEffect(() => {
    if (!runId) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    finished.current = false;

    const connect = () => {
      ws = new WebSocket(wsUrl(`/api/ws/runs/${runId}`));
      ws.onopen = () => {
        retry = 0;
        dispatch({ type: "connected" });
      };
      ws.onmessage = (m) => {
        try {
          const ev = JSON.parse(m.data) as StreamEvent;
          if (ev.type === "ping") return;
          dispatch(ev);
          if (ev.type === "run_finished") {
            finished.current = true;
            qc.invalidateQueries({ queryKey: ["run", runId] });
            qc.invalidateQueries({ queryKey: ["runs"] });
            qc.invalidateQueries({ queryKey: ["overview"] });
          }
          if (ev.type === "finding") qc.invalidateQueries({ queryKey: ["findings"] });
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onclose = () => {
        dispatch({ type: "disconnected" });
        if (closed || finished.current) return;
        retry += 1;
        timer = setTimeout(connect, Math.min(1000 * 2 ** retry, 10000));
      };
    };
    connect();
    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      ws?.close();
    };
  }, [runId, qc]);

  return state;
}
