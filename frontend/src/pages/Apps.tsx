import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AppWindow, KeyRound, Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useApps } from "@/lib/queries";
import type { AppConfig, AppRow, Platform } from "@/lib/types";
import { splitList, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { Sheet } from "@/components/ui/sheet";
import { CredentialsSheet } from "@/components/CredentialsSheet";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/states";
import { Tag } from "@/components/badges";

const DEFAULT_KEYWORDS =
  "delete, remove account, pay, purchase, buy now, confirm order, place order, transfer, unsubscribe, deactivate, close account, cancel subscription, wipe, erase";

export interface AppFormState {
  name: string;
  description: string;
  web: boolean;
  android: boolean;
  base_url: string;
  start_path: string;
  allowed_hosts: string;
  apk_path: string;
  package: string;
  activity: string;
  device_name: string;
  accounts: { name: string; username_env: string; password_env: string; description: string }[];
  destructive_mode: "ask" | "skip" | "allow";
  keywords: string;
  max_steps: number;
  max_minutes: number;
  max_cost_usd: number;
  notes: string;
}

export function emptyForm(): AppFormState {
  return {
    name: "",
    description: "",
    web: true,
    android: false,
    base_url: "",
    start_path: "/",
    allowed_hosts: "",
    apk_path: "",
    package: "",
    activity: "",
    device_name: "emulator-5554",
    accounts: [],
    destructive_mode: "ask",
    keywords: DEFAULT_KEYWORDS,
    max_steps: 60,
    max_minutes: 15,
    max_cost_usd: 2,
    notes: "",
  };
}

export function formFromConfig(c: AppConfig): AppFormState {
  return {
    ...emptyForm(),
    name: c.name,
    description: c.description ?? "",
    web: c.platforms.includes("web"),
    android: c.platforms.includes("android"),
    base_url: c.web?.base_url ?? "",
    start_path: c.web?.start_path ?? "/",
    allowed_hosts: (c.web?.allowed_hosts ?? []).join(", "),
    apk_path: c.android?.apk_path ?? "",
    package: c.android?.package ?? "",
    activity: c.android?.activity ?? "",
    device_name: c.android?.device_name ?? "emulator-5554",
    accounts: (c.test_accounts ?? []).map((a) => ({
      name: a.name,
      username_env: a.username_env ?? "",
      password_env: a.password_env ?? "",
      description: a.description ?? "",
    })),
    destructive_mode: c.destructive?.mode ?? "ask",
    keywords: (c.destructive?.keywords ?? []).join(", "),
    max_steps: c.budgets?.max_steps ?? 60,
    max_minutes: c.budgets?.max_minutes ?? 15,
    max_cost_usd: c.budgets?.max_cost_usd ?? 2,
    notes: c.notes ?? "",
  };
}

export function configFromForm(f: AppFormState): AppConfig {
  const platforms: Platform[] = [];
  if (f.web) platforms.push("web");
  if (f.android) platforms.push("android");
  return {
    name: f.name.trim(),
    description: f.description,
    platforms,
    web: f.web ? { base_url: f.base_url.trim(), start_path: f.start_path || "/", allowed_hosts: splitList(f.allowed_hosts) } : null,
    android: f.android
      ? { package: f.package.trim(), apk_path: f.apk_path || null, activity: f.activity || null, device_name: f.device_name || "emulator-5554" }
      : null,
    test_accounts: f.accounts
      .filter((a) => a.name.trim())
      .map((a) => ({ name: a.name.trim(), username_env: a.username_env || null, password_env: a.password_env || null, description: a.description })),
    destructive: { mode: f.destructive_mode, keywords: splitList(f.keywords) },
    budgets: { max_steps: Number(f.max_steps), max_minutes: Number(f.max_minutes), max_cost_usd: Number(f.max_cost_usd) },
    notes: f.notes,
  };
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="space-y-3 border-t border-border pt-4 first:border-0 first:pt-0">
      <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">{title}</legend>
      {children}
    </fieldset>
  );
}

const ENV_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;

