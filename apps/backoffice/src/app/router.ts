import type { AuthenticatedUser } from '../types'
import { hasPermission, Permission } from '../utils'

export type Route =
  | 'dashboard'
  | 'queue'
  | 'documents'
  | 'upload'
  | 'users'
  | 'roles'
  | 'audit'
  | `case/${string}`
  | `run/${string}`

export function routeFromHash(): Route {
  const path = window.location.hash.replace(/^#\/?/, '')
  if (path.startsWith('case/')) return path as Route
  if (path.startsWith('run/')) return path as Route
  if (['dashboard', 'queue', 'documents', 'upload', 'users', 'roles', 'audit'].includes(path)) {
    return path as Route
  }
  return 'dashboard'
}

export function navigate(route: Route): void {
  window.location.hash = `/${route}`
}


export function isRouteAllowed(user: AuthenticatedUser, route: Route): boolean {
  return (
    route === 'dashboard' ||
    (route === 'queue' && hasPermission(user, Permission.reviewCasesRead)) ||
    (route === 'documents' && hasPermission(user, Permission.documentsReadAll)) ||
    (route === 'upload' && hasPermission(user, Permission.documentsUpload)) ||
    (route === 'users' && hasPermission(user, Permission.usersRead)) ||
    (route === 'roles' && hasPermission(user, Permission.rolesManage)) ||
    (route === 'audit' && hasPermission(user, Permission.auditRead)) ||
    (route.startsWith('case/') && hasPermission(user, Permission.reviewCasesRead)) ||
    (route.startsWith('run/') && hasPermission(user, Permission.processingRunsRead))
  )
}


export function pageTitle(route: Route): string {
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
