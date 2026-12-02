import { useMemo, useState } from 'react'
import type { FieldSpec, Filter } from '../api/types'
import { num } from '../lib/format'
import { Check, ChevronRight } from './Icons'

interface Props {
  fields: FieldSpec[]
  filters: Filter[]
  onChange: (filters: Filter[]) => void
  open: boolean
}

const GROUP_ORDER = ['Disease', 'Demographics', 'Treatment', 'Procedures', 'Available material', 'Outcome']

export function FilterRail({ fields, filters, onChange, open }: Props) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({
    primary_diagnosis: true, idh_status: true,
  })
  const [search, setSearch] = useState('')

  const grouped = useMemo(() => {
    const term = search.trim().toLowerCase()
    const matched = term
      ? fields.filter(
          (f) =>
            f.label.toLowerCase().includes(term) ||
            f.values?.some((v) => v.value.toLowerCase().includes(term))
        )
      : fields
    const map = new Map<string, FieldSpec[]>()
    for (const field of matched) {
      if (!map.has(field.group)) map.set(field.group, [])
      map.get(field.group)!.push(field)
    }
    return [...map.entries()].sort(
      (a, b) => idx(GROUP_ORDER, a[0]) - idx(GROUP_ORDER, b[0])
    )
  }, [fields, search])

  const activeFor = (key: string) => filters.find((f) => f.field === key)

  const setFilter = (key: string, next: Filter | null) => {
    const rest = filters.filter((f) => f.field !== key)
    onChange(next ? [...rest, next] : rest)
  }

  const toggleValue = (field: FieldSpec, value: string) => {
    const current = activeFor(field.key)
    const selected = Array.isArray(current?.value) ? (current!.value as string[]) : []
    const next = selected.includes(value)
      ? selected.filter((v) => v !== value)
      : [...selected, value]
    setFilter(field.key, next.length ? { field: field.key, op: 'in', value: next } : null)
  }

  return (
    <aside className="rail" data-open={open} aria-label="Filters">
      <div className="rail-head">
        <input
          className="input"
          style={{ fontSize: 13, padding: '6px 10px' }}
          placeholder="Search filters"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search filters"
        />
      </div>

      {grouped.length === 0 && (
        <p className="muted" style={{ padding: 16, fontSize: 13 }}>
          No filter matches “{search}”.
        </p>
      )}

      {grouped.map(([group, groupFields]) => (
        <div className="facet-group" key={group}>
          <div className="facet-group-title">
            <span className="eyebrow">{group}</span>
          </div>

          <div className="facet">
            {groupFields.map((field) => {
              const active = activeFor(field.key)
              const isOpen = expanded[field.key] ?? Boolean(search)
              const selectedCount = Array.isArray(active?.value)
                ? (active!.value as string[]).length
                : active ? 1 : 0

              if (field.kind === 'boolean') {
                const on = active?.value === true
                return (
                  <label
                    key={field.key}
                    className={`facet-value${on ? ' on' : ''}`}
                    style={{ padding: '7px 8px' }}
                  >
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() =>
                        setFilter(field.key, on ? null : { field: field.key, op: 'eq', value: true })
                      }
                    />
                    <span className="tick"><Check /></span>
                    <span className="facet-label" title={field.description || field.label}>
                      {field.label}
                    </span>
                  </label>
                )
              }

              return (
                <div key={field.key}>
                  <button
                    className="facet-toggle"
                    aria-expanded={isOpen}
                    onClick={() => setExpanded((e) => ({ ...e, [field.key]: !isOpen }))}
                  >
                    <span className="facet-chevron" data-open={isOpen}><ChevronRight /></span>
                    <span className="facet-label">{field.label}</span>
                    {selectedCount > 0 && (
                      <span className="pill on" style={{ fontSize: 10, padding: '0 6px' }}>
                        {selectedCount}
                      </span>
                    )}
                  </button>

                  {isOpen && field.kind === 'categorical' && (
                    <div className="facet-values">
                      {(field.values ?? []).slice(0, 14).map((option) => {
                        const on =
                          Array.isArray(active?.value) &&
                          (active!.value as string[]).includes(option.value)
                        return (
                          <label
                            key={option.value}
                            className={`facet-value${on ? ' on' : ''}`}
                          >
                            <input
                              type="checkbox"
                              checked={on}
                              onChange={() => toggleValue(field, option.value)}
                            />
                            <span className="tick"><Check /></span>
                            <span className="facet-label" title={option.value}>
                              {option.value}
                            </span>
                            <span className="count">{num(option.count)}</span>
                          </label>
                        )
                      })}
                      {(field.values?.length ?? 0) === 0 && (
                        <p className="dim" style={{ fontSize: 12, padding: '4px 8px' }}>
                          No values recorded.
                        </p>
                      )}
                    </div>
                  )}

                  {isOpen && field.kind === 'number' && (
                    <NumberRange
                      field={field}
                      value={Array.isArray(active?.value) ? (active!.value as number[]) : null}
                      onChange={(range) =>
                        setFilter(
                          field.key,
                          range ? { field: field.key, op: 'between', value: range } : null
                        )
                      }
                    />
                  )}
                </div>
              )
            })}
          </div>
        </div>
      ))}
    </aside>
  )
}

function NumberRange({
  field, value, onChange,
}: {
  field: FieldSpec
  value: number[] | null
  onChange: (range: [number, number] | null) => void
}) {
  const lo = field.min ?? 0
  const hi = field.max ?? 100
  const [low, setLow] = useState(String(value?.[0] ?? lo))
  const [high, setHigh] = useState(String(value?.[1] ?? hi))

  const apply = (nextLow: string, nextHigh: string) => {
    const a = Number(nextLow)
    const b = Number(nextHigh)
    if (Number.isNaN(a) || Number.isNaN(b)) return
    if (a <= lo && b >= hi) onChange(null)
    else onChange([Math.min(a, b), Math.max(a, b)])
  }

  return (
    <div className="range-row">
      <input
        className="range-input" value={low} inputMode="numeric"
        aria-label={`${field.label} minimum`}
        onChange={(e) => { setLow(e.target.value); apply(e.target.value, high) }}
      />
      <span className="dim">to</span>
      <input
        className="range-input" value={high} inputMode="numeric"
        aria-label={`${field.label} maximum`}
        onChange={(e) => { setHigh(e.target.value); apply(low, e.target.value) }}
      />
      {field.unit && <span className="count">{field.unit}</span>}
    </div>
  )
}

const idx = (order: string[], key: string) => {
  const i = order.indexOf(key)
  return i === -1 ? order.length : i
}
