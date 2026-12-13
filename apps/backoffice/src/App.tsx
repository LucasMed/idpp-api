import { useEffect, useState, type FormEvent } from 'react'
import {
  apiGet,
  apiPost,
  ApiError,
  errorMessage,
  setCsrfToken,
  setUnauthorizedHandler,
} from './api'
import type { AuthenticatedUser, DocumentSummary } from './types'
import CaseDetail from './pages/CaseDetail'
import Dashboard from './pages/Dashboard'
import ProcessingRunPage from './pages/ProcessingRunPage'
import ReviewQueue from './pages/ReviewQueue'
import UploadPage from './pages/UploadPage'
import UsersPage from './pages/UsersPage'
import RolesPage from './pages/RolesPage'
import AuditLogPage from './pages/AuditLogPage'
import { hasPermission, Permission } from './utils'
import './App.css'

type Route =
  | 'dashboard'
  | 'queue'
  | 'documents'
  | 'upload'
  | 'users'
  | 'roles'
  | 'audit'
  | `case/${string}`
  | `run/${string}`

function routeFromHash(): Route {
  const path = window.location.hash.replace(/^#\/?/, '')
  if (path.startsWith('case/')) return path as Route
  if (path.startsWith('run/')) return path as Route
  if (['dashboard', 'queue', 'documents', 'upload', 'users', 'roles', 'audit'].includes(path)) {
    return path as Route
  }
  return 'dashboard'
}

function navigate(route: Route): void {
  window.location.hash = `/${route}`
}

function App() {
  const [user, setUser] = useState<AuthenticatedUser | null>(null)
  const [route, setRoute] = useState<Route>(routeFromHash)
  const [authLoading, setAuthLoading] = useState(true)
  const [authError, setAuthError] = useState('')
  const [authNotice, setAuthNotice] = useState('')

  useEffect(() => {
    function syncRoute() {
      setRoute(routeFromHash())
    }
    window.addEventListener('hashchange', syncRoute)
    return () => window.removeEventListener('hashchange', syncRoute)
  }, [])

  useEffect(() => {
    let active = true
    async function restoreSession() {
      try {
        const currentUser = await apiGet<AuthenticatedUser>('/auth/me')
        const csrf = await apiGet<{ csrf_token: string }>('/auth/csrf')
        if (active) {
          setCsrfToken(csrf.csrf_token)
          setUser(currentUser)
        }
      } catch (loadError) {
        if (active) {
          setCsrfToken(null)
          if (!(loadError instanceof ApiError) || loadError.status !== 401) {
            setAuthError(errorMessage(loadError))
          }
        }
      } finally {
        if (active) setAuthLoading(false)
      }
    }
    void restoreSession()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(
      user
        ? () => {
            setCsrfToken(null)
            setAuthError('Your session has expired. Sign in again to continue.')
            setUser(null)
          }
        : null,
    )
    return () => setUnauthorizedHandler(null)
  }, [user])

  useEffect(() => {
    if (!user) return
    const allowed =
      route === 'dashboard' ||
      (route === 'queue' && hasPermission(user, Permission.reviewCasesRead)) ||
      (route === 'documents' && hasPermission(user, Permission.documentsReadAll)) ||
      (route === 'upload' && hasPermission(user, Permission.documentsUpload)) ||
      (route === 'users' && hasPermission(user, Permission.usersRead)) ||
      (route === 'roles' && hasPermission(user, Permission.rolesManage)) ||
      (route === 'audit' && hasPermission(user, Permission.auditRead)) ||
      (route.startsWith('case/') && hasPermission(user, Permission.reviewCasesRead)) ||
      (route.startsWith('run/') && hasPermission(user, Permission.processingRunsRead))
    if (!allowed) navigate('dashboard')
  }, [route, user])

  async function login(username: string, password: string) {
    setAuthError('')
    setAuthNotice('')
    try {
      const loginCsrf = await apiGet<{ csrf_token: string }>('/auth/login-csrf')
      setCsrfToken(loginCsrf.csrf_token)
      const response = await apiPost<{ user: AuthenticatedUser; csrf_token: string }>('/auth/login', {
        username,
        password,
      })
      setCsrfToken(response.csrf_token)
      setUser(response.user)
    } catch (loginError) {
      setCsrfToken(null)
      setAuthError(errorMessage(loginError))
    }
  }

  async function logout() {
    setAuthError('')
    try {
      await apiPost<void>('/auth/logout')
      setUser(null)
      setCsrfToken(null)
      navigate('dashboard')
    } catch (logoutError) {
      setAuthError(errorMessage(logoutError))
    }
  }

  function finishPasswordChange() {
    setCsrfToken(null)
    setAuthError('')
    setAuthNotice('Password changed. Sign in again with your new password.')
    setUser(null)
  }

  if (authLoading) {
    return <main className="auth-loading"><div className="brand-mark">I</div><p>Loading IDPP…</p></main>
  }
  if (!user) {
    return <LoginScreen error={authError} notice={authNotice} onLogin={login} />
  }
  if (user.must_change_password) {
    return <PasswordChangeScreen user={user} onChanged={finishPasswordChange} />
  }

  const caseId = route.startsWith('case/') ? route.slice('case/'.length) : ''
  const runId = route.startsWith('run/') ? route.slice('run/'.length) : ''
  const navItems: Array<{ route: Route; label: string; glyph: string }> = [
    { route: 'dashboard', label: 'Overview', glyph: 'O' },
    ...(hasPermission(user, Permission.reviewCasesRead)
      ? [{ route: 'queue' as const, label: 'Review queue', glyph: 'Q' }]
      : []),
    ...(hasPermission(user, Permission.documentsReadAll)
      ? [{ route: 'documents' as const, label: 'Documents', glyph: 'D' }]
      : []),
    ...(hasPermission(user, Permission.documentsUpload)
      ? [{ route: 'upload' as const, label: 'Upload document', glyph: '↑' }]
      : []),
    ...(hasPermission(user, Permission.usersRead)
      ? [{ route: 'users' as const, label: 'User management', glyph: 'U' }]
      : []),
    ...(hasPermission(user, Permission.rolesManage)
      ? [{ route: 'roles' as const, label: 'Roles & permissions', glyph: 'R' }]
      : []),
    ...(hasPermission(user, Permission.auditRead)
      ? [{ route: 'audit' as const, label: 'Audit log', glyph: 'A' }]
      : []),
  ]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand-lockup" href="#/dashboard" onClick={() => setRoute('dashboard')}>
          <span className="brand-mark">I</span>
          <span><strong>IDPP</strong><small>OPERATIONS</small></span>
        </a>
        <p className="nav-caption">WORKSPACE</p>
        <nav aria-label="Main navigation">
          {navItems.map((item) => {
            const active = route === item.route || (item.route === 'queue' && route.startsWith('case/'))
            return (
              <a
                aria-current={active ? 'page' : undefined}
                className={`nav-link${active ? ' nav-link-active' : ''}`}
                href={`#/${item.route}`}
                key={item.route}
                onClick={() => setRoute(item.route)}
              >
                <span className="nav-glyph" aria-hidden="true">{item.glyph}</span>
                {item.label}
              </a>
            )
          })}
        </nav>
        <div className="sidebar-footer">
          <span className="connection-indicator" />
          <span>Private workspace</span>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><span>IDPP</span><span>/</span><strong>{pageTitle(route)}</strong></div>
          <div className="account-menu">
            <div className="avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</div>
            <div className="account-copy"><strong>{user.username}</strong><small>{user.role}</small></div>
            <button className="button button-quiet" onClick={() => void logout()} type="button">Sign out</button>
          </div>
        </header>
        <div className="content">
          {route === 'dashboard' && (
            <Dashboard user={user} openQueue={() => navigate('queue')} openUpload={() => navigate('upload')} />
          )}
          {route === 'queue' && (
            <ReviewQueue
              currentUserId={user.id}
              openCase={(id) => navigate(`case/${id}`)}
              permissions={user.permissions}
            />
          )}
          {route === 'documents' && (
            <DocumentsPage
              canReadProcessingRuns={hasPermission(user, Permission.processingRunsRead)}
              openRun={(id) => navigate(`run/${id}`)}
            />
          )}
          {route === 'upload' && (
            <UploadPage
              canReadProcessingRuns={hasPermission(user, Permission.processingRunsRead)}
              openRun={(id) => navigate(`run/${id}`)}
            />
          )}
          {route === 'users' && <UsersPage permissions={user.permissions} />}
          {route === 'roles' && <RolesPage />}
          {route === 'audit' && <AuditLogPage />}
          {caseId && (
            <CaseDetail
              caseId={caseId}
              currentUserId={user.id}
              goBack={() => navigate('queue')}
              permissions={user.permissions}
            />
          )}
          {runId && (
            <ProcessingRunPage
              goBack={() =>
                navigate(
                  hasPermission(user, Permission.documentsReadAll)
                    ? 'documents'
                    : hasPermission(user, Permission.documentsUpload)
                      ? 'upload'
                      : 'dashboard',
                )
              }
              openRun={(id) => navigate(`run/${id}`)}
              permissions={user.permissions}
              runId={runId}
            />
          )}
        </div>
      </main>
    </div>
  )
}

