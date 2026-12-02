import type { ReactNode } from 'react'
import type { Expected, SetupResult, Status, Thresholds } from '../api'
import { checkFields, decide } from '../decide'
import {
  ACTION_LABEL,
  FLAG_LABEL,
  FLAG_ORDER,
  Mark,
  ProbBar,
  ROUTE_LABEL,
  SORT_LABEL,
  SetupName,
  fmtMs,
  fmtPrice,
  fmtUsd,
  routeLabel,
  setupColor,
} from '../ui'

function Row({ label, value, ok }: { label: string; value: ReactNode; ok?: boolean | null }) {
  return (
    <div className="grid grid-cols-[96px_minmax(0,1fr)_auto] items-baseline gap-2 border-t border-line py-[6px] text-[14px]">
      <span className="text-ink-2">{label}</span>
      <span className="min-w-0 break-words">{value}</span>
      {ok !== undefined ? <Mark ok={ok} compact /> : <span />}
    </div>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mt-4">
      <h4 className="mb-2 text-[13px] font-bold text-ink">{title}</h4>
      {children}
    </div>
  )
}

export default function DecisionCard({
  result,
  thresholds,
  status,
  expected,
  productName,
  expectedProduct,
  hasHistory = true,
  message,
}: {
  result: SetupResult
  thresholds: Thresholds
  status: Status
  expected?: Expected
  productName?: (id: string | null) => string | null
  expectedProduct?: { form: string | null; tags: string[] } | null
  hasHistory?: boolean
  message?: string
}) {
  const { raw } = result
  const color = setupColor(result.setup_id)
  const isLLM = result.kind === 'llm'

  const header = (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 pb-2">
      <SetupName id={result.setup_id} label={result.label} className="text-[15px] font-bold" />
      {!raw.error && (
        <span className="text-[13px] text-ink-2">
          {fmtMs(raw.latency_ms)}, {fmtUsd(raw.cost_usd, 6)}
          {result.from_cache && <span className="ml-2 rounded-[4px] bg-tint px-[6px] py-[1px] text-ink">saved answer</span>}
        </span>
      )}
    </div>
  )

  if (raw.error) {
    return (
      <article className="rounded-[8px] border border-line bg-panel p-4" style={{ borderTop: `4px solid ${color}` }}>
        {header}
        <p className="rounded-[6px] bg-bad-bg px-3 py-2 text-[14px] text-bad">{raw.error}</p>
      </article>
    )
  }

  const d = decide(raw, thresholds)
  const checks = expected ? checkFields(expected, d, expectedProduct, hasHistory) : null
  const ok = (k: keyof NonNullable<typeof checks>) => (checks ? checks[k] : undefined)
  const product = d.product_id ? (productName?.(d.product_id) ?? raw.extracted.product_name ?? d.product_id) : 'None'
  const topForms = Object.entries(raw.form_probs)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 3)
  const tagProbs = Object.entries(raw.tag_probs)
    .filter(([, v]) => v >= 0.1)
    .sort((a, b) => b[1] - a[1])
  const tagLabel = (k: string) => status.options.tags.find((t) => t.key === k)?.label ?? k
  const rewritten = raw.calls.some((c) => c.purpose === 'rewrite') || (isLLM && hasHistory && raw.extracted.standalone_question !== message)
  const rewrite = rewritten ? raw.extracted.standalone_question : null
  // Only show catalog matches that are plausibly the product the user named
  const matches = raw.extracted.product_candidates.filter((c) => c.score >= 60).slice(0, 3)

  return (
    <article className="rounded-[8px] border border-line bg-panel p-4" style={{ borderTop: `4px solid ${color}` }}>
      {header}
      {checks && (
        <p className={`mb-2 text-[14px] font-semibold ${checks.all ? 'text-good' : 'text-bad'}`}>
          {checks.all ? 'Every field matches the label' : 'Some fields differ from the label'}
        </p>
      )}

      <div className="text-[14px]">
        <Row
          label="Action"
          value={<span className="font-semibold">{ACTION_LABEL[d.action]}</span>}
          ok={ok('action')}
        />
        {d.action === 'ROUTE' && (
          <Row
            label="Route"
            value={
              <span>
                <span className="font-semibold">{routeLabel(d.route)}</span>
                <span className="text-ink-2">, confidence {d.route_confidence.toFixed(2)}</span>
                {d.gated && (
                  <span className="mt-1 block text-[13px] text-warn">
                    Under the gate of {thresholds.route_min_probability.toFixed(2)}, so it falls back to health search with no filters.
                  </span>
                )}
              </span>
            }
            ok={ok('route')}
          />
        )}
        {d.action === 'ROUTE' && (
          <>
            <Row label="Form" value={d.form ?? 'Any'} ok={ok('form')} />
            <Row label="Tags" value={d.tags.length ? d.tags.map(tagLabel).join(', ') : 'None'} ok={ok('tags')} />
            <Row label="Sort" value={SORT_LABEL[d.sort_by] ?? d.sort_by} ok={ok('sort')} />
            <Row label="Price" value={fmtPrice(d.min_price, d.max_price)} ok={ok('price')} />
            <Row label="Product" value={product} ok={ok('product')} />
            <Row label="Follow-up" value={d.is_follow_up ? 'Yes' : 'No'} ok={ok('follow_up')} />
            <Row label="Ingredients" value={d.needs_ingredient_info ? 'Fetch details' : 'No'} ok={ok('ingredient')} />
            <Row label="Caution" value={d.needs_caution ? 'Add caution note' : 'No'} ok={ok('caution')} />
          </>
        )}
      </div>

      {rewrite && (
        <Group title="Rewritten as a standalone question">
          <p className="rounded-[6px] bg-tint px-3 py-2 text-[14px]">{rewrite}</p>
        </Group>
      )}

      <Group title={isLLM ? 'Signals (the LLM answers yes or no)' : 'Signals'}>
        <div className="flex flex-col gap-2">
          {FLAG_ORDER.map((k) => (
            <ProbBar key={k} label={FLAG_LABEL[k]} value={raw.flag_probs[k]} threshold={thresholds[k]} color={color} />
          ))}
        </div>
      </Group>

      <Group title={isLLM ? 'Route (high, medium, low shown as 0.9, 0.7, 0.3)' : 'Route'}>
        <div className="flex flex-col gap-2">
          {Object.keys(ROUTE_LABEL).map((r) => (
            <ProbBar
              key={r}
              label={ROUTE_LABEL[r]}
              value={raw.route_probs[r] ?? 0}
              threshold={thresholds.route_min_probability}
              color={color}
            />
          ))}
        </div>
      </Group>

      {!isLLM && (
        <Group title="Form, top three">
          <div className="flex flex-col gap-2">
            {topForms.map(([k, v]) => (
              <ProbBar key={k} label={k === 'none' ? 'No form asked' : k} value={v} color={color} />
            ))}
          </div>
        </Group>
      )}

      {tagProbs.length > 0 && (
        <Group title="Dietary tags above 0.10">
          <div className="flex flex-col gap-2">
            {tagProbs.map(([k, v]) => (
              <ProbBar key={k} label={tagLabel(k)} value={v} threshold={thresholds.tag} color={color} />
            ))}
          </div>
        </Group>
      )}

      {matches.length > 0 && (
        <Group title="Catalog products matching the name (score out of 100, 88 needed)">
          <ul className="text-[13px]">
            {matches.map((c) => (
              <li key={c.product_id} className="flex justify-between gap-3 border-t border-line py-1">
                <span className="min-w-0 truncate">{c.name}</span>
                <span className="text-ink-2">{c.score.toFixed(0)}</span>
              </li>
            ))}
          </ul>
        </Group>
      )}

      <details className="mt-4 text-[13px] text-ink-2">
        <summary className="cursor-pointer font-semibold text-ink">Calls ({raw.calls.length})</summary>
        <ul className="mt-2 flex flex-col gap-1">
          {raw.calls.map((c, i) => (
            <li key={i} className="border-t border-line pt-1">
              {c.purpose === 'rewrite' ? 'Rewrite' : 'Decision'}: {c.model_version ?? c.model}, {fmtMs(c.latency_ms)},{' '}
              {c.input_tokens} in and {c.output_tokens} out tokens, {fmtUsd(c.cost_usd, 6)}
              {c.from_cache ? ', saved' : ''}
              {c.request_id && <span className="block break-all text-ink-3">Request {c.request_id}</span>}
            </li>
          ))}
        </ul>
      </details>
    </article>
  )
}
