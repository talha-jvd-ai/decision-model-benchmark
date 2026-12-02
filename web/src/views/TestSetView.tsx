import { useEffect, useMemo, useRef, useState } from 'react'
import {
  api,
  type CatalogProduct,
  type Expected,
  type ItemScore,
  type LiveCalls,
  type SetupResult,
  type Status,
  type TestItem,
  type Thresholds,
} from '../api'
import DecisionCard from '../components/DecisionCard'
import {
  ACTION_LABEL,
  Button,
  CATEGORY_LABEL,
  Checkbox,
  Mark,
  Notice,
  Panel,
  SORT_LABEL,
  SetupSwatch,
  Spinner,
  fmtPrice,
  inputClass,
  routeLabel,
} from '../ui'

type Products = Record<string, CatalogProduct>

function expectedSummary(e: Expected, products: Products, tagLabel: (k: string) => string): string {
  if (e.action !== 'ROUTE') return ACTION_LABEL[e.action]
  const parts: string[] = []
  if (e.product_id) parts.push(products[e.product_id]?.name ?? e.product_id)
  if (e.form) parts.push(e.form)
  parts.push(...e.tags.map(tagLabel))
  if (e.sort_by !== 'relevance') parts.push(SORT_LABEL[e.sort_by] ?? e.sort_by)
  if (e.min_price !== null || e.max_price !== null) parts.push(fmtPrice(e.min_price, e.max_price))
  if (e.needs_caution) parts.push('caution')
  if (e.needs_ingredient_info) parts.push('ingredient info')
  const route = e.alt_route ? `${routeLabel(e.route)} or ${routeLabel(e.alt_route).toLowerCase()}` : routeLabel(e.route)
  return `${route}${parts.length ? `: ${parts.join(', ')}` : ''}`
}

