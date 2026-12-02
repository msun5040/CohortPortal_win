import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, downloadCsv } from '../api/client'
import type {
  Aggregate, CohortQuery, FieldSpec, Filter, Histogram as HistogramData,
  Lane, Subject, Summary, SurvivalResult, Views,
} from '../api/types'
import { ApiRecipe } from '../components/ApiRecipe'
import { BarList } from '../components/charts/BarList'
import { Histogram } from '../components/charts/Histogram'
import { KaplanMeier } from '../components/charts/KaplanMeier'
import { Swimlane } from '../components/charts/Swimlane'
import { FilterChips } from '../components/FilterChips'
import { FilterRail } from '../components/FilterRail'
import { Code, Download, Save } from '../components/Icons'
import { SaveCohortModal } from '../components/SaveCohortModal'
import { SubjectDrawer } from '../components/SubjectDrawer'
import { SubjectTable } from '../components/SubjectTable'
import { num, pct } from '../lib/format'
import { useDebounced } from '../lib/useDebounced'

type Tab = 'overview' | 'subjects' | 'survival' | 'courses' | 'api'

const TABS: { id: Tab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'subjects', label: 'Subjects' },
  { id: 'survival', label: 'Survival' },
  { id: 'courses', label: 'Courses' },
  { id: 'api', label: 'Use the API' },
]

interface Props {
  fields: FieldSpec[]
  views: Views | null
  railOpen: boolean
  initialFilters?: Filter[] | null
  onCohortSaved: () => void
}

export function Explore({ fields, views, railOpen, initialFilters, onCohortSaved }: Props) {
  const [filters, setFilters] = useState<Filter[]>(initialFilters ?? [])
  const [tab, setTab] = useState<Tab>('overview')
  const [selected, setSelected] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (initialFilters) { setFilters(initialFilters); setTab('overview') }
  }, [initialFilters])

  const debouncedFilters = useDebounced(filters)
  const query: CohortQuery = useMemo(
    () => ({ filters: debouncedFilters, logic: 'AND' }),
    [debouncedFilters]
  )

  const [count, setCount] = useState<{ count: number; total: number } | null>(null)
  const [counting, setCounting] = useState(true)
  const [summary, setSummary] = useState<Summary | null>(null)

  useEffect(() => { api.summary().then(setSummary).catch(() => setSummary(null)) }, [])

  useEffect(() => {
    let live = true
    setCounting(true)
    api.count(query)
      .then((r) => { if (live) { setCount(r); setError(null) } })
      .catch((e) => { if (live) setError(e.message) })
      .finally(() => { if (live) setCounting(false) })
    return () => { live = false }
  }, [query])

  const removeFilter = (field: string) =>
    setFilters((current) => current.filter((f) => f.field !== field))

  const exportCsv = async () => {
    setExporting(true)
    try {
      await downloadCsv(query, `cohort-${new Date().toISOString().slice(0, 10)}.csv`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Export failed.')
    } finally {
      setExporting(false)
    }
  }

  const matched = count?.count ?? 0
  const total = count?.total ?? 0

  return (
    <>
      <FilterRail fields={fields} filters={filters} onChange={setFilters} open={railOpen} />

      <main className="canvas">
        <div className="canvas-inner">
          {error && (
            <div
              className="card"
              style={{ borderColor: 'var(--critical)', color: 'var(--critical)', marginBottom: 16 }}
            >
              {error}
            </div>
          )}

          <header className="hero">
            <div>
              <div className="eyebrow">Subjects in this cohort</div>
              <div className="hero-count" style={{ opacity: counting ? 0.45 : 1 }}>
                {count ? num(matched) : '—'}
              </div>
              <div className="hero-of">
                {count
                  ? filters.length === 0
                    ? 'the whole tissue bank'
                    : `${pct(matched, total)} of ${num(total)} banked subjects`
                  : 'counting…'}
              </div>
              <div className="hero-bar">
                <span style={{ width: total ? `${(matched / total) * 100}%` : '0%' }} />
              </div>
              {summary?.data_as_of && (
                <div className="dim" style={{ fontSize: 11.5, marginTop: 8 }}>
                  Data as of{' '}
                  <span className="mono">
                    {new Date(summary.data_as_of).toLocaleString(undefined, {
                      year: 'numeric', month: 'short', day: 'numeric',
                      hour: '2-digit', minute: '2-digit',
                    })}
                  </span>
                </div>
              )}
            </div>

            <div className="hero-actions">
              <button className="btn" onClick={() => setSaving(true)} disabled={!matched}>
                <Save /> Save cohort
              </button>
              <button className="btn" onClick={exportCsv} disabled={!matched || exporting}>
                {exporting ? <span className="spinner" /> : <Download />} Export CSV
              </button>
              <button className="btn btn-primary" onClick={() => setTab('api')}>
                <Code /> Use the API
              </button>
            </div>
          </header>

          <FilterChips
            filters={filters}
            fields={fields}
            onRemove={removeFilter}
            onClear={() => setFilters([])}
          />

          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                className="tab"
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>

          {matched === 0 && !counting && tab !== 'api' ? (
            <div className="empty">
              <h3>Nothing matches these filters</h3>
              <p>
                The combination you've built has no subjects in it. Remove a chip
                above to widen the cohort.
              </p>
            </div>
          ) : (
            <>
              {tab === 'overview' && <Overview query={query} total={matched} views={views} fields={fields} />}
              {tab === 'subjects' && <Subjects query={query} views={views} fields={fields} onSelect={setSelected} />}
              {tab === 'survival' && <Survival query={query} views={views} fields={fields} />}
              {tab === 'courses' && <Courses query={query} views={views} onSelect={setSelected} />}
              {tab === 'api' && <ApiRecipe query={query} count={matched} />}
            </>
          )}
        </div>
      </main>

      {selected && (
        <SubjectDrawer
          subjectId={selected}
          fields={fields}
          views={views}
          onClose={() => setSelected(null)}
        />
      )}
      {saving && (
        <SaveCohortModal
          query={query}
          count={matched}
          onClose={() => setSaving(false)}
          onSaved={onCohortSaved}
        />
      )}
    </>
  )
}

