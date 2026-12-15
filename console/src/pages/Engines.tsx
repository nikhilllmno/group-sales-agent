// Orchestrator + deterministic engines: what each does, how it calculates, its live settings
// (the Knowledge sections it reads, editable here) and its source code.
import { Bot, Code2, Cpu, User, Workflow } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type EngineTool, type PipelineStep, type Section } from '../lib/api'
import { Button, Card, Spinner } from '../ui'
import { SectionEditor } from './Knowledge'

const KIND_ICON = { ai: Bot, engine: Cpu, code: Workflow, human: User } as const
const KIND_LABEL = { ai: 'AI agent', engine: 'Engine', code: 'Code', human: 'Manager' } as const

export function EngineView({ engine, open }: { engine: EngineTool; open: (id: string) => void }) {
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-[17px] font-semibold">{engine.name}</h2>
        <p className="mt-1 max-w-[760px] text-[13px] text-[#666]">{engine.purpose}</p>
        <p className="mt-1 text-[11px] text-[#999]">{engine.module} · deterministic, no AI</p>
      </div>
      {engine.steps && (engine.steps.some((s) => s.lane)
        ? <Architecture steps={engine.steps} open={open} />
        : <Card title="Pipeline"><Steps steps={engine.steps} open={open} /></Card>)}
      <Card title="How it works">
        <ul className="list-disc space-y-1 pl-5 text-[13px] text-[#444]">{engine.how.map((h) => <li key={h}>{h}</li>)}</ul>
      </Card>
      {engine.sections.length > 0 && <Settings ids={engine.sections} />}
      {engine.id === 'pms' && <PmsLookup />}
      {engine.id === 'rules' && <IntakeFields />}
      <SourceCode rel={engine.module} />
    </div>
  )
}

function Steps({ steps, open }: { steps: PipelineStep[]; open: (id: string) => void }) {
  return (
    <ol className="space-y-1.5">
      {steps.map((s, i) => {
        const Icon = KIND_ICON[s.kind]
        return (
          <li key={i} className="flex items-center gap-3 text-[13px]">
            <span className="w-5 text-right text-[11px] text-[#999]">{i + 1}</span>
            <Icon className="h-4 w-4 shrink-0 text-[#888]" />
            <span className="flex-1">{s.label}</span>
            <span className="text-[11px] text-[#999]">{KIND_LABEL[s.kind]}</span>
            {s.ref && <Button onClick={() => open(s.ref!)}>Open</Button>}
          </li>
        )
      })}
    </ol>
  )
}

const LANES = [
  { id: 'group', title: 'Group sales', note: 'Manager approves every send', tone: 'border-blue-200 bg-blue-50/40' },
  { id: 'query', title: 'Guest queries', note: 'KB answers auto-sent · owner approves on Slack', tone: 'border-emerald-200 bg-emerald-50/40' },
  { id: 'other', title: 'Other', note: 'Never answered', tone: 'border-[#e5e5e3] bg-[#fafaf8]' },
] as const

/** Master orchestrator: the router on top, then one column per branch. */
function Architecture({ steps, open }: { steps: PipelineStep[]; open: (id: string) => void }) {
  const lane = (id: string) => steps.filter((s) => s.lane === id)
  return (
    <Card title="Architecture">
      <div className="rounded-lg border border-violet-200 bg-violet-50/40 p-3">
        <div className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-violet-700">Router · every inbound email</div>
        <Steps steps={lane('route')} open={open} />
      </div>
      <div className="my-2 text-center text-[12px] text-[#999]">new threads branch by category · replies follow their thread</div>
      <div className="grid gap-3 2xl:grid-cols-[1.4fr_1.2fr_0.6fr]">
        {LANES.map((l) => (
          <div key={l.id} className={`rounded-lg border p-3 ${l.tone}`}>
            <div className="text-[12px] font-semibold uppercase tracking-wide text-[#555]">{l.title}</div>
            <div className="mb-2 text-[11px] text-[#999]">{l.note}</div>
            <Steps steps={lane(l.id)} open={open} />
          </div>
        ))}
      </div>
    </Card>
  )
}

