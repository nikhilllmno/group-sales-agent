// Guest queries: emails the master orchestrator classified as a guest question (or 'other'),
// how each was handled (auto-answered, waiting for the owner on Slack, sent) and the thread.
import { AlertTriangle, ArrowLeft, Bot, CheckCircle2, Clock, Inbox, Mail, MessageSquare, RefreshCw, Send, Slash, type LucideIcon } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, type Email, type Enquiry } from '../lib/api'
import { Button, PageHeader, Spinner } from '../ui'

type Tone = 'green' | 'amber' | 'violet' | 'gray' | 'red'
type Filter = 'all' | 'auto' | 'owner' | 'sent' | 'other'

const TONE: Record<Tone, string> = {
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  amber: 'bg-amber-50 text-amber-700 ring-amber-200',
  violet: 'bg-violet-50 text-violet-700 ring-violet-200',
  gray: 'bg-[#f3f3f0] text-[#666] ring-[#e5e5e3]',
  red: 'bg-red-50 text-red-600 ring-red-200',
}

const STATUS: Record<string, { label: string; tone: Tone; icon: LucideIcon; filter: Filter }> = {
  answered: { label: 'Answered automatically', tone: 'green', icon: Bot, filter: 'auto' },
  awaiting_owner: { label: 'Waiting for owner', tone: 'amber', icon: Clock, filter: 'owner' },
  draft_on_slack: { label: 'Draft on Slack', tone: 'violet', icon: MessageSquare, filter: 'owner' },
  sent: { label: 'Sent by owner', tone: 'green', icon: Send, filter: 'sent' },
  escalation_failed: { label: 'Slack failed', tone: 'red', icon: AlertTriangle, filter: 'owner' },
}
const OTHER = { label: 'Not answered (other)', tone: 'gray' as Tone, icon: Slash, filter: 'other' as Filter }
const RECEIVED = { label: 'Received', tone: 'gray' as Tone, icon: Inbox, filter: 'all' as Filter }

const statusOf = (e: Enquiry) => (e.kind === 'other' ? OTHER : STATUS[e.query?.status ?? ''] ?? RECEIVED)

