import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Validation } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Tag } from "@/components/badges";

/** Monospace YAML editor with line numbers and an error-line marker. */
export function YamlEditor({ value, onChange, errorLine, id = "yaml-editor" }: { value: string; onChange: (v: string) => void; errorLine?: number | null; id?: string }) {
  const gutter = useRef<HTMLDivElement>(null);
  const lines = Math.max(1, value.split("\n").length);
  return (
    <div className="flex overflow-hidden rounded-md border border-border bg-panel font-mono text-xs leading-5">
      <div ref={gutter} aria-hidden="true" className="select-none overflow-hidden border-r border-border bg-muted px-2 py-2 text-right text-fg-muted">
        {Array.from({ length: lines }, (_, i) => (
          <div key={i} className={cn(errorLine === i + 1 && "rounded bg-red-500/20 text-red-600")}>
            {i + 1}
          </div>
        ))}
      </div>
      <textarea
        id={id}
        aria-label="Test case YAML"
        spellCheck={false}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onScroll={(e) => {
          if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop;
        }}
        onKeyDown={(e) => {
          if (e.key === "Tab") {
            e.preventDefault();
            const t = e.currentTarget;
            const { selectionStart: s, selectionEnd: en } = t;
            const next = value.slice(0, s) + "  " + value.slice(en);
            onChange(next);
            requestAnimationFrame(() => t.setSelectionRange(s + 2, s + 2));
          }
        }}
        className="min-h-[360px] flex-1 resize-y bg-transparent px-3 py-2 outline-none"
      />
    </div>
  );
}

export function ValidationPanel({ validation, pending }: { validation: Validation | null; pending?: boolean }) {
  if (!validation) return <p className="text-xs text-fg-muted">{pending ? "Validating…" : "Start typing to validate."}</p>;
  if (!validation.valid)
    return (
      <div role="alert" className="space-y-1 rounded-md border border-red-500/30 bg-red-500/5 p-3" data-testid="yaml-errors">
        {validation.errors.map((e, i) => (
          <p key={i} className="flex items-start gap-1.5 text-xs text-red-700 dark:text-red-300">
            <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
            {e.message}
          </p>
        ))}
      </div>
    );
  const p = validation.parsed!;
  return (
    <div className="space-y-2" data-testid="yaml-preview">
      <p className="flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-300">
        <CheckCircle2 className="size-3.5" /> Valid test case
      </p>
      <div>
        <p className="text-sm font-medium">
          <span className="font-mono text-xs text-fg-muted">{p.id}</span> {p.title}
        </p>
        <div className="mt-1 flex flex-wrap gap-1">
          {p.platforms.map((x) => (
            <Tag key={x}>{x}</Tag>
          ))}
          {p.tags.map((t) => (
            <Tag key={t} className="text-accent">
              #{t}
            </Tag>
          ))}
          {p.explore_after > 0 && <Tag>explore after: {p.explore_after}</Tag>}
        </div>
        {p.preconditions && <p className="mt-1 text-xs text-fg-muted">Preconditions: {p.preconditions}</p>}
      </div>
      <ol className="space-y-1 text-sm">
        {p.checklist.map((c) => (
          <li key={c.index} className="flex gap-2">
            <span className="w-5 text-right font-mono text-xs text-fg-muted">{c.index}</span>
            <span className={cn("w-12 shrink-0 text-xs", c.kind === "step" ? "text-sky-700 dark:text-sky-300" : "text-violet-700 dark:text-violet-300")}>
              {c.kind === "step" ? "Step" : "Expect"}
            </span>
            <span>{c.text}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Debounced server-side validation. */
export function useYamlValidation(yaml: string, delay = 300): { validation: Validation | null; pending: boolean } {
  const [validation, setValidation] = useState<Validation | null>(null);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (!yaml.trim()) {
      setValidation(null);
      return;
    }
    let cancelled = false;
    setPending(true);
    const t = setTimeout(() => {
      api<Validation>("/api/test-cases/validate", { method: "POST", json: { yaml } })
        .then((v) => !cancelled && setValidation(v))
        .catch((e) => !cancelled && setValidation({ valid: false, errors: [{ message: String(e.message ?? e), line: null }], parsed: null }))
        .finally(() => !cancelled && setPending(false));
    }, delay);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [yaml, delay]);
  return { validation, pending };
}
