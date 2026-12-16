import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronLeft, ChevronRight, Play } from "lucide-react";
import { api } from "@/lib/api";
import { useApps, useSettings, useSuites, useTestCases } from "@/lib/queries";
import type { AppRow, Platform, Run } from "@/lib/types";
import { PERSONAS } from "@/lib/types";
import { cn, splitList } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { Tag } from "@/components/badges";

export type Mode = "explore" | "scripted" | "hybrid";
export interface WizardState {
  appId: string;
  platform: Platform | "";
  mode: Mode | "";
  charter: string;
  caseIds: string[];
  tags: string;
  suite: string;
  maxSteps: number;
  maxMinutes: number;
  maxCost: number;
  hybridSteps: number;
  persona: string;
  llm: "" | "anthropic" | "openrouter" | "heuristic";
}

export const STEPS = ["App", "Platform", "Mode", "Goal", "Budget", "Persona & model", "Review"] as const;

/** Whether the wizard may advance past ``step`` (0-based). Exported for tests. */
export function canAdvance(step: number, s: WizardState, app?: AppRow): boolean {
  switch (step) {
    case 0:
      return !!s.appId;
    case 1:
      return !!s.platform && s.platform !== "ios" && (!app || app.platforms.includes(s.platform));
    case 2:
      return !!s.mode;
    case 3:
      if (s.mode === "explore") return true;
      return s.caseIds.length > 0 || splitList(s.tags).length > 0 || !!s.suite;
    case 4:
      return s.maxSteps >= 1 && s.maxMinutes > 0 && s.maxCost >= 0;
    default:
      return true;
  }
}

const MODES: { id: Mode; title: string; body: string }[] = [
  { id: "explore", title: "Exploratory", body: "Charter-driven, coverage-guided exploration that tries to break things." },
  { id: "scripted", title: "Scripted", body: "Run plain-English YAML test cases with per-step pass/fail evidence." },
  { id: "hybrid", title: "Hybrid", body: "Run test cases, then explore from each end state (explore_after)." },
];

function Choice({ selected, disabled, onClick, children, testId }: { selected: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode; testId?: string }) {
  return (
    <button
      type="button"
      data-testid={testId}
      disabled={disabled}
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "flex w-full cursor-pointer flex-col items-start gap-1 rounded-lg border border-border bg-panel p-3 text-left transition-colors hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50",
        selected && "border-accent ring-1 ring-accent",
      )}
    >
      {children}
    </button>
  );
}

