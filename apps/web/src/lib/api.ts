export function getApiBase(): string {
  if (typeof window !== "undefined") {
    return '/api';
  }
  return process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api";
}

let localSessionRequest: Promise<boolean> | undefined;

async function connectLocalSession(): Promise<boolean> {
  if (!localSessionRequest) {
    localSessionRequest = (async () => {
      try {
        const base = process.env.NEXT_PUBLIC_LOCAL_API_URL || 'http://localhost:8000';
        const target = new URL('/auth/local-session', base);
        // Never send a bootstrap request to a configurable external host.
        if (target.hostname !== 'localhost') return false;
        const result = await fetch(target, {method: 'POST', credentials: 'include', cache: 'no-store'});
        return result.status === 204;
      } catch {
        return false;
      }
    })().finally(() => { localSessionRequest = undefined; });
  }
  return localSessionRequest;
}

export async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  // Save a retryable copy before fetch consumes a Request body (uploads included).
  const retryInput = input instanceof Request ? input.clone() : input;
  let response = await fetch(input, init);
  if (response.status === 401 && typeof window !== 'undefined' && window.location.hostname === 'localhost') {
    const target = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, window.location.href);
    const explicitAuth = new Headers(init?.headers || (input instanceof Request ? input.headers : undefined)).has('Authorization');
    if (!explicitAuth && target.origin === window.location.origin && target.pathname.startsWith('/api/') && await connectLocalSession()) {
      response = await fetch(retryInput, init);
    }
  }
  if (response.status === 401 && typeof window !== 'undefined') {
    window.location.assign('/auth/login');
    throw new Error('Sign in to zdWiki to continue');
  }
  return response;
}

export interface ProjectContext {
  language?: Record<string, string>;
  framework?: Record<string, string>;
  database?: Record<string, string>;
  environment?: string;
}

export interface KnowledgeItem {
  id: string;
  type: string;
  title: string;
  summary: string;
  domains: string[];
  tags: string[];
  status?: string;
  lifecycle_status?: string;
  knowledge_scope?: string;
  knowledge_stability?: string;
  verification_status?: string;
  file_path?: string;
}

export interface Attribution { actor:string; actor_kind:string; timestamp:string; operation?:string; provider?:string; model?:string }
export interface Verification extends Attribution { method:string; evidence:string; revision:string; criteria:string[]; limitations?:string }
export interface Reflection extends Attribution { id:string; revision:number; status:string; cause:string; changed_mind:string; boundaries:string; next_time:string }
export interface ReuseRecord extends Attribution { event_id:string; knowledge_id:string; knowledge_revision:string; result:string; evidence:string }
export interface KnowledgeDetail extends KnowledgeItem {
  revision?:string;
  verification_current?:boolean;
  provenance?:Attribution[];
  verifications?:Verification[];
  workflow?:{current_stage?:string; reflections?:Reflection[]; reuse?:ReuseRecord[]; tests?:Array<{command:string; result:string; evidence:string}>};
  used_in?:Array<ReuseRecord & {loop_id:string}>;

  aliases?: string[];
  relations?: Record<string, string[]>;
  sources?: string[];
  technology?: Record<string, any>;
  version?: Record<string, any>;
  evidence?: Array<Record<string, any>>;
  replaced_by?: string[];
  superseded_by?: string[];
  created_at?: string;
  updated_at?: string;
  body: string;
  backlinks?: Array<{ source_id: string; relation_type: string }>;
}

export interface SearchResult {
  id: string;
  type: string;
  title: string;
  summary: string;
  domains: string[];
  tags: string[];
  score: number;
  bm25_score?: number;
  ranking_multiplier?: number;
  lifecycle_status?: string;
  knowledge_scope?: string;
  verification_status?: string;
  file_path?: string;
  related_ids: string[];
}

export interface GraphNode {
  id: string;
  label: string;
  type: string;
  summary: string;
  domains: string[];
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
}

