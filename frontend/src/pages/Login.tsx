import { useState } from 'react'
import { api } from '../api/client'
import type { User } from '../api/types'

interface Props { onSignedIn: (user: User) => void }

type Mode = 'signin' | 'request'

export function Login({ onSignedIn }: Props) {
  const [mode, setMode] = useState<Mode>('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [institution, setInstitution] = useState('')
  const [purpose, setPurpose] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setNotice(null)

    if (mode === 'request') {
      if (!name.trim() || !institution.trim()) {
        setError('Name and institution are both required — they go to whoever reviews the request.')
        return
      }
      if (password.length < 12) {
        setError('Use at least 12 characters.')
        return
      }
    }

    setBusy(true)
    try {
      if (mode === 'signin') {
        onSignedIn(await api.login(email, password))
      } else {
        const user = await api.register({
          email, name: name.trim(), institution: institution.trim(), purpose, password,
        })
        if (user.status === 'approved') onSignedIn(await api.login(email, password))
        else {
          setNotice('Request sent. You will be able to sign in once it is approved.')
          setMode('signin')
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <aside className="auth-aside">
        <div>
          <div className="brand" style={{ marginBottom: 40 }}>
            <span className="brand-mark" />
            <span className="brand-name" style={{ color: '#fff' }}>10-417 Portal</span>
          </div>
        </div>

        <div className="auth-stat">
        </div>
      </aside>

      <main className="auth-main">
        <div className="auth-card">
          <h2 className="display" style={{ fontSize: 30, margin: '0 0 6px' }}>
            {mode === 'signin' ? 'Sign in' : 'Request access'}
          </h2>
          <p className="muted" style={{ marginTop: 0, fontSize: 13.5 }}>
            {mode === 'signin'
              ? 'Portal accounts are issued to named researchers.'
              : 'Tell us who you are and what you plan to study. A curator reviews every request.'}
          </p>

          {notice && (
            <div
              className="card"
              style={{ borderColor: 'var(--hema)', background: 'var(--hema-wash)', marginBottom: 16, fontSize: 13 }}
            >
              {notice}
            </div>
          )}

          <form onSubmit={submit}>
            {mode === 'request' && (
              <>
                <div className="field">
                  <label htmlFor="name">Full name</label>
                  <input id="name" className="input" value={name}
                    onChange={(e) => setName(e.target.value)} autoComplete="name" />
                </div>
                <div className="field">
                  <label htmlFor="institution">Institution</label>
                  <input id="institution" className="input" value={institution}
                    onChange={(e) => setInstitution(e.target.value)} autoComplete="organization" />
                </div>
              </>
            )}

            <div className="field">
              <label htmlFor="email">Email</label>
              <input id="email" type="email" required className="input" value={email}
                onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
            </div>

            <div className="field">
              <label htmlFor="password">Password</label>
              <input id="password" type="password" required className="input" value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} />
              {mode === 'request' && (
                <p className="dim" style={{ fontSize: 11.5, marginTop: 5, marginBottom: 0 }}>
                  At least 12 characters.
                </p>
              )}
            </div>

            {mode === 'request' && (
              <div className="field">
                <label htmlFor="purpose">What do you plan to study?</label>
                <textarea id="purpose" className="input" rows={3} value={purpose}
                  onChange={(e) => setPurpose(e.target.value)}
                  placeholder="A sentence or two is enough." />
              </div>
            )}

            {error && <div className="field-error" style={{ marginBottom: 12 }}>{error}</div>}

            <button className="btn btn-primary" type="submit" disabled={busy} style={{ width: '100%', justifyContent: 'center' }}>
              {busy && <span className="spinner" />}
              {mode === 'signin' ? 'Sign in' : 'Send request'}
            </button>
          </form>

          <p className="muted" style={{ fontSize: 13, marginTop: 18, textAlign: 'center' }}>
            {mode === 'signin' ? "Don't have an account? " : 'Already approved? '}
            <button
              className="btn btn-ghost btn-sm"
              style={{ color: 'var(--hema)' }}
              onClick={() => { setMode(mode === 'signin' ? 'request' : 'signin'); setError(null) }}
            >
              {mode === 'signin' ? 'Request access' : 'Sign in'}
            </button>
          </p>
        </div>
      </main>
    </div>
  )
}
