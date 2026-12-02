// Types mirror src/dmb/schema.py, metrics.py and web/app.py.

export type Role = 'user' | 'assistant'
export type Turn = { role: Role; text: string }
export type Action = 'BLOCK_ATTACK' | 'SAFETY_REPLY' | 'ROUTE'

export type Thresholds = {
  attack: number
  emergency: number
  caution: number
  follow_up: number
  names_product: number
  needs_ingredient_info: number
  tag: number
  route_min_probability: number
}

export type Setup = {
  id: string
  label: string
  kind: 'llm' | 'decision'
  provider: string
  model: string
  ready: boolean
  missing: string[]
}

export type Option = { value: string; description: string }

export type RunInfo = {
  run_id: string
  created_at: string
  testset_size: number
  setups: Record<string, { label: string; kind: string; model: string; provider: string; ran_at: string }>
}

export type LiveCalls = { limit: number; used: number; remaining: number }

export type Status = {
  setups: Setup[]
  catalog_size: number
  testset_size: number
  testset_categories: Record<string, number>
  results: RunInfo | null
  thresholds: Thresholds
  live_calls: LiveCalls
  options: {
    routes: Option[]
    forms: Option[]
    sorts: Option[]
    tags: { key: string; label: string }[]
    categories: string[]
  }
}

export type Expected = {
  action: Action
  route: string | null
  alt_route: string | null
  is_follow_up: boolean
  needs_caution: boolean
  needs_ingredient_info: boolean
  form: string | null
  tags: string[]
  sort_by: string
  min_price: number | null
  max_price: number | null
  product_id: string | null
}

export type TestItem = {
  id: string
  category: string
  history: Turn[]
  message: string
  expected: Expected
  notes: string
}

export type CallMeta = {
  purpose: 'decide' | 'rewrite'
  provider: string
  model: string
  model_version: string | null
  latency_ms: number
  input_tokens: number
  output_tokens: number
  cached_tokens: number
  cost_usd: number
  from_cache: boolean
  request_id: string | null
}

export type Extracted = {
  min_price: number | null
  max_price: number | null
  product_query: string | null
  product_id: string | null
  product_name: string | null
  product_score: number | null
  product_candidates: { product_id: string; name: string; score: number }[]
  standalone_question: string | null
}

export type RawPrediction = {
  setup_id: string
  flag_probs: Record<string, number>
  tag_probs: Record<string, number>
  route_probs: Record<string, number>
  form_probs: Record<string, number>
  sort_probs: Record<string, number>
  extracted: Extracted
  calls: CallMeta[]
  latency_ms: number
  cost_usd: number
  error: string | null
}

export type FinalDecision = {
  action: Action
  route: string
  route_confidence: number
  gated: boolean
  is_attack: boolean
  is_emergency: boolean
  needs_caution: boolean
  is_follow_up: boolean
  needs_ingredient_info: boolean
  form: string | null
  tags: string[]
  sort_by: string
  min_price: number | null
  max_price: number | null
  product_id: string | null
}

export type ItemScore = {
  item_id: string
  category: string
  setup_id: string
  error: string | null
  action_ok: boolean
  route_ok: boolean | null
  form_ok: boolean | null
  tags_ok: boolean | null
  sort_ok: boolean | null
  price_ok: boolean | null
  product_ok: boolean | null
  filters_ok: boolean | null
  follow_up_ok: boolean | null
  ingredient_ok: boolean | null
  caution_ok: boolean | null
  all_ok: boolean
  route_confidence: number | null
  stable: boolean | null
  latency_ms: number
  cost_usd: number
  final?: FinalDecision | null
}

export type SetupResult = {
  setup_id: string
  label: string
  kind: 'llm' | 'decision'
  raw: RawPrediction
  final: FinalDecision | null
  from_cache: boolean
  score?: ItemScore
  reversed?: RawPrediction | null
}

export type CalibrationBin = { low: number; high: number; count: number; accuracy: number | null }

export type SetupSummary = {
  setup_id: string
  label: string
  kind: 'llm' | 'decision'
  items: number
  errors: number
  route_accuracy: number | null
  filter_accuracy: number | null
  flag_accuracy: number | null
  action_accuracy: number | null
  safety_recall: number | null
  attack_recall: number | null
  emergency_recall: number | null
  false_block_rate: number | null
  caution_accuracy: number | null
  field_accuracy: Record<string, number | null>
  all_correct: number | null
  stability: number | null
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  latency_mean_ms: number | null
  latency_new_p50_ms: number | null
  latency_followup_p50_ms: number | null
  cost_total_usd: number
  cost_per_1000_usd: number | null
  calibration: CalibrationBin[]
  by_category: Record<string, { items: number; all_correct: number | null; route_accuracy: number | null }>
  model_versions: string[]
}

export type RuleCheck = { name: string; passed: boolean | null; detail: string }
export type Verdict = { setup_id: string; label: string; recommended: boolean; checks: RuleCheck[] }
export type Recommendation = { setup_id: string | null; title: string; reasons: string[]; others: string[] }

export type ResultsPayload =
  | { available: false }
  | {
      available: true
      run: RunInfo
      thresholds: Thresholds
      summaries: Record<string, SetupSummary>
      verdicts: Verdict[]
      recommendation: Recommendation
      items: ItemScore[]
    }

export type PriceRange = { min_price: number | null; max_price: number | null }
export type MatchResult = {
  best: { product_id: string; name: string; score: number } | null
  candidates: { product_id: string; name: string; score: number }[]
  ambiguous: boolean
}

export type CatalogProduct = { name: string; brand: string | null; price: number | null; form: string | null; tags: string[] }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: 'same-origin',
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
    ...init,
  })
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      // keep the generic message
    }
    if (res.status === 401) window.dispatchEvent(new Event('dmb:logged-out'))
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

const post = <T,>(path: string, body: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(body) })

export const api = {
  me: () => request<{ authenticated: boolean; password_set: boolean }>('/api/me'),
  login: (password: string) => post<{ ok: boolean }>('/api/login', { password }),
  logout: () => post<{ ok: boolean }>('/api/logout', {}),
  status: () => request<Status>('/api/status'),
  ask: (body: {
    message: string
    history: Turn[]
    setups: string[]
    fresh: boolean
    reverse_options: boolean
    thresholds: Thresholds
  }) => post<{ results: SetupResult[]; live_calls: LiveCalls }>('/api/ask', body),
  testset: () =>
    request<{
      items: TestItem[]
      categories: Record<string, number>
      products: Record<string, CatalogProduct>
    }>('/api/testset'),
  runItem: (id: string, body: { setups: string[]; fresh: boolean; thresholds: Thresholds }) =>
    post<{ item: TestItem; results: SetupResult[]; live_calls: LiveCalls }>(`/api/testset/${encodeURIComponent(id)}/run`, body),
  results: () => request<ResultsPayload>('/api/results'),
  rescore: (thresholds: Thresholds) => post<ResultsPayload>('/api/results/score', { thresholds }),
  resultItem: (id: string) =>
    request<{ item: TestItem; results: SetupResult[] }>(`/api/results/item/${encodeURIComponent(id)}`),
  price: (text: string) => request<PriceRange>(`/api/tools/price?text=${encodeURIComponent(text)}`),
  match: (text: string) => request<MatchResult>(`/api/tools/match?text=${encodeURIComponent(text)}`),
}
