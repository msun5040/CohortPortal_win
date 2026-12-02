import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client'
import type { EventDetail, FieldSpec, SubjectDetail, Views } from '../api/types'
import { PatientSwimmer } from '../components/charts/PatientSwimmer'
import { days, num } from '../lib/format'
import { display } from '../lib/values'

interface Props {
  subjectId: string
  fields: FieldSpec[]
  views: Views | null
  /** Told what loaded, so the drawer can enable its print button. */
  onLoaded?: (subject: SubjectDetail | null) => void
}

/** Groups that lead the report, if the mapping declares them. */
const LEAD_GROUPS = ['Disease', 'Molecular', 'Outcome', 'Demographics']

/** Rendered by the Day / Through columns rather than as attributes. */
const CORE_EVENT_KEYS = new Set(['start_day', 'end_day'])

export function SubjectReport({ subjectId, fields, views, onLoaded }: Props) {
  const [subject, setSubject] = useState<SubjectDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    setSubject(null); setError(null)
    api.subject(subjectId)
      .then((d) => { if (live) { setSubject(d); onLoaded?.(d) } })
      .catch((e) => { if (live) { setError(e.message); onLoaded?.(null) } })
    return () => { live = false }
  }, [subjectId])

  const groups = useMemo(() => {
    const map = new Map<string, FieldSpec[]>()
    for (const f of fields) {
      if (f.scope !== 'subject' || f.key === 'subject_id') continue
      if (!map.has(f.group)) map.set(f.group, [])
      map.get(f.group)!.push(f)
    }
    return [...map.entries()].sort(
      (a, b) => rank(LEAD_GROUPS, a[0]) - rank(LEAD_GROUPS, b[0])
    )
  }, [fields])

  const byKind = useMemo(() => {
    const map = new Map<string, EventDetail[]>()
    for (const e of subject?.events ?? []) {
      if (!map.has(e.kind)) map.set(e.kind, [])
      map.get(e.kind)!.push(e)
    }
    for (const rows of map.values()) {
      rows.sort((a, b) => (a.start_day ?? 1e9) - (b.start_day ?? 1e9))
    }
    return map
  }, [subject])

  const labelFor = (kind: string, key: string) =>
    fields.find((f) => f.scope === kind && f.key === key)?.label ?? key

  const instruments = views?.instruments ?? {}

  return (
    <div className="report">
      <div>
        {error && <div className="card" style={{ color: 'var(--critical)' }}>{error}</div>}
        {!subject && !error && <div className="skeleton" style={{ height: 320 }} />}

        {subject && (
          <>
            <header className="report-head">
              <div>
                <div className="eyebrow">{views?.project ?? 'Patient report'}</div>
                <h1 className="display mono report-id">{subject.subject_id}</h1>
                <p className="muted" style={{ margin: '4px 0 0', fontSize: 13.5 }}>
                  {[
                    subject.site && `${subject.site}`,
                    subject.index_year && `diagnosed ${subject.index_year}`,
                    subject.survival_days != null &&
                      `${days(subject.survival_days)} follow-up${subject.survival_event ? '' : ' (censored)'}`,
                  ].filter(Boolean).join(' · ')}
                </p>
              </div>
              <div className="report-stamp">
                <div className="eyebrow">Generated</div>
                <div className="mono" style={{ fontSize: 12 }}>
                  {new Date().toLocaleString()}
                </div>
                <p className="dim" style={{ fontSize: 10.5, maxWidth: 220, marginTop: 8 }}>
                  De-identified. All times are whole days from this subject's own
                  first pathological diagnosis; calendar dates are not stored.
                </p>
              </div>
            </header>

            {/* ---- clinical summary, grouped as the mapping groups it ---- */}
            <div className="grid grid-2 report-groups">
              {groups.map(([group, specs]) => (
                <section className="card" key={group}>
                  <div className="card-head"><span className="card-title">{group}</span></div>
                  <dl className="kv">
                    {specs.map((f) => (
                      <div className="kv-item" key={f.key}>
                        <dt>{f.label}</dt>
                        <dd>
                          {f.key === 'survival_days'
                            ? days(subject.survival_days)
                            : display(subject, f.key)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </section>
              ))}
            </div>

            {/* ---- the course ---- */}
            <section className="card report-plot">
              <div className="card-head">
                <div>
                  <span className="card-title">Course</span>
                  <div className="dim" style={{ fontSize: 12 }}>
                    Every event aligned to the day of diagnosis.
                  </div>
                </div>
              </div>
              <PatientSwimmer
                events={subject.events}
                instruments={instruments}
                survivalDays={subject.survival_days}
                survivalEvent={subject.survival_event}
                labelFor={labelFor}
              />
            </section>

            {/* ---- one table per instrument ---- */}
            {Object.keys(instruments).map((kind) => {
              const rows = byKind.get(kind) ?? []
              // start_day / end_day are real columns, not attributes, and the
              // Day and Through columns already show them.
              //
              // Only columns this patient actually has a value for: the
              // specimen instrument declares seventeen fields, and showing
              // them all would be a wall of em dashes that prints across two
              // pages. A field with nothing in it says nothing.
              const columns = fields
                .filter((f) => f.scope === kind && !CORE_EVENT_KEYS.has(f.key))
                .map((f) => f.key)
                .filter((key) => rows.some((e) => {
                  const v = e.attrs?.[key]
                  return v !== null && v !== undefined && v !== ''
                }))
              return (
                <section className="card report-table" key={kind}>
                  <div className="card-head">
                    <span className="card-title">{instruments[kind].title}</span>
                    <span className="count">{rows.length}</span>
                  </div>
                  {rows.length === 0 ? (
                    <p className="muted" style={{ fontSize: 13, margin: 0 }}>None recorded.</p>
                  ) : (
                    <div className="table-wrap" style={{ border: 'none' }}>
                      <table className="data">
                        <thead>
                          <tr>
                            <th>Day</th>
                            {instruments[kind].render === 'span' && <th>Through</th>}
                            {columns.map((c) => <th key={c}>{labelFor(kind, c)}</th>)}
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((e) => (
                            <tr key={e.event_id} style={{ cursor: 'default' }}>
                              <td className="mono">
                                {e.start_day != null
                                  ? `d${e.start_day >= 0 ? '+' : ''}${e.start_day}` : '—'}
                              </td>
                              {instruments[kind].render === 'span' && (
                                <td className="mono">
                                  {e.end_day != null ? `d+${e.end_day}` : 'ongoing'}
                                </td>
                              )}
                              {columns.map((c) => {
                                const v = e.attrs?.[c]
                                return (
                                  <td key={c}>
                                    {v == null || v === ''
                                      ? '—'
                                      : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v)}
                                  </td>
                                )
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )
            })}

            <p className="dim report-footer" style={{ fontSize: 11 }}>
              {subject.subject_id} · {num(subject.events.length)} recorded events ·
              de-identified extract from {views?.project ?? 'the registry'}.
              Not a medical record. Do not use for clinical care.
            </p>
          </>
        )}
      </div>
    </div>
  )
}

const rank = (order: string[], key: string) => {
  const i = order.indexOf(key)
  return i === -1 ? order.length : i
}
