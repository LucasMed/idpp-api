export interface PermissionSubject {
  permissions: readonly string[]
}

export const Permission = {
  rolesManage: 'roles:manage',
  usersRead: 'users:read',
  usersManage: 'users:manage',
  auditRead: 'audit:read',
  documentsUpload: 'documents:upload',
  documentsReadAll: 'documents:read_all',
  documentsReadOwn: 'documents:read_own',
  documentsCorrect: 'documents:correct',
  processingRunsRead: 'processing_runs:read',
  processingRunsVerify: 'processing_runs:verify',
  processingIssuesRead: 'processing_issues:read',
  intakeAttemptsReadAll: 'intake_attempts:read_all',
  intakeAttemptsReadOwn: 'intake_attempts:read_own',
  reviewCasesRead: 'review_cases:read',
  reviewCasesAssign: 'review_cases:assign',
  reviewCasesResolve: 'review_cases:resolve',
  reviewCasesReopen: 'review_cases:reopen',
  reviewCasesCancel: 'review_cases:cancel',
} as const

export function hasPermission(user: PermissionSubject, permission: string): boolean {
  return user.permissions.includes(permission)
}

export function can(user: PermissionSubject, permission: string): boolean {
  return hasPermission(user, permission)
}

const NAVIGATION_PERMISSIONS = {
  dashboard: null,
  queue: Permission.reviewCasesRead,
  documents: Permission.documentsReadAll,
  upload: Permission.documentsUpload,
  users: Permission.usersRead,
  roles: Permission.rolesManage,
  audit: Permission.auditRead,
} as const

export type NavigationRoute = keyof typeof NAVIGATION_PERMISSIONS

export function canAccessNavigation(user: PermissionSubject, route: NavigationRoute): boolean {
  const permission = NAVIGATION_PERMISSIONS[route]
  return permission === null || hasPermission(user, permission)
}

export function canAccessRoute(user: PermissionSubject, route: string): boolean {
  if (route.startsWith('case/')) return hasPermission(user, Permission.reviewCasesRead)
  if (route.startsWith('run/')) return hasPermission(user, Permission.processingRunsRead)
  if (Object.hasOwn(NAVIGATION_PERMISSIONS, route)) {
    return canAccessNavigation(user, route as NavigationRoute)
  }
  return false
}
