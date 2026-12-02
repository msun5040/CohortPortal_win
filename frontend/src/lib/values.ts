import type { Subject } from '../api/types'

const CORE = new Set([
  'subject_id', 'site', 'index_year', 'survival_days', 'survival_event',
])

/**
 * Read a field off a subject without caring where it lives.
 *
 * The schema keeps a handful of columns that mean the same thing in any
 * registry; everything this particular study records sits in `attrs`. Callers
 * just ask for a key.
 */
export function value(subject: Subject, key: string): unknown {
  if (CORE.has(key)) return (subject as unknown as Record<string, unknown>)[key]
  return subject.attrs?.[key]
}

/** Same lookup, rendered for display. */
export function display(subject: Subject, key: string): string {
  const v = value(subject, key)
  if (v == null || v === '') return '—'
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  return String(v)
}
