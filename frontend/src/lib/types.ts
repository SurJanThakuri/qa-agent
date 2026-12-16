export type Severity = "critical" | "major" | "minor" | "trivial";
export type Platform = "web" | "android" | "ios";
export type RunStatus =
  | "queued"
  | "starting"
  | "running"
  | "paused"
  | "awaiting_approval"
  | "cancelling"
  | "completed"
  | "failed"
  | "cancelled"
  | "error";
export const TERMINAL: RunStatus[] = ["completed", "failed", "cancelled", "error"];
export const SEVERITIES: Severity[] = ["critical", "major", "minor", "trivial"];
export const CATEGORIES = [
  "crash",
  "functional",
  "visual",
  "accessibility",
  "performance",
  "network",
  "ux",
  "content",
  "security-hint",
] as const;
export const PERSONAS = [
  { id: "", label: "None" },
  { id: "first-time", label: "First-time user" },
  { id: "power-user", label: "Power user" },
  { id: "screen-reader", label: "Screen-reader focused" },
  { id: "slow-network", label: "Slow network" },
];

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface AppConfig {
  name: string;
  description?: string;
  platforms: Platform[];
  web?: {
    base_url: string;
    allowed_hosts: string[];
    start_path: string;
    viewport?: { width: number; height: number };
  } | null;
  android?: {
    apk_path?: string | null;
    package: string;
    activity?: string | null;
    device_name?: string;
  } | null;
  ios?: unknown;
  test_accounts: {
    name: string;
    identifier_kind?: "email" | "username" | "phone" | null;
    username_env?: string | null;
    password_env?: string | null;
    otp_env?: string | null;
    mode?: "login" | "signup";
    description?: string;
  }[];
  destructive: { keywords: string[]; mode: "ask" | "skip" | "allow"; approval_timeout_s?: number };
  budgets: { max_steps: number; max_minutes: number; max_cost_usd: number };
  notes?: string;
  app_version?: string | null;
}

export interface AppRow {
  id: string;
  name: string;
  description: string;
  platforms: Platform[];
  config: AppConfig;
  created_at: number;
  updated_at: number;
  run_count?: number;
  open_findings?: number;
  credential_count?: number;
}

export interface Budget {
  steps: number;
  max_steps: number;
  minutes: number;
  max_minutes: number;
  cost_usd: number;
  max_cost_usd: number;
  tokens_in?: number;
  tokens_out?: number;
  screens?: number;
  screens_total?: number;
}

export interface ItemResult {
  index: number;
  kind: "step" | "expect";
  text: string;
  status: string;
  evidence: string;
  screenshot: string | null;
  agent_steps: number[];
}
export interface CaseResult {
  case_id: string;
  title: string;
  status: string;
  items: ItemResult[];
  duration_s: number;
  error: string | null;
  explore_steps: number;
}
export interface Approval {
  id: string;
  description: string;
  keyword: string;
  screen: string;
  step: number;
  action: Record<string, unknown>;
}

export interface Run {
  id: string;
  app_id: string;
  app_name: string | null;
  platform: Platform;
  mode: "explore" | "scripted" | "hybrid";
  status: RunStatus;
  charter: string;
  persona: string | null;
  budgets: Record<string, number>;
  test_case_ids: string[];
  llm: string;
  model: string;
  source: string;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  summary: string;
  stop_reason: string;
  error: string | null;
  stats: Partial<Budget> & {
    findings?: Record<string, number>;
    findings_total?: number;
    suppressed_known?: number;
  };
  case_results: CaseResult[];
  artifacts: Record<string, string>;
  environment: Record<string, unknown>;
  active?: boolean;
  pending_approvals?: Approval[];
  finding_counts?: Record<Severity, number>;
}

export interface StepElement {
  id: string;
  label: string;
  role: string;
  bounds: Bounds;
}

export interface Step {
  index: number;
  phase: string;
  action: Record<string, unknown> | null;
  description: string;
  reasoning: string;
  ok: boolean;
  error: string | null;
  screenshot: string | null;
  fingerprint: string;
  screen_name: string;
  url: string | null;
  element: StepElement | null;
  finding_ids: string[];
  oracle_hits: string[];
  duration_ms: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  is_reset: boolean;
  test_case_id: string | null;
  checklist_item: number | null;
  started_at: number;
}

