// Typed client for the Group Sales backend. Every call carries the InsForge access token;
// on a 401 the session is refreshed once and the call retried.
import { createClient } from '@insforge/sdk'

export const insforge = createClient({
  baseUrl: import.meta.env.VITE_INSFORGE_URL,
  anonKey: import.meta.env.VITE_INSFORGE_ANON_KEY,
})

export const AUTH_DISABLED = import.meta.env.VITE_AUTH_DISABLED === '1'
const BASE = `${import.meta.env.VITE_GSA_API_URL ?? ''}/gsa/api`

let token: string | null = null
export const setToken = (t: string | null) => { token = t }

/** Fresh access token from the InsForge session (refresh cookie), or null if signed out. */
export async function refreshToken(): Promise<string | null> {
  const { data } = await insforge.auth.refreshSession()
  token = (data as { accessToken?: string } | null)?.accessToken ?? null
  return token
}

async function call<T>(method: string, path: string, body?: unknown, retry = true): Promise<T> {
  const r = await fetch(BASE + path, {
    method,
    headers: { ...(body ? { 'Content-Type': 'application/json' } : {}),
               ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (r.status === 401 && retry && !AUTH_DISABLED && (await refreshToken())) return call(method, path, body, false)
  if (!r.ok) {
    const detail = await r.json().then((b) => b?.detail).catch(() => undefined)
    throw new Error(detail ? String(detail) : `${r.status} ${r.statusText}`)
  }
  return r.json() as Promise<T>
}

/** URL a new tab can open (no headers there), e.g. the proposal PDF. */
export const authedUrl = (path: string) => `${BASE}${path}${token ? `?access_token=${encodeURIComponent(token)}` : ''}`

// ---- types ----
export interface QuoteLine { label: string; amount: number; rule_trace: string[] }
export interface Quote { lines: QuoteLine[]; subtotal_pretax: number; tax: number; total: number }
export interface Draft {
  subject: string; body: string; html?: string; to: string; cc?: string[];
  manager_note?: string | null; manually_edited?: boolean
}
export interface QueryState { status?: string; question?: string; draft?: string | null; classification?: { category: string; reason: string } }
export interface Enquiry {
  thread_id: string; status: string; company?: string; contact_name?: string; client_email?: string;
  subject?: string; facts: Record<string, unknown>; facts_display?: Record<string, unknown>;
  quote?: Quote | null; draft?: Draft | null; updated_at?: string; channel?: string;
  kind?: string; query?: QueryState | null; slack_ts?: string | null
}
export interface Email {
  id: string; direction: 'inbound' | 'outbound'; from_addr?: string; to_addr?: string; cc_addrs?: string[];
  subject?: string; body?: string; html?: string; sent_at?: string
}
export interface InsightNight {
  date: string; weekday: string; occupancy: number; transient_adr: number; transient_demand: number;
  displaced_rooms: number; estimated: boolean; available: Record<string, number>; group_rate: number; rate_vs_adr: number
}
export interface Insight {
  ready: boolean; room_types?: string[]; requested?: Record<string, number>; group_room_type?: string;
  summary?: { displacement_revenue: number; uplift_pct: number; verdict: string; economic_floor: number;
              revenue_without: number; revenue_with: number; displaced_revenue: number; group_revenue: number };
  nights?: InsightNight[]
}
export interface ToolField { name: string; type: string; description: string; default_description: string }
export interface Tool {
  name: string; description: string; default_description: string; fields: ToolField[];
  customized: boolean; used_by: string[]
}
export interface PipelineStep { label: string; kind: 'ai' | 'engine' | 'code' | 'human'; ref: string | null; lane?: 'route' | 'group' | 'query' | 'other' }
export interface EngineTool {
  id: string; name: string; module: string; purpose: string; sections: string[]; how: string[]; steps?: PipelineStep[]
}
export interface Agent {
  id: string; name: string; purpose: string; source: string; model: string; system_prompt: string;
  default_model: string; default_system_prompt: string; skills: string[]; customized: boolean;
  tools: Tool[]; updated_by?: string; updated_at?: string
}
export interface Skill { id: string; name: string; content: string; enabled: boolean; used_by: string[]; updated_by?: string; updated_at?: string }
export interface Section { id: string; title: string; value: Record<string, unknown>; customized: boolean; updated_by?: string; updated_at?: string }
export interface HistoryRow { id: string; kind: string; key: string; before: unknown; after: unknown; by?: string; at: string }

// ---- endpoints ----
export const api = {
  me: () => call<{ email: string | null }>('GET', '/me'),
  enquiries: () => call<Enquiry[]>('GET', '/enquiries'),
  enquiry: (id: string) => call<{ enquiry: Enquiry; emails: Email[] }>('GET', `/enquiries/${encodeURIComponent(id)}`),
  insight: (id: string) => call<Insight>('GET', `/enquiries/${encodeURIComponent(id)}/insight`),
  recalculate: (id: string) => call<{ applied: string[]; warnings: string[]; insight: Insight }>('POST', `/enquiries/${encodeURIComponent(id)}/recalculate`),
  refine: (id: string, instruction: string) =>
    call<Draft & { flags?: string[]; warnings?: string[] }>('POST', `/enquiries/${encodeURIComponent(id)}/refine`, { instruction }),
  saveDraft: (id: string, subject: string, body: string) =>
    call<Draft & { flags: string[] }>('PUT', `/enquiries/${encodeURIComponent(id)}/draft`, { subject, body }),
  approve: (id: string) => call<{ sent: boolean; to: string }>('POST', `/enquiries/${encodeURIComponent(id)}/approve`),

  agents: () => call<{ agents: Agent[]; deterministic_tools: EngineTool[] }>('GET', '/agents'),
  saveAgent: (id: string, a: { system_prompt: string | null; model: string | null; skills: string[] }) =>
    call('PUT', `/agents/${id}`, a),
  resetAgent: (id: string) => call('POST', `/agents/${id}/reset`),

  tools: () => call<{ ai_tools: Tool[]; deterministic_tools: EngineTool[] }>('GET', '/tools'),
  saveTool: (name: string, description: string | null, field_descriptions: Record<string, string>) =>
    call('PUT', `/tools/${name}`, { description, field_descriptions }),
  resetTool: (name: string) => call('POST', `/tools/${name}/reset`),

  skills: () => call<Skill[]>('GET', '/skills'),
  createSkill: (s: { name: string; content: string; enabled: boolean }) => call<Skill>('POST', '/skills', s),
  saveSkill: (id: string, s: { name: string; content: string; enabled: boolean }) => call<Skill>('PUT', `/skills/${id}`, s),
  deleteSkill: (id: string) => call('DELETE', `/skills/${id}`),

  sections: () => call<{ sections: Section[]; read_only: Record<string, unknown> }>('GET', '/config/sections'),
  saveSection: (id: string, value: Record<string, unknown>) => call('PUT', `/config/sections/${id}`, { value }),
  resetSection: (id: string) => call('DELETE', `/config/sections/${id}`),

  source: (rel: string) => call<{ module: string; source: string }>('GET', `/agents/source?rel=${encodeURIComponent(rel)}`),
  pmsAvailability: (start: string, nights: number) =>
    call<Record<string, Record<string, number>>>('GET', `/pms/availability?start=${start}&nights=${nights}`),
  queries: () => call<Enquiry[]>('GET', '/queries'),
  kb: () => call<{ content: string; updated_by?: string; updated_at?: string }>('GET', '/kb'),
  saveKb: (content: string) => call('PUT', '/kb', { content }),
  history: (kind: string, key: string) => call<HistoryRow[]>('GET', `/history?kind=${kind}&key=${encodeURIComponent(key)}`),
}
