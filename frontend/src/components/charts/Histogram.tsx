import type { Histogram as HistogramData } from '../../api/types'
import { decimal, num } from '../../lib/format'
import { useTooltip } from '../Tooltip'

interface Props {
  data: HistogramData
  color?: string
  height?: number
}

export function Histogram({ data, color = 'var(--hema)', height = 132 }: Props) {
  const tip = useTooltip()
  if (!data.bins.length) {
    return <p className="muted" style={{ fontSize: 13 }}>Nothing to plot.</p>
  }

  const peak = Math.max(...data.bins.map((b) => b.count), 1)
  const width = 100 / data.bins.length

  return (
    <div>
      <div
        style={{ display: 'flex', alignItems: 'flex-end', gap: 2, height }}
        onMouseLeave={tip.hide}
      >
        {data.bins.map((bin, i) => (
          <div
            key={i}
            style={{ width: `${width}%`, height: '100%', display: 'flex', alignItems: 'flex-end' }}
            onMouseMove={(e) =>
              tip.show(e, (
                <>
                  <div className="mono">
                    {decimal(bin.start, 0)}–{decimal(bin.end, 0)}
                    {data.unit ? ` ${data.unit}` : ''}
                  </div>
                  <div>{num(bin.count)} subjects</div>
                </>
              ))
            }
          >
            <div
              style={{
                width: '100%',
                height: `${Math.max((bin.count / peak) * 100, bin.count ? 2 : 0)}%`,
                background: color,
                borderRadius: '4px 4px 0 0',
                transition: 'height 0.35s cubic-bezier(0.2,0,0.1,1)',
              }}
            />
          </div>
        ))}
      </div>

      <div
        className="mono"
        style={{
          display: 'flex', justifyContent: 'space-between',
          fontSize: 10, color: 'var(--ink-3)',
          borderTop: '1px solid var(--line)', paddingTop: 5, marginTop: 4,
        }}
      >
        <span>{decimal(data.min, 0)}</span>
        <span>{decimal(data.max, 0)}{data.unit ? ` ${data.unit}` : ''}</span>
      </div>

      <div style={{ display: 'flex', gap: 18, marginTop: 10, fontSize: 12 }}>
        <span className="muted">Median <b className="mono" style={{ color: 'var(--ink)' }}>{decimal(data.median, 0)}</b></span>
        <span className="muted">Mean <b className="mono" style={{ color: 'var(--ink)' }}>{decimal(data.mean, 1)}</b></span>
        <span className="muted">n <b className="mono" style={{ color: 'var(--ink)' }}>{num(data.n)}</b></span>
      </div>
      {tip.node}
    </div>
  )
}
