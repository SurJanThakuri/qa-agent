import { useMemo } from "react";
import type { Graph } from "@/lib/types";

/** Small circular-layout graph of screens (nodes) and transitions (edges). */
export function layoutCircle(n: number, w: number, h: number, pad = 28): { x: number; y: number }[] {
  if (n === 0) return [];
  if (n === 1) return [{ x: w / 2, y: h / 2 }];
  const r = Math.min(w, h) / 2 - pad;
  return Array.from({ length: n }, (_, i) => {
    const a = (2 * Math.PI * i) / n - Math.PI / 2;
    return { x: w / 2 + r * Math.cos(a), y: h / 2 + r * Math.sin(a) };
  });
}

export function AppMapGraph({ graph, current, height = 220 }: { graph: Graph | null | undefined; current?: string | null; height?: number }) {
  const w = 320;
  const h = height;
  const pos = useMemo(() => {
    const nodes = graph?.nodes ?? [];
    const pts = layoutCircle(nodes.length, w, h);
    return Object.fromEntries(nodes.map((n, i) => [n.id, pts[i]]));
  }, [graph, h]);
  if (!graph || graph.nodes.length === 0) {
    return <p className="py-6 text-center text-xs text-fg-muted">No screens discovered yet.</p>;
  }
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={`App map: ${graph.nodes.length} screens, ${graph.edges.length} transitions`}>
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" className="fill-fg-muted" />
        </marker>
      </defs>
      {graph.edges.map((e, i) => {
        const a = pos[e.source];
        const b = pos[e.target];
        if (!a || !b) return null;
        return (
          <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="stroke-border" strokeWidth={1 + Math.min(e.count, 4) * 0.4} markerEnd="url(#arrow)">
            <title>{e.action}</title>
          </line>
        );
      })}
      {graph.nodes.map((n) => {
        const p = pos[n.id];
        const isCur = n.id === current;
        return (
          <g key={n.id} transform={`translate(${p.x},${p.y})`}>
            <circle r={isCur ? 9 : 7} className={isCur ? "fill-accent" : "fill-panel stroke-accent"} strokeWidth={2} />
            <text y={-12} textAnchor="middle" className="fill-fg text-[9px]">
              {n.name.length > 18 ? n.name.slice(0, 17) + "…" : n.name}
            </text>
            <title>{`${n.name} (${n.location}) — ${n.visits} visits, ${Math.round(n.coverage * 100)}% elements tried`}</title>
          </g>
        );
      })}
    </svg>
  );
}