export function AppForm({ initial, appId, onDone }: { initial: AppFormState; appId?: string; onDone: (a: AppRow) => void }) {
  const [f, setF] = useState(initial);
  const qc = useQueryClient();
  const set = <K extends keyof AppFormState>(k: K, v: AppFormState[K]) => setF((s) => ({ ...s, [k]: v }));
  const save = useMutation({
    mutationFn: () =>
      api<AppRow>(appId ? `/api/apps/${appId}` : "/api/apps", { method: appId ? "PUT" : "POST", json: configFromForm(f) }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["apps"] });
      onDone(a);
    },
  });
  const badEnv = f.accounts.some((a) => (a.username_env && !ENV_RE.test(a.username_env)) || (a.password_env && !ENV_RE.test(a.password_env)));
  const invalid = !f.name.trim() || (!f.web && !f.android) || (f.web && !/^https?:\/\//.test(f.base_url)) || (f.android && !f.package) || badEnv;
  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!invalid) save.mutate();
      }}
    >
      <Section title="General">
        <Field label="Name" htmlFor="app-name">
          <Input id="app-name" value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="buggy-shop" required />
        </Field>
        <Field label="Description" htmlFor="app-desc">
          <Input id="app-desc" value={f.description} onChange={(e) => set("description", e.target.value)} />
        </Field>
        <div>
          <p className="mb-1 text-xs font-medium text-fg-muted">Platforms</p>
          <div className="flex gap-4 text-sm">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={f.web} onChange={(e) => set("web", e.target.checked)} /> Web
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={f.android} onChange={(e) => set("android", e.target.checked)} /> Android
            </label>
            <label className="flex items-center gap-1.5 text-fg-muted" title="iOS support is planned">
              <input type="checkbox" disabled aria-describedby="ios-soon" /> iOS
              <span id="ios-soon" className="rounded bg-muted px-1 text-[10px]">
                coming soon
              </span>
            </label>
          </div>
        </div>
      </Section>
      {f.web && (
        <Section title="Web">
          <Field label="Base URL" htmlFor="base-url" hint="Use a staging or local environment.">
            <Input id="base-url" value={f.base_url} onChange={(e) => set("base_url", e.target.value)} placeholder="http://127.0.0.1:8765" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Start path" htmlFor="start-path">
              <Input id="start-path" value={f.start_path} onChange={(e) => set("start_path", e.target.value)} placeholder="/" />
            </Field>
            <Field label="Allowed hosts" htmlFor="allowed-hosts" hint="Comma-separated; the base URL host is always allowed.">
              <Input id="allowed-hosts" value={f.allowed_hosts} onChange={(e) => set("allowed_hosts", e.target.value)} placeholder="*.staging.example.com" />
            </Field>
          </div>
        </Section>
      )}
      {f.android && (
        <Section title="Android">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Package" htmlFor="pkg">
              <Input id="pkg" value={f.package} onChange={(e) => set("package", e.target.value)} placeholder="com.example.shop" />
            </Field>
            <Field label="Launch activity" htmlFor="activity">
              <Input id="activity" value={f.activity} onChange={(e) => set("activity", e.target.value)} placeholder=".MainActivity" />
            </Field>
            <Field label="APK path" htmlFor="apk">
              <Input id="apk" value={f.apk_path} onChange={(e) => set("apk_path", e.target.value)} placeholder="./app-debug.apk" />
            </Field>
            <Field label="Device" htmlFor="device">
              <Input id="device" value={f.device_name} onChange={(e) => set("device_name", e.target.value)} />
            </Field>
          </div>
        </Section>
      )}
      <Section title="Test accounts (env vars, optional)">
        <p className="text-xs text-fg-muted">
          Prefer <strong>Logins</strong> on the app card: values are stored in this app, support email / username / phone and
          password / one-time code, and can create a fresh account per run. This section is for credentials you keep in
          environment variables — reference them by name; values are never stored or shown to the model.
        </p>
        {f.accounts.map((a, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto] items-end gap-2">
            <Field label="Account name" htmlFor={`acct-${i}`}>
              <Input id={`acct-${i}`} value={a.name} onChange={(e) => set("accounts", f.accounts.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
            </Field>
            <Field label="Username env var" htmlFor={`user-${i}`}>
              <Input
                id={`user-${i}`}
                className="font-mono"
                value={a.username_env}
                onChange={(e) => set("accounts", f.accounts.map((x, j) => (j === i ? { ...x, username_env: e.target.value } : x)))}
                placeholder="QA_USER"
              />
            </Field>
            <Field label="Password env var" htmlFor={`pass-${i}`}>
              <Input
                id={`pass-${i}`}
                className="font-mono"
                value={a.password_env}
                onChange={(e) => set("accounts", f.accounts.map((x, j) => (j === i ? { ...x, password_env: e.target.value } : x)))}
                placeholder="QA_PASSWORD"
              />
            </Field>
            <Button type="button" variant="ghost" size="icon" aria-label="Remove account" onClick={() => set("accounts", f.accounts.filter((_, j) => j !== i))}>
              <Trash2 />
            </Button>
          </div>
        ))}
        {badEnv && <p className="text-xs text-red-600">Env var names may only contain letters, digits and underscores.</p>}
        <Button type="button" variant="outline" size="sm" onClick={() => set("accounts", [...f.accounts, { name: "default", username_env: "", password_env: "", description: "" }])}>
          <Plus /> Add account
        </Button>
      </Section>
      <Section title="Destructive-action guard">
        <div className="grid grid-cols-[180px_1fr] gap-3">
          <Field label="Mode" htmlFor="dmode">
            <Select id="dmode" value={f.destructive_mode} onChange={(e) => set("destructive_mode", e.target.value as AppFormState["destructive_mode"])}>
              <option value="ask">Ask for approval</option>
              <option value="skip">Always skip</option>
              <option value="allow">Allow (staging override)</option>
            </Select>
          </Field>
          <Field label="Keywords" htmlFor="keywords" hint="Elements whose label matches one of these need approval.">
            <Textarea id="keywords" rows={2} value={f.keywords} onChange={(e) => set("keywords", e.target.value)} />
          </Field>
        </div>
      </Section>
      <Section title="Default budgets">
        <div className="grid grid-cols-3 gap-3">
          <Field label="Max steps" htmlFor="b-steps">
            <Input id="b-steps" type="number" min={1} value={f.max_steps} onChange={(e) => set("max_steps", Number(e.target.value))} />
          </Field>
          <Field label="Max minutes" htmlFor="b-min">
            <Input id="b-min" type="number" min={1} value={f.max_minutes} onChange={(e) => set("max_minutes", Number(e.target.value))} />
          </Field>
          <Field label="Max cost (USD)" htmlFor="b-cost">
            <Input id="b-cost" type="number" min={0} step="0.1" value={f.max_cost_usd} onChange={(e) => set("max_cost_usd", Number(e.target.value))} />
          </Field>
        </div>
        <Field label="Notes for the agent" htmlFor="notes" hint="Domain hints, e.g. 'coupons are uppercase'.">
          <Textarea id="notes" rows={2} value={f.notes} onChange={(e) => set("notes", e.target.value)} />
        </Field>
      </Section>
      {save.error && <ErrorState error={save.error} />}
      <div className="flex justify-end gap-2 border-t border-border pt-4">
        <Button type="submit" disabled={invalid || save.isPending}>
          {save.isPending ? "Saving…" : appId ? "Save changes" : "Create app"}
        </Button>
      </div>
    </form>
  );
}

