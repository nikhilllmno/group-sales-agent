// Skills: reusable instruction blocks, attached to agents on the Agents page.
import { Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Skill } from '../lib/api'
import { Badge, Button, Card, HistoryButton, PageHeader, Spinner, Status, tokens } from '../ui'

const NEW = { id: '', name: '', content: '', enabled: true, used_by: [] as string[] }

export function Skills() {
  const [skills, setSkills] = useState<Skill[] | null>(null)
  const [edit, setEdit] = useState<Skill | null>(null)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const load = async () => setSkills(await api.skills())
  useEffect(() => { void load() }, [])

  const save = async () => {
    if (!edit) return
    try {
      const body = { name: edit.name, content: edit.content, enabled: edit.enabled }
      if (edit.id) await api.saveSkill(edit.id, body); else await api.createSkill(body)
      setMsg({ ok: `Saved "${edit.name}". Agents using it pick it up within 30s.` }); setEdit(null); await load()
    } catch (e) { setMsg({ error: (e as Error).message }) }
  }
  const remove = async (s: Skill) => {
    if (!confirm(`Delete "${s.name}"? It will be detached from ${s.used_by.length} agent(s).`)) return
    await api.deleteSkill(s.id); setMsg({ ok: `Deleted "${s.name}".` }); await load()
  }

  if (!skills) return <Spinner />
  return (
    <div className="space-y-4">
      <PageHeader title="Skills" subtitle="Reusable instructions (house style, policies, playbooks). Attach them to agents; they are appended to the agent's system prompt."
        right={<Button kind="primary" onClick={() => setEdit({ ...NEW })}><Plus className="h-3.5 w-3.5" /> New skill</Button>} />
      <Status {...msg} />
      {edit && (
        <Card title={edit.id ? `Edit: ${edit.name}` : 'New skill'} right={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button kind="primary" onClick={save}>Save</Button></>}>
          <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="Name, e.g. Discount policy"
            className="mb-3 w-full rounded-lg border border-[#e5e5e3] px-3 py-2 text-[13px] outline-none focus:border-[#999]" />
          <textarea value={edit.content} onChange={(e) => setEdit({ ...edit, content: e.target.value })} rows={10}
            placeholder="Instructions the agent should follow, e.g. 'Never offer more than 10% without manager approval.'"
            className="w-full rounded-lg border border-[#e5e5e3] p-3 font-mono text-[12.5px] outline-none focus:border-[#999]" />
          <div className="mt-2 flex items-center justify-between text-[12px] text-[#777]">
            <label className="flex items-center gap-2"><input type="checkbox" checked={edit.enabled} onChange={(e) => setEdit({ ...edit, enabled: e.target.checked })} /> Enabled</label>
            <span>{tokens(edit.content)} tokens</span>
          </div>
        </Card>
      )}
      {skills.length === 0 && !edit && <Card><p className="text-[13px] text-[#777]">No skills yet.</p></Card>}
      {skills.map((s) => (
        <Card key={s.id} title={<span>{s.name} {!s.enabled && <Badge tone="amber">disabled</Badge>}</span>}
          right={<><HistoryButton kind="skill" itemKey={s.id} /><Button onClick={() => setEdit(s)}>Edit</Button><Button kind="danger" onClick={() => remove(s)}><Trash2 className="h-3.5 w-3.5" /></Button></>}>
          <pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[12px] text-[#444]">{s.content}</pre>
          <p className="mt-2 text-[11px] text-[#999]">Used by: {s.used_by.length ? s.used_by.join(', ') : 'no agents yet'}{s.updated_by ? ` · last edited by ${s.updated_by}` : ''}</p>
        </Card>
      ))}
    </div>
  )
}
