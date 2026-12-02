import { useEffect, useState } from 'react'
import type { User } from '../api/types'
import { num } from '../lib/format'

interface LoadRun {
  id: number
  source: string
  trigger: string
  status: 'queued' | 'running' | 'success' | 'failed'
  requested_by: string | null
  requested_at: string
  finished_at: string | null
  subjects_loaded: number | null
  subjects_removed: number | null
  message: string
}

interface LogRow {
  id: number; user: string | null; endpoint: string
  query: string; result_count: number; via_api_key: boolean; created_at: string
}

async function adminGet<T>(path: string): Promise<T> {
  const response = await fetch(`/api/v1/admin${path}`, { credentials: 'include' })
  if (!response.ok) throw new Error(`Request failed (${response.status})`)
  return response.json()
}
async function adminPost<T>(path: string): Promise<T> {
  const response = await fetch(`/api/v1/admin${path}`, { method: 'POST', credentials: 'include' })
  if (!response.ok) throw new Error(`Request failed (${response.status})`)
  return response.json()
}

export function Admin() {
  const [users, setUsers] = useState<User[] | null>(null)
  const [log, setLog] = useState<LogRow[] | null>(null)
  const [audit, setAudit] = useState<{ clean: boolean; findings: string[] } | null>(null)
  const [runs, setRuns] = useState<LoadRun[]>([])
  const [asOf, setAsOf] = useState<string | null>(null)
  const [reloading, setReloading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    adminGet<User[]>('/users').then(setUsers).catch((e) => setError(e.message))
    adminGet<LogRow[]>('/query-log?limit=60').then(setLog).catch(() => setLog([]))
    adminGet<{ clean: boolean; findings: string[] }>('/audit').then(setAudit).catch(() => setAudit(null))
    adminGet<{ runs: LoadRun[]; data_as_of: string | null }>('/reload')
      .then((r) => { setRuns(r.runs); setAsOf(r.data_as_of) })
      .catch(() => setRuns([]))
  }
  useEffect(load, [])

  // While a load is queued or running, keep the panel live.
  const busy = runs.some((r) => r.status === 'queued' || r.status === 'running')
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(load, 4000)
    return () => clearInterval(timer)
  }, [busy])

  const requestReload = async () => {
    setReloading(true)
    setError(null)
    try {
      const response = await fetch('/api/v1/admin/reload', {
        method: 'POST', credentials: 'include',
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail ?? `Request failed (${response.status})`)
      }
      load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not queue a reload.')
    } finally {
      setReloading(false)
    }
  }

  const act = async (id: number, action: 'approve' | 'suspend') => {
    try { await adminPost(`/users/${id}/${action}`); load() }
    catch (e) { setError(e instanceof Error ? e.message : 'Action failed.') }
  }

  const pending = users?.filter((u) => u.status === 'pending') ?? []

  return (
    <main className="canvas">
      <div className="canvas-inner" style={{ maxWidth: 940 }}>
        <div className="eyebrow">Administration</div>
        <h1 className="display" style={{ fontSize: 38, margin: '2px 0 22px' }}>Access & audit</h1>

        {error && <p style={{ color: 'var(--critical)' }}>{error}</p>}

        <section className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <div>
              <span className="card-title">Data refresh</span>
              <div className="dim" style={{ fontSize: 12 }}>
                {asOf
                  ? <>Portal data as of <span className="mono">{new Date(asOf).toLocaleString()}</span></>
                  : 'No data loaded yet.'}
              </div>
            </div>
            <button className="btn btn-primary btn-sm" onClick={requestReload}
              disabled={reloading || busy}>
              {(reloading || busy) && <span className="spinner" />}
              {busy ? 'Refresh in progress' : 'Refresh from REDCap'}
            </button>
          </div>

          <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
            Queues a request. The portal holds no REDCap credentials — the loader
            picks this up and runs it, then the audit decides whether the result is
            safe to serve.
          </p>

          {runs.length === 0 && (
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>No runs recorded yet.</p>
          )}
          {runs.slice(0, 8).map((r) => (
            <div key={r.id} style={{
              display: 'flex', gap: 12, alignItems: 'baseline',
              padding: '8px 0', borderTop: '1px solid var(--line)', fontSize: 12.5,
            }}>
              <span className="mono" style={{ color: 'var(--ink-3)', flex: '0 0 132px' }}>
                {new Date(r.requested_at).toLocaleString(undefined, {
                  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
                })}
              </span>
              <span className="pill" style={{
                color: r.status === 'success' ? 'var(--good)'
                  : r.status === 'failed' ? 'var(--critical)' : 'var(--ink-2)',
                borderColor: r.status === 'success' ? 'var(--good)'
                  : r.status === 'failed' ? 'var(--critical)' : 'var(--line-strong)',
              }}>{r.status}</span>
              <span style={{ flex: '0 0 80px' }} className="dim">{r.trigger}</span>
              <span style={{ flex: 1, minWidth: 0 }}>
                {r.subjects_loaded != null
                  ? <>{num(r.subjects_loaded)} subjects{r.subjects_removed
                      ? `, ${num(r.subjects_removed)} removed` : ''}</>
                  : <span className="dim">{r.requested_by ?? 'scheduled'}</span>}
              </span>
              {r.status === 'failed' && (
                <details style={{ flex: '0 0 auto' }}>
                  <summary style={{ cursor: 'pointer', color: 'var(--critical)' }}>why</summary>
                  <pre className="code" style={{
                    position: 'absolute', right: 40, maxWidth: 560,
                    whiteSpace: 'pre-wrap', marginTop: 6, zIndex: 5,
                  }}>{r.message}</pre>
                </details>
              )}
            </div>
          ))}
        </section>

        {audit && (
          <section
            className="card"
            style={{
              marginBottom: 18,
              borderColor: audit.clean ? 'var(--line)' : 'var(--critical)',
            }}
          >
            <div className="card-head">
              <span className="card-title">Identifier scan</span>
              <span className="pill" style={{
                color: audit.clean ? 'var(--good)' : 'var(--critical)',
                borderColor: audit.clean ? 'var(--good)' : 'var(--critical)',
              }}>
                {audit.clean ? 'clean' : `${audit.findings.length} findings`}
              </span>
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              {audit.clean
                ? 'No names, record numbers, accessions, or calendar dates found in the research tables.'
                : 'Possible identifiers are present. The portal should not be exposed until the transform is fixed and the data reloaded.'}
            </p>
            {!audit.clean && (
              <ul style={{ fontSize: 12.5, color: 'var(--critical)', marginBottom: 0 }}>
                {audit.findings.slice(0, 10).map((f, i) => <li key={i}>{f}</li>)}
              </ul>
            )}
          </section>
        )}

        <section className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <span className="card-title">Access requests</span>
            <span className="count">{pending.length} waiting</span>
          </div>
          {pending.length === 0 && (
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>Nothing waiting for review.</p>
          )}
          {pending.map((u) => (
            <div key={u.id} style={{
              display: 'flex', gap: 12, alignItems: 'center',
              padding: '10px 0', borderTop: '1px solid var(--line)',
            }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13.5 }}>{u.name} <span className="dim">· {u.institution}</span></div>
                <div className="count">{u.email}</div>
              </div>
              <button className="btn btn-sm btn-primary" onClick={() => act(u.id, 'approve')}>Approve</button>
              <button className="btn btn-sm btn-ghost btn-danger" onClick={() => act(u.id, 'suspend')}>Decline</button>
            </div>
          ))}
        </section>

        <section className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <span className="card-title">Accounts</span>
            <span className="count">{users?.length ?? 0}</span>
          </div>
          <div className="table-wrap" style={{ border: 'none' }}>
            <table className="data">
              <thead>
                <tr><th>Name</th><th>Institution</th><th>Role</th><th>Status</th><th /></tr>
              </thead>
              <tbody>
                {users?.map((u) => (
                  <tr key={u.id} style={{ cursor: 'default' }}>
                    <td>{u.name}<div className="count">{u.email}</div></td>
                    <td>{u.institution}</td>
                    <td>{u.role}</td>
                    <td><span className={`pill${u.status === 'approved' ? ' on' : ''}`}>{u.status}</span></td>
                    <td>
                      {u.status === 'approved' && u.role !== 'admin' && (
                        <button className="btn btn-sm btn-ghost btn-danger" onClick={() => act(u.id, 'suspend')}>
                          Suspend
                        </button>
                      )}
                      {u.status === 'suspended' && (
                        <button className="btn btn-sm btn-ghost" onClick={() => act(u.id, 'approve')}>
                          Reinstate
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card">
          <div className="card-head">
            <span className="card-title">Recent queries</span>
            <span className="count">{log?.length ?? 0}</span>
          </div>
          {log?.length === 0 && <p className="muted" style={{ fontSize: 13, margin: 0 }}>No queries logged yet.</p>}
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            {log?.map((row) => (
              <div key={row.id} style={{
                display: 'flex', gap: 12, alignItems: 'baseline',
                padding: '7px 0', borderTop: '1px solid var(--line)', fontSize: 12.5,
              }}>
                <span className="mono" style={{ color: 'var(--ink-3)', flex: '0 0 132px' }}>
                  {new Date(row.created_at).toLocaleString(undefined, {
                    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
                  })}
                </span>
                <span style={{ flex: '0 0 180px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {row.user ?? 'unknown'}
                </span>
                <span className="mono" style={{ flex: 1 }}>{row.endpoint}</span>
                {row.via_api_key && <span className="pill" style={{ fontSize: 10 }}>API key</span>}
                <span className="mono" style={{ color: 'var(--ink-3)' }}>{num(row.result_count)}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </main>
  )
}
