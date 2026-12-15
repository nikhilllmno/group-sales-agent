// Knowledge: the hotel config the engines price from (rates, venues, F&B, taxes, forecast...).
// Saved sections are validated on the server by pricing a sample deal before they go live.
import { Braces, RotateCcw, Table2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Section } from '../lib/api'
import { Badge, Button, Card, HistoryButton, PageHeader, Spinner, Status } from '../ui'

type Json = unknown
type Obj = Record<string, Json>
const isObj = (v: Json): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)
const isNum = (v: Json) => typeof v === 'number'

const NOTES: Record<string, string> = {
  FORECAST_MONTHS: 'Per month: Mon-Thu forecast occupancy (0-1) and transient ADR ($). Other weekdays adjust via FORECAST_DOW.',
  FORECAST_DOW: 'Weekday (0=Mon .. 6=Sun): [occupancy points change, ADR multiplier].',
  VOLUME_MATRIX: 'Rows: rooms from (1, 50, 150...). Columns: nights from (1, 2, 3). Value: discount fraction.',
  RATE_CARDS: 'Base rate per room-night by room type and occupancy (USD).',
  WEEKEND_DOW: 'Weekdays with the weekend surcharge (4=Fri, 5=Sat).',
  PEAK_RANGES: '[[month, day], [month, day]] ranges with the peak surcharge.',
  TAX_RATES: 'Fractions: 0.174 = 17.4%.',
}

export function Knowledge() {
  const [sections, setSections] = useState<Section[] | null>(null)
  const [readOnly, setReadOnly] = useState<Record<string, Json>>({})
  const [active, setActive] = useState('rates')
  const load = async () => { const d = await api.sections(); setSections(d.sections); setReadOnly(d.read_only) }
  useEffect(() => { void load() }, [])
  if (!sections) return <Spinner />
  const section = sections.find((s) => s.id === active)

  return (
    <div>
      <PageHeader title="Knowledge" subtitle="Hotel config the pricing, displacement and availability engines read. Changes go live within 30s; open deals update when re-priced (Recalculate)." />
      <div className="mb-4 flex flex-wrap gap-1.5">
        {sections.map((s) => (
          <button key={s.id} onClick={() => setActive(s.id)}
            className={`rounded-full px-3 py-1 text-[12px] ${s.id === active ? 'bg-[#1a1a1a] text-white' : 'border border-[#e5e5e3] bg-white text-[#555]'}`}>
            {s.title}{s.customized ? ' •' : ''}
          </button>
        ))}
        <button onClick={() => setActive('_kb')}
          className={`rounded-full px-3 py-1 text-[12px] ${active === '_kb' ? 'bg-[#1a1a1a] text-white' : 'border border-[#e5e5e3] bg-white text-[#555]'}`}>Guest knowledge base (.md)</button>
        <button onClick={() => setActive('_readonly')}
          className={`rounded-full px-3 py-1 text-[12px] ${active === '_readonly' ? 'bg-[#1a1a1a] text-white' : 'border border-[#e5e5e3] bg-white text-[#555]'}`}>Intake form (read-only)</button>
      </div>
      {active === '_kb' ? <KbEditor /> : section ? <SectionEditor key={section.id + (section.updated_at ?? '')} section={section} onSaved={load} /> : (
        <Card title="Intake fields (read-only)"><pre className="overflow-auto text-[11.5px]">{JSON.stringify(readOnly, null, 2)}</pre></Card>
      )}
    </div>
  )
}

export function SectionEditor({ section, onSaved }: { section: Section; onSaved: () => Promise<void> }) {
  const [value, setValue] = useState<Obj>(structuredClone(section.value))
  const [raw, setRaw] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})

  const save = async () => {
    let v = value
    if (raw !== null) {
      try { v = JSON.parse(raw) } catch { return setMsg({ error: 'Invalid JSON' }) }
    }
    try {
      await api.saveSection(section.id, v)
      setMsg({ ok: 'Saved and validated. Live within 30s.' }); setRaw(null); await onSaved()
    } catch (e) { setMsg({ error: (e as Error).message }) }
  }
  const reset = async () => {
    if (!confirm(`Reset "${section.title}" to the code defaults?`)) return
    await api.resetSection(section.id); setMsg({ ok: 'Reset to default.' }); await onSaved()
  }

  return (
    <Card title={<span>{section.title} {section.customized && <Badge tone="violet">edited{section.updated_by ? ` by ${section.updated_by}` : ''}</Badge>}</span>}
      right={<>
        <Button onClick={() => setRaw(raw === null ? JSON.stringify(value, null, 2) : null)}>
          {raw === null ? <><Braces className="h-3.5 w-3.5" /> JSON</> : <><Table2 className="h-3.5 w-3.5" /> Tables</>}
        </Button>
        <HistoryButton kind="config" itemKey={section.id} />
        <Button onClick={reset}><RotateCcw className="h-3.5 w-3.5" /> Reset</Button>
        <Button kind="primary" onClick={save}>Save</Button>
      </>}>
      <div className="mb-3"><Status {...msg} /></div>
      {raw !== null ? (
        <textarea value={raw} onChange={(e) => setRaw(e.target.value)} rows={24}
          className="w-full rounded-lg border border-[#e5e5e3] p-3 font-mono text-[12px] outline-none focus:border-[#999]" />
      ) : (
        <div className="space-y-6">
          {Object.entries(value).map(([attr, v]) => (
            <div key={attr}>
              <div className="mb-1 text-[12px] font-semibold">{attr}</div>
              {NOTES[attr] && <p className="mb-2 text-[11px] text-[#999]">{NOTES[attr]}</p>}
              <ValueEditor value={v} onChange={(nv) => setValue({ ...value, [attr]: nv })} />
            </div>
          ))}
        </div>
      )}
    </Card>
  )
}

