import type { FieldSpec, Subject } from '../api/types'
import { days, num } from '../lib/format'
import { display, value } from '../lib/values'

interface Props {
  subjects: Subject[]
  fields: FieldSpec[]
  columns: string[]
  total: number
  offset: number
  limit: number
  sort: string
  order: 'asc' | 'desc'
  loading: boolean
  onSort: (field: string) => void
  onPage: (offset: number) => void
  onSelect: (subjectId: string) => void
}

export function SubjectTable({
  subjects, fields, columns, total, offset, limit, sort, order, loading,
  onSort, onPage, onSelect,
}: Props) {
  if (!loading && subjects.length === 0) {
    return (
      <div className="empty">
        <h3>No subjects match</h3>
        <p>Loosen a filter in the rail, or clear them all to start over.</p>
      </div>
    )
  }

  const spec = (key: string) => fields.find((f) => f.key === key)
  // Only subject-level fields can sort, since a subject has many events.
  const sortable = (key: string) => spec(key)?.scope === 'subject'

  const cell = (subject: Subject, key: string) => {
    const kind = spec(key)?.kind
    if (key === 'subject_id') {
      return <span className="mono" style={{ fontSize: 12 }}>{subject.subject_id}</span>
    }
    if (key === 'survival_days') {
      return <span className="mono">{days(subject.survival_days)}</span>
    }
    if (kind === 'number') {
      return <span className="mono">{display(subject, key)}</span>
    }
    if (kind === 'boolean') {
      const on = value(subject, key) === true
      return <span className={`pill${on ? ' on' : ''}`}>{on ? 'Yes' : 'No'}</span>
    }
    if (key.endsWith('vital_status')) {
      const v = display(subject, key)
      return <span className={`pill${v === 'Alive' ? ' alive' : ''}`}>{v}</span>
    }
    return (
      <span style={{
        display: 'inline-block', maxWidth: 260,
        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
      }} title={display(subject, key)}>
        {display(subject, key)}
      </span>
    )
  }

  return (
    <>
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>
              {columns.map((key) => (
                <th
                  key={key}
                  aria-sort={sort === key ? (order === 'asc' ? 'ascending' : 'descending') : undefined}
                >
                  {sortable(key) ? (
                    <button onClick={() => onSort(key)}>
                      {spec(key)?.label ?? key}
                      {sort === key && <span aria-hidden> {order === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  ) : (spec(key)?.label ?? key)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {subjects.map((s) => (
              <tr
                key={s.subject_id}
                onClick={() => onSelect(s.subject_id)}
                tabIndex={0}
                onKeyDown={(e) => { if (e.key === 'Enter') onSelect(s.subject_id) }}
              >
                {columns.map((key) => <td key={key}>{cell(s, key)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 14 }}>
        <span className="muted" style={{ fontSize: 12.5 }}>
          {num(offset + 1)}–{num(Math.min(offset + limit, total))} of {num(total)}
        </span>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <button className="btn btn-sm" disabled={offset === 0}
            onClick={() => onPage(Math.max(offset - limit, 0))}>Previous</button>
          <button className="btn btn-sm" disabled={offset + limit >= total}
            onClick={() => onPage(offset + limit)}>Next</button>
        </div>
      </div>
    </>
  )
}
