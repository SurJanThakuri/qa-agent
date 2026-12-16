import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleAlert, CircleMinus, KeyRound } from "lucide-react";
import { api, getApiBase, getApiToken, setApiBase, setApiToken } from "@/lib/api";
import { useDoctor, useSettings } from "@/lib/queries";
import type { Settings } from "@/lib/types";
import { useTheme, type Theme } from "@/lib/theme";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, Field, Input, Select } from "@/components/ui/primitives";
import { ErrorState, LoadingRows, PageHeader } from "@/components/states";

export function SettingsPage() {
  const settings = useSettings();
  const doctor = useDoctor();
  const { theme, setTheme } = useTheme();
  const qc = useQueryClient();
  const [form, setForm] = useState<Partial<Settings>>({});
  const [apiToken, setApiTokenState] = useState(() => getApiToken());
  const [tokenSaved, setTokenSaved] = useState(false);
  const [apiBase, setApiBaseState] = useState(() => getApiBase());
  const [apiBaseSaved, setApiBaseSaved] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [keySaved, setKeySaved] = useState<"saved" | "cleared" | null>(null);
  const [orKey, setOrKey] = useState("");
  const [orKeySaved, setOrKeySaved] = useState<"saved" | "cleared" | null>(null);
  useEffect(() => {
    if (settings.data) setForm(settings.data);
  }, [settings.data]);
  const save = useMutation({
    mutationFn: () =>
      api<Settings>("/api/settings", {
        method: "PUT",
        json: {
          model: form.model,
          effort: form.effort,
          llm: form.llm,
          default_max_steps: Number(form.default_max_steps),
          default_max_minutes: Number(form.default_max_minutes),
          default_max_cost_usd: Number(form.default_max_cost_usd),
          fail_on_severity: form.fail_on_severity,
          theme,
          openrouter_model: form.openrouter_model,
          openrouter_base_url: form.openrouter_base_url,
        },
      }),
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s);
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setForm((f) => ({ ...f, [k]: v }));

  const saveKey = useMutation({
    mutationFn: (value: string) =>
      api<Settings>("/api/settings", { method: "PUT", json: { anthropic_api_key: value } }),
    onSuccess: (s, value) => {
      qc.setQueryData(["settings"], s);
      setApiKey("");
      setKeySaved(value ? "saved" : "cleared");
      qc.invalidateQueries({ queryKey: ["overview"] });
      qc.invalidateQueries({ queryKey: ["doctor"] });
    },
  });

  const saveOrKey = useMutation({
    mutationFn: (value: string) =>
      api<Settings>("/api/settings", { method: "PUT", json: { openrouter_api_key: value } }),
    onSuccess: (s, value) => {
      qc.setQueryData(["settings"], s);
      setOrKey("");
      setOrKeySaved(value ? "saved" : "cleared");
      qc.invalidateQueries({ queryKey: ["overview"] });
      qc.invalidateQueries({ queryKey: ["doctor"] });
    },
  });

  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader
        title="Settings"
        description="Model, API key, budgets and appearance. The key and preferences are stored on this device."
      />
      {settings.error && <ErrorState error={settings.error} />}
      <Card>
        <CardHeader>
          <CardTitle>Anthropic API</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {!settings.data ? (
            <LoadingRows rows={2} />
          ) : (
            <>
              <p className="flex items-center gap-2 text-sm" data-testid="api-key-status">
                {settings.data.api_key_present ? (
                  <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <KeyRound className="size-4 text-amber-600 dark:text-amber-400" />
                )}
                {settings.data.api_key_present ? (
                  <span className="text-emerald-700 dark:text-emerald-300">
                    API key configured
                    {settings.data.api_key_hint && <span className="font-mono"> {settings.data.api_key_hint}</span>}
                    {settings.data.api_key_source === "settings" && " — saved in this app"}
                    {settings.data.api_key_source === "env" && " — from ANTHROPIC_API_KEY in your environment"}
                  </span>
                ) : (
                  <span className="text-amber-700 dark:text-amber-300">
                    No API key yet — runs use the offline heuristic explorer. Paste your Anthropic key below to let the agent
                    think for itself.
                  </span>
                )}
              </p>
              <div className="flex items-end gap-2">
                <Field label="Anthropic API key" htmlFor="anthropic-key" className="flex-1">
                  <Input
                    id="anthropic-key"
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    value={apiKey}
                    onChange={(e) => {
                      setApiKey(e.target.value);
                      setKeySaved(null);
                    }}
                    placeholder={settings.data.api_key_present ? "•••••••• (enter a new key to replace)" : "sk-ant-…"}
                  />
                </Field>
                <Button
                  variant="secondary"
                  disabled={!apiKey.trim() || saveKey.isPending}
                  onClick={() => saveKey.mutate(apiKey.trim())}
                >
                  {saveKey.isPending ? "Saving…" : "Save key"}
                </Button>
                {settings.data.api_key_source === "settings" && (
                  <Button variant="ghost" disabled={saveKey.isPending} onClick={() => saveKey.mutate("")}>
                    Remove
                  </Button>
                )}
              </div>
              <p className="text-xs text-fg-muted">
                Stored on this device in <code className="font-mono">data/settings.json</code>; only sent to
                api.anthropic.com. Never committed to git and never shown again after saving.
              </p>
              {keySaved === "saved" && (
                <div className="flex items-center gap-2 text-xs text-emerald-600">
                  <CheckCircle2 className="size-3.5" /> API key saved.
                </div>
              )}
              {keySaved === "cleared" && <span className="text-xs text-fg-muted">API key removed.</span>}
              {saveKey.error && <ErrorState error={saveKey.error} />}
              <div className="grid grid-cols-3 gap-3">
                <Field label="Model" htmlFor="model">
                  <Input id="model" className="font-mono" value={form.model ?? ""} onChange={(e) => set("model", e.target.value)} />
                </Field>
                <Field label="Effort" htmlFor="effort">
                  <Select id="effort" value={form.effort ?? "low"} onChange={(e) => set("effort", e.target.value)}>
                    {["low", "medium", "high", "xhigh", "max"].map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Agent mode" htmlFor="llm-mode">
                  <Select id="llm-mode" value={form.llm ?? "auto"} onChange={(e) => set("llm", e.target.value)}>
                    <option value="auto">auto</option>
                    <option value="anthropic">anthropic</option>
                    <option value="openrouter">openrouter</option>
                    <option value="heuristic">heuristic (offline)</option>
                  </Select>
                </Field>
              </div>
            </>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>OpenRouter (free models)</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {!settings.data ? (
            <LoadingRows rows={2} />
          ) : (
            <>
              <p className="flex items-center gap-2 text-sm" data-testid="or-key-status">
                {settings.data.openrouter_key_present ? (
                  <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <KeyRound className="size-4 text-amber-600 dark:text-amber-400" />
                )}
                {settings.data.openrouter_key_present ? (
                  <span className="text-emerald-700 dark:text-emerald-300">
                    OpenRouter key configured
                    {settings.data.openrouter_key_hint && <span className="font-mono"> {settings.data.openrouter_key_hint}</span>}
                    {settings.data.openrouter_key_source === "settings" && " — saved in this app"}
                    {settings.data.openrouter_key_source === "env" && " — from OPENROUTER_API_KEY in your environment"}
                  </span>
                ) : (
                  <span className="text-amber-700 dark:text-amber-300">
                    No OpenRouter key yet. Add one to use OpenRouter models (including free ones).
                  </span>
                )}
              </p>
              <div className="flex items-end gap-2">
                <Field label="OpenRouter API key" htmlFor="openrouter-key" className="flex-1">
                  <Input
                    id="openrouter-key"
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    value={orKey}
                    onChange={(e) => {
                      setOrKey(e.target.value);
                      setOrKeySaved(null);
                    }}
                    placeholder={settings.data.openrouter_key_present ? "•••••••• (enter a new key to replace)" : "sk-or-…"}
                  />
                </Field>
                <Button
                  variant="secondary"
                  disabled={!orKey.trim() || saveOrKey.isPending}
                  onClick={() => saveOrKey.mutate(orKey.trim())}
                >
                  {saveOrKey.isPending ? "Saving…" : "Save key"}
                </Button>
                {settings.data.openrouter_key_source === "settings" && (
                  <Button variant="ghost" disabled={saveOrKey.isPending} onClick={() => saveOrKey.mutate("")}>
                    Remove
                  </Button>
                )}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="OpenRouter model" htmlFor="or-model" hint="Free models end with :free. Browse openrouter.ai/models?max_price=0">
                  <Input
                    id="or-model"
                    className="font-mono"
                    value={form.openrouter_model ?? ""}
                    onChange={(e) => set("openrouter_model", e.target.value)}
                    placeholder="meta-llama/llama-3.3-8b-instruct:free"
                  />
                </Field>
                <Field label="Base URL" htmlFor="or-base">
                  <Input
                    id="or-base"
                    className="font-mono"
                    value={form.openrouter_base_url ?? ""}
                    onChange={(e) => set("openrouter_base_url", e.target.value)}
                    placeholder="https://openrouter.ai/api/v1"
                  />
                </Field>
              </div>
              <p className="text-xs text-fg-muted">
                Get a key at <span className="font-mono">openrouter.ai/keys</span>. Free models work with a key but have rate limits.
                Vision/screenshots only work on vision-capable models; otherwise the agent uses the UI tree.
              </p>
              {orKeySaved === "saved" && (
                <div className="flex items-center gap-2 text-xs text-emerald-600">
                  <CheckCircle2 className="size-3.5" /> OpenRouter key saved.
                </div>
              )}
              {orKeySaved === "cleared" && <span className="text-xs text-fg-muted">OpenRouter key removed.</span>}
              {saveOrKey.error && <ErrorState error={saveOrKey.error} />}
            </>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Defaults</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field label="Max steps" htmlFor="d-steps">
            <Input id="d-steps" type="number" value={form.default_max_steps ?? ""} onChange={(e) => set("default_max_steps", Number(e.target.value))} />
          </Field>
          <Field label="Max minutes" htmlFor="d-min">
            <Input id="d-min" type="number" value={form.default_max_minutes ?? ""} onChange={(e) => set("default_max_minutes", Number(e.target.value))} />
          </Field>
          <Field label="Max cost (USD)" htmlFor="d-cost">
            <Input id="d-cost" type="number" step="0.1" value={form.default_max_cost_usd ?? ""} onChange={(e) => set("default_max_cost_usd", Number(e.target.value))} />
          </Field>
          <Field label="CI fails on" htmlFor="fail-on">
            <Select id="fail-on" value={form.fail_on_severity ?? "major"} onChange={(e) => set("fail_on_severity", e.target.value)}>
              {["critical", "major", "minor", "trivial"].map((x) => (
                <option key={x} value={x}>
                  {x}+
                </option>
              ))}
            </Select>
          </Field>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Appearance</CardTitle>
        </CardHeader>
        <CardContent>
          <Field label="Theme" htmlFor="theme">
            <Select id="theme" className="w-48" value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
              <option value="system">System</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </Select>
          </Field>
        </CardContent>
      </Card>
      <div className="flex items-center gap-3">
        <Button onClick={() => save.mutate()} disabled={save.isPending || !settings.data}>
          {save.isPending ? "Saving…" : "Save settings"}
        </Button>
        {save.isSuccess && <span className="text-xs text-emerald-600">Saved.</span>}
        {save.error && <ErrorState error={save.error} />}
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Dashboard connection</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-fg-muted">
            For a split deploy (Vercel frontend + tunnel/backend), set the backend URL. Leave empty when the dashboard is served by the
            backend itself. The token is only needed when you reach the server from another machine or a tunnel (local{" "}
            <code className="font-mono">127.0.0.1</code> access skips it).
          </p>
          <div className="flex items-end gap-2">
            <Field label="Backend API URL" htmlFor="api-base" className="flex-1">
              <Input
                id="api-base"
                value={apiBase}
                onChange={(e) => {
                  setApiBaseState(e.target.value);
                  setApiBaseSaved(false);
                }}
                placeholder="https://your-tunnel.trycloudflare.com (empty = same origin)"
              />
            </Field>
            <Button
              variant="secondary"
              onClick={() => {
                setApiBase(apiBase);
                setApiBaseSaved(true);
                window.location.reload();
              }}
            >
              Save URL
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setApiBase("");
                setApiBaseState("");
                setApiBaseSaved(true);
                window.location.reload();
              }}
            >
              Clear
            </Button>
          </div>
          {apiBaseSaved && <span className="text-xs text-emerald-600">Saved locally.</span>}
          <div className="flex items-end gap-2">
            <Field label="API token (local browser)" htmlFor="api-token" className="flex-1">
              <Input
                id="api-token"
                type="password"
                autoComplete="off"
                value={apiToken}
                onChange={(e) => {
                  setApiTokenState(e.target.value);
                  setTokenSaved(false);
                }}
                placeholder="Leave empty for local mode"
              />
            </Field>
            <Button
              variant="secondary"
              onClick={() => {
                setApiToken(apiToken);
                setTokenSaved(true);
              }}
            >
              Save token
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setApiToken("");
                setApiTokenState("");
                setTokenSaved(true);
              }}
            >
              Clear
            </Button>
          </div>
          {tokenSaved && <span className="text-xs text-emerald-600">Saved locally.</span>}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Environment check</CardTitle>
          <Button size="sm" variant="ghost" onClick={() => doctor.refetch()}>
            Re-run
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          {doctor.error ? (
            <div className="p-4">
              <ErrorState error={doctor.error} />
            </div>
          ) : !doctor.data ? (
            <div className="p-4">
              <LoadingRows rows={4} />
            </div>
          ) : (
            <ul className="divide-y divide-border" data-testid="doctor">
              {doctor.data.map((c) => (
                <li key={c.name} className="flex items-start gap-3 px-4 py-2.5 text-sm">
                  {c.ok === true ? (
                    <CheckCircle2 className="mt-0.5 size-4 text-emerald-500" aria-label="ok" />
                  ) : c.ok === false ? (
                    <CircleAlert className="mt-0.5 size-4 text-red-500" aria-label="failed" />
                  ) : (
                    <CircleMinus className="mt-0.5 size-4 text-amber-500" aria-label="warning" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">
                      {c.name} {!c.required && <span className="text-xs font-normal text-fg-muted">(optional)</span>}
                    </p>
                    <p className="break-all text-xs text-fg-muted">{c.detail}</p>
                    {c.ok !== true && c.fix && <p className="mt-0.5 font-mono text-[11px] text-fg-muted">→ {c.fix}</p>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <p className="text-xs text-fg-muted">
        Version {settings.data?.version} · data in <span className="font-mono">{settings.data?.data_dir}</span>
      </p>
    </div>
  );
}