const cell = 'w-28 rounded-md border border-[#e5e5e3] px-2 py-1 text-[12px] outline-none focus:border-[#999]'

function Scalar({ value, onChange }: { value: Json; onChange: (v: Json) => void }) {
  return isNum(value)
    ? <input type="number" step="any" value={value as number} onChange={(e) => onChange(Number(e.target.value))} className={cell} />
    : <input value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} className={`${cell} w-64`} />
}

/** Tables for common shapes; JSON text for anything else. */
function ValueEditor({ value, onChange }: { value: Json; onChange: (v: Json) => void }) {
  if (!isObj(value) && !Array.isArray(value)) return <Scalar value={value} onChange={onChange} />
  if (isObj(value)) {
    const vals = Object.values(value)
    if (vals.every((x) => isNum(x) || typeof x === 'string')) {   // key -> number/string
      return (
        <table className="text-[12px]"><tbody>
          {Object.entries(value).map(([k, x]) => (
            <tr key={k}><td className="pr-4 font-mono text-[#555]">{k}</td>
              <td className="py-0.5"><Scalar value={x} onChange={(nx) => onChange({ ...value, [k]: nx })} /></td></tr>
          ))}
        </tbody></table>
      )
    }
    if (vals.every((x) => isObj(x) && Object.values(x).every(isNum))) {   // grid: row -> col -> number
      const cols = [...new Set(vals.flatMap((x) => Object.keys(x as Obj)))]
      return (
        <table className="text-[12px]"><thead><tr><th />{cols.map((c) => <th key={c} className="px-1 text-left font-medium text-[#999]">{c}</th>)}</tr></thead>
          <tbody>{Object.entries(value).map(([k, row]) => (
            <tr key={k}><td className="pr-4 font-mono text-[#555]">{k}</td>
              {cols.map((c) => (
                <td key={c} className="px-1 py-0.5">{(row as Obj)[c] === undefined ? <span className="text-[#ccc]">-</span>
                  : <Scalar value={(row as Obj)[c]} onChange={(nv) => onChange({ ...value, [k]: { ...(row as Obj), [c]: nv } })} />}</td>
              ))}</tr>
          ))}</tbody></table>
      )
    }
    if (vals.every((x) => Array.isArray(x) && x.every(isNum))) {   // key -> [n, n] (forecast)
      return (
        <table className="text-[12px]"><tbody>{Object.entries(value).map(([k, arr]) => (
          <tr key={k}><td className="pr-4 font-mono text-[#555]">{k}</td>
            {(arr as number[]).map((n, i) => (
              <td key={i} className="px-1 py-0.5"><Scalar value={n} onChange={(nv) => {
                const next = [...(arr as number[])]; next[i] = nv as number; onChange({ ...value, [k]: next })
              }} /></td>
            ))}</tr>
        ))}</tbody></table>
      )
    }
  }
  return <JsonField value={value} onChange={onChange} />
}

function JsonField({ value, onChange }: { value: Json; onChange: (v: Json) => void }) {
  const [text, setText] = useState(JSON.stringify(value, null, 2))
  const [bad, setBad] = useState(false)
  return (
    <textarea value={text} rows={Math.min(14, text.split('\n').length + 1)}
      onChange={(e) => { setText(e.target.value); try { onChange(JSON.parse(e.target.value)); setBad(false) } catch { setBad(true) } }}
      className={`w-full rounded-lg border p-2.5 font-mono text-[11.5px] outline-none ${bad ? 'border-red-300' : 'border-[#e5e5e3] focus:border-[#999]'}`} />
  )
}

/** The guest knowledge base the Email Query Agent answers from (markdown). */
function KbEditor() {
  const [text, setText] = useState<string | null>(null)
  const [saved, setSaved] = useState('')
  const [meta, setMeta] = useState('')
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const load = async () => {
    const kb = await api.kb()
    setText(kb.content); setSaved(kb.content)
    setMeta(kb.updated_by ? `last saved by ${kb.updated_by}${kb.updated_at ? ` · ${new Date(kb.updated_at).toLocaleString()}` : ''}` : 'not saved yet')
  }
  useEffect(() => { void load() }, [])
  const upload = (f?: File) => f && f.text().then((t) => { setText(t); setMsg({ ok: `Loaded ${f.name}. Review, then Save.` }) })
  const save = async () => {
    try { await api.saveKb(text ?? ''); setMsg({ ok: 'Saved. The Email Query Agent uses it on the next email.' }); await load() }
    catch (e) { setMsg({ error: (e as Error).message }) }
  }
  if (text === null) return <Spinner />
  return (
    <Card title={<span>Guest knowledge base <span className="font-normal text-[#999]">· {meta}</span></span>}
      right={<>
        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#e5e5e3] bg-white px-3 py-1.5 text-[12px] font-medium text-[#333] hover:bg-[#fafaf8]">
          Upload .md<input type="file" accept=".md,.markdown,.txt,text/markdown" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
        </label>
        <HistoryButton kind="kb" itemKey="guest_kb" />
        <Button kind="primary" onClick={save} disabled={text === saved}>Save</Button>
      </>}>
      <p className="mb-2 text-[12px] text-[#777]">The only source of facts the Email Query Agent may use. Anything not written here is escalated to the owner on Slack.</p>
      <div className="mb-2"><Status {...msg} /></div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={26} placeholder="# Wyndham Grand Chicago - guest FAQ\n\n## Parking\n..."
        className="w-full rounded-lg border border-[#e5e5e3] p-3 font-mono text-[12.5px] leading-relaxed outline-none focus:border-[#999]" />
      <div className="mt-1 text-right text-[11px] text-[#999]">{text.length.toLocaleString()} characters</div>
    </Card>
  )
}
