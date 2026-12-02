import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from './api/client'
import type { FieldSpec, Filter, User, Views } from './api/types'
import { Menu, Moon, Sun } from './components/Icons'
import { Account } from './pages/Account'
import { Admin } from './pages/Admin'
import { Cohorts } from './pages/Cohorts'
import { Explore } from './pages/Explore'
import { Login } from './pages/Login'

type Route = 'explore' | 'cohorts' | 'account' | 'admin'

export function App() {
  const [user, setUser] = useState<User | null>(null)
  const [booting, setBooting] = useState(true)
  const [route, setRoute] = useState<Route>('explore')
  const [fields, setFields] = useState<FieldSpec[]>([])
  const [views, setViews] = useState<Views | null>(null)
  const [railOpen, setRailOpen] = useState(false)
  const [theme, setTheme] = useState<'light' | 'dark'>(
    () => (localStorage.getItem('cp-theme') as 'light' | 'dark') ?? 'light'
  )
  const [offline, setOffline] = useState(false)
  const [cohortKey, setCohortKey] = useState(0)
  const [pendingFilters, setPendingFilters] = useState<Filter[] | null>(null)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('cp-theme', theme)
  }, [theme])

  // Restore an existing session before deciding what to render.
  useEffect(() => {
    api.me()
      .then(setUser)
      .catch((e) => { if (e instanceof ApiError && e.status === 0) setOffline(true) })
      .finally(() => setBooting(false))
  }, [])

  useEffect(() => {
    if (!user) return
    // One round trip each: what is queryable, and what to render where.
    // Both come from the project mapping, so the client hardcodes no fields.
    Promise.all([api.fields(), api.views()])
      .then(([catalog, v]) => { setFields(catalog.fields); setViews(v) })
      .catch((e) => { if (e instanceof ApiError && e.status === 0) setOffline(true) })
  }, [user])

  // The API going away mid-session is the failure the user must not miss.
  useEffect(() => {
    if (!user) return
    const check = () =>
      fetch('/health')
        .then((r) => setOffline(!r.ok))
        .catch(() => setOffline(true))
    const timer = setInterval(check, 20000)
    return () => clearInterval(timer)
  }, [user])

  const openCohort = useCallback((filters: Filter[]) => {
    setPendingFilters(filters)
    setRoute('explore')
  }, [])

  const signOut = async () => {
    try { await api.logout() } finally { setUser(null); setRoute('explore') }
  }

  if (booting) {
    return (
      <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}>
        <span className="spinner" style={{ width: 22, height: 22 }} />
      </div>
    )
  }

  if (!user) return <Login onSignedIn={setUser} />

  const nav: { id: Route; label: string }[] = [
    { id: 'explore', label: 'Explore' },
    { id: 'cohorts', label: 'Cohorts' },
    { id: 'account', label: 'Account' },
    ...(user.role === 'admin' ? [{ id: 'admin' as Route, label: 'Admin' }] : []),
  ]

  return (
    <div className="app">
      {offline && (
        <div className="banner" role="alert">
          <span>The portal API is unreachable. Results on screen may be out of date.</span>
        </div>
      )}

      <header className="topbar">
        <button
          className="btn btn-ghost btn-sm rail-toggle"
          onClick={() => setRailOpen((v) => !v)}
          aria-label="Toggle filters"
          aria-expanded={railOpen}
        >
          <Menu />
        </button>

        <div className="brand">
          <span className="brand-mark" />
          <span className="brand-name">
            {views?.short_name ? `${views.short_name} Portal` : 'Portal'}
          </span>
        </div>

        <nav className="nav">
          {nav.map((item) => (
            <button
              key={item.id}
              className="nav-item"
              aria-current={route === item.id ? 'page' : undefined}
              onClick={() => { setRoute(item.id); setRailOpen(false) }}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="topbar-right">
          <a className="btn btn-ghost btn-sm" href="/docs" target="_blank" rel="noreferrer">
            API docs
          </a>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}
            aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
          >
            {theme === 'light' ? <Moon /> : <Sun />}
          </button>
          <button className="btn btn-sm" onClick={signOut}>Sign out</button>
        </div>
      </header>

      <div className="workspace">
        {route === 'explore' && (
          <Explore
            fields={fields}
            views={views}
            railOpen={railOpen}
            initialFilters={pendingFilters}
            onCohortSaved={() => setCohortKey((k) => k + 1)}
          />
        )}
        {route === 'cohorts' && <Cohorts reloadKey={cohortKey} onOpen={openCohort} />}
        {route === 'account' && <Account user={user} />}
        {route === 'admin' && <Admin />}
      </div>
    </div>
  )
}