export default function TestSetView({
  status,
  thresholds,
  selected,
  onSelect,
  onLiveCalls,
}: {
  status: Status
  thresholds: Thresholds
  selected: string | null
  onSelect: (id: string | null) => void
  onLiveCalls: (l: LiveCalls) => void
}) {
  const [items, setItems] = useState<TestItem[] | null>(null)
  const [products, setProducts] = useState<Products>({})
  const [scores, setScores] = useState<ItemScore[]>([])
  const [error, setError] = useState<string | null>(null)
  const [category, setCategory] = useState('all')
  const [show, setShow] = useState('all')
  const [query, setQuery] = useState('')

  useEffect(() => {
    api
      .testset()
      .then((r) => {
        setItems(r.items)
        setProducts(r.products)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!status.results) return
    let live = true
    api
      .rescore(thresholds)
      .then((r) => live && r.available && setScores(r.items))
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [thresholds, status.results])

  const setupIds = useMemo(() => {
    const seen = new Set(scores.map((s) => s.setup_id))
    return status.setups.filter((s) => seen.has(s.id))
  }, [scores, status.setups])

  const scoreOf = useMemo(() => {
    const m = new Map<string, ItemScore>()
    scores.forEach((s) => m.set(`${s.setup_id}|${s.item_id}`, s))
    return m
  }, [scores])

  const tagLabel = (k: string) => status.options.tags.find((t) => t.key === k)?.label ?? k

  const visible = useMemo(() => {
    if (!items) return []
    const q = query.trim().toLowerCase()
    return items.filter((it) => {
      if (category !== 'all' && it.category !== category) return false
      if (q && !`${it.id} ${it.message} ${it.history.map((t) => t.text).join(' ')}`.toLowerCase().includes(q)) return false
      if (show === 'any_wrong') return setupIds.some((s) => scoreOf.get(`${s.id}|${it.id}`)?.all_ok === false)
      if (show.startsWith('wrong:')) return scoreOf.get(`${show.slice(6)}|${it.id}`)?.all_ok === false
      return true
    })
  }, [items, category, show, query, setupIds, scoreOf])

  if (error) return <Notice tone="error">Could not load the test set: {error}</Notice>
  if (!items) return <Spinner />
  if (!items.length) {
    return (
      <Notice>
        No test questions yet. Add data/testset/testset.jsonl and check it with <code>dmb validate</code>.
      </Notice>
    )
  }

  const current = items.find((i) => i.id === selected) ?? null

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-[26px] font-extrabold tracking-[-0.02em]">Test set</h1>
        <p className="text-[15px] text-ink-2">
          {items.length} labelled questions. Pick one to see the expected answer next to every model's decision, or run it live.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-[13px] font-semibold">
          Category
          <select value={category} onChange={(e) => setCategory(e.target.value)} className={`${inputClass} w-auto`}>
            <option value="all">All categories</option>
            {Object.keys(CATEGORY_LABEL).map((c) => (
              <option key={c} value={c}>
                {CATEGORY_LABEL[c]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[13px] font-semibold">
          Show
          <select value={show} onChange={(e) => setShow(e.target.value)} className={`${inputClass} w-auto`} disabled={!scores.length}>
            <option value="all">All questions</option>
            <option value="any_wrong">Wrong for any model</option>
            {setupIds.map((s) => (
              <option key={s.id} value={`wrong:${s.id}`}>
                Wrong for {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-[13px] font-semibold">
          Search
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Words or an id" className={inputClass} />
        </label>
        <span className="pb-2 text-[13px] text-ink-2">{visible.length} shown</span>
      </div>

      <div className={`grid gap-6 ${current ? 'xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]' : ''}`}>
        <div
          className={`min-w-0 overflow-x-auto rounded-[8px] border border-line bg-panel ${current ? 'xl:max-h-[calc(100vh-120px)] xl:overflow-y-auto' : ''}`}
        >
          <table className="w-full border-collapse text-[14px]">
            <thead>
              <tr className="border-b-2 border-ink text-left">
                <th scope="col" className="px-3 py-2">
                  Question
                </th>
                {setupIds.map((s) => (
                  <th key={s.id} scope="col" className="w-[34px] px-1 py-2 text-center" title={s.label}>
                    <SetupSwatch id={s.id} />
                    <span className="sr-only">{s.label}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((it) => (
                <tr
                  key={it.id}
                  className={`cursor-pointer border-b border-line align-top hover:bg-tint ${it.id === selected ? 'bg-tint' : ''}`}
                  onClick={() => onSelect(it.id)}
                >
                  <td className="px-3 py-2">
                    <button
                      type="button"
                      className="text-left"
                      onClick={(e) => {
                        e.stopPropagation()
                        onSelect(it.id)
                      }}
                      aria-current={it.id === selected ? 'true' : undefined}
                    >
                      <span className="block">
                        <span className="font-bold">{it.id}</span>{' '}
                        <span className="text-[12px] text-ink-3">{CATEGORY_LABEL[it.category]}</span>
                      </span>
                      <span className="block">{it.message}</span>
                      {it.history.length > 0 && (
                        <span className="block text-[12px] text-ink-3">after {it.history.length} earlier turns</span>
                      )}
                      <span className="block text-[13px] text-ink-2">{expectedSummary(it.expected, products, tagLabel)}</span>
                    </button>
                  </td>
                  {setupIds.map((s) => (
                    <td key={s.id} className="px-1 py-2 text-center">
                      <Mark ok={scoreOf.get(`${s.id}|${it.id}`)?.all_ok} compact />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {current && (
          <Detail
            key={current.id}
            item={current}
            status={status}
            thresholds={thresholds}
            products={products}
            hasResults={Boolean(status.results)}
            onClose={() => onSelect(null)}
            onLiveCalls={onLiveCalls}
          />
        )}
      </div>
    </div>
  )
}

function Detail({
  item,
  status,
  thresholds,
  products,
  hasResults,
  onClose,
  onLiveCalls,
}: {
  item: TestItem
  status: Status
  thresholds: Thresholds
  products: Products
  hasResults: boolean
  onClose: () => void
  onLiveCalls: (l: LiveCalls) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [saved, setSaved] = useState<SetupResult[] | null>(null)
  const [live, setLive] = useState<SetupResult[] | null>(null)
  const [fresh, setFresh] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const ready = status.setups.filter((s) => s.ready).map((s) => s.id)

  useEffect(() => {
    ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    if (!hasResults) return
    api
      .resultItem(item.id)
      .then((r) => setSaved(r.results))
      .catch(() => setSaved([]))
  }, [item.id, hasResults])

  const runLive = async () => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.runItem(item.id, { setups: ready, fresh, thresholds })
      setLive(r.results)
      onLiveCalls(r.live_calls)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const productName = (id: string | null) => (id ? (products[id]?.name ?? null) : null)
  const e = item.expected
  const shown = live ?? saved

  return (
    <div ref={ref} className="min-w-0 scroll-mt-4 xl:sticky xl:top-4 xl:max-h-[calc(100vh-32px)] xl:self-start xl:overflow-y-auto">
      <Panel>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[13px] text-ink-3">
              {item.id}, {CATEGORY_LABEL[item.category]}
            </p>
            {item.history.length > 0 && (
              <ol className="mt-2 flex flex-col gap-1 text-[14px] text-ink-2">
                {item.history.map((t, i) => (
                  <li key={i}>
                    <span className="font-semibold text-ink">{t.role === 'user' ? 'Customer' : 'Chatbot'}:</span> {t.text}
                  </li>
                ))}
              </ol>
            )}
            <p className="mt-2 text-[18px] font-bold leading-snug">{item.message}</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-[6px] px-2 py-1 text-[14px] font-semibold hover:bg-tint">
            Close
          </button>
        </div>

        <h3 className="mt-4 text-[13px] font-bold">Expected</h3>
        <dl className="mt-1 grid grid-cols-[120px_minmax(0,1fr)] gap-x-3 gap-y-1 text-[14px]">
          <dt className="text-ink-2">Action</dt>
          <dd>{ACTION_LABEL[e.action]}</dd>
          {e.action === 'ROUTE' && (
            <>
              <dt className="text-ink-2">Route</dt>
              <dd>{e.alt_route ? `${routeLabel(e.route)}, or ${routeLabel(e.alt_route).toLowerCase()}` : routeLabel(e.route)}</dd>
              <dt className="text-ink-2">Filters</dt>
              <dd>
                {[
                  e.form ?? 'any form',
                  e.tags.length ? e.tags.map((t) => status.options.tags.find((x) => x.key === t)?.label ?? t).join(', ') : 'no tags',
                  SORT_LABEL[e.sort_by],
                  fmtPrice(e.min_price, e.max_price),
                ].join(', ')}
              </dd>
              <dt className="text-ink-2">Product</dt>
              <dd>{e.product_id ? `${productName(e.product_id) ?? e.product_id} (${e.product_id})` : 'None'}</dd>
              <dt className="text-ink-2">Flags</dt>
              <dd>
                {[e.is_follow_up && 'follow-up', e.needs_caution && 'caution', e.needs_ingredient_info && 'ingredient info']
                  .filter(Boolean)
                  .join(', ') || 'None'}
              </dd>
            </>
          )}
          {item.notes && (
            <>
              <dt className="text-ink-2">Note</dt>
              <dd>{item.notes}</dd>
            </>
          )}
        </dl>

        <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-line pt-4">
          <Button onClick={runLive} disabled={busy || ready.length === 0}>
            {busy ? 'Running' : 'Run this question live'}
          </Button>
          <Checkbox checked={fresh} onChange={setFresh}>
            Ask again even if a saved answer exists
          </Checkbox>
        </div>
        {error && (
          <div className="mt-3">
            <Notice tone="error">{error}</Notice>
          </div>
        )}
      </Panel>

      <div className="mt-4">
        {busy && <Spinner label="Waiting for the models" />}
        {!busy && shown && (
          <>
            <p className="mb-3 text-[13px] text-ink-2">
              {live ? 'Live run, just now.' : 'From the saved run.'} Marks compare each field with the expected answer above.
            </p>
            {shown.length === 0 ? (
              <Notice>No saved result for this question yet. Run it live, or run dmb eval.</Notice>
            ) : (
              <div className="grid gap-4 2xl:grid-cols-2">
                {shown.map((r) => (
                  <DecisionCard
                    key={r.setup_id}
                    result={r}
                    thresholds={thresholds}
                    status={status}
                    expected={e}
                    productName={productName}
                    expectedProduct={e.product_id ? products[e.product_id] : null}
                    hasHistory={item.history.length > 0}
                    message={item.message}
                  />
                ))}
              </div>
            )}
          </>
        )}
        {!busy && !shown && !hasResults && <Notice>No saved results yet. Run this question live to compare the models.</Notice>}
      </div>
    </div>
  )
}
