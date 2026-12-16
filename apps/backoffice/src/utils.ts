import type { AuthenticatedUser } from './types'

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

export function hasPermission(
  user: Pick<AuthenticatedUser, 'permissions'>,
  permission: string,
): boolean {
  return user.permissions.includes(permission)
}

export function humanize(value: string): string {
  return value.replaceAll('_', ' ')
}

export function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.'
}
