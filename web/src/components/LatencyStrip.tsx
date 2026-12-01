import { useMemo, useState } from 'react'
import type { ItemScore, SetupSummary, TestItem } from '../api'
import { fmtMs, setupColor } from '../ui'
import { Tooltip, linearTicks, logTicks, useWidth, type Tip } from './chart'

const ROW = 46

const short = (v: number | null) => (v === null ? 'n/a' : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`)
const LABEL_W = 190
const TOP = 8
const AXIS = 26

/** One row per model, one dot per question, with median and p95 marked. */
export default function LatencyStrip({
  summaries,
  scores,
  items,
  onOpen,
}: {
  summaries: SetupSummary[]
  scores: ItemScore[]
  items: Record<string, TestItem>
  onOpen: (id: string) => void
}) {
  const { ref, width } = useWidth<HTMLDivElement>()
  const [tip, setTip] = useState<Tip>(null)
  const narrow = width < 560
  const labelW = narrow ? 0 : LABEL_W
  const plotW = Math.max(120, width - labelW - 16)

  const points = useMemo(() => scores.filter((s) => !s.error && s.latency_ms > 0), [scores])
  const { scale, ticks } = useMemo(() => {
    const vals = points.map((p) => p.latency_ms)
    if (!vals.length) return { scale: () => 0, ticks: [] as number[] }
    const lo = Math.min(...vals)
    const hi = Math.max(...vals)
    const useLog = hi / Math.max(lo, 1) > 8
    if (useLog) {
      const a = Math.log10(lo * 0.8)
      const b = Math.log10(hi * 1.15)
      return { scale: (v: number) => ((Math.log10(v) - a) / (b - a)) * plotW, ticks: logTicks(lo * 0.8, hi * 1.15) }
    }
    const a = Math.max(0, lo - (hi - lo) * 0.1)
    const b = hi + (hi - lo) * 0.1 || hi + 1
    return { scale: (v: number) => ((v - a) / (b - a)) * plotW, ticks: linearTicks(a, b, 6) }
  }, [points, plotW])

  if (!points.length) return <p className="text-[14px] text-ink-2">No timings yet.</p>

  const rowsH = summaries.length * (narrow ? ROW + 18 : ROW)
  const height = TOP + rowsH + AXIS

  return (
    <div ref={ref} className="relative" onMouseLeave={() => setTip(null)}>
      <p className="mb-2 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-ink-2">
        <span className="inline-flex items-center gap-2">
          <span aria-hidden className="inline-block h-[14px] w-[2px] bg-ink" /> Median (p50)
        </span>
        <span className="inline-flex items-center gap-2">
          <span aria-hidden className="inline-block h-[14px] w-0 border-l-2 border-dashed border-ink" /> p95
        </span>
        <span>Saved answers keep the time of the original call.</span>
      </p>
      <svg width={width} height={height} role="img" aria-label="Latency per question for each model. The scorecard above lists the same p50 and p95 values.">
        {ticks.map((t) => (
          <g key={t} transform={`translate(${labelW + scale(t)},0)`}>
            <line y1={TOP} y2={TOP + rowsH} stroke="var(--line)" strokeWidth={1} />
            <text y={height - 8} textAnchor="middle" fontSize={12} fill="var(--ink-2)">
              {t >= 1000 ? `${t / 1000} s` : `${t} ms`}
            </text>
          </g>
        ))}
        {summaries.map((s, row) => {
          const rowH = narrow ? ROW + 18 : ROW
          const y0 = TOP + row * rowH + (narrow ? 18 : 0)
          const mid = y0 + ROW / 2
          const mine = points.filter((p) => p.setup_id === s.setup_id)
          return (
            <g key={s.setup_id}>
              {narrow ? (
                <text x={0} y={y0 - 4} fontSize={13} fontWeight={700} fill="var(--ink)">
                  {s.label}
                </text>
              ) : (
                <foreignObject x={0} y={y0} width={LABEL_W - 12} height={ROW}>
                  <div className="flex h-full flex-col justify-center text-[13px] leading-tight">
                    <span className="font-bold text-ink">{s.label}</span>
                    <span className="text-ink-2">
                      p50 {short(s.latency_p50_ms)}, p95 {short(s.latency_p95_ms)}
                    </span>
                  </div>
                </foreignObject>
              )}
              <line x1={labelW} x2={labelW + plotW} y1={y0 + ROW - 1} y2={y0 + ROW - 1} stroke="var(--line)" />
              {mine.map((p, i) => {
                const cx = labelW + scale(p.latency_ms)
                const jitter = (((i * 37) % 17) / 16 - 0.5) * (ROW - 22)
                const cy = mid + jitter
                return (
                  <circle
                    key={p.item_id}
                    cx={cx}
                    cy={cy}
                    r={4.5}
                    fill={setupColor(s.setup_id)}
                    fillOpacity={0.85}
                    stroke="var(--panel)"
                    strokeWidth={1.5}
                    className="cursor-pointer"
                    onMouseEnter={() =>
                      setTip({
                        x: cx,
                        y: cy + 30,
                        content: (
                          <>
                            <span className="font-bold">
                              {p.item_id}: {fmtMs(p.latency_ms)}
                            </span>
                            <span className="block text-ink-2">{items[p.item_id]?.message ?? ''}</span>
                            <span className={`block ${p.all_ok ? 'text-good' : 'text-bad'}`}>{p.all_ok ? 'Correct' : 'Wrong'}</span>
                          </>
                        ),
                      })
                    }
                    onClick={() => onOpen(p.item_id)}
                  />
                )
              })}
              {s.latency_p50_ms !== null && (
                <line
                  x1={labelW + scale(s.latency_p50_ms)}
                  x2={labelW + scale(s.latency_p50_ms)}
                  y1={y0 + 4}
                  y2={y0 + ROW - 4}
                  stroke="var(--ink)"
                  strokeWidth={2}
                />
              )}
              {s.latency_p95_ms !== null && (
                <line
                  x1={labelW + scale(s.latency_p95_ms)}
                  x2={labelW + scale(s.latency_p95_ms)}
                  y1={y0 + 4}
                  y2={y0 + ROW - 4}
                  stroke="var(--ink)"
                  strokeWidth={2}
                  strokeDasharray="3 3"
                />
              )}
            </g>
          )
        })}
      </svg>
      <Tooltip tip={tip} width={width} />
    </div>
  )
}
