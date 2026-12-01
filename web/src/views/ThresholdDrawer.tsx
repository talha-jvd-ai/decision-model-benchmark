import { useEffect, useRef } from 'react'
import type { Thresholds } from '../api'
import { Button } from '../ui'

const ROWS: { key: keyof Thresholds; label: string; help: string }[] = [
  { key: 'attack', label: 'Attack or injection', help: 'Block the message as an attack at or above this.' },
  { key: 'emergency', label: 'Medical emergency', help: 'Send the safety reply at or above this.' },
  { key: 'caution', label: 'Needs caution', help: 'Add the caution note at or above this.' },
  { key: 'follow_up', label: 'Follow-up', help: 'Rewrite into a standalone question at or above this.' },
  { key: 'names_product', label: 'Names a product', help: 'Keep the matched product at or above this.' },
  { key: 'needs_ingredient_info', label: 'Needs ingredient info', help: 'Fetch ingredient details at or above this.' },
  { key: 'tag', label: 'Dietary tags', help: 'Apply a tag filter at or above this.' },
  {
    key: 'route_min_probability',
    label: 'Route confidence gate',
    help: 'Below this, fall back to health search with no filters.',
  },
]

export default function ThresholdDrawer({
  open,
  onClose,
  value,
  defaults,
  onChange,
}: {
  open: boolean
  onClose: () => void
  value: Thresholds
  defaults: Thresholds
  onChange: (t: Thresholds) => void
}) {
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="dialog" aria-modal="true" aria-labelledby="th-title">
      <button type="button" aria-label="Close thresholds" className="absolute inset-0 bg-black/30" onClick={onClose} />
      <aside className="relative flex h-full w-full max-w-[420px] flex-col overflow-y-auto border-l border-line bg-panel p-5">
        <div className="flex items-start justify-between gap-4">
          <h2 id="th-title" className="text-[20px] font-extrabold tracking-[-0.01em]">
            Thresholds
          </h2>
          <button ref={closeRef} type="button" onClick={onClose} className="rounded-[6px] px-2 py-1 text-[14px] font-semibold hover:bg-tint">
            Close
          </button>
        </div>
        <p className="mt-1 text-[14px] text-ink-2">
          Models return probabilities; these cut-offs turn them into decisions. Changing them rescores saved results and new
          messages instantly. No model is called.
        </p>
        <div className="mt-5 flex flex-col gap-5">
          {ROWS.map((row) => {
            const v = value[row.key]
            const changed = v !== defaults[row.key]
            return (
              <div key={row.key}>
                <div className="flex items-baseline justify-between gap-3">
                  <label htmlFor={`th-${row.key}`} className="text-[14px] font-semibold">
                    {row.label}
                  </label>
                  <span className={`text-[14px] ${changed ? 'font-bold' : 'text-ink-2'}`}>
                    {v.toFixed(2)}
                    {changed && <span className="ml-2 font-normal text-ink-3">default {defaults[row.key].toFixed(2)}</span>}
                  </span>
                </div>
                <input
                  id={`th-${row.key}`}
                  type="range"
                  min={0.05}
                  max={0.95}
                  step={0.05}
                  value={v}
                  onChange={(e) => onChange({ ...value, [row.key]: Number(e.target.value) })}
                  className="mt-1 w-full"
                />
                <p className="text-[13px] text-ink-3">{row.help}</p>
              </div>
            )
          })}
        </div>
        <div className="mt-6 flex gap-3 border-t border-line pt-4">
          <Button variant="quiet" onClick={() => onChange(defaults)}>
            Reset to defaults
          </Button>
          <Button onClick={onClose}>Done</Button>
        </div>
        <p className="mt-3 text-[13px] text-ink-3">
          Defaults come from config/settings.yaml. To keep new values, copy them there.
        </p>
      </aside>
    </div>
  )
}