export interface GraphData {
  center_id?: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface StatsData {
  total_objects: number;
  total_sources: number;
  total_bugs: number;
  total_tests: number;
  total_playbooks: number;
  total_decisions: number;
  total_loops: number;
  by_type: Record<string, number>;
  by_domain: Record<string, number>;
  recent: Array<{ id: string; type: string; title: string; updated_at?: string }>;
  db_size_bytes?: number;
  db_size_formatted?: string;
}

export interface MaintenanceItem {
  id: string;
  category: string;
  severity: string;
  message: string;
  file_path?: string;
  recommendation?: string;
  suggested_action?: string;
}

export interface MaintenanceReport {
  total_scanned: number;
  total_issues: number;
  by_category: Record<string, number>;
  by_severity: Record<string, number>;
  items: MaintenanceItem[];
  is_healthy: boolean;
}

export interface UsageHistoryItem {
  id: number;
  provider: string;
  model: string;
  operation_type: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  cost_usd: number;
  prompt_preview?: string;
  response_preview?: string;
  timestamp: string;
}

export interface UsageMetrics {
  period?: string;
  total_requests: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  avg_latency_ms: number;
  estimated_cost_usd: number;
  price_rates: {
    input_per_1m: number;
    output_per_1m: number;
  };
  by_operation: Record<string, { count: number; tokens: number }>;
  by_model: Record<string, { count: number; tokens: number }>;
  history: UsageHistoryItem[];
}

export async function fetchStats(): Promise<StatsData> {
  const res = await apiFetch(`${getApiBase()}/stats`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Failed to fetch stats");
  return res.json();
}

export async function fetchUsageMetrics(period: string = "all"): Promise<UsageMetrics> {
  const res = await apiFetch(`${getApiBase()}/stats/usage?period=${encodeURIComponent(period)}`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Failed to fetch usage metrics");
  return res.json();
}

export async function fetchKnowledgeList(params?: { type?: string; domain?: string; tag?: string }): Promise<KnowledgeItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.type) searchParams.set("type", params.type);
  if (params?.domain) searchParams.set("domain", params.domain);
  if (params?.tag) searchParams.set("tag", params.tag);
  
  const res = await apiFetch(`${getApiBase()}/knowledge?${searchParams.toString()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Failed to fetch knowledge list");
  return res.json();
}

export async function fetchKnowledgeObject(id: string): Promise<KnowledgeDetail> {
  const res = await apiFetch(`${getApiBase()}/knowledge/${id}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`Knowledge object ${id} not found`);
  return res.json();
}

export async function searchKnowledge(query: string, type?: string, domain?: string, projectContext?: ProjectContext): Promise<SearchResult[]> {
  if (projectContext) {
    const res = await apiFetch(`${getApiBase()}/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        type,
        domain,
        project_context: projectContext
      })
    });
    if (!res.ok) throw new Error("Search failed");
    const data = await res.json();
    return data.results || [];
  }

  const searchParams = new URLSearchParams({ q: query });
  if (type) searchParams.set("type", type);
  if (domain) searchParams.set("domain", domain);
  
  const res = await apiFetch(`${getApiBase()}/search?${searchParams.toString()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Search failed");
  const data = await res.json();
  return data.results || [];
}

export async function fetchGraph(centerId?: string, hops: number = 1): Promise<GraphData> {
  const searchParams = new URLSearchParams({ hops: hops.toString() });
  if (centerId) searchParams.set("center_id", centerId);
  
  const res = await apiFetch(`${getApiBase()}/graph?${searchParams.toString()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Graph fetch failed");
  return res.json();
}

export async function askZdWiki(question: string, maxTokens: number = 6000, projectContext?: ProjectContext) {
  const res = await apiFetch(`${getApiBase()}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      max_context_tokens: maxTokens,
      project_context: projectContext
    })
  });
  if (!res.ok) throw new Error("Ask request failed");
  return res.json();
}

export async function askZdWikiStream(
  question: string,
  maxTokens: number = 6000,
  projectContext?: ProjectContext,
  callbacks?: {
    onChunk?: (text: string) => void;
    onTelemetry?: (data: { tag: string; message: string; detail?: string; tokens?: number; max?: number }) => void;
    onDone?: (data: { used_objects: string[]; sources: string[]; latency_ms: number; in_tokens: number; out_tokens: number }) => void;
    onError?: (err: any) => void;
  }
) {
  try {
    const response = await apiFetch(`${getApiBase()}/ask/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        max_context_tokens: maxTokens,
        project_context: projectContext
      })
    });

    if (!response.ok || !response.body) {
      throw new Error(`Stream request failed: ${response.statusText}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop() || "";

      for (const block of lines) {
        const trimmed = block.trim();
        if (!trimmed) continue;

        let eventType = "message";
        let dataStr = "";

        const eventMatch = trimmed.match(/^event:\s*(\w+)/m);
        if (eventMatch) eventType = eventMatch[1];

        const dataMatch = trimmed.match(/^data:\s*(.+)$/m);
        if (dataMatch) dataStr = dataMatch[1];

        try {
          const parsed = JSON.parse(dataStr);
          if (eventType === "chunk" && callbacks?.onChunk) {
            callbacks.onChunk(parsed.text);
          } else if (eventType === "telemetry" && callbacks?.onTelemetry) {
            callbacks.onTelemetry(parsed);
          } else if (eventType === "done" && callbacks?.onDone) {
            callbacks.onDone(parsed);
          }
        } catch {
          if (eventType === "chunk" && callbacks?.onChunk) {
            callbacks.onChunk(dataStr);
          }
        }
      }
    }
  } catch (err) {
    if (callbacks?.onError) {
      callbacks.onError(err);
    } else {
      throw err;
    }
  }
}

export async function fetchMaintenanceReport(): Promise<MaintenanceReport> {
  const res = await apiFetch(`${getApiBase()}/maintenance/analyze`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Failed to fetch maintenance report");
  return res.json();
}

export async function fetchLoops() {
  const res = await apiFetch(`${getApiBase()}/loops`, { cache: 'no-store' });
  if (!res.ok) throw new Error("Failed to fetch loops");
  return res.json();
}

export async function createLoop(data: any) {
  const res = await apiFetch(`${getApiBase()}/loops`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data)
  });
  if (!res.ok) throw new Error("Failed to create loop");
  return res.json();
}

