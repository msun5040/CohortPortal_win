import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Filter, SavedCohort } from '../api/types'
import { num } from '../lib/format'

interface Props {
  reloadKey: number
  onOpen: (filters: Filter[]) => void
}

export function Cohorts({ reloadKey, onOpen }: Props) {
  const [cohorts, setCohorts] = useState<SavedCohort[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    api.listCohorts().then(setCohorts).catch((e) => setError(e.message))
  }
  useEffect(load, [reloadKey])

  const open = async (id: number) => {
    try {
      const cohort = await api.getCohort(id)
      onOpen(cohort.query?.filters ?? [])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not open that cohort.')
    }
  }

  const remove = async (id: number) => {
    try { await api.deleteCohort(id); load() }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not delete that cohort.') }
  }

  return (
    <main className="canvas">
      <div className="canvas-inner" style={{ maxWidth: 860 }}>
        <div className="eyebrow">Saved</div>
        <h1 className="display" style={{ fontSize: 38, margin: '2px 0 6px' }}>Your cohorts</h1>
        <p className="muted" style={{ marginTop: 0, maxWidth: '58ch' }}>
          A cohort stores its filters, not a frozen list of subjects. Opening one
          re-runs the query, so counts move as the bank grows.
        </p>

        {error && <p style={{ color: 'var(--critical)' }}>{error}</p>}
        {!cohorts && <div className="skeleton" style={{ height: 140, marginTop: 20 }} />}

        {cohorts?.length === 0 && (
          <div className="empty">
            <h3>No saved cohorts yet</h3>
            <p>Build a set of filters under Explore, then choose Save cohort.</p>
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 22 }}>
          {cohorts?.map((cohort) => (
            <article className="card" key={cohort.id} style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <h3 style={{ margin: 0, fontSize: 15 }}>{cohort.name}</h3>
                {cohort.description && (
                  <p className="muted" style={{ margin: '3px 0 0', fontSize: 13 }}>{cohort.description}</p>
                )}
                <p className="count" style={{ marginTop: 6, marginBottom: 0 }}>
                  {num(cohort.subject_count)} subjects when saved
                  {cohort.created_at && ` · ${new Date(cohort.created_at).toLocaleDateString()}`}
                </p>
              </div>
              <button className="btn" onClick={() => open(cohort.id)}>Open</button>
              <button className="btn btn-ghost btn-danger" onClick={() => remove(cohort.id)}>Delete</button>
            </article>
          ))}
        </div>
      </div>
    </main>
  )
}
