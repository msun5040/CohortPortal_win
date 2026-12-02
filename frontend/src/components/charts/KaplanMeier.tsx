import { useMemo, useState } from 'react'
import type { SurvivalResult } from '../../api/types'
import { num, pValue, seriesColor } from '../../lib/format'
import { useSize } from '../../lib/useSize'
import { useTooltip } from '../Tooltip'

interface Props { data: SurvivalResult; height?: number }

const PAD = { top: 14, right: 84, bottom: 40, left: 46 }

export function KaplanMeier({ data, height = 300 }: Props) {
  const { ref, width } = useSize<HTMLDivElement>()
  const tip = useTooltip()
  const [hoverDay, setHoverDay] = useState<number | null>(null)

  const curves = data.curves.filter((c) => c.points.length > 1)

  const maxDay = useMemo(
    () => Math.max(...curves.flatMap((c) => c.points.map((p) => p.time)), 1),
    [curves]
  )

  if (!curves.length) {
    return (
      <p className="muted" style={{ fontSize: 13 }}>
        No subject in this cohort has follow-up recorded, so no survival curve can be fit.
      </p>
    )
  }

  const plotW = Math.max(width - PAD.left - PAD.right, 120)
  const plotH = height - PAD.top - PAD.bottom

  const x = (day: number) => PAD.left + (day / maxDay) * plotW
  const y = (s: number) => PAD.top + (1 - s) * plotH

  // Kaplan-Meier is a step function: survival holds flat until the next
  // event, then drops. Drawing it as a smooth line would misstate the data.
  const stepPath = (points: { time: number; survival: number }[]) => {
    let d = `M ${x(points[0].time)} ${y(points[0].survival)}`
    for (let i = 1; i < points.length; i++) {
      d += ` L ${x(points[i].time)} ${y(points[i - 1].survival)}`
      d += ` L ${x(points[i].time)} ${y(points[i].survival)}`
    }
    return d
  }

  const yTicks = [0, 0.25, 0.5, 0.75, 1]
  const xTickStep = niceStep(maxDay)
  const xTicks: number[] = []
  for (let t = 0; t <= maxDay; t += xTickStep) xTicks.push(t)

  const atDay = (curve: (typeof curves)[number], day: number) => {
    let last = curve.points[0]
    for (const p of curve.points) { if (p.time <= day) last = p; else break }
    return last
  }

  const showLegend = curves.length >= 2

  return (
    <div ref={ref}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`Kaplan-Meier survival${data.stratified_label ? ` by ${data.stratified_label}` : ''}`}
        onMouseLeave={() => { setHoverDay(null); tip.hide() }}
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect()
          const px = e.clientX - box.left
          if (px < PAD.left || px > PAD.left + plotW) { setHoverDay(null); tip.hide(); return }
          const day = Math.round(((px - PAD.left) / plotW) * maxDay)
          setHoverDay(day)
          tip.show(e, (
            <>
              <div className="mono" style={{ marginBottom: 4 }}>
                {(day / 30.44).toFixed(1)} months
              </div>
              {curves.map((c, i) => {
                const p = atDay(c, day)
                return (
                  <div key={c.label} style={{ display: 'flex', gap: 7, alignItems: 'center' }}>
                    <span className="swatch" style={{ background: seriesColor(i) }} />
                    <span style={{ flex: 1 }}>{c.label}</span>
                    <span className="mono">{(p.survival * 100).toFixed(0)}%</span>
                    <span className="mono" style={{ opacity: 0.6 }}>n={p.at_risk}</span>
                  </div>
                )
              })}
            </>
          ))
        }}
      >
        {yTicks.map((t) => (
          <g key={t}>
            <line className="grid-line" x1={PAD.left} x2={PAD.left + plotW} y1={y(t)} y2={y(t)} />
            <text className="axis-label" x={PAD.left - 8} y={y(t) + 3} textAnchor="end">
              {t * 100}%
            </text>
          </g>
        ))}

        {xTicks.map((t) => (
          <text key={t} className="axis-label" x={x(t)} y={height - PAD.bottom + 15} textAnchor="middle">
            {Math.round(t / 30.44)}
          </text>
        ))}
        <text
          className="axis-label"
          x={PAD.left + plotW / 2}
          y={height - 6}
          textAnchor="middle"
          style={{ fontSize: 11 }}
        >
          Months from diagnosis
        </text>

        <line className="axis-line" x1={PAD.left} x2={PAD.left} y1={PAD.top} y2={PAD.top + plotH} />
        <line
          className="axis-line"
          x1={PAD.left} x2={PAD.left + plotW}
          y1={PAD.top + plotH} y2={PAD.top + plotH}
        />

        {hoverDay != null && (
          <line
            x1={x(hoverDay)} x2={x(hoverDay)} y1={PAD.top} y2={PAD.top + plotH}
            stroke="var(--ink-3)" strokeWidth={1} strokeDasharray="3 3"
          />
        )}

        {/* median reference */}
        <line
          className="grid-line" strokeDasharray="2 4"
          x1={PAD.left} x2={PAD.left + plotW} y1={y(0.5)} y2={y(0.5)}
        />

        {curves.map((curve, i) => (
          <g key={curve.label}>
            <path
              d={stepPath(curve.points)}
              fill="none"
              stroke={seriesColor(i)}
              strokeWidth={2}
              strokeLinejoin="round"
            />
            {/* Direct label at the curve end -- identity never rests on color alone. */}
            <text
              x={PAD.left + plotW + 6}
              y={y(curve.points[curve.points.length - 1].survival) + 3}
              fill={seriesColor(i)}
              style={{ fontSize: 10.5, fontWeight: 600 }}
            >
              {curve.label.length > 12 ? `${curve.label.slice(0, 11)}…` : curve.label}
            </text>
            {hoverDay != null && (
              <circle
                cx={x(hoverDay)}
                cy={y(atDay(curve, hoverDay).survival)}
                r={4}
                fill={seriesColor(i)}
                stroke="var(--surface)"
                strokeWidth={2}
              />
            )}
          </g>
        ))}
      </svg>

      {showLegend && (
        <div className="legend">
          {curves.map((c, i) => (
            <span className="legend-item" key={c.label}>
              <span className="swatch" style={{ background: seriesColor(i) }} />
              {c.label}
              <span className="count">
                n={num(c.n)} · {c.median_months ? `median ${c.median_months} mo` : 'median not reached'}
              </span>
            </span>
          ))}
        </div>
      )}

      {!showLegend && curves[0] && (
        <div className="legend">
          <span className="legend-item">
            n={num(curves[0].n)} · {curves[0].events} events ·{' '}
            {curves[0].median_months ? `median ${curves[0].median_months} mo` : 'median not reached'}
          </span>
        </div>
      )}

      {data.logrank?.p_value != null && curves.length >= 2 && (
        <div style={{ marginTop: 8, fontSize: 12 }} className="muted">
          Log-rank{' '}
          <span className="mono" style={{ color: 'var(--ink)' }}>
            χ²={data.logrank.statistic} (df {data.logrank.df}), {pValue(data.logrank.p_value)}
          </span>
        </div>
      )}
      {tip.node}
    </div>
  )
}

function niceStep(maxDay: number): number {
  const targetMonths = maxDay / 30.44 / 6
  const candidates = [3, 6, 12, 24, 36, 60, 120]
  const months = candidates.find((c) => c >= targetMonths) ?? 120
  return months * 30.44
}
