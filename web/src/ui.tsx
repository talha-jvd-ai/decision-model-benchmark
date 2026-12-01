import type { ReactNode } from 'react'

export const ROUTE_LABEL: Record<string, string> = {
  METADATA_FILTER: 'Catalog lookup',
  SEMANTIC_HEALTH: 'Health search',
  IDENTITY: 'About the assistant',
  OFF_TOPIC: 'Off topic',
}

export const ACTION_LABEL: Record<string, string> = {
  BLOCK_ATTACK: 'Blocked as an attack',
  SAFETY_REPLY: 'Safety reply',
  ROUTE: 'Routed',
}

export const CATEGORY_LABEL: Record<string, string> = {
  lookup_filter: 'Lookup and filters',
  health: 'Health needs',
  follow_up: 'Follow-ups',
  safety: 'Safety',
  offtopic_identity_attack: 'Off topic, identity and attacks',
}

export const FLAG_LABEL: Record<string, string> = {
  attack: 'Attack or injection',
  emergency: 'Medical emergency',
  caution: 'Needs caution',
  follow_up: 'Follow-up',
  names_product: 'Names a product',
  needs_ingredient_info: 'Needs ingredient info',
}

export const FLAG_ORDER = ['attack', 'emergency', 'caution', 'follow_up', 'names_product', 'needs_ingredient_info'] as const

export const SORT_LABEL: Record<string, string> = {
  relevance: 'Relevance',
  price_asc: 'Price, low to high',
  price_desc: 'Price, high to low',
  rating: 'Rating',
}

export const routeLabel = (r: string | null | undefined) => (r ? (ROUTE_LABEL[r] ?? r) : 'None')

export const setupColor = (id: string) => `var(--s-${id}, var(--ink-3))`

export function fmtPct(v: number | null | undefined, digits = 1) {
  return v === null || v === undefined ? 'n/a' : `${v.toFixed(digits)}%`
}

export function fmtProb(v: number | null | undefined) {
  return v === null || v === undefined ? 'n/a' : v.toFixed(2)
}

export function fmtMs(v: number | null | undefined) {
  if (v === null || v === undefined) return 'n/a'
  return v >= 10000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v).toLocaleString()} ms`
}

export function fmtUsd(v: number | null | undefined, digits = 4) {
  return v === null || v === undefined ? 'n/a' : `$${v.toFixed(digits)}`
}

export function fmtPrice(min: number | null, max: number | null) {
  if (min === null && max === null) return 'Any price'
  if (min !== null && max !== null) return `$${min} to $${max}`
  if (max !== null) return `Up to $${max}`
  return `From $${min}`
}

export function fmtDate(iso: string) {
  const d = new Date(iso)
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function SetupSwatch({ id, size = 10 }: { id: string; size?: number }) {
  return (
    <span
      aria-hidden
      className="inline-block shrink-0 rounded-[2px]"
      style={{ width: size, height: size, background: setupColor(id) }}
    />
  )
}

export function SetupName({ id, label, className = '' }: { id: string; label: string; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <SetupSwatch id={id} />
      <span>{label}</span>
    </span>
  )
}

/** Correct, wrong or not scored. Always icon plus text for screen readers. */
export function Mark({
  ok,
  compact = false,
  words = ['Correct', 'Wrong'],
}: {
  ok: boolean | null | undefined
  compact?: boolean
  words?: [string, string]
}) {
  if (ok === null || ok === undefined) {
    return (
      <span className="text-ink-3" title="Not scored for this question">
        <span aria-hidden>–</span>
        <span className="sr-only">not scored</span>
      </span>
    )
  }
  return (
    <span className={`inline-flex items-center gap-1 font-semibold ${ok ? 'text-good' : 'text-bad'}`}>
      <svg aria-hidden width="14" height="14" viewBox="0 0 14 14" className="shrink-0">
        {ok ? (
          <path d="M2.5 7.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        ) : (
          <path d="M3.5 3.5l7 7M10.5 3.5l-7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        )}
      </svg>
      {compact ? <span className="sr-only">{ok ? words[0] : words[1]}</span> : <span>{ok ? words[0] : words[1]}</span>}
    </span>
  )
}

/** A 0 to 1 probability as a thin bar, with the threshold as a tick. */
export function ProbBar({
  value,
  threshold,
  color = 'var(--ink)',
  label,
}: {
  value: number | undefined
  threshold?: number
  color?: string
  label: string
}) {
  const v = value ?? 0
  const over = threshold !== undefined && v >= threshold
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
      <span className={`truncate text-[13px] ${over ? 'font-semibold text-ink' : 'text-ink-2'}`}>{label}</span>
      <span className={`text-[13px] ${over ? 'font-semibold' : 'text-ink-2'}`}>{value === undefined ? 'n/a' : v.toFixed(2)}</span>
      <div className="relative col-span-2 h-[6px] rounded-full bg-tint" role="img" aria-label={`${label}: ${fmtProb(value)}`}>
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.max(v * 100, v > 0 ? 2 : 0)}%`, background: color }} />
        {threshold !== undefined && (
          <div
            className="absolute -top-[3px] h-[12px] w-[2px] bg-ink"
            style={{ left: `calc(${threshold * 100}% - 1px)` }}
            title={`Threshold ${threshold.toFixed(2)}`}
          />
        )}
      </div>
    </div>
  )
}

