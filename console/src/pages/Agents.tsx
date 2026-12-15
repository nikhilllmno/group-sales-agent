// Agents (subagents): model, system prompt, attached skills and tools for each AI agent.
import { Bot, Cpu, RotateCcw, Workflow, Wrench } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Agent, type EngineTool, type Skill } from '../lib/api'
import { Badge, Button, Card, HistoryButton, PageHeader, Spinner, Status, tokens } from '../ui'
import { EngineView } from './Engines'

const MODELS = ['sonnet', 'opus', 'haiku', 'fable']

export function Agents({ openTools }: { openTools: () => void }) {
  const [agents, setAgents] = useState<Agent[] | null>(null)
  const [engines, setEngines] = useState<EngineTool[]>([])
  const [skills, setSkills] = useState<Skill[]>([])
  const [selected, setSelected] = useState<string>('')
  const load = async () => {
    const [a, s] = await Promise.all([api.agents(), api.skills()])
    setAgents(a.agents); setEngines(a.deterministic_tools); setSkills(s)
    setSelected((cur) => cur || 'orchestrator')
  }
  useEffect(() => { void load() }, [])
  if (!agents) return <Spinner />
  const agent = agents.find((a) => a.id === selected)
  const engine = engines.find((e) => e.id === selected)
  const orchestrator = engines.find((e) => e.id === 'orchestrator')
  const item = (id: string, label: string, Icon: typeof Bot, edited = false) => (
    <button key={id} onClick={() => setSelected(id)}
      className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[13px] ${id === selected ? 'bg-white font-semibold shadow-sm' : 'text-[#555] hover:bg-white/60'}`}>
      <Icon className="h-4 w-4 shrink-0" /> <span className="flex-1">{label}</span>
      {edited && <Badge tone="violet">edited</Badge>}
    </button>
  )

  return (
    <div>
      <PageHeader title="Agents" subtitle="The orchestrator, its AI agents (every LLM call goes through one of these) and the deterministic engines that produce every number." />
      <div className="grid grid-cols-[240px_1fr] gap-5">
        <div className="space-y-1">
          {orchestrator && item(orchestrator.id, 'Master orchestrator', Workflow)}
          <div className="pt-3 text-[11px] font-semibold uppercase tracking-wide text-[#999]">AI agents</div>
          {agents.map((a) => item(a.id, a.name, Bot, a.customized))}
          <div className="pt-3 text-[11px] font-semibold uppercase tracking-wide text-[#999]">Engines (deterministic)</div>
          {engines.filter((e) => e.id !== 'orchestrator').map((e) => item(e.id, e.name, Cpu))}
        </div>
        {agent ? <AgentEditor key={agent.id} agent={agent} skills={skills} onSaved={load} openTools={openTools} />
          : engine ? <EngineView key={engine.id} engine={engine} open={setSelected} /> : null}
      </div>
    </div>
  )
}

function AgentEditor({ agent, skills, onSaved, openTools }: { agent: Agent; skills: Skill[]; onSaved: () => Promise<void>; openTools: () => void }) {
  const [prompt, setPrompt] = useState(agent.system_prompt)
  const [model, setModel] = useState(agent.model)
  const [attached, setAttached] = useState<string[]>(agent.skills)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const dirty = prompt !== agent.system_prompt || model !== agent.model || attached.join() !== agent.skills.join()

  const save = async () => {
    try {
      await api.saveAgent(agent.id, {
        system_prompt: prompt === agent.default_system_prompt ? null : prompt,
        model: model === agent.default_model ? null : model, skills: attached,
      })
      setMsg({ ok: 'Saved. Takes effect on the next call (within 30s).' }); await onSaved()
    } catch (e) { setMsg({ error: (e as Error).message }) }
  }
  const reset = async () => {
    if (!confirm(`Reset ${agent.name} to its default prompt, model and no skills?`)) return
    await api.resetAgent(agent.id); setMsg({ ok: 'Reset to default.' }); await onSaved()
  }
  const toggle = (id: string) => setAttached((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]))

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-[17px] font-semibold">{agent.name}</h2>
          <p className="mt-1 max-w-[720px] text-[13px] text-[#666]">{agent.purpose}</p>
          <p className="mt-1 text-[11px] text-[#999]">{agent.source}{agent.updated_by ? ` · last edited by ${agent.updated_by}` : ''}</p>
        </div>
        <div className="flex gap-2">
          <HistoryButton kind="agent" itemKey={agent.id} />
          <Button onClick={reset}><RotateCcw className="h-3.5 w-3.5" /> Reset</Button>
          <Button kind="primary" onClick={save} disabled={!dirty}>Save</Button>
        </div>
      </div>
      <Status {...msg} />

      <Card title="Model">
        <div className="flex items-center gap-3">
          <select value={model} onChange={(e) => setModel(e.target.value)}
            className="rounded-lg border border-[#e5e5e3] bg-white px-3 py-1.5 text-[13px]">
            {MODELS.map((m) => <option key={m}>{m}</option>)}
          </select>
          <span className="text-[12px] text-[#999]">default: {agent.default_model}</span>
        </div>
      </Card>

      <Card title="System prompt" right={<span className="text-[11px] text-[#999]">{tokens(prompt)} tokens{prompt !== agent.default_system_prompt ? ' · edited' : ''}</span>}>
        <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={12}
          className="w-full rounded-lg border border-[#e5e5e3] p-3 font-mono text-[12.5px] leading-relaxed outline-none focus:border-[#999]" />
        {prompt !== agent.default_system_prompt && (
          <button onClick={() => setPrompt(agent.default_system_prompt)} className="mt-1 text-[11px] text-[#777] underline">Restore default text</button>
        )}
      </Card>

      <Card title="Skills" right={<span className="text-[11px] text-[#999]">appended to the prompt as "# Skill: name"</span>}>
        {skills.length === 0 ? <p className="text-[13px] text-[#777]">No skills yet. Create them on the Skills page.</p> : (
          <div className="flex flex-wrap gap-2">
            {skills.map((s) => (
              <label key={s.id} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-[12px] ${attached.includes(s.id) ? 'border-[#1a1a1a] bg-[#fafaf8]' : 'border-[#e5e5e3]'}`}>
                <input type="checkbox" checked={attached.includes(s.id)} onChange={() => toggle(s.id)} />
                {s.name} {!s.enabled && <Badge tone="amber">disabled</Badge>}
              </label>
            ))}
          </div>
        )}
      </Card>

      <Card title="Tools">
        {agent.tools.length === 0 ? <p className="text-[13px] text-[#777]">Writes free text; no forced tool. Numbers are inserted by code.</p> : agent.tools.map((t) => (
          <div key={t.name} className="flex items-start gap-2">
            <Wrench className="mt-0.5 h-4 w-4 text-[#999]" />
            <div className="flex-1">
              <div className="text-[13px] font-medium">{t.name} {t.customized && <Badge tone="violet">edited</Badge>}</div>
              <div className="text-[12px] text-[#666]">{t.description}</div>
              <div className="mt-1 text-[11px] text-[#999]">{t.fields.length} fields</div>
            </div>
            <Button onClick={openTools}>Edit tool prompts</Button>
          </div>
        ))}
      </Card>
    </div>
  )
}