export interface Finding {
  id: string;
  run_id: string;
  app_id: string;
  app_name?: string;
  title: string;
  description: string;
  severity: Severity;
  category: string;
  confidence: number;
  source: "deterministic" | "llm-judgment";
  oracle: string;
  expected: string;
  actual: string;
  screen_name: string;
  url: string | null;
  step_index: number | null;
  evidence: {
    screenshot: string | null;
    log_excerpt: string | null;
    request: string | null;
    element: unknown;
    url: string | null;
    extra?: unknown;
  };
  repro_steps: string[];
  environment: Record<string, unknown>;
  occurrences: number;
  status: "new" | "confirmed" | "dismissed" | "fixed";
  triage_note?: string;
  wcag?: string[];
  created_at: number;
}

export interface TestCaseRow {
  id: string;
  case_id: string;
  title: string;
  yaml: string;
  tags: string[];
  platforms: Platform[];
  source: string;
  path: string | null;
  updated_at: number;
}
export interface Suite {
  id: string;
  name: string;
  description: string;
  case_ids: string[];
  tags: string[];
  platform: string | null;
  resolved_case_ids?: string[];
}
export interface ChecklistItem {
  index: number;
  kind: "step" | "expect";
  text: string;
}
export interface Validation {
  valid: boolean;
  errors: { message: string; line: number | null }[];
  parsed: null | {
    id: string;
    title: string;
    platforms: Platform[];
    tags: string[];
    preconditions: string;
    explore_after: number;
    checklist: ChecklistItem[];
  };
}
export interface Report {
  id: string;
  run_id: string;
  type: string;
  format: string;
  created_at: number;
  filename: string;
}
export interface GraphNode {
  id: string;
  name: string;
  location: string;
  visits: number;
  coverage: number;
}
export interface Graph {
  nodes: GraphNode[];
  edges: { source: string; target: string; action: string; count: number }[];
}
export interface Settings {
  api_key_present: boolean;
  api_key_source: "settings" | "env" | "none";
  api_key_hint: string;
  env_api_key_present: boolean;
  openrouter_key_present: boolean;
  openrouter_key_source: "settings" | "env" | "none";
  openrouter_key_hint: string;
  openrouter_base_url: string;
  openrouter_model: string;
  model: string;
  effort: string;
  llm: string;
  effective_llm: string;
  default_max_steps: number;
  default_max_minutes: number;
  default_max_cost_usd: number;
  fail_on_severity: string;
  theme: string;
  max_concurrent_runs: number;
  data_dir: string;
  version: string;
}
export type IdentifierKind = "email" | "username" | "phone";
export type SecretKind = "password" | "otp" | "totp";
export type AccountMode = "login" | "signup";

/** A test login stored for an app (values are never returned; only masks). */
export interface Credential {
  id: string;
  app_id: string;
  name: string;
  mode: AccountMode;
  identifier_kind: IdentifierKind;
  identifier_masked: string;
  identifier_is_pattern: boolean;
  secret_kind: SecretKind;
  has_secret: boolean;
  notes: string;
  placeholders: { identifier: string; password: string | null; otp: string | null };
  created_at: number;
  updated_at: number;
}

export interface DoctorCheck {
  name: string;
  ok: boolean | null;
  detail: string;
  fix: string;
  required: boolean;
}
export interface Overview {
  recent_runs: Run[];
  open_findings_by_severity: Record<Severity, number>;
  open_findings_by_category: Record<string, number>;
  pass_rate_trend: { date: string; passed: number; total: number; pass_rate: number | null }[];
  totals: { apps: number; runs: number; active_runs: number; open_findings: number };
  settings: { api_key_present: boolean; openrouter_key_present: boolean; effective_llm: string };
}
export interface ExporterInfo {
  name: string;
  configured: boolean;
  stub: boolean;
}
export interface ExportResult {
  ok: boolean;
  target: string;
  url: string | null;
  message: string;
  payload: Record<string, unknown> | null;
}
