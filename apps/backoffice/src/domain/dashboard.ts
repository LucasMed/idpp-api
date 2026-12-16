import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../types'
import { hasPermission, Permission, type PermissionSubject } from './permissions'
import { isActiveReviewCaseStatus } from './reviewCases'

export interface DashboardCapabilities {
  canReadOwnAttempts: boolean
  canReadAllAttempts: boolean
  canReadDocuments: boolean
  canReadCases: boolean
  canUpload: boolean
  submitterView: boolean
}

export type DashboardActivityView = 'attempts' | 'documents' | 'empty'

export function dashboardCapabilities(user: PermissionSubject): DashboardCapabilities {
  const canReadOwnAttempts = hasPermission(user, Permission.intakeAttemptsReadOwn)
  const canReadAllAttempts = hasPermission(user, Permission.intakeAttemptsReadAll)
  const canReadDocuments = hasPermission(user, Permission.documentsReadAll)
  const canReadCases = hasPermission(user, Permission.reviewCasesRead)
  return {
    canReadOwnAttempts,
    canReadAllAttempts,
    canReadDocuments,
    canReadCases,
    canUpload: hasPermission(user, Permission.documentsUpload),
    submitterView:
      canReadOwnAttempts && !canReadAllAttempts && !canReadDocuments && !canReadCases,
  }
}

export function dashboardActivityView(
  capabilities: Pick<
    DashboardCapabilities,
    'submitterView' | 'canReadOwnAttempts' | 'canReadAllAttempts' | 'canReadDocuments'
  >,
): DashboardActivityView {
  if (
    capabilities.submitterView ||
    (!capabilities.canReadDocuments &&
      (capabilities.canReadOwnAttempts || capabilities.canReadAllAttempts))
  ) {
    return 'attempts'
  }
  if (capabilities.canReadDocuments) return 'documents'
  return 'empty'
}

export function activeReviewCaseCount(cases: ReviewCaseSummary[]): number {
  return cases.filter((item) => isActiveReviewCaseStatus(item.status)).length
}

export function needsReviewDocumentCount(documents: DocumentSummary[]): number {
  return documents.filter((item) => item.latest_run?.status === 'needs_review').length
}

export function failedAttemptCount(attempts: IntakeAttempt[]): number {
  return attempts.filter((item) => item.status === 'failed').length
}
