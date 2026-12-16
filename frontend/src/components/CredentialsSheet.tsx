import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Pencil, Plus, Trash2, UserRoundPlus } from "lucide-react";
import { api } from "@/lib/api";
import { useCredentials } from "@/lib/queries";
import type { AccountMode, Credential, IdentifierKind, SecretKind } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { Sheet } from "@/components/ui/sheet";
import { EmptyState, ErrorState, LoadingRows } from "@/components/states";
import { Tag } from "@/components/badges";

const IDENTIFIER_LABELS: Record<IdentifierKind, string> = {
  email: "Email",
  username: "Username",
  phone: "Phone number",
};

const SECRET_LABELS: Record<SecretKind, string> = {
  password: "Password",
  otp: "One-time code",
  totp: "Authenticator (TOTP)",
};

interface Draft {
  id: string;
  name: string;
  mode: AccountMode;
  identifier_kind: IdentifierKind;
  identifier: string;
  secret_kind: SecretKind;
  secret: string;
  notes: string;
}

function emptyDraft(): Draft {
  return {
    id: "",
    name: "default",
    mode: "login",
    identifier_kind: "email",
    identifier: "",
    secret_kind: "password",
    secret: "",
    notes: "",
  };
}

/** Test logins for one app: existing accounts, or accounts the agent should create itself. */
export function CredentialsSheet({
  appId,
  appName,
  open,
  onOpenChange,
}: {
  appId: string;
  appName: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const qc = useQueryClient();
  const creds = useCredentials(appId, open);
  const [draft, setDraft] = useState<Draft | null>(null);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["credentials", appId] });
    qc.invalidateQueries({ queryKey: ["apps"] });
  };

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body: Record<string, unknown> = {
        name: d.name.trim(),
        mode: d.mode,
        identifier_kind: d.identifier_kind,
        secret_kind: d.secret_kind,
        notes: d.notes,
      };
      // on edit, empty identifier/secret means "keep the stored value"
      if (!d.id || d.identifier.trim()) body.identifier = d.identifier.trim();
      if (!d.id || d.secret) body.secret = d.secret;
      return d.id
        ? api<Credential>(`/api/apps/${appId}/credentials/${d.id}`, { method: "PUT", json: body })
        : api<Credential>(`/api/apps/${appId}/credentials`, { method: "POST", json: body });
    },
    onSuccess: () => {
      invalidate();
      setDraft(null);
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/apps/${appId}/credentials/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });

  const secretPlaceholder =
    draft?.secret_kind === "totp"
      ? "Base32 seed from the authenticator, e.g. JBSWY3DP…"
      : draft?.secret_kind === "otp"
        ? "Code the app accepts in staging, e.g. 123456"
        : "Password for this test account";

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) setDraft(null);
        onOpenChange(o);
      }}
      title={`Test logins — ${appName}`}
      description="Credentials the agent uses to sign in, or to create an account for apps with a sign-up flow."
    >
      <div className="space-y-4 px-5 py-4">
        <div className="rounded-md border border-border bg-muted/40 p-3 text-xs text-fg-muted">
          Values are stored on this machine and are never shown to the AI model — it only sees placeholders like{" "}
          <code className="font-mono">{"{{env:QA_CRED_…_IDENTIFIER}}"}</code> that are filled in when the agent types.
        </div>

        {creds.error ? (
          <ErrorState error={creds.error} onRetry={() => creds.refetch()} />
        ) : !creds.data ? (
          <LoadingRows rows={2} />
        ) : creds.data.length === 0 && !draft ? (
          <EmptyState
            icon={<KeyRound className="size-6" />}
            title="No test logins yet"
            description="Add an existing test account, or let the agent create a new one on each run."
            action={
              <Button onClick={() => setDraft(emptyDraft())}>
                <Plus /> Add login
              </Button>
            }
          />
        ) : (
          <ul className="divide-y divide-border rounded-md border border-border">
            {creds.data.map((c) => (
              <li key={c.id} className="flex items-start gap-3 px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    {c.name}
                    <Tag>{IDENTIFIER_LABELS[c.identifier_kind]}</Tag>
                    <Tag>{SECRET_LABELS[c.secret_kind]}</Tag>
                    {c.mode === "signup" && (
                      <Tag className="border-sky-300 text-sky-700 dark:text-sky-300">creates account</Tag>
                    )}
                    {!c.has_secret && <span className="text-xs font-normal text-amber-600">no secret set</span>}
                  </p>
                  <p className="truncate font-mono text-xs text-fg-muted">
                    {c.mode === "signup" ? "new account per run: " : ""}
                    {c.identifier_masked}
                  </p>
                  <p className="mt-1 truncate font-mono text-[10px] text-fg-muted">
                    {c.placeholders.identifier}
                    {c.placeholders.password ? ` · ${c.placeholders.password}` : ""}
                    {c.placeholders.otp ? ` · ${c.placeholders.otp}` : ""}
                  </p>
                  {c.notes && <p className="text-xs text-fg-muted">{c.notes}</p>}
                </div>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Edit ${c.name}`}
                  onClick={() =>
                    setDraft({
                      id: c.id,
                      name: c.name,
                      mode: c.mode,
                      identifier_kind: c.identifier_kind,
                      identifier: "",
                      secret_kind: c.secret_kind,
                      secret: "",
                      notes: c.notes,
                    })
                  }
                >
                  <Pencil />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Delete ${c.name}`}
                  onClick={() => {
                    if (confirm(`Delete the test login "${c.name}"?`)) remove.mutate(c.id);
                  }}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}

        {remove.error && <ErrorState error={remove.error} />}

        {draft ? (
          <form
            className="space-y-3 rounded-md border border-border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(draft);
            }}
          >
            <div className="grid grid-cols-2 gap-3">
              <Field label="Account label" htmlFor="cred-name" hint="How the agent refers to it.">
                <Input
                  id="cred-name"
                  value={draft.name}
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  placeholder="default"
                  required
                />
              </Field>
              <Field label="Flow" htmlFor="cred-mode">
                <Select
                  id="cred-mode"
                  value={draft.mode}
                  onChange={(e) => setDraft({ ...draft, mode: e.target.value as AccountMode })}
                >
                  <option value="login">Log in with an existing account</option>
                  <option value="signup">Create a new account each run</option>
                </Select>
              </Field>
            </div>
            <div className="grid grid-cols-[160px_1fr] gap-3">
              <Field label="Login type" htmlFor="cred-kind">
                <Select
                  id="cred-kind"
                  value={draft.identifier_kind}
                  onChange={(e) => setDraft({ ...draft, identifier_kind: e.target.value as IdentifierKind })}
                >
                  {(Object.keys(IDENTIFIER_LABELS) as IdentifierKind[]).map((k) => (
                    <option key={k} value={k}>
                      {IDENTIFIER_LABELS[k]}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label={IDENTIFIER_LABELS[draft.identifier_kind]}
                htmlFor="cred-identifier"
                hint={
                  draft.mode === "signup"
                    ? "Use {run} for a unique value per run, e.g. qa+{run}@shop.dev"
                    : "Leave empty to keep the current one when editing."
                }
              >
                <Input
                  id="cred-identifier"
                  value={draft.identifier}
                  onChange={(e) => setDraft({ ...draft, identifier: e.target.value })}
                  placeholder={draft.mode === "signup" ? "qa+{run}@shop.dev" : "tester@shop.dev"}
                  required={!draft.id}
                />
              </Field>
            </div>
            <div className="grid grid-cols-[160px_1fr] gap-3">
              <Field label="Secret" htmlFor="cred-secret-kind">
                <Select
                  id="cred-secret-kind"
                  value={draft.secret_kind}
                  onChange={(e) => setDraft({ ...draft, secret_kind: e.target.value as SecretKind })}
                >
                  {(Object.keys(SECRET_LABELS) as SecretKind[]).map((k) => (
                    <option key={k} value={k}>
                      {SECRET_LABELS[k]}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label={SECRET_LABELS[draft.secret_kind]}
                htmlFor="cred-secret"
                hint={draft.id ? "Leave empty to keep the stored secret." : "Stored locally, never returned by the API."}
              >
                <Input
                  id="cred-secret"
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={draft.secret}
                  onChange={(e) => setDraft({ ...draft, secret: e.target.value })}
                  placeholder={secretPlaceholder}
                />
              </Field>
            </div>
            <Field label="Notes for the agent" htmlFor="cred-notes" hint="Optional, e.g. 'use the coupon code field after login'.">
              <Textarea
                id="cred-notes"
                rows={2}
                value={draft.notes}
                onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
              />
            </Field>
            {save.error && <ErrorState error={save.error} />}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={save.isPending}>
                {draft.id ? <Pencil /> : <UserRoundPlus />}
                {save.isPending ? "Saving…" : draft.id ? "Save login" : "Add login"}
              </Button>
            </div>
          </form>
        ) : (
          creds.data &&
          creds.data.length > 0 && (
            <Button size="sm" variant="outline" onClick={() => setDraft(emptyDraft())}>
              <Plus /> Add login
            </Button>
          )
        )}
      </div>
    </Sheet>
  );
}
