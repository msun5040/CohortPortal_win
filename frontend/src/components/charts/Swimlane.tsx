import { useMemo } from 'react'
import type { InstrumentView, Lane } from '../../api/types'
import { days, num, seriesColor } from '../../lib/format'
import { useSize } from '../../lib/useSize'
import { useTooltip } from '../Tooltip'

interface Props {
  lanes: Lane[]
  instruments: Record<string, InstrumentView>
  onSelect?: (subjectId: string) => void
}

const LANE_H = 17
const PAD = { top: 26, right: 20, bottom: 34, left: 108 }

/**
 * The cohort as a stack of aligned courses.
 *
 * De-identification already expressed every event as days from that subject's
 * own index date, so day 0 is a shared origin and hundreds of patients read on
 * one axis with no date arithmetic -- the privacy constraint is what makes the
 * comparison possible.
 *
 * Which instruments exist, whether each is a moment or a duration, and how it
 * is coloured all come from the project mapping. This component does not know
 * what a surgery is.
 */
export function Swimlane({ lanes, instruments, onSelect }: Props) {
  const { ref, width } = useSize<HTMLDivElement>()
  const tip = useTooltip()

  const kinds = Object.keys(instruments)
  const spanKinds = kinds.filter((k) => instruments[k].render === 'span')
  const pointKinds = kinds.filter((k) => instruments[k].render === 'point')

  const { maxDay, palettes } = useMemo(() => {
    let max = 1
    const counts: Record<string, Map<string, number>> = {}
    for (const lane of lanes) {
      max = Math.max(max, lane.survival_days ?? 0)
      for (const kind of kinds) {
        const by = instruments[kind].color_by
        for (const e of lane.events[kind] ?? []) {
          max = Math.max(max, e.end ?? e.start)
          if (!by) continue
          const v = String(e.attrs?.[by] ?? 'Other')
          counts[kind] ??= new Map()
          counts[kind].set(v, (counts[kind].get(v) ?? 0) + 1)
        }
      }
    }
    const palettes: Record<string, string[]> = {}
    for (const [kind, m] of Object.entries(counts)) {
      palettes[kind] = [...m.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k)
    }
    return { maxDay: max, palettes }
  }, [lanes, instruments, kinds])

  if (!lanes.length) {
    return (
      <div className="empty">
        <h3>No courses to draw</h3>
        <p>No subject matches the current filters.</p>
      </div>
    )
  }

  const height = PAD.top + lanes.length * LANE_H + PAD.bottom
  const plotW = Math.max(width - PAD.left - PAD.right, 160)
  const x = (day: number) => PAD.left + (day / maxDay) * plotW

  const colorFor = (kind: string, attrs: Record<string, unknown>) => {
    const cfg = instruments[kind]
    if (cfg.color === 'ink') return 'var(--ink)'
    if (cfg.color === 'accent') return 'var(--eosin)'
    if (!cfg.color_by) return seriesColor(0)
    const v = String(attrs?.[cfg.color_by] ?? 'Other')
    return seriesColor(Math.max((palettes[kind] ?? []).indexOf(v), 0))
  }

  const tickStep = niceStep(maxDay)
  const ticks: number[] = []
  for (let t = 0; t <= maxDay; t += tickStep) ticks.push(t)

  return (
    <div ref={ref}>
      <div className="chart-scroll">
        <svg width={width} height={height} role="img"
          aria-label="Patient courses aligned at the index date">
          <defs>
            {/* A course with no end date is still running. Fading its right
                edge keeps it from reading as one that stopped at last contact. */}
            <linearGradient id="lane-fade-grad" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0.72" stopColor="#fff" />
              <stop offset="1" stopColor="#000" />
            </linearGradient>
            <mask id="lane-fade" maskContentUnits="objectBoundingBox">
              <rect width="1" height="1" fill="url(#lane-fade-grad)" />
            </mask>
          </defs>

          {ticks.map((t) => (
            <g key={t}>
              <line className="grid-line" x1={x(t)} x2={x(t)}
                y1={PAD.top - 6} y2={height - PAD.bottom} />
              <text className="axis-label" x={x(t)} y={PAD.top - 12} textAnchor="middle">
                {t === 0 ? '0' : Math.round(t / 30.44)}
              </text>
            </g>
          ))}
          <text className="axis-label" x={PAD.left} y={height - 12} style={{ fontSize: 11 }}>
            Months from index date →
          </text>

          {lanes.map((lane, i) => {
            const top = PAD.top + i * LANE_H
            const mid = top + 8
            const end = lane.survival_days ?? maxDay
            const counts = kinds
              .map((k) => `${(lane.events[k] ?? []).length} ${instruments[k].title.toLowerCase()}`)
              .join(' · ')

            return (
              <g key={lane.subject_id}
                style={{ cursor: onSelect ? 'pointer' : 'default' }}
                onClick={() => onSelect?.(lane.subject_id)}
                onMouseMove={(e) => tip.show(e, (
                  <>
                    <div className="mono" style={{ marginBottom: 3 }}>{lane.subject_id}</div>
                    <div className="mono" style={{ opacity: 0.75 }}>
                      {counts} · follow-up {days(lane.survival_days)}
                    </div>
                  </>
                ))}
                onMouseLeave={tip.hide}
              >
                <rect x={0} y={top} width={width} height={LANE_H} fill="transparent" />
                <text className="mono" x={8} y={mid + 3}
                  style={{ fontSize: 9.5, fill: 'var(--ink-3)' }}>
                  {lane.subject_id}
                </text>

                <line x1={x(0)} x2={x(end)} y1={mid} y2={mid}
                  stroke="var(--line-strong)" strokeWidth={1.25} />

                {/* durations, one row per span instrument */}
                {spanKinds.map((kind, row) => (
                  (lane.events[kind] ?? []).map((e, k) => {
                    const stop = e.end ?? end
                    const running = e.end == null
                    return (
                      <rect
                        key={`${kind}${k}`}
                        x={x(e.start)} y={top + 2 + row * 9}
                        width={Math.max(x(stop) - x(e.start), 2)}
                        height={row === 0 ? 5 : 3}
                        rx={row === 0 ? 2 : 1.5}
                        fill={colorFor(kind, e.attrs)}
                        opacity={0.9}
                        mask={running ? 'url(#lane-fade)' : undefined}
                      />
                    )
                  })
                ))}

                {/* moments */}
                {pointKinds.map((kind) => (
                  (lane.events[kind] ?? []).map((e, k) => (
                    <path
                      key={`${kind}${k}`}
                      d={`M ${x(e.start)} ${mid - 4} L ${x(e.start) + 3.2} ${mid} L ${x(e.start)} ${mid + 4} L ${x(e.start) - 3.2} ${mid} Z`}
                      fill={colorFor(kind, e.attrs)}
                      stroke="var(--surface)"
                      strokeWidth={0.8}
                    />
                  ))
                ))}

                {lane.survival_event === 1 ? (
                  <rect x={x(end) - 2} y={mid - 3} width={4} height={6} fill="var(--ink)" />
                ) : (
                  <path d={`M ${x(end) - 1} ${mid - 3.5} L ${x(end) + 3.5} ${mid} L ${x(end) - 1} ${mid + 3.5}`}
                    fill="none" stroke="var(--ink-3)" strokeWidth={1.4} strokeLinecap="round" />
                )}
              </g>
            )
          })}
        </svg>
      </div>

      <div className="legend" style={{ rowGap: 8 }}>
        {kinds.map((kind) => {
          const cfg = instruments[kind]
          if (cfg.color === 'series' && palettes[kind]?.length) {
            return palettes[kind].slice(0, 5).map((v, i) => (
              <span className="legend-item" key={`${kind}-${v}`} title={v}>
                <span className="swatch" style={{ background: seriesColor(i) }} />
                {shorten(v)}
              </span>
            ))
          }
          return (
            <span className="legend-item" key={kind}>
              {cfg.render === 'point' ? (
                <svg width="10" height="10" viewBox="0 0 10 10">
                  <path d="M5 1 8 5 5 9 2 5Z" fill={cfg.color === 'accent' ? 'var(--eosin)' : 'var(--ink)'} />
                </svg>
              ) : (
                <span className="swatch" style={{
                  background: cfg.color === 'accent' ? 'var(--eosin)' : 'var(--ink)',
                  height: 4, borderRadius: 2,
                }} />
              )}
              {cfg.title}
            </span>
          )
        })}
        <span className="legend-item">
          <svg width="10" height="10" viewBox="0 0 10 10">
            <rect x="3.5" y="2" width="3" height="6" fill="var(--ink)" />
          </svg>
          Died
        </span>
        <span className="legend-item">
          <svg width="10" height="10" viewBox="0 0 10 10">
            <path d="M3 2 7 5 3 8" fill="none" stroke="var(--ink-3)" strokeWidth="1.4" />
          </svg>
          Still in follow-up
        </span>
        <span className="legend-item">
          <svg width="18" height="8" viewBox="0 0 18 8">
            <defs>
              <linearGradient id="legend-fade" x1="0" x2="1" y1="0" y2="0">
                <stop offset="0.5" stopColor="var(--ink-3)" />
                <stop offset="1" stopColor="var(--ink-3)" stopOpacity="0" />
              </linearGradient>
            </defs>
            <rect y="2" width="18" height="4" rx="2" fill="url(#legend-fade)" />
          </svg>
          Course still running
        </span>
      </div>

      <p className="dim" style={{ fontSize: 11.5, marginTop: 10 }}>
        {num(lanes.length)} courses, longest follow-up first. Every row starts at
        that subject's own index date.
      </p>
      {tip.node}
    </div>
  )
}

/**
 * Controlled vocabularies carry their own baggage -- a real drug list has
 * entries like "Leuprolide Acetate(Lupron,Lupron Depot,Lupron Depot-3 Month...)".
 * Trim to the part before the parenthetical, then cap, and keep the full
 * string in a title attribute.
 */
function shorten(value: string, max = 22): string {
  const head = value.split('(')[0].trim() || value
  return head.length > max ? `${head.slice(0, max - 1)}\u2026` : head
}

function niceStep(maxDay: number): number {
  const targetMonths = maxDay / 30.44 / 8
  const candidates = [3, 6, 12, 24, 36, 60, 120]
  const months = candidates.find((c) => c >= targetMonths) ?? 120
  return months * 30.44
}
