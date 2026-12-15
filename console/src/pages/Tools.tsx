// Tools: the prompts the AI sees for each forced tool (description + per-field), plus the
// deterministic engines (read-only; tune them under Knowledge).
import { Cpu, RotateCcw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type EngineTool, type Tool } from '../lib/api'
import { Badge, Button, Card, HistoryButton, PageHeader, Spinner, Status } from '../ui'

export function Tools() {
  const [tools, setTools] = useState<Tool[] | null>(null)
  const [engines, setEngines] = useState<EngineTool[]>([])
  const load = async () => { const t = await api.tools(); setTools(t.ai_tools); setEngines(t.deterministic_tools) }
  useEffect(() => { void load() }, [])
  if (!tools) return <Spinner />
  return (
    <div className="space-y-5">
      <PageHeader title="Tools" subtitle="AI tools: edit the prompts the model reads (field names and types are fixed by code). Engines: deterministic code, tuned under Knowledge." />
      {tools.map((t) => <ToolEditor key={t.name} tool={t} onSaved={load} />)}
      <Card title="Deterministic engines (no AI; every number comes from these)">
        <div className="space-y-3">
          {engines.map((e) => (
            <div key={e.name} className="flex gap-2">
              <Cpu className="mt-0.5 h-4 w-4 text-[#999]" />
              <div><div className="text-[13px] font-medium">{e.name} <span className="font-normal text-[#999]">· {e.module}</span></div>
                <div className="text-[12px] text-[#666]">{e.purpose}</div></div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}

function ToolEditor({ tool, onSaved }: { tool: Tool; onSaved: () => Promise<void> }) {
  const [desc, setDesc] = useState(tool.description)
  const [fields, setFields] = useState<Record<string, string>>(Object.fromEntries(tool.fields.map((f) => [f.name, f.description])))
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})

  const save = async () => {
    const changed = Object.fromEntries(tool.fields.filter((f) => fields[f.name] !== f.default_description).map((f) => [f.name, fields[f.name]]))
    try {
      await api.saveTool(tool.name, desc === tool.default_description ? null : desc, changed)
      setMsg({ ok: 'Saved. Used on the next call (within 30s).' }); await onSaved()
    } catch (e) { setMsg({ error: (e as Error).message }) }
  }
  const reset = async () => {
    if (!confirm(`Reset all prompts of ${tool.name} to default?`)) return
    await api.resetTool(tool.name); setMsg({ ok: 'Reset to default.' }); await onSaved()
  }

  return (
    <Card title={<span>{tool.name} <span className="font-normal text-[#999]">· used by {tool.used_by.join(', ')}</span> {tool.customized && <Badge tone="violet">edited</Badge>}</span>}
      right={<><HistoryButton kind="tool" itemKey={tool.name} /><Button onClick={reset}><RotateCcw className="h-3.5 w-3.5" /> Reset</Button><Button kind="primary" onClick={save}>Save</Button></>}>
      <Status {...msg} />
      <label className="mb-1 block text-[12px] font-medium text-[#555]">Tool description (what the model is told this tool is for)</label>
      <textarea value={desc} onChange={(e) => setDesc(e.target.value)} rows={3}
        className="mb-4 w-full rounded-lg border border-[#e5e5e3] p-2.5 text-[12.5px] outline-none focus:border-[#999]" />
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-[#999]"><th className="w-44 pb-1 font-medium">Field</th><th className="w-20 pb-1 font-medium">Type</th><th className="pb-1 font-medium">Field prompt</th></tr></thead>
        <tbody>
          {tool.fields.map((f) => (
            <tr key={f.name} className="border-t border-[#f2f2ef] align-top">
              <td className="py-1.5 font-mono">{f.name}</td>
              <td className="py-1.5 text-[#999]">{f.type}</td>
              <td className="py-1">
                <input value={fields[f.name] ?? ''} onChange={(e) => setFields({ ...fields, [f.name]: e.target.value })}
                  placeholder="(no description)"
                  className={`w-full rounded-md border px-2 py-1 outline-none focus:border-[#999] ${fields[f.name] !== f.default_description ? 'border-violet-300 bg-violet-50/40' : 'border-[#e5e5e3]'}`} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
