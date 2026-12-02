export const num = (n: number | null | undefined) =>
  n == null ? '—' : n.toLocaleString('en-US')

export const decimal = (n: number | null | undefined, places = 1) =>
  n == null ? '—' : n.toFixed(places)

/** Days from diagnosis, rendered the way a clinician reads a course. */
export function days(d: number | null | undefined): string {
  if (d == null) return '—'
  if (Math.abs(d) < 60) return `${d} d`
  const months = d / 30.44
  if (Math.abs(months) < 24) return `${months.toFixed(1)} mo`
  return `${(d / 365.25).toFixed(1)} y`
}

export function pValue(p: number | null | undefined): string {
  if (p == null || Number.isNaN(p)) return '—'
  if (p < 0.0001) return 'p < 0.0001'
  return `p = ${p < 0.001 ? p.toExponential(1) : p.toFixed(4)}`
}

export const pct = (part: number, whole: number) =>
  whole === 0 ? '0%' : `${((part / whole) * 100).toFixed(0)}%`

/** Chart series colors, read from the stylesheet so themes stay in one place. */
export const SERIES = ['--s1', '--s2', '--s3', '--s4', '--s5', '--s6', '--s7', '--s8']
export const seriesColor = (index: number) => `var(${SERIES[index % SERIES.length]})`
