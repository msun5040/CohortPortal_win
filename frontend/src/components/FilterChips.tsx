import type { FieldSpec, Filter } from '../api/types'
import { Close } from './Icons'

interface Props {
  filters: Filter[]
  fields: FieldSpec[]
  onRemove: (field: string) => void
  onClear: () => void
}

export function FilterChips({ filters, fields, onRemove, onClear }: Props) {
  if (!filters.length) return null
  const label = (key: string) => fields.find((f) => f.key === key)?.label ?? key

  return (
    <div className="chips">
      {filters.map((filter) => (
        <span className="chip" key={filter.field}>
          <b>{label(filter.field)}</b>
          <span className="chip-value">{describe(filter)}</span>
          <button
            className="chip-x"
            onClick={() => onRemove(filter.field)}
            aria-label={`Remove the ${label(filter.field)} filter`}
          >
            <Close size={11} />
          </button>
        </span>
      ))}
      <button className="btn btn-ghost btn-sm" onClick={onClear}>Clear all</button>
    </div>
  )
}

function describe(filter: Filter): string {
  const { op, value } = filter
  if (op === 'between' && Array.isArray(value)) return `${value[0]}–${value[1]}`
  if (op === 'eq' && value === true) return 'yes'
  if (op === 'eq' && value === false) return 'no'
  if (Array.isArray(value)) {
    const list = value as string[]
    return list.length <= 2 ? list.join(', ') : `${list[0]} +${list.length - 1} more`
  }
  return String(value)
}
