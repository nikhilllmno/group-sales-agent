// Leads: every email deal, its thread, and the draft workbench (edit, refine with the agent,
// recalculate displacement, preview PDF, send). Nothing is sent without the Send click.
import { ArrowLeft, FileText, RefreshCw, Send } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, authedUrl, type Email, type Enquiry, type Insight } from '../lib/api'
import { Badge, Button, Card, PageHeader, Spinner, Status } from '../ui'

const money = (n?: number | null) => n == null ? '-' : '$' + n.toLocaleString('en-US', { maximumFractionDigits: 0 })
const STATUS_TONE: Record<string, 'gray' | 'green' | 'amber' | 'violet'> = {
  COLLECTING: 'amber', QUOTED_ROUGH: 'violet', QUOTED_FINAL: 'violet', SENT: 'green',
}

export function Leads() {
  const [list, setList] = useState<Enquiry[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const load = useCallback(() => api.enquiries().then(setList), [])
  useEffect(() => { void load(); const t = setInterval(load, 20000); return () => clearInterval(t) }, [load])

  if (open) return <LeadDetail id={open} onBack={() => { setOpen(null); void load() }} />
  if (!list) return <Spinner />
  return (
    <div>
      <PageHeader title="Leads" subtitle={`${list.length} email deals · new enquiries to salesagent.dextr@gmail.com appear within ~20s`} />
      <div className="overflow-hidden rounded-xl border border-[#e5e5e3] bg-white">
        <table className="w-full text-[13px]">
          <thead className="bg-[#fafaf8] text-left text-[11px] uppercase tracking-wide text-[#999]">
            <tr><th className="px-4 py-2">Company / contact</th><th className="px-2">Subject</th><th className="px-2">Status</th>
              <th className="px-2 text-right">Quote</th><th className="px-4 text-right">Updated</th></tr>
          </thead>
          <tbody>
            {list.map((e) => (
              <tr key={e.thread_id} onClick={() => setOpen(e.thread_id)} className="cursor-pointer border-t border-[#f2f2ef] hover:bg-[#fafaf8]">
                <td className="px-4 py-2.5"><div className="font-medium">{e.company ?? 'Unknown'}</div><div className="text-[12px] text-[#999]">{e.contact_name} · {e.client_email}</div></td>
                <td className="px-2 text-[#555]">{e.subject}</td>
                <td className="px-2"><Badge tone={STATUS_TONE[e.status] ?? 'gray'}>{e.status}</Badge>{e.draft && <span className="ml-1"><Badge tone="amber">draft</Badge></span>}</td>
                <td className="px-2 text-right">{money(e.quote?.total)}</td>
                <td className="px-4 text-right text-[12px] text-[#999]">{e.updated_at ? new Date(e.updated_at).toLocaleString() : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function LeadDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const [data, setData] = useState<{ enquiry: Enquiry; emails: Email[] } | null>(null)
  const [version, setVersion] = useState(0)
  const reload = useCallback(async () => { setData(await api.enquiry(id)); setVersion((v) => v + 1) }, [id])
  useEffect(() => { void reload() }, [reload])
  if (!data) return <Spinner />
  const { enquiry: e, emails } = data

  return (
    <div className="space-y-4">
      <button onClick={onBack} className="flex items-center gap-1 text-[13px] text-[#777]"><ArrowLeft className="h-4 w-4" /> Leads</button>
      <PageHeader title={`${e.company ?? 'Unknown'} - ${e.subject ?? ''}`}
        subtitle={`${e.contact_name ?? ''} · ${e.client_email ?? ''} · ${e.status}`} />
      <Card title="Facts">
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-[12px]">
          {Object.entries(e.facts_display ?? e.facts).filter(([k]) => k !== 'dates').map(([k, v]) => (
            <span key={k}><span className="text-[#999]">{k}:</span> {String(v)}</span>
          ))}
        </div>
      </Card>
      <Card title={`Email thread (${emails.length})`}>
        <div className="space-y-3">
          {emails.map((m) => (
            <div key={m.id} className={`rounded-lg border p-3 ${m.direction === 'inbound' ? 'border-[#e5e5e3]' : 'border-emerald-100 bg-emerald-50/30'}`}>
              <div className="mb-1 text-[11px] text-[#999]">{m.direction === 'inbound' ? `From ${m.from_addr}` : `To ${m.to_addr}`} · {m.sent_at ? new Date(m.sent_at).toLocaleString() : ''} · {m.subject}</div>
              {m.html ? <div className="text-[13px]" dangerouslySetInnerHTML={{ __html: m.html }} />
                : <pre className="whitespace-pre-wrap font-sans text-[13px]">{m.body}</pre>}
            </div>
          ))}
        </div>
      </Card>
      {e.draft ? <DraftPanel enquiry={e} version={version} onChanged={reload} /> : (
        <Card><p className="text-[13px] text-[#777]">No pending draft. The agent drafts a reply when the client writes again.</p></Card>
      )}
    </div>
  )
}

function DraftPanel({ enquiry: e, version, onChanged }: { enquiry: Enquiry; version: number; onChanged: () => Promise<void> }) {
  const d = e.draft!
  const [instruction, setInstruction] = useState('')
  const [editing, setEditing] = useState<{ subject: string; body: string } | null>(null)
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const [warnings, setWarnings] = useState<string[]>([])

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setMsg({})
    try { await fn() } catch (err) { setMsg({ error: (err as Error).message }) }
    setBusy('')
  }
  const refine = () => run('refine', async () => {
    const r = await api.refine(e.thread_id, instruction.trim())
    setWarnings([...(r.warnings ?? []), ...(r.flags ?? []).map((f) => `$${f} in the text is not in the quote`)])
    setInstruction(''); setMsg({ ok: 'Draft updated.' }); await onChanged()
  })
  const saveEdit = () => run('save', async () => {
    const r = await api.saveDraft(e.thread_id, editing!.subject, editing!.body)
    setWarnings(r.flags.map((f) => `$${f} is not in the quote; press Recalculate to apply typed prices`))
    setEditing(null); setMsg({ ok: 'Saved your edits.' }); await onChanged()
  })
  const send = () => run('send', async () => {
    if (!confirm(`Send this email to ${d.to}${d.cc?.length ? ` (cc ${d.cc.join(', ')})` : ''}?`)) return
    const r = await api.approve(e.thread_id); setMsg({ ok: `Sent to ${r.to}.` }); await onChanged()
  })

  return (
    <Card title="Draft - awaiting your approval" right={<>
      <Button onClick={() => setEditing({ subject: d.subject, body: d.body })} disabled={!!editing}>Edit</Button>
      {e.quote && <Button onClick={() => window.open(authedUrl(`/enquiries/${encodeURIComponent(e.thread_id)}/pdf`), '_blank')}><FileText className="h-3.5 w-3.5" /> PDF</Button>}
      <Button kind="primary" onClick={send} disabled={!!busy}><Send className="h-3.5 w-3.5" /> {busy === 'send' ? 'Sending...' : 'Send to client'}</Button>
    </>}>
      <div className="space-y-3">
        {e.quote && <InsightBox id={e.thread_id} version={version} onRecalculated={onChanged} />}
        {d.manager_note && <div className="rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-[12px] text-violet-800"><b>Note:</b> {d.manager_note}</div>}
        <div className="text-[12px] text-[#777]">To: {d.to}{d.cc?.length ? ` · Cc: ${d.cc.join(', ')}` : ''} · Subject: {d.subject}</div>
        {editing ? (
          <div className="space-y-2">
            <input value={editing.subject} onChange={(x) => setEditing({ ...editing, subject: x.target.value })} className="w-full rounded-lg border border-[#e5e5e3] px-3 py-1.5 text-[13px]" />
            <textarea value={editing.body} onChange={(x) => setEditing({ ...editing, body: x.target.value })} rows={20} className="w-full rounded-lg border border-[#e5e5e3] p-3 font-mono text-[12.5px]" />
            <div className="flex gap-2"><Button kind="primary" onClick={saveEdit} disabled={!!busy}>Save edits</Button><Button onClick={() => setEditing(null)}>Cancel</Button></div>
          </div>
        ) : (
          <div className="rounded-lg border border-[#efefec] p-3 text-[13px]">
            {d.html ? <div dangerouslySetInnerHTML={{ __html: d.html }} /> : <pre className="whitespace-pre-wrap font-sans">{d.body}</pre>}
          </div>
        )}
        <Status {...msg} />
        {warnings.map((w) => <p key={w} className="text-[12px] text-amber-700">⚠ {w}</p>)}
        <div className="flex gap-2">
          <input value={instruction} onChange={(x) => setInstruction(x.target.value)} onKeyDown={(x) => x.key === 'Enter' && instruction.trim() && refine()}
            placeholder="Tell the agent what to change (e.g. 10% off guest rooms, add airport transfers $600, more formal)"
            className="flex-1 rounded-lg border border-[#e5e5e3] px-3 py-2 text-[13px] outline-none focus:border-[#999]" />
          <Button onClick={refine} disabled={!!busy || !instruction.trim()}>{busy === 'refine' ? 'Refining...' : 'Refine'}</Button>
        </div>
      </div>
    </Card>
  )
}

function InsightBox({ id, version, onRecalculated }: { id: string; version: number; onRecalculated: () => Promise<void> }) {
  const [data, setData] = useState<Insight | null>(null)
  const [busy, setBusy] = useState(false)
  const [applied, setApplied] = useState<string[]>([])
  useEffect(() => { api.insight(id).then(setData).catch(() => setData(null)) }, [id, version])
  if (!data?.ready || !data.summary || !data.nights) return null
  const s = data.summary
  const pct = (n: number) => `${n >= 0 ? '+' : ''}${(n * 100).toFixed(1)}%`
  const tone = s.verdict === 'HEALTHY' ? 'border-emerald-200 bg-emerald-50/50' : s.verdict === 'MARGINAL' ? 'border-amber-200 bg-amber-50/50' : 'border-red-200 bg-red-50/50'
  const recalc = async () => {
    setBusy(true)
    try { const r = await api.recalculate(id); setApplied(r.applied.length ? r.applied : ['No price changes found; refreshed']); await onRecalculated() }
    finally { setBusy(false) }
  }
  return (
    <div className={`rounded-lg border ${tone}`}>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-3 py-2 text-[12px]">
        <b>Displacement revenue {money(s.displacement_revenue)} ({pct(s.uplift_pct)}) · {s.verdict}</b>
        <span>Without group {money(s.revenue_without)}</span><span>With group {money(s.revenue_with)}</span>
        <span>Transient given up {money(s.displaced_revenue)}</span><span>Economic floor {money(s.economic_floor)}</span>
        <span className="ml-auto"><Button onClick={recalc} disabled={busy}><RefreshCw className="h-3.5 w-3.5" /> {busy ? 'Recalculating...' : 'Recalculate'}</Button></span>
      </div>
      {applied.length > 0 && <p className="px-3 pb-1 text-[11px]">Applied: {applied.join(' · ')}</p>}
      <table className="w-full border-t border-[#e5e5e3] bg-white/70 text-[11.5px]">
        <thead><tr className="text-left text-[#888]"><th className="px-3 py-1">Night</th><th>Occ.</th><th>Guests</th><th>ADR</th><th>Group rate</th>
          {data.room_types!.map((t) => <th key={t}>{t} avail/req</th>)}<th>Displaced</th></tr></thead>
        <tbody>{data.nights.map((n) => (
          <tr key={n.date} className="border-t border-[#efefec]">
            <td className="px-3 py-1">{n.weekday} {n.date}{n.estimated ? ' (est.)' : ''}</td><td>{Math.round(n.occupancy * 100)}%</td><td>{n.transient_demand}</td>
            <td>${n.transient_adr.toFixed(2)}</td><td>${n.group_rate.toFixed(2)} <span className="text-[#999]">({pct(n.rate_vs_adr)})</span></td>
            {data.room_types!.map((t) => { const a = n.available[t] ?? 0, r = data.requested![t] ?? 0
              return <td key={t} className={r > a ? 'font-semibold text-red-600' : ''}>{a} / {r}</td> })}
            <td>{n.displaced_rooms}</td>
          </tr>))}</tbody>
      </table>
    </div>
  )
}