/** The Knowledge sections this engine reads, editable in place. */
function Settings({ ids }: { ids: string[] }) {
  const [sections, setSections] = useState<Section[] | null>(null)
  const load = async () => setSections((await api.sections()).sections)
  useEffect(() => { void load() }, [ids.join()])
  if (!sections) return <Spinner />
  return (
    <div className="space-y-4">
      <div className="text-[12px] font-semibold uppercase tracking-wide text-[#999]">Settings (live hotel config this engine reads)</div>
      {sections.filter((s) => ids.includes(s.id)).map((s) => (
        <SectionEditor key={s.id + (s.updated_at ?? '')} section={s} onSaved={load} />
      ))}
    </div>
  )
}

function IntakeFields() {
  const [fields, setFields] = useState<Record<string, unknown>[] | null>(null)
  useEffect(() => { api.sections().then((d) => setFields(d.read_only.INTAKE_FIELDS as Record<string, unknown>[])) }, [])
  if (!fields) return <Spinner />
  return (
    <Card title="Intake fields (read-only)">
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-[#999]"><th className="pb-1 font-medium">Field</th><th className="font-medium">Policy</th><th className="font-medium">Depends on</th><th className="font-medium">Affects price</th></tr></thead>
        <tbody>{fields.map((f) => (
          <tr key={String(f.id)} className="border-t border-[#f2f2ef]">
            <td className="py-1 font-mono">{String(f.id)}</td>
            <td>{(f.policy as unknown[]).map(String).join(' = ')}</td>
            <td className="text-[#777]">{((f.depends_on as unknown[][]) ?? []).map((d) => `${d[0]} = ${d[1]}`).join(', ')}</td>
            <td>{f.affects_pricing ? 'yes' : ''}</td>
          </tr>
        ))}</tbody>
      </table>
    </Card>
  )
}

function PmsLookup() {
  const [start, setStart] = useState('2027-03-09')
  const [nights, setNights] = useState(7)
  const [data, setData] = useState<Record<string, Record<string, number>> | null>(null)
  const [error, setError] = useState('')
  const look = async () => { setError(''); try { setData(await api.pmsAvailability(start, nights)) } catch (e) { setError((e as Error).message) } }
  useEffect(() => { void look() }, [])
  const types = data ? [...new Set(Object.values(data).flatMap((d) => Object.keys(d)))].sort() : []
  return (
    <Card title="Live room availability" right={<>
      <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="rounded-md border border-[#e5e5e3] px-2 py-1 text-[12px]" />
      <input type="number" min={1} max={31} value={nights} onChange={(e) => setNights(Number(e.target.value))} className="w-16 rounded-md border border-[#e5e5e3] px-2 py-1 text-[12px]" />
      <Button onClick={look}>Check</Button>
    </>}>
      {error && <p className="text-[12px] text-red-600">{error}</p>}
      {!data ? <Spinner /> : (
        <table className="w-full text-[12px]">
          <thead><tr className="text-left text-[#999]"><th className="pb-1 font-medium">Night</th>{types.map((t) => <th key={t} className="font-medium">{t} available</th>)}</tr></thead>
          <tbody>{Object.entries(data).map(([d, row]) => (
            <tr key={d} className="border-t border-[#f2f2ef]"><td className="py-1">{new Date(d + 'T00:00:00').toDateString()}</td>
              {types.map((t) => <td key={t}>{row[t] ?? '-'}</td>)}</tr>
          ))}</tbody>
        </table>
      )}
    </Card>
  )
}

function SourceCode({ rel }: { rel: string }) {
  const [code, setCode] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => { if (open && code === null) api.source(rel).then((r) => setCode(r.source)).catch(() => setCode('Could not load source.')) }, [open, rel, code])
  return (
    <Card title={<span className="flex items-center gap-1.5"><Code2 className="h-4 w-4" /> Source · {rel}</span>}
      right={<Button onClick={() => setOpen(!open)}>{open ? 'Hide' : 'View code'}</Button>}>
      {open ? (code === null ? <Spinner /> : <pre className="max-h-[520px] overflow-auto rounded-lg bg-[#fafaf8] p-3 text-[11.5px] leading-relaxed">{code}</pre>)
        : <p className="text-[12px] text-[#999]">Read-only. Changes to the logic itself are code changes; tune the numbers in Settings above.</p>}
    </Card>
  )
}
