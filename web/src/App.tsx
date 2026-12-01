import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type LiveCalls, type Status, type Thresholds } from './api'
import { Button, Notice, Spinner } from './ui'
import Login from './views/Login'
import ResultsView from './views/ResultsView'
import TryView from './views/TryView'
import TestSetView from './views/TestSetView'
import HelpersView from './views/HelpersView'
import AboutView from './views/AboutView'
import ThresholdDrawer from './views/ThresholdDrawer'

const TABS = [
  { id: 'results', label: 'Results' },
  { id: 'try', label: 'Try a message' },
  { id: 'testset', label: 'Test set' },
  { id: 'helpers', label: 'Helpers' },
  { id: 'about', label: 'How it works' },
] as const
type TabId = (typeof TABS)[number]['id']

function readHash(): { tab: TabId | null; item: string | null } {
  const [tab, item] = window.location.hash.replace(/^#\/?/, '').split('/')
  return { tab: TABS.some((t) => t.id === tab) ? (tab as TabId) : null, item: item ? decodeURIComponent(item) : null }
}

export default function App() {
  const [auth, setAuth] = useState<'checking' | 'in' | 'out'>('checking')
  const [passwordSet, setPasswordSet] = useState(true)
  const [status, setStatus] = useState<Status | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [route, setRoute] = useState(readHash)
  const [thresholds, setThresholds] = useState<Thresholds | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [liveCalls, setLiveCalls] = useState<LiveCalls | null>(null)

  useEffect(() => {
    api
      .me()
      .then((r) => {
        setPasswordSet(r.password_set)
        setAuth(r.authenticated ? 'in' : 'out')
      })
      .catch(() => setAuth('out'))
    const onOut = () => setAuth('out')
    const onHash = () => setRoute(readHash())
    window.addEventListener('dmb:logged-out', onOut)
    window.addEventListener('hashchange', onHash)
    return () => {
      window.removeEventListener('dmb:logged-out', onOut)
      window.removeEventListener('hashchange', onHash)
    }
  }, [])

  const loadStatus = useCallback(() => {
    setStatusError(null)
    api
      .status()
      .then((s) => {
        setStatus(s)
        setLiveCalls(s.live_calls)
        setThresholds((t) => t ?? s.thresholds)
      })
      .catch((e: Error) => setStatusError(e.message))
  }, [])

  useEffect(() => {
    if (auth === 'in') loadStatus()
  }, [auth, loadStatus])

  const tab: TabId = route.tab ?? (status?.results ? 'results' : 'try')
  const go = (id: TabId, item?: string) => {
    window.location.hash = item ? `/${id}/${encodeURIComponent(item)}` : `/${id}`
  }

  const customThresholds = useMemo(() => {
    if (!status || !thresholds) return false
    return (Object.keys(status.thresholds) as (keyof Thresholds)[]).some((k) => status.thresholds[k] !== thresholds[k])
  }, [status, thresholds])

  if (auth === 'checking') {
    return (
      <div className="grid min-h-screen place-items-center">
        <Spinner />
      </div>
    )
  }
  if (auth === 'out') return <Login passwordSet={passwordSet} onDone={() => setAuth('in')} />

  const logout = async () => {
    await api.logout().catch(() => undefined)
    setStatus(null)
    setThresholds(null)
    setAuth('out')
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-panel">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-8 gap-y-2 px-4 pt-3 sm:px-6">
          <a href="#/results" className="flex items-center gap-2 py-1 text-[19px] font-black tracking-[-0.02em] text-ink no-underline">
            <span aria-hidden className="inline-flex flex-col gap-[3px]">
              <span className="block h-[4px] w-[18px] bg-ink" />
              <span className="block h-[2px] w-[12px] bg-ink" />
              <span className="block h-[2px] w-[15px] bg-ink" />
            </span>
            Router Bench
          </a>
          <div className="ml-auto flex items-center gap-4 text-[13px] text-ink-2">
            {liveCalls && (
              <span title="Paid model calls left today. Saved answers are free.">
                {liveCalls.remaining} of {liveCalls.limit} live calls left today
              </span>
            )}
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className={`rounded-[6px] border px-3 py-1 font-semibold ${customThresholds ? 'border-ink bg-ink text-panel' : 'border-line-strong text-ink hover:bg-tint'}`}
            >
              {customThresholds ? 'Custom thresholds' : 'Thresholds'}
            </button>
            <button type="button" onClick={logout} className="font-semibold text-ink underline-offset-4 hover:underline">
              Log out
            </button>
          </div>
          <nav className="-mb-px flex w-full gap-6 overflow-x-auto" aria-label="Sections">
            {TABS.map((t) => (
              <a
                key={t.id}
                href={`#/${t.id}`}
                aria-current={tab === t.id ? 'page' : undefined}
                className={`whitespace-nowrap border-b-[3px] pb-2 pt-1 text-[14px] font-semibold no-underline ${
                  tab === t.id ? 'border-ink text-ink' : 'border-transparent text-ink-2 hover:text-ink'
                }`}
              >
                {t.label}
              </a>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-[1240px] px-4 py-6 sm:px-6">
        {statusError && (
          <div className="mb-4">
            <Notice tone="error">
              Could not load the app status: {statusError}{' '}
              <Button variant="quiet" onClick={loadStatus} className="ml-2 !py-1">
                Try again
              </Button>
            </Notice>
          </div>
        )}
        {!status || !thresholds ? (
          !statusError && <Spinner />
        ) : (
          <>
            {tab === 'results' && <ResultsView status={status} thresholds={thresholds} openItem={(id) => go('testset', id)} />}
            {tab === 'try' && <TryView status={status} thresholds={thresholds} onLiveCalls={setLiveCalls} />}
            {tab === 'testset' && (
              <TestSetView
                status={status}
                thresholds={thresholds}
                selected={route.item}
                onSelect={(id) => go('testset', id ?? undefined)}
                onLiveCalls={setLiveCalls}
              />
            )}
            {tab === 'helpers' && <HelpersView status={status} />}
            {tab === 'about' && <AboutView status={status} />}
          </>
        )}
      </main>

      {status && thresholds && (
        <ThresholdDrawer
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          value={thresholds}
          defaults={status.thresholds}
          onChange={setThresholds}
        />
      )}
    </div>
  )
}
