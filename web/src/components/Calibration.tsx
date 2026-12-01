import { useState } from 'react'
import type { SetupSummary } from '../api'
import { fmtPct, setupColor } from '../ui'
import { Tooltip, useWidth, type Tip } from './chart'

const H = 120

/** Small multiples: for each model, route accuracy in each confidence band, on the same scale. */
export default function Calibration({ summaries }: { summaries: SetupSummary[] }) {
  const { ref, width } = useWidth<HTMLDivElement>()
  const [tip, setTip] = useState<Tip>(null)
  const cols = width < 520 ? 1 : 2
  const cellW = (width - (cols - 1) * 24) / cols

  return (
    <div ref={ref} className="relative" onMouseLeave={() => setTip(null)}>
      <p className="mb-3 text-[13px] text-ink-2">
        A well calibrated model is right more often when it is more confident. The baseline LLM only says high, medium or low, so
        its bars sit in three bands.
      </p>
      <div className="grid gap-6" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
        {summaries.map((s, si) => {
          const bins = s.calibration
          const barW = Math.min(44, (cellW - 46) / bins.length - 10)
          return (
            <figure key={s.setup_id} className="m-0">
              <figcaption className="mb-1 text-[13px] font-bold">{s.label}</figcaption>
              <svg width={cellW} height={H + 34} role="img" aria-label={`${s.label}: route accuracy by confidence band`}>
                {[0, 50, 100].map((g) => (
                  <g key={g}>
                    <line x1={36} x2={cellW} y1={8 + H - (g / 100) * H} y2={8 + H - (g / 100) * H} stroke="var(--line)" />
                    <text x={31} y={12 + H - (g / 100) * H} textAnchor="end" fontSize={11} fill="var(--ink-2)">
                      {g}%
                    </text>
                  </g>
                ))}
                {bins.map((b, i) => {
                  const slot = (cellW - 46) / bins.length
                  const x = 42 + i * slot + (slot - barW) / 2
                  const acc = b.accuracy ?? 0
                  const h = (acc / 100) * H
                  const cx = x + barW / 2
                  return (
                    <g
                      key={i}
                      onMouseEnter={() =>
                        setTip({
                          x: (si % cols) * (cellW + 24) + cx,
                          y: Math.floor(si / cols) * (H + 60) + 8 + H - h,
                          content: (
                            <>
                              <span className="font-bold">
                                Confidence {b.low.toFixed(1)} to {b.high.toFixed(1)}
                              </span>
                              <span className="block">
                                {b.count} questions, {fmtPct(b.accuracy)} routed right
                              </span>
                            </>
                          ),
                        })
                      }
                    >
                      <rect x={x - 4} y={8} width={barW + 8} height={H} fill="transparent" />
                      {b.count > 0 ? (
                        h >= 4 ? (
                          <path
                            d={`M${x},${8 + H} v${-(h - 4)} q0,-4 4,-4 h${barW - 8} q4,0 4,4 v${h - 4} z`}
                            fill={setupColor(s.setup_id)}
                          />
                        ) : (
                          <rect x={x} y={8 + H - 2} width={barW} height={2} fill={setupColor(s.setup_id)} />
                        )
                      ) : (
                        <text x={cx} y={8 + H - 6} textAnchor="middle" fontSize={11} fill="var(--ink-3)">
                          none
                        </text>
                      )}
                      <text x={cx} y={H + 22} textAnchor="middle" fontSize={11} fill="var(--ink-2)">
                        {b.low.toFixed(1)}+
                      </text>
                      <text x={cx} y={H + 33} textAnchor="middle" fontSize={10} fill="var(--ink-3)">
                        n={b.count}
                      </text>
                    </g>
                  )
                })}
              </svg>
            </figure>
          )
        })}
      </div>
      <Tooltip tip={tip} width={width} />
    </div>
  )
}
