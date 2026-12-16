export class ApiError extends Error {
  status: number;
  detail?: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

interface DetailItem {
  loc?: unknown;
  msg?: string;
}

export function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((d: DetailItem) =>
        d && d.loc ? `${([] as unknown[]).concat(d.loc).join(".")}: ${d.msg}` : String(d?.msg ?? d),
      )
      .join("; ");
  return fallback;
}

const TOKEN_KEY = "qa_agent_api_token";
const API_BASE_KEY = "qa_agent_api_base";
const ENV_API_BASE =
  ((import.meta as unknown as { env?: Record<string, string | undefined> }).env?.VITE_API_BASE || "")
    .trim()
    .replace(/\/$/, "");

export function getApiBase(): string {
  try {
    return localStorage.getItem(API_BASE_KEY)?.trim().replace(/\/$/, "") || ENV_API_BASE;
  } catch {
    return ENV_API_BASE;
  }
}

export function setApiBase(url: string): void {
  try {
    const v = url.trim().replace(/\/$/, "");
    if (v) localStorage.setItem(API_BASE_KEY, v);
    else localStorage.removeItem(API_BASE_KEY);
  } catch {
    /* ignore */
  }
}

export function getApiToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setApiToken(token: string): void {
  try {
    if (token.trim()) localStorage.setItem(TOKEN_KEY, token.trim());
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
}

function authHeaders(): Record<string, string> {
  const token = getApiToken();
  return token ? { "X-QA-Agent-Token": token } : {};
}

function resolveApiPath(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const base = getApiBase();
  return base ? `${base}${path}` : path;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(resolveApiPath(path), {
    ...rest,
    headers: {
      ...authHeaders(),
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = undefined;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    data = text;
  }
  if (!res.ok) {
    if (res.status === 401) {
      // Let the UI prompt for the backend URL / API token (see ConnectionGate).
      window.dispatchEvent(new CustomEvent("qa:unauthorized"));
    }
    const detail = (data as { detail?: unknown } | undefined)?.detail ?? data;
    throw new ApiError(res.status, messageFrom(detail, `${res.status} ${res.statusText}`), data);
  }
  return data as T;
}

export const artifactUrl = (runId: string, path: string) => resolveApiPath(`/api/runs/${runId}/artifacts/${path}`);

export function wsUrl(path: string): string {
  const apiBase = getApiBase();
  let base: string;
  if (apiBase) {
    const u = new URL(apiBase);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    u.pathname = path;
    u.search = "";
    u.hash = "";
    base = u.toString();
  } else {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    base = `${proto}//${location.host}${path}`;
  }
  const token = getApiToken();
  if (!token) return base;
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}token=${encodeURIComponent(token)}`;
}
