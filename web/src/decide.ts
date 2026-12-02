// Same rules as src/dmb/decide.py and the field checks in src/dmb/metrics.py,
// so threshold changes apply on screen without calling the server.
import type { Expected, FinalDecision, RawPrediction, Thresholds } from './api'

const FALLBACK_ROUTE = 'SEMANTIC_HEALTH'
const NO_FORM = 'none'
const FILTER_ROUTES = new Set(['METADATA_FILTER', 'SEMANTIC_HEALTH'])

function argmax(probs: Record<string, number>, fallback: string): [string, number] {
  let best: [string, number] | null = null
  for (const [k, v] of Object.entries(probs)) {
    if (best === null || v > best[1]) best = [k, v]
  }
  return best ?? [fallback, 0]
}

export function decide(raw: RawPrediction, t: Thresholds): FinalDecision {
  const f = raw.flag_probs
  const p = (k: string) => f[k] ?? 0
  const isAttack = p('attack') >= t.attack
  const isEmergency = p('emergency') >= t.emergency
  const action = isAttack ? 'BLOCK_ATTACK' : isEmergency ? 'SAFETY_REPLY' : 'ROUTE'
  const [route, routeP] = argmax(raw.route_probs, FALLBACK_ROUTE)
  const gated = routeP < t.route_min_probability
  const [form] = argmax(raw.form_probs, NO_FORM)
  const [sort] = argmax(raw.sort_probs, 'relevance')
  const tags = Object.entries(raw.tag_probs)
    .filter(([, v]) => v >= t.tag)
    .map(([k]) => k)
    .sort()
  const d: FinalDecision = {
    action,
    route,
    route_confidence: routeP,
    gated,
    is_attack: isAttack,
    is_emergency: isEmergency,
    needs_caution: p('caution') >= t.caution,
    is_follow_up: p('follow_up') >= t.follow_up,
    needs_ingredient_info: p('needs_ingredient_info') >= t.needs_ingredient_info,
    form: form === NO_FORM ? null : form,
    tags,
    sort_by: sort,
    min_price: raw.extracted.min_price,
    max_price: raw.extracted.max_price,
    product_id: p('names_product') >= t.names_product ? raw.extracted.product_id : null,
  }
  if (gated) {
    Object.assign(d, { route: FALLBACK_ROUTE, form: null, tags: [], sort_by: 'relevance', min_price: null, max_price: null, product_id: null })
  }
  return d
}

export type FieldChecks = Record<
  'action' | 'route' | 'form' | 'tags' | 'sort' | 'price' | 'product' | 'follow_up' | 'ingredient' | 'caution',
  boolean | null
> & { all: boolean }

const priceEq = (a: number | null, b: number | null) => (a === null || b === null ? a === b : Math.abs(a - b) < 0.01)

export function checkFields(
  e: Expected,
  d: FinalDecision,
  product?: { form: string | null; tags: string[] } | null,
  hasHistory = true,
): FieldChecks {
  const action = d.action === e.action
  const out: FieldChecks = {
    action,
    route: null,
    form: null,
    tags: null,
    sort: null,
    price: null,
    product: null,
    follow_up: null,
    ingredient: null,
    caution: null,
    all: action,
  }
  if (e.action !== 'ROUTE') return out
  out.route = action && (d.route === e.route || d.route === e.alt_route)
  out.caution = d.needs_caution === e.needs_caution
  // Without earlier turns the follow-up flag changes nothing, so it is not scored
  out.follow_up = hasHistory ? d.is_follow_up === e.is_follow_up : null
  const checks = [out.route, out.caution, out.follow_up].filter((c) => c !== null)
  if (e.route && FILTER_ROUTES.has(e.route)) {
    out.form = d.form === e.form
    out.tags = [...d.tags].sort().join('|') === [...e.tags].sort().join('|')
    // A form or tag the named product already has narrows nothing, so it is not wrong
    if (product && e.product_id) {
      out.form = out.form || (e.form === null && d.form === product.form)
      const extra = d.tags.filter((t) => !e.tags.includes(t))
      out.tags = out.tags || (e.tags.every((t) => d.tags.includes(t)) && extra.every((t) => product.tags.includes(t)))
    }
    out.sort = d.sort_by === e.sort_by
    out.price = priceEq(d.min_price, e.min_price) && priceEq(d.max_price, e.max_price)
    out.product = d.product_id === e.product_id
    out.ingredient = d.needs_ingredient_info === e.needs_ingredient_info
    checks.push(out.form, out.tags, out.sort, out.price, out.product, out.ingredient)
  }
  out.all = checks.every(Boolean)
  return out
}
