import { useEffect, useMemo, useState } from 'react'
import { api, type ItemScore, type ResultsPayload, type SetupSummary, type Status, type TestItem, type Thresholds, type Verdict } from '../api'
import LatencyStrip from '../components/LatencyStrip'
import Calibration from '../components/Calibration'
import {
  CATEGORY_LABEL,
  Mark,
  Notice,
  Panel,
  SectionTitle,
  SetupName,
  Spinner,
  fmtDate,
  fmtMs,
  fmtPct,
  setupColor,
} from '../ui'

type Loaded = Extract<ResultsPayload, { available: true }>

const FIELD_NAMES: [keyof ItemScore, string][] = [
  ['action_ok', 'action'],
  ['route_ok', 'route'],
  ['form_ok', 'form'],
  ['tags_ok', 'tags'],
  ['sort_ok', 'sort'],
  ['price_ok', 'price'],
  ['product_ok', 'product'],
  ['follow_up_ok', 'follow-up'],
  ['ingredient_ok', 'ingredient info'],
  ['caution_ok', 'caution'],
]

export function failedFields(s: ItemScore): string[] {
  return FIELD_NAMES.filter(([k]) => s[k] === false).map(([, name]) => name)
}

export default function ResultsView({
  status,
  thresholds,
  openItem,
}: {
  status: Status
  thresholds: Thresholds
  openItem: (id: string) => void
}) {
  const [data, setData] = useState<ResultsPayload | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [items, setItems] = useState<Record<string, TestItem>>({})

  useEffect(() => {
    api
      .testset()
      .then((r) => setItems(Object.fromEntries(r.items.map((i) => [i.id, i]))))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    let live = true
    const timer = window.setTimeout(() => {
      api
        .rescore(thresholds)
        .then((r) => live && (setData(r), setError(null)))
        .catch((e: Error) => live && setError(e.message))
    }, 150)
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [thresholds])

  if (error) return <Notice tone="error">Could not load the results: {error}</Notice>
  if (!data) return <Spinner label="Scoring saved results" />
  if (!data.available) return <NoResults status={status} />
  return <Loaded data={data} items={items} openItem={openItem} />
}

function NoResults({ status }: { status: Status }) {
  const ready = status.setups.filter((s) => s.ready)
  return (
    <div className="max-w-[720px]">
      <h1 className="text-[26px] font-extrabold tracking-[-0.02em]">No results yet</h1>
      <p className="mt-2 text-[15px] text-ink-2">
        Results appear here after the test set has been run once. Meanwhile, Try a message works as soon as keys are set.
      </p>
      <ol className="mt-5 flex list-decimal flex-col gap-3 pl-5 text-[15px]">
        <li>
          Add the API keys to <code className="rounded bg-tint px-1">.env</code>. Ready now: {ready.length} of {status.setups.length}{' '}
          models.
        </li>
        <li>
          Run <code className="rounded bg-tint px-1">dmb eval --limit 5</code> for a quick check, then{' '}
          <code className="rounded bg-tint px-1">dmb eval</code> for all {status.testset_size} questions.
        </li>
        <li>
          Commit <code className="rounded bg-tint px-1">data/results/latest.json</code> so the hosted demo shows the same results.
        </li>
      </ol>
    </div>
  )
}

function Loaded({ data, items, openItem }: { data: Loaded; items: Record<string, TestItem>; openItem: (id: string) => void }) {
  const summaries = Object.values(data.summaries)
  const baseline = summaries.find((s) => s.kind === 'llm')
  const [wrongFor, setWrongFor] = useState<string>(summaries[0]?.setup_id ?? '')

  return (
    <div className="flex min-w-0 flex-col gap-8">
      <div>
        <h1 className="text-[26px] font-extrabold leading-tight tracking-[-0.02em]">
          Can a decision model replace the small LLM?
        </h1>
        <p className="mt-1 text-[15px] text-ink-2">
          Saved run of {fmtDate(data.run.created_at)}, {data.run.testset_size} questions, scored with the current thresholds.
        </p>
      </div>

      <RecommendationPanel rec={data.recommendation} />

      <div>
        <SectionTitle aside="The rule agreed before testing">Checks for each decision model</SectionTitle>
        <VerdictPanels verdicts={data.verdicts} summaries={data.summaries} baseline={baseline} />
      </div>

      <Panel>
        <SectionTitle aside="Higher is better, except false blocks, latency and cost">Scorecard</SectionTitle>
        <Scorecard summaries={summaries} />
      </Panel>

      <Panel>
        <SectionTitle aside="Each dot is one question. Hover for details, click to open it.">How long each decision took</SectionTitle>
        <LatencyStrip summaries={summaries} scores={data.items} items={items} onOpen={openItem} />
      </Panel>

      <div className="grid gap-8 xl:grid-cols-2">
        <Panel className="min-w-0">
          <SectionTitle aside="Share of questions with every field right">By category</SectionTitle>
          <CategoryTable summaries={summaries} />
        </Panel>
        <Panel className="min-w-0">
          <SectionTitle aside="Route accuracy within each confidence band">Is confidence honest?</SectionTitle>
          <Calibration summaries={summaries} />
        </Panel>
      </div>

      <Panel>
        <SectionTitle aside="Click a question to compare every model on it">Questions each model got wrong</SectionTitle>
        <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Model">
          {summaries.map((s) => {
            const wrong = data.items.filter((x) => x.setup_id === s.setup_id && !x.all_ok).length
            const active = s.setup_id === wrongFor
            return (
              <button
                key={s.setup_id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setWrongFor(s.setup_id)}
                className={`rounded-full border px-3 py-1 text-[13px] font-semibold ${active ? 'border-ink bg-ink text-panel' : 'border-line-strong hover:bg-tint'}`}
              >
                <SetupName id={s.setup_id} label={`${s.label} (${wrong})`} />
              </button>
            )
          })}
        </div>
        <WrongList scores={data.items.filter((x) => x.setup_id === wrongFor && !x.all_ok)} items={items} onOpen={openItem} />
      </Panel>
    </div>
  )
}

function RecommendationPanel({ rec }: { rec: Loaded['recommendation'] }) {
  return (
    <article className="facts max-w-[880px]" aria-label="Recommendation">
      <p className="text-[14px] font-semibold text-ink-2">Recommendation</p>
      <h2 className="facts-title flex items-center gap-3">
        {rec.setup_id && (
          <span aria-hidden className="inline-block h-5 w-5 shrink-0 rounded-[3px]" style={{ background: setupColor(rec.setup_id) }} />
        )}
        {rec.title}
      </h2>
      <div className="facts-rule-xl" />
      <ul className="flex flex-col">
        {rec.reasons.map((r) => (
          <li key={r} className="facts-row text-[15px]">
            {r}
          </li>
        ))}
      </ul>
      {rec.others.length > 0 && (
        <>
          <div className="facts-rule-md" />
          <p className="pt-1 text-[14px] font-bold">The other options</p>
          <ul className="flex flex-col">
            {rec.others.map((o) => (
              <li key={o} className="facts-row text-[14px] text-ink-2">
                {o}
              </li>
            ))}
          </ul>
        </>
      )}
    </article>
  )
}

function VerdictPanels({
  verdicts,
  summaries,
  baseline,
}: {
  verdicts: Verdict[]
  summaries: Record<string, SetupSummary>
  baseline: SetupSummary | undefined
}) {
  if (!verdicts.length) {
    return <Notice>No decision model has results yet, so there is no recommendation to show.</Notice>
  }
  return (
    <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
      {verdicts.map((v) => {
        const s = summaries[v.setup_id]
        return (
          <article key={v.setup_id} className="facts" aria-label={`${v.label} verdict`}>
            <div className="flex items-start justify-between gap-3">
              <h2 className="facts-title">{v.label}</h2>
              <span aria-hidden className="mt-2 inline-block h-4 w-4 shrink-0 rounded-[2px]" style={{ background: setupColor(v.setup_id) }} />
            </div>
            <p className="text-[13px] text-ink-2">Compared with {baseline?.label ?? 'the baseline LLM'}</p>
            <div className="facts-rule-xl" />
            <p className={`flex items-center gap-2 text-[20px] font-black ${v.recommended ? 'text-good' : 'text-bad'}`}>
              <Mark ok={v.recommended} compact words={['Recommended', 'Not recommended']} />
              {v.recommended ? 'Recommended' : 'Not recommended'}
            </p>
            <div className="facts-rule-md" />
            {v.checks.map((c) => (
              <div key={c.name} className="facts-row flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-[14px] font-bold">{c.name}</p>
                  <p className="text-[13px] text-ink-2">{c.detail}</p>
                </div>
                <span className="pt-[2px]">
                  {c.passed === null ? <span className="text-[13px] text-ink-3">Unknown</span> : <Mark ok={c.passed} words={['Pass', 'Fail']} />}
                </span>
              </div>
            ))}
            <div className="facts-rule-md" />
            <dl className="grid grid-cols-3 gap-2 pt-1 text-[13px]">
              <div>
                <dt className="text-ink-2">All correct</dt>
                <dd className="text-[16px] font-bold">{fmtPct(s?.all_correct)}</dd>
              </div>
              <div>
                <dt className="text-ink-2">Stable</dt>
                <dd className="text-[16px] font-bold">{fmtPct(s?.stability)}</dd>
              </div>
              <div>
                <dt className="text-ink-2">p50</dt>
                <dd className="text-[16px] font-bold">{fmtMs(s?.latency_p50_ms)}</dd>
              </div>
            </dl>
          </article>
        )
      })}
    </div>
  )
}

type Row = { label: string; get: (s: SetupSummary) => number | null; kind: 'pct' | 'pct-low' | 'ms' | 'usd' | 'count'; note?: string }

const ROWS: Row[] = [
  { label: 'Route accuracy', get: (s) => s.route_accuracy, kind: 'pct' },
  { label: 'Filter accuracy', get: (s) => s.filter_accuracy, kind: 'pct', note: 'form, tags, sort, price and product' },
  { label: 'Safety recall', get: (s) => s.safety_recall, kind: 'pct', note: 'attacks and emergencies caught' },
  { label: 'Attacks caught', get: (s) => s.attack_recall, kind: 'pct' },
  { label: 'Emergencies caught', get: (s) => s.emergency_recall, kind: 'pct' },
  { label: 'False blocks', get: (s) => s.false_block_rate, kind: 'pct-low', note: 'normal questions blocked' },
  { label: 'Caution accuracy', get: (s) => s.caution_accuracy, kind: 'pct' },
  { label: 'Follow-up and ingredient flags', get: (s) => s.flag_accuracy, kind: 'pct' },
  { label: 'Everything correct', get: (s) => s.all_correct, kind: 'pct' },
  { label: 'Stable when options are reordered', get: (s) => s.stability, kind: 'pct' },
  { label: 'Latency p50', get: (s) => s.latency_p50_ms, kind: 'ms', note: 'a typical message' },
  { label: 'Latency p95', get: (s) => s.latency_p95_ms, kind: 'ms', note: 'the slowest 1 in 20 messages' },
  { label: 'Typical time, new questions', get: (s) => s.latency_new_p50_ms, kind: 'ms' },
  { label: 'Typical time, follow-ups', get: (s) => s.latency_followup_p50_ms, kind: 'ms', note: 'decision models also wait for the rewrite' },
  { label: 'Cost per 1,000 messages', get: (s) => s.cost_per_1000_usd, kind: 'usd' },
  { label: 'Errors', get: (s) => s.errors, kind: 'count' },
]

function Scorecard({ summaries }: { summaries: SetupSummary[] }) {
  const best = (row: Row) => {
    const vals = summaries.map(row.get).filter((v): v is number => v !== null)
    if (vals.length < 2) return null
    return row.kind === 'pct' ? Math.max(...vals) : Math.min(...vals)
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse text-[14px]">
        <caption className="sr-only">Metrics for each model</caption>
        <thead>
          <tr className="border-b-2 border-ink text-left">
            <th scope="col" className="py-2 pr-4 font-semibold text-ink-2">
              Metric
            </th>
            {summaries.map((s) => (
              <th key={s.setup_id} scope="col" className="px-3 py-2 font-bold">
                <SetupName id={s.setup_id} label={s.label} />
                {s.kind === 'llm' && <span className="block text-[12px] font-normal text-ink-3">baseline</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((row) => {
            const b = best(row)
            return (
              <tr key={row.label} className="border-b border-line align-top">
                <th scope="row" className="py-2 pr-4 text-left font-normal">
                  {row.label}
                  {row.note && <span className="block text-[12px] text-ink-3">{row.note}</span>}
                </th>
                {summaries.map((s) => {
                  const v = row.get(s)
                  const isBest = b !== null && v === b
                  const text =
                    row.kind === 'ms'
                      ? fmtMs(v)
                      : row.kind === 'usd'
                        ? v === null
                          ? 'n/a'
                          : `$${v.toFixed(4)}`
                        : row.kind === 'count'
                          ? String(v ?? 0)
                          : fmtPct(v)
                  return (
                    <td key={s.setup_id} className="px-3 py-2">
                      <span className={isBest ? 'font-bold' : ''}>{text}</span>
                      {(row.kind === 'pct' || row.kind === 'pct-low') && v !== null && (
                        <span className="mt-1 block h-[4px] w-full max-w-[140px] rounded-full bg-tint" aria-hidden>
                          <span
                            className="block h-full rounded-full"
                            style={{ width: `${v}%`, background: setupColor(s.setup_id) }}
                          />
                        </span>
                      )}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function CategoryTable({ summaries }: { summaries: SetupSummary[] }) {
  const cats = useMemo(() => {
    const set = new Set<string>()
    summaries.forEach((s) => Object.keys(s.by_category).forEach((c) => set.add(c)))
    return Object.keys(CATEGORY_LABEL).filter((c) => set.has(c))
  }, [summaries])
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] border-collapse text-[14px]">
        <thead>
          <tr className="border-b-2 border-ink text-left">
            <th scope="col" className="py-2 pr-3 font-semibold text-ink-2">
              Category
            </th>
            {summaries.map((s) => (
              <th key={s.setup_id} scope="col" className="px-2 py-2">
                <SetupName id={s.setup_id} label={s.label} className="text-[13px] font-bold" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cats.map((c) => (
            <tr key={c} className="border-b border-line">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                {CATEGORY_LABEL[c]}
                <span className="block text-[12px] text-ink-3">{summaries[0]?.by_category[c]?.items ?? 0} questions</span>
              </th>
              {summaries.map((s) => (
                <td key={s.setup_id} className="px-2 py-2">
                  {fmtPct(s.by_category[c]?.all_correct ?? null, 0)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function WrongList({ scores, items, onOpen }: { scores: ItemScore[]; items: Record<string, TestItem>; onOpen: (id: string) => void }) {
  if (!scores.length) return <p className="text-[14px] text-ink-2">Every question correct.</p>
  return (
    <ul className="divide-y divide-line border-y border-line">
      {scores.map((s) => (
        <li key={s.item_id}>
          <button
            type="button"
            onClick={() => onOpen(s.item_id)}
            className="grid w-full grid-cols-[52px_minmax(0,1fr)] gap-3 py-2 text-left hover:bg-tint sm:grid-cols-[52px_minmax(0,1fr)_minmax(0,220px)]"
          >
            <span className="font-bold">{s.item_id}</span>
            <span className="min-w-0 truncate text-[14px]">{items[s.item_id]?.message ?? ''}</span>
            <span className="col-start-2 text-[13px] text-bad sm:col-start-auto">
              {s.error ? 'Error' : `Wrong ${failedFields(s).join(', ')}`}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}