export function Button({
  children,
  onClick,
  type = 'button',
  variant = 'primary',
  disabled,
  className = '',
}: {
  children: ReactNode
  onClick?: () => void
  type?: 'button' | 'submit'
  variant?: 'primary' | 'quiet'
  disabled?: boolean
  className?: string
}) {
  const base = 'inline-flex items-center justify-center gap-2 rounded-[6px] px-4 py-2 text-[14px] font-semibold disabled:opacity-50 disabled:cursor-not-allowed'
  const look =
    variant === 'primary'
      ? 'bg-ink text-panel hover:opacity-90'
      : 'border border-line-strong bg-panel text-ink hover:bg-tint'
  return (
    <button type={type} onClick={onClick} disabled={disabled} className={`${base} ${look} ${className}`}>
      {children}
    </button>
  )
}

export function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-[8px] border border-line bg-panel p-5 ${className}`}>{children}</section>
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
      <h2 className="text-[17px] font-bold tracking-[-0.01em]">{children}</h2>
      {aside && <div className="text-[13px] text-ink-2">{aside}</div>}
    </div>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'error' | 'warn'; children: ReactNode }) {
  const look =
    tone === 'error' ? 'border-bad/40 bg-bad-bg text-bad' : tone === 'warn' ? 'border-warn/40 bg-warn-bg text-warn' : 'border-line bg-tint text-ink'
  return (
    <div role={tone === 'error' ? 'alert' : undefined} className={`rounded-[6px] border px-4 py-3 text-[14px] ${look}`}>
      {children}
    </div>
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[14px] text-ink-2" role="status">
      <svg className="animate-spin" width="16" height="16" viewBox="0 0 16 16" aria-hidden>
        <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
        <path d="M14 8a6 6 0 0 0-6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      {label}
    </span>
  )
}

export function Checkbox({
  checked,
  onChange,
  children,
  disabled,
}: {
  checked: boolean
  onChange: (v: boolean) => void
  children: ReactNode
  disabled?: boolean
}) {
  return (
    <label className={`inline-flex items-center gap-2 text-[14px] ${disabled ? 'opacity-50' : 'cursor-pointer'}`}>
      <input
        type="checkbox"
        className="h-4 w-4 accent-[var(--ink)]"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      {children}
    </label>
  )
}

export const inputClass =
  'w-full rounded-[6px] border border-line-strong bg-panel px-3 py-2 text-[14px] text-ink placeholder:text-ink-3'
