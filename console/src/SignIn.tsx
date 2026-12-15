// Email-code sign-in (InsForge OTP). The backend decides who is allowed in (GSA_CONSOLE_USERS).
import { useState } from 'react'
import { insforge, setToken } from './lib/api'
import { Button, Status } from './ui'

export function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const send = async () => {
    setBusy(true); setError('')
    const { error } = await insforge.auth.signInWithOtp({ email: email.trim() })
    setBusy(false)
    if (error) setError(error.message); else setSent(true)
  }
  const verify = async () => {
    setBusy(true); setError('')
    const { data, error } = await insforge.auth.verifyOtp({ email: email.trim(), otp: code.trim() })
    setBusy(false)
    if (error) return setError(error.message)
    setToken((data as { accessToken?: string } | null)?.accessToken ?? null)
    onSignedIn()
  }

  return (
    <div className="flex min-h-screen items-center justify-center">
      <div className="w-[380px] rounded-2xl border border-[#e5e5e3] bg-white p-7">
        <h1 className="text-[18px] font-semibold">Group Sales Agent Console</h1>
        <p className="mb-5 mt-1 text-[13px] text-[#777]">Wyndham Grand Chicago · sign in with your work email</p>
        <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@dextr.ai" disabled={sent}
          className="mb-3 w-full rounded-lg border border-[#e5e5e3] px-3 py-2 text-[14px] outline-none focus:border-[#999]" />
        {sent && (
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code from your email"
            onKeyDown={(e) => e.key === 'Enter' && verify()}
            className="mb-3 w-full rounded-lg border border-[#e5e5e3] px-3 py-2 text-[14px] outline-none focus:border-[#999]" />
        )}
        <div className="flex items-center gap-2">
          {!sent
            ? <Button kind="primary" onClick={send} disabled={busy || !email.includes('@')}>Email me a code</Button>
            : <Button kind="primary" onClick={verify} disabled={busy || code.trim().length < 6}>Sign in</Button>}
          {sent && <Button onClick={() => { setSent(false); setCode('') }}>Change email</Button>}
        </div>
        <div className="mt-3"><Status error={error} /></div>
      </div>
    </div>
  )
}
