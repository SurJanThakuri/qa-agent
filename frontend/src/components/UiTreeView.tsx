import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { LoadingRows, ErrorState } from "@/components/states";

interface TreeNode {
  id: string;
  role: string;
  label: string;
  text: string;
  value: string | null;
  enabled: boolean;
  editable: boolean;
  children: TreeNode[];
}

function Node({ n, depth, highlight }: { n: TreeNode; depth: number; highlight?: string | null }) {
  return (
    <>
      <div
        className={`whitespace-pre font-mono text-[11px] leading-5 ${n.id === highlight ? "bg-fuchsia-500/15 text-fuchsia-700 dark:text-fuchsia-300" : ""}`}
        style={{ paddingLeft: depth * 12 }}
      >
        <span className="text-fg-muted">[{n.id}]</span> <span className="text-sky-700 dark:text-sky-300">{n.role}</span>
        {n.label && <span> "{n.label.slice(0, 80)}"</span>}
        {n.text && n.text !== n.label && <span className="text-fg-muted"> text="{n.text.slice(0, 60)}"</span>}
        {n.editable && n.value != null && <span className="text-emerald-700 dark:text-emerald-300"> value="{n.value.slice(0, 40)}"</span>}
        {!n.enabled && <span className="text-fg-muted"> (disabled)</span>}
      </div>
      {n.children?.map((c) => <Node key={c.id} n={c} depth={depth + 1} highlight={highlight} />)}
    </>
  );
}

export function UiTreeView({ runId, index, highlight }: { runId: string; index: number; highlight?: string | null }) {
  const q = useQuery({
    queryKey: ["tree", runId, index],
    queryFn: () => api<{ url: string | null; activity: string | null; tree: TreeNode[]; logs: { level: string; text: string }[] }>(`/api/runs/${runId}/steps/${index}/tree`),
  });
  if (q.error) return <ErrorState error={q.error} />;
  if (!q.data) return <LoadingRows rows={3} />;
  return (
    <div className="max-h-[420px] overflow-auto rounded-md border border-border bg-muted/40 p-2 scrollbar-thin" data-testid="ui-tree">
      <p className="mb-1 font-mono text-[11px] text-fg-muted">{q.data.url ?? q.data.activity}</p>
      {q.data.tree.map((n) => (
        <Node key={n.id} n={n} depth={0} highlight={highlight} />
      ))}
      {q.data.logs?.length > 0 && (
        <div className="mt-2 border-t border-border pt-1">
          {q.data.logs.map((l, i) => (
            <p key={i} className={`font-mono text-[11px] ${l.level === "error" ? "text-red-600 dark:text-red-400" : "text-fg-muted"}`}>
              [{l.level}] {l.text}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