function Pill({ e }: { e: Enquiry }) {
  const s = statusOf(e)
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${TONE[s.tone]}`}>
      <s.icon className="h-3 w-3" /> {s.label}
    </span>
  )
}

function ago(iso?: string) {
  if (!iso) return ''
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (m < 1) return 'just now'
  if (m < 60) return `${m}m ago`
  if (m < 1440) return `${Math.round(m / 60)}h ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

const initial = (email?: string) => (email ?? '?').trim()[0]?.toUpperCase() ?? '?'
const withoutQuote = (body = '') => body.split(/\n\s*On .{5,200}wrote:\s*\n/s)[0].replace(/\n(>.*\n?)+$/g, '').trim()

export function Queries() {
  const [list, setList] = useState<Enquiry[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const load = useCallback(() => api.queries().then(setList), [])
  useEffect(() => { void load(); const t = setInterval(load, 20000); return () => clearInterval(t) }, [load])

  if (open) return <QueryDetail id={open} onBack={() => { setOpen(null); void load() }} />
  if (!list) return <Spinner />
  const count = (f: Filter) => (f === 'all' ? list.length : list.filter((e) => statusOf(e).filter === f).length)
  const shown = filter === 'all' ? list : list.filter((e) => statusOf(e).filter === filter)
  const tiles: { id: Filter; label: string; icon: LucideIcon; accent: string }[] = [
    { id: 'all', label: 'All emails', icon: Mail, accent: 'text-[#333]' },
    { id: 'auto', label: 'Answered automatically', icon: Bot, accent: 'text-emerald-600' },
    { id: 'owner', label: 'Needs owner (Slack)', icon: Clock, accent: 'text-amber-600' },
    { id: 'sent', label: 'Sent by owner', icon: Send, accent: 'text-violet-600' },
    { id: 'other', label: 'Not answered', icon: Slash, accent: 'text-[#999]' },
  ]

  return (
    <div>
      <PageHeader title="Guest queries"
        subtitle="Guest questions are answered from the knowledge base automatically; anything else goes to the owner on Slack."
        right={<Button onClick={() => void load()}><RefreshCw className="h-3.5 w-3.5" /> Refresh</Button>} />

      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-5">
        {tiles.map((t) => (
          <button key={t.id} onClick={() => setFilter(t.id)}
            className={`rounded-xl border bg-white p-3 text-left transition ${filter === t.id ? 'border-[#1a1a1a] shadow-sm' : 'border-[#e5e5e3] hover:border-[#ccc]'}`}>
            <t.icon className={`mb-2 h-4 w-4 ${t.accent}`} />
            <div className="text-[22px] font-semibold leading-none">{count(t.id)}</div>
            <div className="mt-1 text-[12px] text-[#777]">{t.label}</div>
          </button>
        ))}
      </div>

      <div className="space-y-2">
        {shown.length === 0 && (
          <div className="rounded-xl border border-dashed border-[#e5e5e3] bg-white py-12 text-center text-[13px] text-[#999]">Nothing here yet.</div>
        )}
        {shown.map((e) => (
          <button key={e.thread_id} onClick={() => setOpen(e.thread_id)}
            className="flex w-full items-start gap-3 rounded-xl border border-[#e5e5e3] bg-white p-4 text-left transition hover:border-[#ccc] hover:shadow-sm">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#f1f1ee] text-[13px] font-semibold text-[#555]">{initial(e.client_email)}</div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="truncate text-[14px] font-semibold">{e.subject}</span>
                <span className="ml-auto shrink-0 text-[11px] text-[#999]">{ago(e.updated_at)}</span>
              </div>
              <div className="truncate text-[12px] text-[#888]">{e.client_email}</div>
              {(e.query?.question || e.query?.classification?.reason) && (
                <div className="mt-1.5 line-clamp-2 text-[12.5px] text-[#555]">{e.query?.question ?? e.query?.classification?.reason}</div>
              )}
            </div>
            <div className="shrink-0 pt-0.5"><Pill e={e} /></div>
          </button>
        ))}
      </div>
    </div>
  )
}

function QueryDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const [data, setData] = useState<{ enquiry: Enquiry; emails: Email[] } | null>(null)
  useEffect(() => { api.enquiry(id).then(setData) }, [id])
  if (!data) return <Spinner />
  const { enquiry: e, emails } = data
  return (
    <div className="space-y-4">
      <button onClick={onBack} className="flex items-center gap-1 text-[13px] text-[#777] hover:text-[#333]"><ArrowLeft className="h-4 w-4" /> Guest queries</button>
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-[20px] font-semibold">{e.subject}</h1>
          <p className="text-[13px] text-[#777]">{e.client_email}</p>
        </div>
        <Pill e={e} />
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
        <section className="rounded-xl border border-[#e5e5e3] bg-[#fbfbf9] p-4">
          <div className="mb-3 text-[12px] font-semibold uppercase tracking-wide text-[#999]">Conversation ({emails.length})</div>
          <div className="space-y-3">
            {emails.map((m) => {
              const guest = m.direction === 'inbound'
              return (
                <div key={m.id} className={`flex ${guest ? 'justify-start' : 'justify-end'}`}>
                  <div className={`max-w-[85%] rounded-2xl px-4 py-3 shadow-sm ${guest ? 'rounded-tl-sm border border-[#e5e5e3] bg-white' : 'rounded-tr-sm bg-[#1a1a1a] text-white'}`}>
                    <div className={`mb-1 text-[11px] ${guest ? 'text-[#999]' : 'text-white/60'}`}>
                      {guest ? m.from_addr : 'Wyndham Grand Chicago'} · {m.sent_at ? new Date(m.sent_at).toLocaleString() : ''}
                    </div>
                    <div className="whitespace-pre-wrap text-[13px] leading-relaxed">{withoutQuote(m.body)}</div>
                  </div>
                </div>
              )
            })}
          </div>
        </section>
        <Handling e={e} />
      </div>
    </div>
  )
}

/** Timeline of what the orchestrator and the owner did with this email. */
function Handling({ e }: { e: Enquiry }) {
  const q = e.query ?? {}
  const st = q.status ?? ''
  const escalated = ['awaiting_owner', 'draft_on_slack', 'sent', 'escalation_failed'].includes(st)
  const steps: { label: string; detail?: string; done: boolean; tone?: Tone }[] = [
    { label: `Classified as ${q.classification?.category?.replace('_', ' ') ?? e.kind}`, detail: q.classification?.reason, done: true },
  ]
  if (e.kind === 'other') steps.push({ label: 'Stored, no reply sent', done: true })
  else if (st === 'answered') steps.push({ label: 'Answered from the knowledge base', detail: 'Sent automatically in the same thread', done: true, tone: 'green' })
  else if (escalated) {
    steps.push({ label: st === 'escalation_failed' ? 'Slack post failed, guest not contacted' : 'Escalated to the owner on Slack',
                 detail: q.question, done: true, tone: st === 'escalation_failed' ? 'red' : 'amber' })
    if (st !== 'escalation_failed') steps.push({ label: 'Holding reply sent to the guest', done: true })
    steps.push({ label: 'Owner answered, draft posted on Slack', done: st === 'draft_on_slack' || st === 'sent' })
    steps.push({ label: "Owner replied 'send', email sent", done: st === 'sent', tone: 'green' })
  }
  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-[#e5e5e3] bg-white p-4">
        <div className="mb-3 text-[12px] font-semibold uppercase tracking-wide text-[#999]">How it was handled</div>
        <ol className="relative space-y-4 border-l border-[#e5e5e3] pl-5">
          {steps.map((s, i) => (
            <li key={i} className="relative">
              <span className={`absolute -left-[27px] top-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full ring-4 ring-white ${s.done ? (s.tone === 'red' ? 'bg-red-500' : s.tone === 'amber' ? 'bg-amber-500' : 'bg-emerald-500') : 'bg-[#ddd]'}`}>
                {s.done && <CheckCircle2 className="h-3.5 w-3.5 text-white" />}
              </span>
              <div className={`text-[13px] ${s.done ? 'font-medium text-[#222]' : 'text-[#aaa]'}`}>{s.label}</div>
              {s.detail && <div className="mt-0.5 text-[12px] text-[#777]">{s.detail}</div>}
            </li>
          ))}
        </ol>
      </section>
      {q.draft && (
        <section className="rounded-xl border border-violet-200 bg-violet-50/40 p-4">
          <div className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-wide text-violet-700"><MessageSquare className="h-3.5 w-3.5" /> {st === 'sent' ? 'Sent reply' : 'Draft on Slack'}</div>
          <div className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-[#333]">{q.draft}</div>
          {st === 'draft_on_slack' && <div className="mt-2 text-[11px] text-violet-700">Reply `send` in the Slack thread to email it.</div>}
        </section>
      )}
    </div>
  )
}