function pageTitle(route: Route): string {
  if (route.startsWith('case/')) return 'Review case'
  if (route.startsWith('run/')) return 'Processing run'
  const titles: Record<string, string> = {
    dashboard: 'Overview',
    queue: 'Review queue',
    documents: 'Documents',
    upload: 'Upload document',
    users: 'User management',
    roles: 'Roles & permissions',
    audit: 'Audit log',
  }
  return titles[route] ?? 'IDPP'
}

function PasswordChangeScreen({
  user,
  onChanged,
}: {
  user: AuthenticatedUser
  onChanged: () => void
}) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      await apiPost<void>('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      })
      onChanged()
    } catch (changeError) {
      setError(errorMessage(changeError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="password-change-screen">
      <section className="password-change-card">
        <p className="eyebrow">SECURE ACCOUNT</p>
        <h1>Change your password</h1>
        <p className="muted">
          {user.username}, an administrator requires you to replace your temporary password.
        </p>
        {error && <div className="notice notice-error">{error}</div>}
        <form className="login-form" onSubmit={submit}>
          <label>
            <span>Temporary password</span>
            <input
              autoComplete="current-password"
              minLength={12}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              type="password"
              value={currentPassword}
            />
          </label>
          <label>
            <span>New password</span>
            <input
              autoComplete="new-password"
              minLength={12}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              type="password"
              value={newPassword}
            />
          </label>
          <button className="button button-primary" disabled={saving} type="submit">
            {saving ? 'Saving…' : 'Set new password'}
          </button>
        </form>
      </section>
    </main>
  )
}

function DocumentsPage({
  openRun,
  canReadProcessingRuns,
}: {
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
}) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    apiGet<DocumentSummary[]>('/documents?limit=100&offset=0')
      .then((data) => {
        if (active) setDocuments(data)
      })
      .catch((loadError: unknown) => {
        if (active) setError(errorMessage(loadError))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div><p className="eyebrow">DOCUMENT REGISTER</p><h1>Documents</h1><p className="muted">Processed documents and version history.</p></div>
        <span className="count-pill">{documents.length} recent</span>
      </section>
      <section className="panel">
        {error && <div className="notice notice-error">{error}</div>}
        {loading ? (
          <p className="muted">Loading documents…</p>
        ) : (
          <DocumentTable
            canReadProcessingRuns={canReadProcessingRuns}
            documents={documents}
            openRun={openRun}
          />
        )}
      </section>
    </div>
  )
}

function DocumentTable({
  documents,
  openRun,
  canReadProcessingRuns,
}: {
  documents: DocumentSummary[]
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
}) {
  if (!documents.length) return <p className="empty-state">No documents have been processed yet.</p>
  return (
    <div className="table-scroll">
      <table>
        <thead><tr><th>Document</th><th>Submitted by</th><th>Processing</th><th>Runs</th><th>Corrections</th><th>Received</th><th>Details</th></tr></thead>
        <tbody>
          {documents.map((document) => (
            <tr key={document.document_id}>
              <td><strong>{document.original_filename || 'Untitled document'}</strong></td>
              <td>{document.submitted_by_username || '—'}</td>
              <td>{document.latest_run ? <span className={`status-badge status-${document.latest_run.status}`}>{document.latest_run.status.replaceAll('_', ' ')}</span> : '—'}</td>
              <td>{document.run_count}</td>
              <td>{document.has_corrections ? (document.ai_value_modified ? 'AI value modified' : 'Recorded') : '—'}</td>
              <td>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(document.created_at))}</td>
              <td>
                {canReadProcessingRuns && document.latest_run && (
                  <button
                    className="button button-secondary button-small"
                    onClick={() => openRun(document.latest_run!.processing_run_id)}
                    type="button"
                  >
                    Inspect
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function LoginScreen({
  error,
  notice,
  onLogin,
}: {
  error: string
  notice: string
  onLogin: (username: string, password: string) => Promise<void>
}) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    await onLogin(username, password)
    setSubmitting(false)
  }

  return (
    <main className="login-screen">
      <section className="login-card">
        <a className="brand-lockup login-brand" href="#/dashboard">
          <span className="brand-mark">I</span>
          <span><strong>IDPP</strong><small>OPERATIONS</small></span>
        </a>
        <p className="eyebrow">SECURE WORKSPACE</p>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to manage invoice intake and review.</p>
        <form className="login-form" onSubmit={submit}>
          <label><span>Username</span><input autoComplete="username" onChange={(event) => setUsername(event.target.value)} required value={username} /></label>
          <label><span>Password</span><input autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} required type="password" value={password} /></label>
          {error && <div className="notice notice-error" role="alert">{error}</div>}
          {notice && <div className="notice notice-success" role="status">{notice}</div>}
          <button className="button button-primary button-full" disabled={submitting} type="submit">
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <small className="login-footnote">Access is managed by your IDPP administrator.</small>
      </section>
      <div className="login-decoration" aria-hidden="true"><span>01</span><span>DOCUMENT INTAKE</span><div /></div>
    </main>
  )
}

export default App