/* ---------------------------------------------------------------- overview */

function Overview({
  query, total, views, fields,
}: {
  query: CohortQuery; total: number; views: Views | null; fields: FieldSpec[]
}) {
  const [aggregates, setAggregates] = useState<Record<string, Aggregate>>({})
  const [numeric, setNumeric] = useState<HistogramData | null>(null)
  const [loading, setLoading] = useState(true)

  const wanted = views?.views.overview ?? []
  const histogramField = views?.views.histogram

  useEffect(() => {
    if (!views) return
    let live = true
    setLoading(true)
    Promise.all([
      ...wanted.map((g) => api.aggregate({ ...query, group_by: g, limit: 12 })),
      histogramField
        ? api.histogram({ ...query, field: histogramField, bins: 18 })
        : Promise.resolve(null),
    ])
      .then((results) => {
        if (!live) return
        const next: Record<string, Aggregate> = {}
        wanted.forEach((g, i) => { next[g] = results[i] as Aggregate })
        setAggregates(next)
        setNumeric(results[results.length - 1] as HistogramData | null)
      })
      .catch(() => { if (live) setAggregates({}) })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [query, views])

  if (loading) {
    return (
      <div className="grid grid-2">
        {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 220 }} />)}
      </div>
    )
  }

  const label = (key: string) => fields.find((f) => f.key === key)?.label ?? key
  // Rotate the accent across cards so adjacent charts stay distinguishable.
  const colors = ['var(--hema)', 'var(--s1)', 'var(--s3)', 'var(--eosin)', 'var(--s2)']

  return (
    <div className="grid grid-2">
      {wanted.map((key, i) => (
        <Card title={label(key)} key={key}>
          {aggregates[key] && (
            <BarList data={aggregates[key]} total={total} color={colors[i % colors.length]} max={7} />
          )}
        </Card>
      ))}
      {numeric && histogramField && (
        <Card title={label(histogramField)} hint={fields.find((f) => f.key === histogramField)?.unit ?? undefined}>
          <Histogram data={numeric} />
        </Card>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- subjects */

function Subjects({
  query, views, fields, onSelect,
}: {
  query: CohortQuery; views: Views | null; fields: FieldSpec[]; onSelect: (id: string) => void
}) {
  const [page, setPage] = useState<{ subjects: Subject[]; total: number } | null>(null)
  const [offset, setOffset] = useState(0)
  const [sort, setSort] = useState('subject_id')
  const [order, setOrder] = useState<'asc' | 'desc'>('asc')
  const [loading, setLoading] = useState(true)
  const limit = 25

  useEffect(() => { setOffset(0) }, [query])

  useEffect(() => {
    let live = true
    setLoading(true)
    api.subjects({ ...query, limit, offset, sort, order })
      .then((r) => { if (live) setPage(r) })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [query, offset, sort, order])

  const onSort = useCallback((field: string) => {
    setSort((current) => {
      if (current === field) { setOrder((o) => (o === 'asc' ? 'desc' : 'asc')); return current }
      setOrder('asc')
      return field
    })
    setOffset(0)
  }, [])

  if (loading && !page) return <div className="skeleton" style={{ height: 360 }} />

  return (
    <SubjectTable
      subjects={page?.subjects ?? []}
      fields={fields}
      columns={views?.views.table ?? ['subject_id']}
      total={page?.total ?? 0}
      offset={offset}
      limit={limit}
      sort={sort}
      order={order}
      loading={loading}
      onSort={onSort}
      onPage={setOffset}
      onSelect={onSelect}
    />
  )
}

/* ---------------------------------------------------------------- survival */

function Survival({
  query, views, fields,
}: {
  query: CohortQuery; views: Views | null; fields: FieldSpec[]
}) {
  const options = views?.views.stratify_by ?? []
  const [stratify, setStratify] = useState('')

  useEffect(() => {
    if (!stratify && options.length) setStratify(options[0])
  }, [options, stratify])
  const [data, setData] = useState<SurvivalResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    setLoading(true)
    setError(null)
    api.survival({ ...query, stratify_by: stratify || null })
      .then((r) => { if (live) setData(r) })
      .catch((e) => { if (live) setError(e.message) })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [query, stratify])

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">Overall survival</div>
          <div className="dim" style={{ fontSize: 12 }}>
            Kaplan–Meier from diagnosis. Subjects still in follow-up are censored.
          </div>
        </div>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
          <span className="muted">Split by</span>
          <select
            className="input"
            style={{ width: 'auto', padding: '5px 9px', fontSize: 12.5 }}
            value={stratify}
            onChange={(e) => setStratify(e.target.value)}
          >
            <option value="">No split</option>
            {options.map((key) => (
              <option key={key} value={key}>
                {fields.find((f) => f.key === key)?.label ?? key}
              </option>
            ))}
          </select>
        </label>
      </div>

      {loading && <div className="skeleton" style={{ height: 300 }} />}
      {error && <p style={{ color: 'var(--critical)', fontSize: 13 }}>{error}</p>}
      {!loading && !error && data && <KaplanMeier data={data} />}
    </div>
  )
}

/* ----------------------------------------------------------------- courses */

function Courses({
  query, views, onSelect,
}: {
  query: CohortQuery; views: Views | null; onSelect: (id: string) => void
}) {
  const [lanes, setLanes] = useState<Lane[]>([])
  const [limit, setLimit] = useState(40)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let live = true
    setLoading(true)
    api.timeline({ ...query, limit })
      .then((r) => { if (live) setLanes(r.lanes) })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [query, limit])

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">Treatment courses</div>
          <div className="dim" style={{ fontSize: 12 }}>
            Each row is one subject, aligned at their own day of diagnosis.
          </div>
        </div>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
          <span className="muted">Show</span>
          <select
            className="input"
            style={{ width: 'auto', padding: '5px 9px', fontSize: 12.5 }}
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
          >
            {[25, 40, 80, 150].map((n) => <option key={n} value={n}>{n} subjects</option>)}
          </select>
        </label>
      </div>

      {loading
        ? <div className="skeleton" style={{ height: 380 }} />
        : <Swimlane lanes={lanes} instruments={views?.instruments ?? {}} onSelect={onSelect} />}
    </div>
  )
}

/* -------------------------------------------------------------------- card */

function Card({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="card">
      <div className="card-head">
        <span className="card-title">{title}</span>
        {hint && <span className="count">{hint}</span>}
      </div>
      {children}
    </section>
  )
}
