import { useEffect, useState } from 'react'
import { isRouteAllowed, navigate, pageTitle, routeFromHash, type Route } from './app/router'
import { authApi } from './infrastructure/api/auth'
import { ApiError } from './infrastructure/http/client'
import type { AuthenticatedUser } from './types'
import CaseDetail from './pages/CaseDetail'
import Dashboard from './pages/Dashboard'
import DocumentsPage from './pages/DocumentsPage'
import LoginScreen from './pages/LoginScreen'
import PasswordChangeScreen from './pages/PasswordChangeScreen'
import ProcessingRunPage from './pages/ProcessingRunPage'
import ReviewQueue from './pages/ReviewQueue'
import UploadPage from './pages/UploadPage'
import UsersPage from './pages/UsersPage'
import RolesPage from './pages/RolesPage'
import AuditLogPage from './pages/AuditLogPage'
import { errorMessage, hasPermission, Permission } from './utils'
import './App.css'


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
        const currentUser = await authApi.me()
        const csrf = await authApi.csrf()
        if (active) {
          authApi.setCsrfToken(csrf.csrf_token)
          setUser(currentUser)
        }
      } catch (loadError) {
        if (active) {
          authApi.setCsrfToken(null)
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
    authApi.setUnauthorizedHandler(
      user
        ? () => {
            authApi.setCsrfToken(null)
            setAuthError('Your session has expired. Sign in again to continue.')
            setUser(null)
          }
        : null,
    )
    return () => authApi.setUnauthorizedHandler(null)
  }, [user])

  useEffect(() => {
    if (!user) return
    if (!isRouteAllowed(user, route)) navigate('dashboard')
  }, [route, user])

  async function login(username: string, password: string) {
    setAuthError('')
    setAuthNotice('')
    try {
      const loginCsrf = await authApi.loginCsrf()
      authApi.setCsrfToken(loginCsrf.csrf_token)
      const response = await authApi.login(username, password)
      authApi.setCsrfToken(response.csrf_token)
      setUser(response.user)
    } catch (loginError) {
      authApi.setCsrfToken(null)
      setAuthError(errorMessage(loginError))
    }
  }

  async function logout() {
    setAuthError('')
    try {
      await authApi.logout()
      setUser(null)
      authApi.setCsrfToken(null)
      navigate('dashboard')
    } catch (logoutError) {
      setAuthError(errorMessage(logoutError))
    }
  }

  function finishPasswordChange() {
    authApi.setCsrfToken(null)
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

export default App
