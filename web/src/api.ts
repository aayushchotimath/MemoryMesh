// Typed client for the MemoryMesh JSON API (src/memorymesh/api.py).

export type Scope = Record<string, string>;

export interface Evidence {
  evidence_id?: string;
  source_kind: string;
  source_uri: string;
  source_location?: string | null;
  source_date?: string | null;
  excerpt?: string | null;
  trust_level?: string;
  actor?: string | null;
  extractor?: string | null;
  content_hash?: string | null;
  captured_at?: string | null;
}

export interface Fact {
  fact_id: string;
  lineage_id?: string;
  subject_id: string;
  subject_label: string;
  subject_type: string;
  predicate: string;
  predicate_label: string;
  object_label: string;
  object_entity_id?: string | null;
  object_type?: string;
  scope: Scope;
  scope_key?: string;
  statement?: string | null;
  confidence: number;
  authority: number;
  status: string;
  contested: boolean;
  valid_from: string | null;
  valid_to: string | null;
  recorded_at: string | null;
  superseded_at?: string | null;
  supersedes_fact_id?: string | null;
  superseded_by_fact_id?: string | null;
  conflict_id?: string | null;
  version?: number;
  evidence_count: number;
  evidence: Evidence[];
  sources: string[];
  score?: number;
  score_parts?: Record<string, number>;
}

export interface Stats {
  facts_total: number;
  facts_current: number;
  facts_historical: number;
  facts_contested: number;
  entities: number;
  evidence: number;
  conflicts_open: number;
  conflicts_resolved: number;
  events: number;
  ingestions: number;
  last_event_seq: number;
}

export interface Snapshot {
  snapshot_id: string;
  commit_sha: string;
  branch: string | null;
  commit_author: string | null;
  commit_date: string | null;
  commit_message: string | null;
  status: string;
  files_discovered: number;
  files_processed: number;
  files_skipped: number;
  parse_errors: number;
  symbols_extracted: number;
  relationships_extracted: number;
  duration_sec: number;
  peak_mem_mb: number;
  recorded_at: string;
  stats: Record<string, unknown>;
  limits: Record<string, unknown>;
}

export interface RepoInfo {
  repo_id: string;
  project_id: string;
  source_kind: "github" | "local";
  source_url: string | null;
  local_path: string | null;
  default_branch: string | null;
  active_branch: string | null;
  head_commit: string | null;
  metadata: Record<string, any>;
  updated_at: string;
  latest_snapshot: Snapshot | null;
  snapshot_count: number;
}

export interface Project {
  project_id: string;
  name: string;
  kind: "repository" | "knowledge";
  created_at: string;
  stats: Stats;
  repo: RepoInfo | null;
}

export interface EventRow {
  seq: number;
  event_id?: string;
  event_type: string;
  aggregate_type?: string;
  aggregate_id: string;
  actor: string | null;
  recorded_at: string;
  payload?: Record<string, any>;
  hash?: string;
  prev_hash?: string;
}

export interface Ingestion {
  ingest_id?: string;
  outcome: string;
  reason: string;
  fact_id: string | null;
  conflict_id?: string | null;
  recorded_at: string;
  [k: string]: any;
}

export interface Overview {
  project: string;
  kind: "repository" | "knowledge";
  stats: Stats;
  chain_verified: boolean;
  chain_bad_seq: number | null;
  repo: RepoInfo | null;
  current_facts: Fact[];
  open_conflicts: { conflict_id: string; subject_label: string; predicate_label: string; members: string[]; opened_at: string; severity: string }[];
  recent_events: EventRow[];
  recent_ingestions: Ingestion[];
}

export interface ConflictMember extends Fact {
  arbitration_score?: number | null;
  arbitration_components?: Record<string, number> | null;
  arbitration_weights?: Record<string, number> | null;
  recommended?: boolean;
}

export interface Conflict {
  conflict_id: string;
  subject_label: string;
  predicate: string;
  predicate_label: string;
  scope: Scope;
  severity: string;
  status: string;
  opened_at: string;
  resolved_at: string | null;
  resolution_method: string | null;
  resolution_rationale: string | null;
  winner_fact_id: string | null;
  members: ConflictMember[];
  suggestion: { winner_fact_id?: string | null; reason?: string; margin?: number; mode?: string; scores?: any[] };
  recommended_fact_id?: string | null;
  decision_history: EventRow[];
  deferred?: { count?: number; last_deferred_at?: string; last_rationale?: string } | null;
}

export interface CyNode {
  data: {
    id: string;
    label: string;
    type: string;
    status: string;
    contested: boolean;
    historical: boolean;
    fact_count: number;
    valid_from?: string | null;
    valid_to?: string | null;
    sources?: string[];
    conflict_ids?: string[];
    [k: string]: any;
  };
}

export interface CyEdge {
  data: {
    id: string;
    source: string;
    target: string;
    label: string;
    relation: string;
    status: string;
    contested: boolean;
    historical: boolean;
    line_style: "solid" | "dashed" | "dotted";
    confidence: number;
    authority?: number;
    valid_from?: string | null;
    valid_to?: string | null;
    recorded_at?: string | null;
    statement?: string;
    sources?: string[];
    evidence?: Evidence[];
    conflict_id?: string | null;
    [k: string]: any;
  };
}

export interface GraphData {
  nodes: CyNode[];
  edges: CyEdge[];
  node_count: number;
  edge_count: number;
  total_nodes: number;
  total_edges: number;
  truncated: boolean;
  entity_types: { type: string; count: number }[];
  predicates: { predicate: string; count: number }[];
}

export interface Job {
  job_id: string;
  slug: string;
  project_id: string;
  status: "running" | "completed" | "failed";
  stage: string;
  message: string;
  progress: number;
  log: { stage: string; message: string; at: number }[];
  result: Record<string, any> | null;
  error: string | null;
  elapsed_sec: number;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  } catch {
    throw new ApiError("Can't reach the MemoryMesh server. Is it running?", 0);
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    throw new ApiError("The server sent something unexpected.", res.status);
  }
  if (!res.ok) throw new ApiError(data?.error || `Request failed (${res.status}).`, res.status);
  return data as T;
}

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === "") continue;
    u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
}

export const get = <T>(path: string, params: Record<string, any> = {}) => request<T>(path + qs(params));
export const post = <T>(path: string, body: unknown) => request<T>(path, { method: "POST", body: JSON.stringify(body) });

export function graphExportUrl(params: Record<string, any>): string {
  return `/api/graph/export${qs(params)}`;
}
