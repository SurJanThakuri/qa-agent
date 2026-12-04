import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, ListChecks, Play, RefreshCw, Save, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useApps, useSuites, useTestCases } from "@/lib/queries";
import type { Run, TestCaseRow } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, Field, Select } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { Tag } from "@/components/badges";
import { ValidationPanel, YamlEditor, useYamlValidation } from "@/components/YamlEditor";

export const TEMPLATE = `id: TC-100
title: Describe what this case verifies
platforms: [web]
tags: [smoke]
preconditions: Logged in as the test user
steps:
  - Log in as the test user
  - Open /cart.html
  - Click "Checkout"
expect:
  - The "Checkout" heading is shown
# explore_after: 10   # optional: explore N steps from the end state
`;

export function TestCasesPage() {
  const cases = useTestCases();
  const suites = useSuites();
  const apps = useApps();
  const qc = useQueryClient();
  const nav = useNavigate();
  const [selected, setSelected] = useState<TestCaseRow | null>(null);
  const [draft, setDraft] = useState<string>("");
  const [tagFilter, setTagFilter] = useState("");
  const [runApp, setRunApp] = useState("");
  const editing = selected !== null || draft !== "";
  const { validation, pending } = useYamlValidation(draft);

  const allTags = useMemo(() => Array.from(new Set((cases.data ?? []).flatMap((c) => c.tags))).sort(), [cases.data]);
  const shown = (cases.data ?? []).filter((c) => !tagFilter || c.tags.includes(tagFilter));

  const save = useMutation({
    mutationFn: () =>
      selected
        ? api<TestCaseRow>(`/api/test-cases/${selected.id}`, { method: "PUT", json: { yaml: draft } })
        : api<TestCaseRow>("/api/test-cases", { method: "POST", json: { yaml: draft } }),
    onSuccess: (row) => {
      qc.invalidateQueries({ queryKey: ["test-cases"] });
      qc.invalidateQueries({ queryKey: ["suites"] });
      setSelected(row);
      setDraft(row.yaml);
    },
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/api/test-cases/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["test-cases"] });
      setSelected(null);
      setDraft("");
    },
  });
  const sync = useMutation({
    mutationFn: () => api<{ loaded: number; suites: number; errors: { path: string; error: string }[] }>("/api/test-cases/sync", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["test-cases"] });
      qc.invalidateQueries({ queryKey: ["suites"] });
    },
  });
  const runCase = useMutation({
    mutationFn: (row: TestCaseRow) => {
      const app = apps.data?.find((a) => a.id === runApp) ?? apps.data?.find((a) => row.platforms.some((p) => a.platforms.includes(p)));
      if (!app) throw new Error("Create an app first (Apps page) to run this case against.");
      const platform = row.platforms.find((p) => app.platforms.includes(p) && p !== "ios");
      if (!platform) throw new Error(`App '${app.name}' is not configured for ${row.platforms.join("/")}.`);
      return api<Run>("/api/runs", { method: "POST", json: { app_id: app.id, platform, mode: "scripted", test_case_ids: [row.case_id] } });
    },
    onSuccess: (run) => nav(`/runs/${run.id}`),
  });

  const dirty = selected ? draft !== selected.yaml : draft.trim() !== "";

  return (
    <div>
      <PageHeader
        title="Test cases"
        description="Plain-English YAML test cases. Files in test_cases/ are synced; edits to file-backed cases are written back."
        actions={
          <>
            <Button variant="outline" onClick={() => sync.mutate()} disabled={sync.isPending}>
              <RefreshCw /> Sync folder
            </Button>
            <Button
              onClick={() => {
                setSelected(null);
                setDraft(TEMPLATE);
              }}
            >
              <FilePlus2 /> New test case
            </Button>
          </>
        }
      />
      {sync.data && (
        <p className="mb-3 text-xs text-fg-muted">
          Synced {sync.data.loaded} cases and {sync.data.suites} suites{sync.data.errors.length ? `, ${sync.data.errors.length} invalid files` : ""}.
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Cases</CardTitle>
              <Select aria-label="Filter by tag" className="h-7 text-xs" value={tagFilter} onChange={(e) => setTagFilter(e.target.value)}>
                <option value="">All tags</option>
                {allTags.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </Select>
            </CardHeader>
            {cases.error ? (
              <div className="p-3">
                <ErrorState error={cases.error} />
              </div>
            ) : !cases.data ? (
              <div className="p-3">
                <LoadingRows />
              </div>
            ) : shown.length === 0 ? (
              <div className="p-3">
                <EmptyState icon={<ListChecks className="size-6" />} title="No test cases" description="Write one in YAML or add files to test_cases/." />
              </div>
            ) : (
              <ul className="max-h-[520px] divide-y divide-border overflow-y-auto" data-testid="case-list">
                {shown.map((c) => (
                  <li key={c.id}>
                    <button
                      className={cn("w-full cursor-pointer px-3 py-2 text-left hover:bg-muted/60", selected?.id === c.id && "bg-muted")}
                      onClick={() => {
                        setSelected(c);
                        setDraft(c.yaml);
                      }}
                    >
                      <span className="flex items-center gap-2">
                        <span className="font-mono text-xs text-fg-muted">{c.case_id}</span>
                        <span className="flex-1 truncate text-sm">{c.title}</span>
                      </span>
                      <span className="mt-0.5 flex flex-wrap gap-1">
                        {c.platforms.map((p) => (
                          <Tag key={p}>{p}</Tag>
                        ))}
                        {c.tags.map((t) => (
                          <Tag key={t} className="text-accent">
                            #{t}
                          </Tag>
                        ))}
                        <span className="ml-auto text-[10px] text-fg-muted">
                          {c.source} · {timeAgo(c.updated_at)}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Suites</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 p-3">
              {!suites.data ? (
                <LoadingRows rows={2} />
              ) : suites.data.length === 0 ? (
                <p className="text-xs text-fg-muted">Define suites in test_cases/**/suites.yaml.</p>
              ) : (
                suites.data.map((s) => (
                  <div key={s.id} className="text-sm">
                    <p className="font-medium">
                      {s.name} <span className="text-xs text-fg-muted">({s.resolved_case_ids?.length ?? 0} cases)</span>
                    </p>
                    <p className="text-xs text-fg-muted">{s.description || [...s.tags.map((t) => `#${t}`), ...s.case_ids].join(", ")}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
        <Card>
          {!editing ? (
            <CardContent>
              <EmptyState
                title="Select a test case"
                description="Pick a case to edit it, or create a new one from the template."
                action={
                  <Button
                    size="sm"
                    onClick={() => {
                      setSelected(null);
                      setDraft(TEMPLATE);
                    }}
                  >
                    New test case
                  </Button>
                }
              />
            </CardContent>
          ) : (
            <>
              <CardHeader>
                <CardTitle>{selected ? `Edit ${selected.case_id}` : "New test case"}</CardTitle>
                <div className="flex items-center gap-2">
                  {dirty && <span className="text-xs text-amber-600">unsaved</span>}
                  {selected && (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label="Delete test case"
                      onClick={() => confirm(`Delete ${selected.case_id}?`) && del.mutate(selected.id)}
                    >
                      <Trash2 />
                    </Button>
                  )}
                  <Button size="sm" onClick={() => save.mutate()} disabled={!validation?.valid || save.isPending || !dirty} data-testid="save-case">
                    <Save /> {save.isPending ? "Saving…" : "Save"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="grid gap-4 xl:grid-cols-2">
                <YamlEditor value={draft} onChange={setDraft} errorLine={validation?.errors[0]?.line ?? null} />
                <div className="space-y-4">
                  <ValidationPanel validation={validation} pending={pending} />
                  {save.error && <ErrorState error={save.error} />}
                  {selected && (
                    <div className="space-y-2 border-t border-border pt-4">
                      <Field label="Run against" htmlFor="run-app">
                        <Select id="run-app" value={runApp} onChange={(e) => setRunApp(e.target.value)}>
                          <option value="">First matching app</option>
                          {apps.data?.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.name}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Button onClick={() => runCase.mutate(selected)} disabled={runCase.isPending || dirty} data-testid="run-case">
                        <Play /> Run this case
                      </Button>
                      {dirty && <p className="text-xs text-fg-muted">Save your changes before running.</p>}
                      {runCase.error && <ErrorState error={runCase.error} />}
                    </div>
                  )}
                </div>
              </CardContent>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