export async function updateLoopStage(id: string, stageData: any) {
  const res = await apiFetch(`${getApiBase()}/loops/${id}/stage`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(stageData)
  });
  if (!res.ok) throw new Error("Failed to update loop stage");
  return res.json();
}

export async function rebuildIndex() {
  const res = await apiFetch(`${getApiBase()}/index/rebuild`, { method: "POST" });
  if (!res.ok) throw new Error("Rebuild failed");
  return res.json();
}

export interface ProposalItem {
  id: string;
  source_id: string;
  action: string;
  target_object_id?: string;
  reason?: string;
  status: string;
  candidate_id: string;
  candidate_type: string;
  candidate_verification_status?:string;
  candidate_data?:{provenance?:Attribution[]; verifications?:Verification[]};
  citations?:Array<{ref:string; quote:string}>;
  candidate_title: string;
  candidate_summary: string;
  candidate_domains: string[];
  candidate_tags: string[];
  candidate_relations: Record<string, string[]>;
  candidate_sources: string[];
  body: string;
}

export async function compileSource(sourceId: string, mode: "deterministic" | "semantic" = "deterministic"): Promise<ProposalItem[]> {
  const res = await apiFetch(`${getApiBase()}/sources/${sourceId}/compile?mode=${mode}`, { method: "POST" });
  if (!res.ok) throw new Error(await responseError(res));
  return res.json();
}

export async function fetchProposals(sourceId?: string): Promise<ProposalItem[]> {
  const searchParams = new URLSearchParams();
  if (sourceId) searchParams.set("source_id", sourceId);
  const res = await apiFetch(`${getApiBase()}/sources/proposals?${searchParams.toString()}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to fetch proposals");
  return res.json();
}

export async function approveProposal(proposalId: string): Promise<{ status: string; object_id: string }> {
  const res = await apiFetch(`${getApiBase()}/sources/proposals/${proposalId}/approve`, { method: "POST" });
  if (!res.ok) throw new Error("Approval failed");
  return res.json();
}

export async function rejectProposal(proposalId: string): Promise<{ status: string }> {
  const res = await apiFetch(`${getApiBase()}/sources/proposals/${proposalId}/reject`, { method: "POST" });
  if (!res.ok) throw new Error("Rejection failed");
  return res.json();
}


export async function responseError(res:Response):Promise<string> {
  const body=await res.json().catch(()=>({}));
  return typeof body.detail==="string"?body.detail:body.detail?.message||`Request failed (${res.status})`;
}
export async function learningOperation(id:string,operation:string,data:Record<string,unknown>) {
  const route=["approve","reject"].includes(operation)?"proposals":"loops";
  const res=await apiFetch(`${getApiBase()}/${route}/${encodeURIComponent(id)}/${operation}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  if(!res.ok)throw new Error(await responseError(res));
  return res.json();
}
export async function fetchAllProposals():Promise<ProposalItem[]> {
  const res=await apiFetch(`${getApiBase()}/proposals`,{cache:"no-store"});
  if(!res.ok)throw new Error(await responseError(res));
  return res.json();
}