export function NewRunPage() {
  const [params] = useSearchParams();
  const apps = useApps();
  const cases = useTestCases();
  const suites = useSuites();
  const settings = useSettings();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [s, setS] = useState<WizardState>({
    appId: params.get("app") ?? "",
    platform: "",
    mode: (params.get("mode") as Mode) || "",
    charter: "",
    caseIds: params.get("case") ? [params.get("case")!] : [],
    tags: "",
    suite: "",
    maxSteps: 40,
    maxMinutes: 15,
    maxCost: 2,
    hybridSteps: 10,
    persona: "",
    llm: "",
  });
  const set = <K extends keyof WizardState>(k: K, v: WizardState[K]) => setS((x) => ({ ...x, [k]: v }));
  const app = useMemo(() => apps.data?.find((a) => a.id === s.appId), [apps.data, s.appId]);

  useEffect(() => {
    if (app) {
      setS((x) => ({
        ...x,
        platform: x.platform && app.platforms.includes(x.platform as Platform) ? x.platform : app.platforms[0] ?? "",
        maxSteps: app.config.budgets?.max_steps ?? x.maxSteps,
        maxMinutes: app.config.budgets?.max_minutes ?? x.maxMinutes,
        maxCost: app.config.budgets?.max_cost_usd ?? x.maxCost,
      }));
    }
  }, [app]);

  const start = useMutation({
    mutationFn: () =>
      api<Run>("/api/runs", {
        method: "POST",
        json: {
          app_id: s.appId,
          platform: s.platform,
          mode: s.mode,
          charter: s.charter,
          test_case_ids: s.mode === "explore" ? [] : s.caseIds,
          tags: s.mode === "explore" ? [] : splitList(s.tags),
          suite: s.mode === "explore" ? null : s.suite || null,
          budgets: { max_steps: s.maxSteps, max_minutes: s.maxMinutes, max_cost_usd: s.maxCost },
          persona: s.persona || null,
          llm: s.llm || null,
          hybrid_explore_steps: s.hybridSteps,
        },
      }),
    onSuccess: (run) => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      nav(`/runs/${run.id}`);
    },
  });

  const casesForPlatform = (cases.data ?? []).filter((c) => !s.platform || c.platforms.includes(s.platform as Platform));
  const ok = canAdvance(step, s, app);

  if (apps.data && apps.data.length === 0)
    return (
      <div>
        <PageHeader title="New run" />
        <EmptyState title="No apps configured" description="Create an app first, then come back to start a run." action={<Button onClick={() => nav("/apps")}>Go to apps</Button>} />
      </div>
    );

  return (
    <div className="max-w-3xl">
      <PageHeader title="New run" description="Configure a run step by step." />
      <ol className="mb-5 flex flex-wrap gap-1" aria-label="Wizard steps">
        {STEPS.map((label, i) => (
          <li key={label}>
            <button
              type="button"
              disabled={i > step && !STEPS.slice(0, i).every((_, j) => canAdvance(j, s, app))}
              onClick={() => setStep(i)}
              aria-current={i === step ? "step" : undefined}
              className={cn(
                "flex cursor-pointer items-center gap-1.5 rounded-full px-2.5 py-1 text-xs disabled:cursor-not-allowed disabled:opacity-40",
                i === step ? "bg-accent text-accent-fg" : i < step ? "bg-muted text-fg" : "text-fg-muted",
              )}
            >
              {i < step ? <Check className="size-3" /> : <span className="tabular-nums">{i + 1}</span>}
              {label}
            </button>
          </li>
        ))}
      </ol>
      <Card className="p-5">
        {step === 0 &&
          (!apps.data ? (
            <LoadingRows />
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              {apps.data.map((a) => (
                <Choice key={a.id} selected={s.appId === a.id} onClick={() => set("appId", a.id)} testId={`pick-app-${a.name}`}>
                  <span className="font-medium">{a.name}</span>
                  <span className="text-xs text-fg-muted">{a.config.web?.base_url ?? a.config.android?.package}</span>
                </Choice>
              ))}
            </div>
          ))}
        {step === 1 && (
          <div className="grid gap-2 sm:grid-cols-3">
            {(["web", "android", "ios"] as Platform[]).map((p) => {
              const supported = p !== "ios" && !!app?.platforms.includes(p);
              return (
                <Choice key={p} selected={s.platform === p} disabled={!supported} onClick={() => set("platform", p)} testId={`pick-platform-${p}`}>
                  <span className="font-medium capitalize">{p === "ios" ? "iOS" : p}</span>
                  <span className="text-xs text-fg-muted">
                    {p === "ios" ? "Coming soon" : supported ? "Configured" : "Not configured for this app"}
                  </span>
                </Choice>
              );
            })}
          </div>
        )}
        {step === 2 && (
          <div className="grid gap-2 sm:grid-cols-3">
            {MODES.map((m) => (
              <Choice key={m.id} selected={s.mode === m.id} onClick={() => set("mode", m.id)} testId={`pick-mode-${m.id}`}>
                <span className="font-medium">{m.title}</span>
                <span className="text-xs text-fg-muted">{m.body}</span>
              </Choice>
            ))}
          </div>
        )}
        {step === 3 && (
          <div className="space-y-4">
            {s.mode !== "scripted" && (
              <Field label={s.mode === "hybrid" ? "Charter for the final exploration (optional)" : "Charter"} htmlFor="charter" hint="Leave empty to explore the whole app as a new user.">
                <Textarea
                  id="charter"
                  rows={3}
                  value={s.charter}
                  onChange={(e) => set("charter", e.target.value)}
                  placeholder="Explore checkout as a new user, try to break it."
                />
              </Field>
            )}
            {s.mode !== "explore" && (
              <>
                <div>
                  <p className="mb-1.5 text-xs font-medium text-fg-muted">Test cases ({s.platform})</p>
                  {!cases.data ? (
                    <LoadingRows rows={2} />
                  ) : casesForPlatform.length === 0 ? (
                    <p className="text-xs text-fg-muted">No test cases for this platform. Create one on the Test cases page.</p>
                  ) : (
                    <div className="max-h-60 space-y-1 overflow-y-auto rounded-md border border-border p-2">
                      {casesForPlatform.map((c) => (
                        <label key={c.id} className="flex items-center gap-2 rounded px-1 py-0.5 text-sm hover:bg-muted">
                          <input
                            type="checkbox"
                            checked={s.caseIds.includes(c.case_id)}
                            onChange={(e) =>
                              set("caseIds", e.target.checked ? [...s.caseIds, c.case_id] : s.caseIds.filter((x) => x !== c.case_id))
                            }
                          />
                          <span className="font-mono text-xs text-fg-muted">{c.case_id}</span>
                          <span className="flex-1 truncate">{c.title}</span>
                          {c.tags.map((t) => (
                            <Tag key={t}>{t}</Tag>
                          ))}
                        </label>
                      ))}
                    </div>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="…or by tags" htmlFor="tags" hint="Comma-separated, e.g. smoke, checkout">
                    <Input id="tags" value={s.tags} onChange={(e) => set("tags", e.target.value)} />
                  </Field>
                  <Field label="…or a suite" htmlFor="suite">
                    <Select id="suite" value={s.suite} onChange={(e) => set("suite", e.target.value)}>
                      <option value="">—</option>
                      {suites.data?.map((x) => (
                        <option key={x.id} value={x.name}>
                          {x.name} ({x.resolved_case_ids?.length ?? 0})
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                {s.mode === "hybrid" && (
                  <Field label="Exploration steps after each case" htmlFor="hybrid" hint="Used when a case has no explore_after of its own.">
                    <Input id="hybrid" type="number" min={0} value={s.hybridSteps} onChange={(e) => set("hybridSteps", Number(e.target.value))} />
                  </Field>
                )}
              </>
            )}
          </div>
        )}
        {step === 4 && (
          <div className="grid grid-cols-3 gap-3">
            <Field label="Max steps" htmlFor="max-steps">
              <Input id="max-steps" type="number" min={1} value={s.maxSteps} onChange={(e) => set("maxSteps", Number(e.target.value))} />
            </Field>
            <Field label="Max minutes" htmlFor="max-minutes">
              <Input id="max-minutes" type="number" min={1} value={s.maxMinutes} onChange={(e) => set("maxMinutes", Number(e.target.value))} />
            </Field>
            <Field label="Max cost (USD)" htmlFor="max-cost">
              <Input id="max-cost" type="number" min={0} step="0.1" value={s.maxCost} onChange={(e) => set("maxCost", Number(e.target.value))} />
            </Field>
          </div>
        )}
        {step === 5 && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Persona (optional)" htmlFor="persona">
              <Select id="persona" value={s.persona} onChange={(e) => set("persona", e.target.value)}>
                {PERSONAS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Agent"
              htmlFor="llm"
              hint={
                settings.data && !settings.data.api_key_present && !settings.data.openrouter_key_present
                  ? "No AI key set — using the offline heuristic explorer."
                  : `Default: ${settings.data?.effective_llm ?? "auto"}`
              }
            >
              <Select id="llm" value={s.llm} onChange={(e) => set("llm", e.target.value as WizardState["llm"])}>
                <option value="">Auto (best available)</option>
                <option value="anthropic" disabled={settings.data ? !settings.data.api_key_present : false}>
                  Claude ({settings.data?.model ?? "model"})
                </option>
                <option value="openrouter" disabled={settings.data ? !settings.data.openrouter_key_present : false}>
                  OpenRouter ({settings.data?.openrouter_model ?? "model"})
                </option>
                <option value="heuristic">Offline heuristic explorer</option>
              </Select>
            </Field>
          </div>
        )}
        {step === 6 && (
          <dl className="grid grid-cols-[160px_1fr] gap-y-2 text-sm">
            <dt className="text-fg-muted">App</dt>
            <dd>{app?.name}</dd>
            <dt className="text-fg-muted">Platform</dt>
            <dd>{s.platform}</dd>
            <dt className="text-fg-muted">Mode</dt>
            <dd>{MODES.find((m) => m.id === s.mode)?.title}</dd>
            {s.mode !== "scripted" && (
              <>
                <dt className="text-fg-muted">Charter</dt>
                <dd>{s.charter || <span className="text-fg-muted">Default: explore the whole app</span>}</dd>
              </>
            )}
            {s.mode !== "explore" && (
              <>
                <dt className="text-fg-muted">Test cases</dt>
                <dd>{[...s.caseIds, ...splitList(s.tags).map((t) => `tag:${t}`), ...(s.suite ? [`suite:${s.suite}`] : [])].join(", ")}</dd>
              </>
            )}
            <dt className="text-fg-muted">Budget</dt>
            <dd>
              {s.maxSteps} steps · {s.maxMinutes} min · ${s.maxCost.toFixed(2)}
            </dd>
            <dt className="text-fg-muted">Persona / agent</dt>
            <dd>
              {PERSONAS.find((p) => p.id === s.persona)?.label} · {s.llm || "auto"}
            </dd>
          </dl>
        )}
        {start.error && (
          <div className="mt-4">
            <ErrorState error={start.error} />
          </div>
        )}
        <div className="mt-6 flex items-center justify-between border-t border-border pt-4">
          <Button variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>
            <ChevronLeft /> Back
          </Button>
          {step < STEPS.length - 1 ? (
            <Button disabled={!ok} onClick={() => setStep(step + 1)}>
              Next <ChevronRight />
            </Button>
          ) : (
            <Button disabled={start.isPending} onClick={() => start.mutate()} data-testid="start-run">
              <Play /> {start.isPending ? "Starting…" : "Start run"}
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}
