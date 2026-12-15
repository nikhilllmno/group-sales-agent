// Small shared UI pieces for the console.
import { History, Loader2, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { api, type HistoryRow } from './lib/api'

export function Button({ children, onClick, kind = 'secondary', disabled, title }: {
  children: ReactNode; onClick?: () => void; kind?: 'primary' | 'secondary' | 'danger'; disabled?: boolean; title?: string
}) {
  const style = {
    primary: 'bg-[#1a1a1a] text-white hover:bg-[#333]',
    secondary: 'border border-[#e5e5e3] bg-white text-[#333] hover:bg-[#fafaf8]',
    danger: 'border border-red-200 bg-white text-red-600 hover:bg-red-50',
  }[kind]
  return (
    <button onClick={onClick} disabled={disabled} title={title}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] font-medium disabled:opacity-50 ${style}`}>
      {children}
    </button>
  )
}

export function Card({ title, right, children }: { title?: ReactNode; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-[#e5e5e3] bg-white">
      {(title || right) && (
        <div className="flex items-center justify-between border-b border-[#efefec] px-4 py-2.5">
          <div className="text-[13px] font-semibold">{title}</div>
          <div className="flex items-center gap-2">{right}</div>
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Badge({ children, tone = 'gray' }: { children: ReactNode; tone?: 'gray' | 'green' | 'amber' | 'red' | 'violet' }) {
  const c = { gray: 'bg-[#f1f1ee] text-[#555]', green: 'bg-emerald-50 text-emerald-700', amber: 'bg-amber-50 text-amber-700',
              red: 'bg-red-50 text-red-600', violet: 'bg-violet-50 text-violet-700' }[tone]
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${c}`}>{children}</span>
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <div className="mb-5 flex items-start justify-between">
      <div>
        <h1 className="text-[20px] font-semibold">{title}</h1>
        {subtitle && <p className="mt-0.5 text-[13px] text-[#777]">{subtitle}</p>}
      </div>
      {right}
    </div>
  )
}

export const Spinner = () => <Loader2 className="h-4 w-4 animate-spin text-[#999]" />

export function Status({ error, ok }: { error?: string; ok?: string }) {
  if (error) return <p className="text-[12px] text-red-600">{error}</p>
  if (ok) return <p className="text-[12px] text-emerald-700">{ok}</p>
  return null
}

/** "History" button that opens the change log for one item. */
export function HistoryButton({ kind, itemKey }: { kind: string; itemKey: string }) {
  const [rows, setRows] = useState<HistoryRow[] | null>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => { if (open) api.history(kind, itemKey).then(setRows).catch(() => setRows([])) }, [open, kind, itemKey])
  return (
    <>
      <Button onClick={() => setOpen(true)}><History className="h-3.5 w-3.5" /> History</Button>
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/20" onClick={() => setOpen(false)}>
          <div className="h-full w-[520px] overflow-y-auto bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-[15px] font-semibold">Change history</h2>
              <button onClick={() => setOpen(false)}><X className="h-4 w-4" /></button>
            </div>
            {!rows ? <Spinner /> : rows.length === 0 ? <p className="text-[13px] text-[#777]">No changes yet.</p> : rows.map((r) => (
              <div key={r.id} className="mb-3 rounded-lg border border-[#efefec] p-3">
                <div className="mb-1 text-[12px] text-[#777]">{new Date(r.at).toLocaleString()} · {r.by ?? 'unknown'} · {r.after == null ? 'reset to default' : 'changed'}</div>
                <pre className="max-h-48 overflow-auto whitespace-pre-wrap text-[11px] text-[#444]">{JSON.stringify(r.after, null, 2)}</pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  )
}

/** Rough token count (~4 chars per token), shown under prompt editors like Vapi. */
export const tokens = (s: string) => Math.ceil(s.length / 4)