export function AppsPage() {
  const apps = useApps();
  const qc = useQueryClient();
  const [editing, setEditing] = useState<{ app?: AppRow } | null>(null);
  const [loginsFor, setLoginsFor] = useState<AppRow | null>(null);
  const del = useMutation({
    mutationFn: (id: string) => api(`/api/apps/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["apps"] }),
  });
  return (
    <div>
      <PageHeader
        title="Apps"
        description="Configurations for the apps under test."
        actions={
          <Button onClick={() => setEditing({})}>
            <Plus /> New app
          </Button>
        }
      />
      {apps.error ? (
        <ErrorState error={apps.error} onRetry={() => apps.refetch()} />
      ) : !apps.data ? (
        <LoadingRows />
      ) : apps.data.length === 0 ? (
        <EmptyState
          icon={<AppWindow className="size-6" />}
          title="No apps yet"
          description="Add your first app: a web base URL (staging!) or an Android package."
          action={<Button onClick={() => setEditing({})}>Create app</Button>}
        />
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {apps.data.map((a) => (
            <Card key={a.id} className="flex flex-col p-4" data-testid="app-card">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-semibold">{a.name}</p>
                  <p className="truncate text-xs text-fg-muted">{a.config.web?.base_url ?? a.config.android?.package ?? a.description}</p>
                </div>
                <div className="flex gap-1">
                  {a.platforms.map((p) => (
                    <Tag key={p}>{p}</Tag>
                  ))}
                </div>
              </div>
              <div className="mt-3 flex gap-4 text-xs text-fg-muted">
                <span>{a.run_count ?? 0} runs</span>
                <span>{a.open_findings ?? 0} open findings</span>
                <span>{a.credential_count ? `${a.credential_count} logins` : "no logins"}</span>
                <span>guard: {a.config.destructive?.mode}</span>
                <span className="ml-auto">updated {timeAgo(a.updated_at)}</span>
              </div>
              <div className="mt-3 flex gap-2">
                <Button asChild size="sm">
                  <Link to={`/runs/new?app=${a.id}`}>Run</Link>
                </Button>
                <Button size="sm" variant="outline" onClick={() => setLoginsFor(a)}>
                  <KeyRound /> Logins
                </Button>
                <Button size="sm" variant="outline" onClick={() => setEditing({ app: a })}>
                  <Pencil /> Edit
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Delete ${a.name}`}
                  onClick={() => {
                    if (confirm(`Delete app "${a.name}" and all its runs and findings?`)) del.mutate(a.id);
                  }}
                >
                  <Trash2 />
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <Sheet
        open={!!editing}
        onOpenChange={(o) => !o && setEditing(null)}
        title={editing?.app ? `Edit ${editing.app.name}` : "New app"}
        description="Targets, safety rails and default budgets."
      >
        {editing && (
          <AppForm
            key={editing.app?.id ?? "new"}
            appId={editing.app?.id}
            initial={editing.app ? formFromConfig(editing.app.config) : emptyForm()}
            onDone={() => setEditing(null)}
          />
        )}
      </Sheet>
      {loginsFor && (
        <CredentialsSheet
          appId={loginsFor.id}
          appName={loginsFor.name}
          open
          onOpenChange={(o) => !o && setLoginsFor(null)}
        />
      )}
    </div>
  );
}
