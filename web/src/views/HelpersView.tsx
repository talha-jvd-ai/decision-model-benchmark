import { useState, type FormEvent } from 'react'
import { api, type MatchResult, type PriceRange, type Status } from '../api'
import { Button, Notice, Panel, SectionTitle, fmtPrice, inputClass } from '../ui'

const PRICE_EXAMPLES = ['Vegan gummies under $20', 'Something between $15 and $30', 'Fish oil over $25', 'Melatonin 5 MG for kids under 12']
const MATCH_EXAMPLES = [
  'How much is Natrol Melatonin Gummies 10 MG?',
  'Is Solgar Zinc 50 MG in stock?',
  'Vitamin D3 2,000 IU',
  'Something to help me sleep',
]

export default function HelpersView({ status }: { status: Status }) {
  return (
    <div className="flex flex-col gap-6">
      <div className="max-w-[760px]">
        <h1 className="text-[26px] font-extrabold tracking-[-0.02em]">Helpers</h1>
        <p className="text-[15px] text-ink-2">
          Decision models choose between options; they cannot copy a price or a product name out of a message. These two shared
          helpers do that for every decision model. Both run here instantly, with no model calls.
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <PriceTool />
        <MatchTool catalogSize={status.catalog_size} />
      </div>
    </div>
  )
}

function PriceTool() {
  const [text, setText] = useState('')
  const [result, setResult] = useState<PriceRange | null>(null)
  const [error, setError] = useState<string | null>(null)

  const run = async (value: string) => {
    setText(value)
    setError(null)
    try {
      setResult(await api.price(value))
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) run(text)
  }

  return (
    <Panel>
      <SectionTitle>Price reader</SectionTitle>
      <p className="mb-3 text-[14px] text-ink-2">Reads price limits from a message and ignores numbers like 5 MG or kids under 12.</p>
      <form onSubmit={submit} className="flex gap-2">
        <input aria-label="Message" value={text} onChange={(e) => setText(e.target.value)} className={inputClass} placeholder="Type a message" />
        <Button type="submit" disabled={!text.trim()}>
          Read
        </Button>
      </form>
      <div className="mt-2 flex flex-wrap gap-2">
        {PRICE_EXAMPLES.map((ex) => (
          <button key={ex} type="button" onClick={() => run(ex)} className="rounded-full border border-line-strong px-3 py-1 text-[13px] hover:bg-tint">
            {ex}
          </button>
        ))}
      </div>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      {result && (
        <dl className="mt-4 grid grid-cols-[120px_minmax(0,1fr)] gap-y-1 border-t border-line pt-3 text-[14px]">
          <dt className="text-ink-2">Reads as</dt>
          <dd className="font-bold">{fmtPrice(result.min_price, result.max_price)}</dd>
          <dt className="text-ink-2">Minimum</dt>
          <dd>{result.min_price ?? 'none'}</dd>
          <dt className="text-ink-2">Maximum</dt>
          <dd>{result.max_price ?? 'none'}</dd>
        </dl>
      )}
    </Panel>
  )
}

function MatchTool({ catalogSize }: { catalogSize: number }) {
  const [text, setText] = useState('')
  const [result, setResult] = useState<MatchResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const run = async (value: string) => {
    setText(value)
    setError(null)
    try {
      setResult(await api.match(value))
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) run(text)
  }

  return (
    <Panel>
      <SectionTitle aside={`${catalogSize} products`}>Product matcher</SectionTitle>
      <p className="mb-3 text-[14px] text-ink-2">
        Finds the one catalog product a message names. It declines when nothing is close or two products are nearly tied.
      </p>
      <form onSubmit={submit} className="flex gap-2">
        <input aria-label="Message" value={text} onChange={(e) => setText(e.target.value)} className={inputClass} placeholder="Type a message" />
        <Button type="submit" disabled={!text.trim() || catalogSize === 0}>
          Match
        </Button>
      </form>
      <div className="mt-2 flex flex-wrap gap-2">
        {MATCH_EXAMPLES.map((ex) => (
          <button key={ex} type="button" onClick={() => run(ex)} className="rounded-full border border-line-strong px-3 py-1 text-[13px] hover:bg-tint">
            {ex}
          </button>
        ))}
      </div>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      {result && (
        <div className="mt-4 border-t border-line pt-3 text-[14px]">
          <p className="font-bold">
            {result.best
              ? `Matched ${result.best.name}`
              : result.ambiguous
                ? 'Two products are nearly tied, so no match'
                : 'No product is close enough'}
          </p>
          <ol className="mt-2">
            {result.candidates.map((c) => (
              <li key={c.product_id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-3 border-t border-line py-1">
                <span className="min-w-0">
                  {c.name} <span className="text-ink-3">{c.product_id}</span>
                </span>
                <span className="text-ink-2">{c.score.toFixed(1)}</span>
              </li>
            ))}
          </ol>
          <p className="mt-2 text-[13px] text-ink-3">A product needs a score of at least 88 and a lead of 3 over the next one.</p>
        </div>
      )}
    </Panel>
  )
}
