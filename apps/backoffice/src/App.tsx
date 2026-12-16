import { useEffect, useState } from 'react'
import { navigate, pageTitle, routeFromHash, type Route } from './app/router'
import {
  canAccessNavigation,
  canAccessRoute,
  hasPermission,
  Permission,
  type NavigationRoute,
} from './domain/permissions'
import { useAuthSession } from './interfaces/hooks/useAuthSession'
import { auditApi } from './infrastructure/api/audit'
import { authApi } from './infrastructure/api/auth'
import { documentsApi } from './infrastructure/api/documents'
import { intakeAttemptsApi } from './infrastructure/api/intakeAttempts'
import { processingRunsApi } from './infrastructure/api/processingRuns'
import { reviewCasesApi } from './infrastructure/api/reviewCases'
import { rolesApi } from './infrastructure/api/roles'
import { usersApi } from './infrastructure/api/users'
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
import './App.css'

const ALL_NAV_ITEMS: ReadonlyArray<{ route: NavigationRoute; label: string; glyph: string }> = [
  { route: 'dashboard', label: 'Overview', glyph: 'O' },
  { route: 'queue', label: 'Review queue', glyph: 'Q' },
  { route: 'documents', label: 'Documents', glyph: 'D' },
  { route: 'upload', label: 'Upload document', glyph: '↑' },
  { route: 'users', label: 'User management', glyph: 'U' },
  { route: 'roles', label: 'Roles & permissions', glyph: 'R' },
  { route: 'audit', label: 'Audit log', glyph: 'A' },
]

const REVIEW_QUEUE_PORTS = {
  reviewCases: reviewCasesApi,
  documents: documentsApi,
}

const CASE_DETAIL_PORTS = {
  reviewCases: reviewCasesApi,
  processingRuns: processingRunsApi,
  documents: documentsApi,
}

const USERS_PAGE_PORTS = {
  users: usersApi,
  roles: rolesApi,
}

const ROLES_PAGE_PORTS = {
  roles: rolesApi,
}

const DASHBOARD_PORTS = {
  intakeAttempts: intakeAttemptsApi,
  documents: documentsApi,
  reviewCases: reviewCasesApi,
}

const DOCUMENTS_PAGE_PORTS = {
  documents: documentsApi,
}

const UPLOAD_PAGE_PORTS = {
  documents: documentsApi,
}

const PROCESSING_RUN_PAGE_PORTS = {
  processingRuns: processingRunsApi,
}

const AUDIT_PAGE_PORTS = {
  audit: auditApi,
}

function App() {
  const [route, setRoute] = useState<Route>(routeFromHash)
  const {
    user,
    loading: authLoading,
    error: authError,
    notice: authNotice,
    login,
    logout,
    finishPasswordChange,
  } = useAuthSession(authApi)

  useEffect(() => {
    function syncRoute() {
      setRoute(routeFromHash())
    }
    window.addEventListener('hashchange', syncRoute)
    return () => window.removeEventListener('hashchange', syncRoute)
  }, [])

  useEffect(() => {
    if (!user) return
    if (!canAccessRoute(user, route)) navigate('dashboard')
  }, [route, user])

  async function handleLogout() {
    if (await logout()) navigate('dashboard')
  }

  if (authLoading) {
    return <main className="auth-loading"><div className="brand-mark">I</div><p>Loading IDPP…</p></main>
  }
  if (!user) {
    return <LoginScreen error={authError} notice={authNotice} onLogin={login} />
  }
  if (user.must_change_password) {
    return (
      <PasswordChangeScreen
        authPort={authApi}
        onChanged={finishPasswordChange}
        user={user}
      />
    )
  }

  const caseId = route.startsWith('case/') ? route.slice('case/'.length) : ''
  const runId = route.startsWith('run/') ? route.slice('run/'.length) : ''
  const navItems = ALL_NAV_ITEMS.filter((item) => canAccessNavigation(user, item.route))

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
            <button className="button button-quiet" onClick={() => void handleLogout()} type="button">Sign out</button>
          </div>
        </header>
        <div className="content">
          {route === 'dashboard' && (
            <Dashboard
              openQueue={() => navigate('queue')}
              openUpload={() => navigate('upload')}
              ports={DASHBOARD_PORTS}
              user={user}
            />
          )}
          {route === 'queue' && (
            <ReviewQueue
              currentUserId={user.id}
              openCase={(id) => navigate(`case/${id}`)}
              permissions={user.permissions}
              ports={REVIEW_QUEUE_PORTS}
            />
          )}
          {route === 'documents' && (
            <DocumentsPage
              canReadProcessingRuns={hasPermission(user, Permission.processingRunsRead)}
              openRun={(id) => navigate(`run/${id}`)}
              ports={DOCUMENTS_PAGE_PORTS}
            />
          )}
          {route === 'upload' && (
            <UploadPage
              canReadProcessingRuns={hasPermission(user, Permission.processingRunsRead)}
              openRun={(id) => navigate(`run/${id}`)}
              ports={UPLOAD_PAGE_PORTS}
            />
          )}
          {route === 'users' && <UsersPage permissions={user.permissions} ports={USERS_PAGE_PORTS} />}
          {route === 'roles' && <RolesPage ports={ROLES_PAGE_PORTS} />}
          {route === 'audit' && <AuditLogPage ports={AUDIT_PAGE_PORTS} />}
          {caseId && (
            <CaseDetail
              caseId={caseId}
              currentUserId={user.id}
              goBack={() => navigate('queue')}
              permissions={user.permissions}
              ports={CASE_DETAIL_PORTS}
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
              ports={PROCESSING_RUN_PAGE_PORTS}
              runId={runId}
            />
          )}
        </div>
      </main>
    </div>
  )
}

export default App
