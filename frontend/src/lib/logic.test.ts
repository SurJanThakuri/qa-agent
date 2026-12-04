import { canAdvance, type WizardState } from "@/pages/NewRun";
import { configFromForm, emptyForm, formFromConfig } from "@/pages/Apps";
import { initialStream, streamReducer } from "@/lib/useRunStream";
import { messageFrom } from "@/lib/api";
import { pct, scaleBounds, splitList, timeAgo, usd } from "@/lib/utils";
import type { AppRow, Run } from "@/lib/types";

const base: WizardState = {
  appId: "",
  platform: "",
  mode: "",
  charter: "",
  caseIds: [],
  tags: "",
  suite: "",
  maxSteps: 40,
  maxMinutes: 15,
  maxCost: 2,
  hybridSteps: 10,
  persona: "",
  llm: "",
};
const app = { id: "a1", platforms: ["web"] } as unknown as AppRow;

describe("wizard step gating", () => {
  it("requires an app, a supported platform and a mode", () => {
    expect(canAdvance(0, base)).toBe(false);
    expect(canAdvance(0, { ...base, appId: "a1" })).toBe(true);
    expect(canAdvance(1, { ...base, platform: "web" }, app)).toBe(true);
    expect(canAdvance(1, { ...base, platform: "android" }, app)).toBe(false);
    expect(canAdvance(1, { ...base, platform: "ios" }, app)).toBe(false);
    expect(canAdvance(2, base)).toBe(false);
    expect(canAdvance(2, { ...base, mode: "explore" })).toBe(true);
  });

  it("requires test cases, tags or a suite for scripted/hybrid but not for exploration", () => {
    expect(canAdvance(3, { ...base, mode: "explore" })).toBe(true);
    expect(canAdvance(3, { ...base, mode: "scripted" })).toBe(false);
    expect(canAdvance(3, { ...base, mode: "scripted", caseIds: ["TC-1"] })).toBe(true);
    expect(canAdvance(3, { ...base, mode: "hybrid", tags: " smoke " })).toBe(true);
    expect(canAdvance(3, { ...base, mode: "hybrid", suite: "checkout" })).toBe(true);
  });

  it("validates budgets", () => {
    expect(canAdvance(4, base)).toBe(true);
    expect(canAdvance(4, { ...base, maxSteps: 0 })).toBe(false);
    expect(canAdvance(4, { ...base, maxCost: -1 })).toBe(false);
  });
});

describe("app form <-> config", () => {
  it("round-trips and converts lists", () => {
    const f = {
      ...emptyForm(),
      name: " shop ",
      base_url: "http://127.0.0.1:8765",
      start_path: "/login.html",
      allowed_hosts: "a.example.com,\n b.example.com",
      keywords: "delete, deactivate",
      accounts: [{ name: "shopper", username_env: "QA_U", password_env: "QA_P", description: "" }],
    };
    const c = configFromForm(f);
    expect(c.name).toBe("shop");
    expect(c.platforms).toEqual(["web"]);
    expect(c.web?.allowed_hosts).toEqual(["a.example.com", "b.example.com"]);
    expect(c.android).toBeNull();
    expect(c.destructive.keywords).toEqual(["delete", "deactivate"]);
    expect(c.test_accounts[0]).toMatchObject({ username_env: "QA_U", password_env: "QA_P" });
    const back = formFromConfig(c);
    expect(back.allowed_hosts).toBe("a.example.com, b.example.com");
    expect(back.accounts[0].password_env).toBe("QA_P");
  });
});

describe("run stream reducer", () => {
  const run = { id: "r1", status: "running", stats: { steps: 1, max_steps: 10 }, budgets: { max_steps: 10 }, case_results: [], pending_approvals: [] } as unknown as Run;
  it("applies snapshot, steps, findings, approvals and finish", () => {
    let s = streamReducer(initialStream, { type: "snapshot", run, steps: [], findings: [], app_map: { nodes: [], edges: [] } });
    expect(s.run?.id).toBe("r1");
    expect(s.budget.max_steps).toBe(10);
    s = streamReducer(s, { type: "step", step: { index: 1, description: "a" }, budget: { steps: 1, max_steps: 10 } });
    s = streamReducer(s, { type: "step", step: { index: 1, description: "a2" } });
    expect(s.steps).toHaveLength(1);
    expect(s.steps[0].description).toBe("a2");
    s = streamReducer(s, { type: "finding", finding: { id: "f1", title: "x", severity: "major" } });
    s = streamReducer(s, { type: "finding_updated", finding: { id: "f1", title: "x", severity: "critical" } });
    expect(s.findings).toHaveLength(1);
    expect(s.findings[0].severity).toBe("critical");
    s = streamReducer(s, { type: "approval_request", request: { id: "q1", description: "Tap Delete" } });
    expect(s.approvals).toHaveLength(1);
    s = streamReducer(s, { type: "approval_resolved", id: "q1", approved: false });
    expect(s.approvals).toHaveLength(0);
    s = streamReducer(s, { type: "status", status: "paused" });
    expect(s.run?.status).toBe("paused");
    s = streamReducer(s, { type: "case_result", result: { case_id: "TC-1", status: "passed" } });
    s = streamReducer(s, { type: "case_result", result: { case_id: "TC-1", status: "failed" } });
    expect(s.cases).toHaveLength(1);
    s = streamReducer(s, { type: "run_finished", status: "completed", summary: "done" });
    expect(s.run?.status).toBe("completed");
    expect(s.run?.summary).toBe("done");
  });
});

describe("utils", () => {
  it("scales bounds", () => {
    expect(scaleBounds({ x: 10, y: 20, width: 30, height: 40 }, { width: 100, height: 200 }, { width: 50, height: 100 })).toEqual({
      left: 5,
      top: 10,
      width: 15,
      height: 20,
    });
    expect(scaleBounds({ x: 1, y: 1, width: 1, height: 1 }, { width: 0, height: 0 }, { width: 5, height: 5 }).width).toBe(0);
  });
  it("formats", () => {
    expect(pct(5, 10)).toBe(50);
    expect(pct(50, 10)).toBe(100);
    expect(pct(1, 0)).toBe(0);
    expect(usd(1.234)).toBe("$1.23");
    expect(splitList("a, b,,c\nd")).toEqual(["a", "b", "c", "d"]);
    expect(timeAgo(100, 130)).toBe("30s ago");
    expect(timeAgo(0)).toBe("—");
  });
  it("formats API error details", () => {
    expect(messageFrom("nope", "x")).toBe("nope");
    expect(messageFrom([{ loc: ["body", "name"], msg: "required" }], "x")).toBe("body.name: required");
    expect(messageFrom({}, "fallback")).toBe("fallback");
  });
});
