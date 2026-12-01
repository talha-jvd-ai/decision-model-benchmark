import { useEffect, useRef, useState, type ReactNode } from 'react'

/** Width of an element, kept current as the layout changes. */
export function useWidth<T extends HTMLElement>(fallback = 640) {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const update = () => setWidth(Math.max(240, el.clientWidth))
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return { ref, width }
}

export type Tip = { x: number; y: number; content: ReactNode } | null

/** Tooltip placed inside a relatively positioned chart wrapper, kept on screen. */
export function Tooltip({ tip, width }: { tip: Tip; width: number }) {
  if (!tip) return null
  const left = Math.min(Math.max(tip.x, 8), width - 8)
  const alignRight = left > width * 0.6
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 max-w-[280px] rounded-[6px] border border-line-strong bg-panel px-3 py-2 text-[13px] leading-snug text-ink"
      style={{
        left,
        top: tip.y,
        transform: `translate(${alignRight ? 'calc(-100% - 12px)' : '12px'}, -50%)`,
        boxShadow: '0 2px 10px rgba(0,0,0,0.12)',
      }}
    >
      {tip.content}
    </div>
  )
}

export function logTicks(lo: number, hi: number): number[] {
  const base = [1, 2, 5]
  const out: number[] = []
  for (let exp = Math.floor(Math.log10(lo)); exp <= Math.ceil(Math.log10(hi)); exp++) {
    for (const b of base) {
      const v = b * 10 ** exp
      if (v >= lo && v <= hi) out.push(v)
    }
  }
  return out
}

export function linearTicks(lo: number, hi: number, count = 5): number[] {
  const span = hi - lo || 1
  const raw = span / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? raw
  const out: number[] = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Number(v.toFixed(6)))
  return out
}
