export type FieldKind = 'categorical' | 'number' | 'boolean'
export type Op =
  | 'in' | 'not_in' | 'eq' | 'ne' | 'gt' | 'gte' | 'lt' | 'lte'
  | 'between' | 'is_null' | 'not_null' | 'contains'

export interface Filter { field: string; op: Op; value: unknown }
export interface CohortQuery { filters: Filter[]; logic: 'AND' | 'OR' }

export interface FieldValue { value: string; count: number }

export interface FieldSpec {
  key: string
  label: string
  kind: FieldKind
  group: string
  scope: 'subject' | 'specimen' | 'treatment' | 'radiation'
  unit: string | null
  description: string
  values?: FieldValue[]
  min?: number | null
  max?: number | null
}

export interface FieldCatalog {
  fields: FieldSpec[]
  operators: string[]
  disclosure_control: { min_cell_size: number; enabled: boolean }
}

export interface Subject {
  subject_id: string
  site: string | null
  index_year: number | null
  survival_days: number | null
  survival_event: number
  /** Everything project-specific, keyed by the names in project.yml. */
  attrs: Record<string, unknown>
}

export interface EventDetail {
  event_id: string
  kind: string
  seq: number
  start_day: number | null
  end_day: number | null
  attrs: Record<string, unknown>
}

export interface SubjectDetail extends Subject {
  events: EventDetail[]
}

export interface SubjectPage {
  total: number; limit: number; offset: number; subjects: Subject[]
}

export interface Bucket {
  value: string
  count: number | null
  suppressed: boolean
  rollup_of?: number
}

export interface Aggregate {
  field: string; label: string; kind: FieldKind
  buckets: Bucket[]
  suppressed_buckets: number
  min_cell_size: number | null
}

export interface HistogramBin { start: number; end: number; count: number }
export interface Histogram {
  field: string; label: string; unit: string | null
  n: number; median: number; mean: number; min: number; max: number
  bins: HistogramBin[]
}

export interface KMPoint {
  time: number; survival: number; at_risk: number
  events?: number; lower: number; upper: number
}

export interface KMCurve {
  label: string; points: KMPoint[]
  n: number; events: number
  median: number | null; median_months: number | null
}

export interface SurvivalResult {
  stratified_by: string | null
  stratified_label?: string
  curves: KMCurve[]
  logrank?: { statistic: number | null; df: number | null; p_value: number | null }
}

export interface LaneEvent {
  start: number
  end: number | null
  attrs: Record<string, unknown>
}

export interface Lane {
  subject_id: string
  site: string | null
  survival_days: number | null
  survival_event: number
  attrs: Record<string, unknown>
  /** Events grouped by instrument kind, as declared in project.yml. */
  events: Record<string, LaneEvent[]>
}

export interface User {
  id: number; email: string; name: string; institution: string
  role: string; status: string; created_at?: string
}

export interface ApiKey {
  id: number; name: string; prefix: string
  created_at?: string; last_used_at?: string | null; revoked_at?: string | null
}
export interface ApiKeyCreated extends ApiKey { key: string }

export interface SavedCohort {
  id: number; name: string; description: string
  subject_count: number; created_at?: string
  query?: CohortQuery | null
}

export interface InstrumentView {
  title: string
  render: 'point' | 'span'
  color: 'ink' | 'accent' | 'series'
  color_by: string | null
}

/** What the client should render where — served from the project mapping. */
export interface Views {
  project: string
  short_name: string
  views: {
    overview: string[]
    stratify_by: string[]
    histogram: string
    table: string[]
  }
  instruments: Record<string, InstrumentView>
}

export interface Summary {
  project: string
  data_as_of: string | null
  subjects: number
  events: Record<string, number>
  index_year_range: [number | null, number | null]
}
