import { useState } from 'react'
import type { Aggregate } from '../../api/types'
import { num, pct } from '../../lib/format'
import { Shield } from '../Icons'

interface Props {
  data: Aggregate
  total: number
  color?: string
  max?: number
}

/**
 * Horizontal magnitude bars. Every bar is directly labeled with its count,
 * so the chart stays readable without relying on color contrast alone --
 * which is also the relief the palette's contrast warning requires.
 */
export function BarList({ data, total, color = 'var(--hema)', max = 8 }: Props) {
  const [expanded, setExpanded] = useState(false)
  const visible = expanded ? data.buckets : data.buckets.slice(0, max)
  const peak = Math.max(...data.buckets.map((b) => b.count ?? 0), 1)
  const suppressedCount = data.buckets.filter((b) => b.suppressed).length

  if (data.buckets.length === 0) {
    return <p className="muted" style={{ fontSize: 13 }}>No subjects match this filter.</p>
  }

  const allSuppressed = suppressedCount === data.buckets.length

  return (
    <div>
      {allSuppressed ? (
        <p className="muted" style={{ fontSize: 13, margin: '4px 0 0' }}>
          Every group here is too small to report.
        </p>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          {visible.map((bucket) => (
            <div className="bar-row" key={bucket.value}>
              <div style={{ minWidth: 0 }}>
                <div className="bar-name" title={bucket.value}>
                  {bucket.value}
                  {bucket.rollup_of ? (
                    <span className="dim"> · {bucket.rollup_of} more groups</span>
                  ) : null}
                </div>
                <div className="bar-track">
                  {bucket.suppressed ? (
                    <div
                      style={{
                        height: 12, width: 42, borderRadius: 4,
                        border: '1px dashed var(--line-strong)',
                        background:
                          'repeating-linear-gradient(45deg, var(--surface-sunken) 0 4px, transparent 4px 8px)',
                      }}
                    />
                  ) : (
                    <div
                      className="bar-fill"
                      style={{
                        width: `${Math.max(((bucket.count ?? 0) / peak) * 100, 1.5)}%`,
                        background: color,
                      }}
                    />
                  )}
                </div>
              </div>
              <div style={{ textAlign: 'right', paddingBottom: 2 }}>
                {bucket.suppressed ? (
                  <span className="dim" style={{ fontSize: 11 }}>hidden</span>
                ) : (
                  <>
                    <div className="mono" style={{ fontSize: 13, fontWeight: 500 }}>
                      {num(bucket.count)}
                    </div>
                    <div className="count">{pct(bucket.count ?? 0, total)}</div>
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {data.buckets.length > max && !allSuppressed && (
        <button
          className="btn btn-ghost btn-sm"
          style={{ marginTop: 8 }}
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? 'Show fewer' : `Show all ${data.buckets.length}`}
        </button>
      )}

      {suppressedCount > 0 && (
        <div className="suppressed-note">
          <span style={{ color: 'var(--hema)', flex: '0 0 auto', marginTop: 1 }}>
            <Shield />
          </span>
          <span>
            {suppressedCount === 1 ? '1 group is' : `${suppressedCount} groups are`} hidden.
            Counts below {data.min_cell_size} aren't reported, and one extra group is
            hidden alongside them so the missing number can't be worked out by
            subtraction.
          </span>
        </div>
      )}
    </div>
  )
}
