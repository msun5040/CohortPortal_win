import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ApiKey, User } from '../api/types'

export function Account({ user }: { user: User }) {
  const [keys, setKeys] = useState<ApiKey[] | null>(null)
  const [fresh, setFresh] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  const load = () => { api.listKeys().then(setKeys).catch((e) => setError(e.message)) }
  useEffect(load, [])

  const create = async () => {
    setError(null)
    try {
      const created = await api.createKey(name.trim() || 'default')
      setFresh(created.key)
      setName('')
      load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not create a key.')
    }
  }

  const revoke = async (id: number) => {
    try { await api.revokeKey(id); load() }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not revoke that key.') }
  }

  const copy = async () => {
    if (!fresh) return
    try { await navigator.clipboard.writeText(fresh); setCopied(true); setTimeout(() => setCopied(false), 1800) }
    catch { setCopied(false) }
  }

  const active = keys?.filter((k) => !k.revoked_at) ?? []

  return (
    <main className="canvas">
      <div className="canvas-inner" style={{ maxWidth: 780 }}>
        <div className="eyebrow">Account</div>
        <h1 className="display" style={{ fontSize: 38, margin: '2px 0 22px' }}>{user.name}</h1>

        <section className="card" style={{ marginBottom: 18 }}>
          <dl className="kv">
            <div className="kv-item"><dt>Email</dt><dd>{user.email}</dd></div>
            <div className="kv-item"><dt>Institution</dt><dd>{user.institution}</dd></div>
            <div className="kv-item"><dt>Role</dt><dd>{user.role}</dd></div>
            <div className="kv-item"><dt>Status</dt><dd><span className="pill on">{user.status}</span></dd></div>
          </dl>
        </section>

        <section className="card">
          <div className="card-head">
            <div>
              <span className="card-title">API keys</span>
              <div className="dim" style={{ fontSize: 12 }}>
                Send as <code className="mono">Authorization: Bearer …</code>. Every request is
                logged against the key that made it.
              </div>
            </div>
          </div>

          {fresh && (
            <div
              className="card"
              style={{ background: 'var(--hema-wash)', borderColor: 'var(--hema-edge)', marginBottom: 16 }}
            >
              <p style={{ margin: '0 0 8px', fontSize: 13, fontWeight: 600 }}>
                Copy this key now — it is not shown again.
              </p>
              <pre className="code" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{fresh}</pre>
              <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                <button className="btn btn-sm btn-primary" onClick={copy}>
                  {copied ? 'Copied' : 'Copy key'}
                </button>
                <button className="btn btn-sm" onClick={() => setFresh(null)}>Done</button>
              </div>
            </div>
          )}

          <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
            <input
              className="input"
              placeholder="Name this key (e.g. laptop, cluster)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') create() }}
            />
            <button className="btn btn-primary" onClick={create}>Create key</button>
          </div>

          {error && <p style={{ color: 'var(--critical)', fontSize: 13 }}>{error}</p>}
          {!keys && <div className="skeleton" style={{ height: 60 }} />}

          {keys && active.length === 0 && (
            <p className="muted" style={{ fontSize: 13 }}>
              No active keys. Create one to query the portal from a script.
            </p>
          )}

          {active.map((key) => (
            <div
              key={key.id}
              style={{
                display: 'flex', alignItems: 'center', gap: 12,
                padding: '10px 0', borderTop: '1px solid var(--line)',
              }}
            >
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13.5 }}>{key.name}</div>
                <div className="count">
                  {key.prefix}…
                  {key.last_used_at
                    ? ` · last used ${new Date(key.last_used_at).toLocaleDateString()}`
                    : ' · never used'}
                </div>
              </div>
              <button className="btn btn-sm btn-ghost btn-danger" onClick={() => revoke(key.id)}>
                Revoke
              </button>
            </div>
          ))}
        </section>
      </div>
    </main>
  )
}
