import { useEffect, useState } from "react";
import { KeyRound, PlugZap } from "lucide-react";
import { api, getApiBase, getApiToken, setApiBase, setApiToken } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/primitives";

/**
 * Shown when the API answers 401 (token enabled) or when the dashboard cannot reach its backend.
 * Saves the backend URL + token in this browser, then reloads.
 */
export function ConnectionGate() {
  const [open, setOpen] = useState(false);
  const [base, setBase] = useState(() => getApiBase());
  const [token, setToken] = useState(() => getApiToken());

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener("qa:unauthorized", show);
    // Proactive: the server says auth is on and this browser has no token yet.
    let cancelled = false;
    api<{ auth_required?: boolean }>("/api/health")
      .then((h) => {
        if (!cancelled && h.auth_required && !getApiToken()) setOpen(true);
      })
      .catch(() => {
        /* backend unreachable; the first request will surface it */
      });
    return () => {
      cancelled = true;
      window.removeEventListener("qa:unauthorized", show);
    };
  }, []);

  if (!open) return null;

  const connect = () => {
    setApiBase(base);
    setApiToken(token);
    window.location.reload();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-labelledby="connection-title">
      <div className="w-full max-w-md rounded-lg border border-border bg-panel p-5 shadow-xl">
        <div className="flex items-center gap-2">
          <KeyRound className="size-4 text-accent" />
          <h2 id="connection-title" className="text-base font-semibold">
            Connect to the backend
          </h2>
        </div>
        <p className="mt-2 text-sm text-fg-muted">
          The server requires an API token, or this dashboard is hosted separately from the backend. Set the backend URL (leave empty
          for same-origin) and the token.
        </p>
        <div className="mt-4 space-y-3">
          <Field label="Backend API URL" htmlFor="gate-base">
            <Input
              id="gate-base"
              value={base}
              onChange={(e) => setBase(e.target.value)}
              placeholder="https://your-backend.example.com (empty = same origin)"
            />
          </Field>
          <Field label="API token" htmlFor="gate-token">
            <Input
              id="gate-token"
              type="password"
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="QA_AGENT_API_TOKEN"
            />
          </Field>
        </div>
        <div className="mt-4 flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button onClick={connect}>
            <PlugZap /> Connect
          </Button>
        </div>
      </div>
    </div>
  );
}
