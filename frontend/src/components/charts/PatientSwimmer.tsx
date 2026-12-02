import { useMemo } from 'react'
import type { EventDetail, InstrumentView } from '../../api/types'
import { seriesColor } from '../../lib/format'
import { useSize } from '../../lib/useSize'

interface Props {
  events: EventDetail[]
  instruments: Record<string, InstrumentView>
  survivalDays: number | null
  survivalEvent: number
  labelFor: (kind: string, key: string) => string
}

const ROW_H = 26
const PAD = { top: 34, right: 22, bottom: 44, left: 150 }

/**
 * One patient's course on a single day-zero axis.
 *
 * The cohort swimlane compresses a patient to one row; this expands them, so
 * each drug course, each surgery, each radiation course gets its own labelled
 * track and the sequence is readable. Instruments and their point/span
 * behaviour come from the project mapping, so this stays generic.
 */
export function PatientSwimmer({
  events, instruments, survivalDays, survivalEvent, labelFor,
}: Props) {
  const { ref, width: measured } = useSize<HTMLDivElement>()
  const kinds = Object.keys(instruments)

  const tracks = useMemo(() => {
    const out: { kind: string; label: string; events: EventDetail[] }[] = []
    for (const kind of kinds) {
      const mine = events.filter((e) => e.kind === kind && e.start_day != null)
      if (!mine.length) continue
      const cfg = instruments[kind]
      if (cfg.render === 'span' && cfg.color_by) {
        // One track per distinct value, so a sequence of agents reads in order.
        const groups = new Map<string, EventDetail[]>()
        for (const e of mine) {
          const v = String(e.attrs?.[cfg.color_by] ?? 'Not recorded')
          if (!groups.has(v)) groups.set(v, [])
          groups.get(v)!.push(e)
        }
        for (const [value, rows] of groups) out.push({ kind, label: value, events: rows })
      } else {
        out.push({ kind, label: cfg.title, events: mine })
      }
    }
    return out
  }, [events, instruments, kinds])

  const maxDay = useMemo(() => {
    let m = survivalDays ?? 0
    for (const e of events) m = Math.max(m, e.end_day ?? e.start_day ?? 0)
    return Math.max(m, 30)
  }, [events, survivalDays])

  if (!tracks.length) {
    return (
      <p className="muted" style={{ fontSize: 13 }}>
        No dated events recorded for this subject, so there is no course to plot.
      </p>
    )
  }

  // Narrow enough for the drawer, wide enough that months stay readable.
  const width = Math.max(measured || 620, 460)
  const height = PAD.top + tracks.length * ROW_H + PAD.bottom
  const plotW = width - PAD.left - PAD.right
  const x = (day: number) => PAD.left + (day / maxDay) * plotW

  const step = niceStep(maxDay)
  const ticks: number[] = []
  for (let t = 0; t <= maxDay; t += step) ticks.push(t)

  const palette = new Map<string, number>()
  tracks.forEach((t, i) => { if (!palette.has(t.label)) palette.set(t.label, i) })

  const colorFor = (kind: string, label: string) => {
    const cfg = instruments[kind]
    if (cfg.color === 'ink') return 'var(--ink)'
    if (cfg.color === 'accent') return 'var(--eosin)'
    return seriesColor(palette.get(label) ?? 0)
  }

  return (
    <div className="chart-scroll" ref={ref}>
      <svg width={width} height={height} role="img"
        aria-label="Treatment course for this subject, in days from diagnosis">
        <defs>
          <linearGradient id="pt-fade" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0.7" stopColor="#fff" />
            <stop offset="1" stopColor="#000" />
          </linearGradient>
          <mask id="pt-fade-mask" maskContentUnits="objectBoundingBox">
            <rect width="1" height="1" fill="url(#pt-fade)" />
          </mask>
        </defs>

        {ticks.map((t) => (
          <g key={t}>
            <line className="grid-line" x1={x(t)} x2={x(t)}
              y1={PAD.top - 10} y2={height - PAD.bottom} />
            <text className="axis-label" x={x(t)} y={PAD.top - 16} textAnchor="middle">
              {Math.round(t / 30.44)}
            </text>
          </g>
        ))}
        <text className="axis-label" x={PAD.left + plotW / 2} y={height - 14}
          textAnchor="middle" style={{ fontSize: 11 }}>
          Months from first pathological diagnosis
        </text>

        {/* day zero */}
        <line x1={x(0)} x2={x(0)} y1={PAD.top - 10} y2={height - PAD.bottom}
          stroke="var(--hema)" strokeWidth={1.5} />
        <text className="axis-label" x={x(0)} y={height - PAD.bottom + 15}
          textAnchor="middle" style={{ fill: 'var(--hema)', fontWeight: 600 }}>
          diagnosis
        </text>

        {/* end of follow-up */}
        {survivalDays != null && (
          <g>
            <line x1={x(survivalDays)} x2={x(survivalDays)} y1={PAD.top - 10}
              y2={height - PAD.bottom} stroke="var(--ink-3)" strokeWidth={1}
              strokeDasharray="3 3" />
            <text className="axis-label" x={x(survivalDays)} y={height - PAD.bottom + 15}
              textAnchor="middle">
              {survivalEvent === 1 ? 'died' : 'last contact'}
            </text>
          </g>
        )}

        {tracks.map((track, i) => {
          const top = PAD.top + i * ROW_H
          const mid = top + ROW_H / 2
          const cfg = instruments[track.kind]
          const color = colorFor(track.kind, track.label)
          return (
            <g key={`${track.kind}-${track.label}-${i}`}>
              {i % 2 === 1 && (
                <rect x={PAD.left} y={top} width={plotW} height={ROW_H}
                  fill="var(--surface-sunken)" opacity={0.5} />
              )}
              <text x={PAD.left - 10} y={mid + 4} textAnchor="end"
                style={{ fontSize: 11.5, fill: 'var(--ink-2)' }}>
                {track.label.length > 26 ? `${track.label.slice(0, 25)}…` : track.label}
              </text>

              {track.events.map((e, k) => {
                const start = e.start_day!
                if (cfg.render === 'point') {
                  return (
                    <g key={k}>
                      <path
                        d={`M ${x(start)} ${mid - 6} L ${x(start) + 5} ${mid} L ${x(start)} ${mid + 6} L ${x(start) - 5} ${mid} Z`}
                        fill={color} stroke="var(--surface)" strokeWidth={1}
                      />
                      <title>{`Day ${start}`}</title>
                    </g>
                  )
                }
                const stop = e.end_day ?? survivalDays ?? maxDay
                const running = e.end_day == null
                return (
                  <rect key={k}
                    x={x(start)} y={mid - 5}
                    width={Math.max(x(stop) - x(start), 3)} height={10} rx={3}
                    fill={color} opacity={0.9}
                    mask={running ? 'url(#pt-fade-mask)' : undefined}
                  />
                )
              })}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

function niceStep(maxDay: number): number {
  const target = maxDay / 30.44 / 7
  const months = [1, 3, 6, 12, 24, 36, 60, 120].find((c) => c >= target) ?? 120
  return months * 30.44
}
