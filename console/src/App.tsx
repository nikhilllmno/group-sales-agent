// Group Sales Agent Console: sign-in gate + sidebar navigation.
import { Bot, BookOpen, Inbox, LogOut, MessageCircleQuestion, Sparkles, Wrench } from 'lucide-react'
import { useEffect, useState } from 'react'
import { AUTH_DISABLED, api, insforge, refreshToken, setToken } from './lib/api'
import { Agents } from './pages/Agents'
import { Knowledge } from './pages/Knowledge'
import { Leads } from './pages/Leads'
import { Queries } from './pages/Queries'
import { Skills } from './pages/Skills'
import { Tools } from './pages/Tools'
import { SignIn } from './SignIn'
import { Spinner } from './ui'

const PAGES = [
  { id: 'leads', label: 'Group sales', icon: Inbox },
  { id: 'queries', label: 'Guest queries', icon: MessageCircleQuestion },
  { id: 'agents', label: 'Agents', icon: Bot },
  { id: 'tools', label: 'Tools', icon: Wrench },
  { id: 'skills', label: 'Skills', icon: Sparkles },
  { id: 'knowledge', label: 'Knowledge', icon: BookOpen },
] as const
type PageId = (typeof PAGES)[number]['id']

const pageFromHash = (): PageId => (PAGES.find((p) => `#${p.id}` === location.hash)?.id ?? 'leads')

export default function App() {
  const [state, setState] = useState<'loading' | 'signedOut' | 'denied' | 'in'>('loading')
  const [email, setEmail] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [page, setPage] = useState<PageId>(pageFromHash())

  const enter = async () => {
    try {
      setEmail((await api.me()).email)
      const next = new URLSearchParams(location.search).get('next')  // signed in from the Dextr dashboard
      if (next?.startsWith('/') && !next.startsWith('//')) return void (location.href = next)
      setState('in')
    }
    catch (e) { setError((e as Error).message); setState('denied') }
  }
  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHash)
    void (async () => {
      if (AUTH_DISABLED) return enter()
      if (await refreshToken()) return enter()
      setState('signedOut')
    })()
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const signOut = async () => { await insforge.auth.signOut(); setToken(null); setState('signedOut') }

  if (state === 'loading') return <div className="p-10"><Spinner /></div>
  if (state === 'signedOut') return <SignIn onSignedIn={enter} />
  if (state === 'denied') return (
    <div className="p-10 text-[14px]"><p className="mb-3 text-red-600">{error}</p><button className="underline" onClick={signOut}>Sign in with another email</button></div>
  )

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-56 shrink-0 flex-col border-r border-[#e5e5e3] bg-[#fbfbf9] p-3">
        <div className="mb-5 px-2 pt-1">
          <div className="text-[14px] font-semibold">Group Sales Agent</div>
          <div className="text-[11px] text-[#999]">Wyndham Grand Chicago</div>
        </div>
        {PAGES.map((p) => (
          <a key={p.id} href={`#${p.id}`}
            className={`mb-0.5 flex items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] ${page === p.id ? 'bg-white font-semibold shadow-sm' : 'text-[#555] hover:bg-white/70'}`}>
            <p.icon className="h-4 w-4" /> {p.label}
          </a>
        ))}
        <div className="mt-auto px-2 text-[11px] text-[#999]">
          <div className="truncate">{email}</div>
          {!AUTH_DISABLED && <button onClick={signOut} className="mt-1 flex items-center gap-1 underline"><LogOut className="h-3 w-3" /> Sign out</button>}
        </div>
      </aside>
      <main className="flex-1 overflow-x-hidden p-7">
        {page === 'leads' && <Leads />}
        {page === 'queries' && <Queries />}
        {page === 'agents' && <Agents openTools={() => { location.hash = 'tools' }} />}
        {page === 'tools' && <Tools />}
        {page === 'skills' && <Skills />}
        {page === 'knowledge' && <Knowledge />}
      </main>
    </div>
  )
}
