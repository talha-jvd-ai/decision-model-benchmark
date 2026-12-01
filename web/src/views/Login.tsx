import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { Button, Notice, inputClass } from '../ui'

export default function Login({ passwordSet, onDone }: { passwordSet: boolean; onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.login(password)
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen place-items-center px-4 py-10">
      <form onSubmit={submit} className="facts w-full max-w-[380px]">
        <h1 className="facts-title">Router Bench</h1>
        <p className="text-[14px] text-ink-2">Decision models against a small LLM, on the chatbot's guardrail and router.</p>
        <div className="facts-rule-xl" />
        {!passwordSet ? (
          <Notice tone="warn">
            The server has no password yet. Set APP_PASSWORD in .env (or in the Render dashboard) and restart.
          </Notice>
        ) : (
          <>
            <label htmlFor="pw" className="mb-1 block text-[14px] font-semibold">
              Password
            </label>
            <input
              id="pw"
              type="password"
              autoComplete="current-password"
              autoFocus
              className={inputClass}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {error && (
              <div className="mt-3">
                <Notice tone="error">{error}</Notice>
              </div>
            )}
            <div className="facts-rule-md mt-4" />
            <Button type="submit" disabled={busy || !password} className="mt-2 w-full">
              {busy ? 'Logging in' : 'Log in'}
            </Button>
          </>
        )}
      </form>
    </div>
  )
}
