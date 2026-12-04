import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function timeAgo(ts: number | null | undefined, now = Date.now() / 1000): string {
  if (!ts) return "—";
  const d = Math.max(0, now - ts);
  if (d < 60) return `${Math.floor(d)}s ago`;
  if (d < 3600) return `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
  return `${Math.floor(d / 86400)}d ago`;
}

export function duration(start: number | null | undefined, end?: number | null): string {
  if (!start) return "—";
  const s = Math.max(0, (end ?? Date.now() / 1000) - start);
  if (s < 60) return `${s.toFixed(0)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.floor(s % 60)}s`;
}

export const usd = (n: number | undefined | null) => `$${(n ?? 0).toFixed(2)}`;

export function pct(value: number, max: number): number {
  if (!max || max <= 0) return 0;
  return Math.max(0, Math.min(100, (value / max) * 100));
}

/** Scale an element's bounds (in screenshot pixels) to the rendered image size. */
export function scaleBounds(
  b: { x: number; y: number; width: number; height: number },
  natural: { width: number; height: number },
  rendered: { width: number; height: number },
): { left: number; top: number; width: number; height: number } {
  if (!natural.width || !natural.height) return { left: 0, top: 0, width: 0, height: 0 };
  const sx = rendered.width / natural.width;
  const sy = rendered.height / natural.height;
  return { left: b.x * sx, top: b.y * sy, width: b.width * sx, height: b.height * sy };
}

export function splitList(s: string): string[] {
  return s
    .split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean);
}

export function formatDate(ts: number | null | undefined): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleString();
}
