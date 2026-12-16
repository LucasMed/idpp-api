import type {
  InvoiceFieldName,
  ReviewCaseDetail,
  ReviewCaseSummary,
  ValidationField,
} from '../types'
import { hasPermission, Permission, type PermissionSubject } from './permissions'

export type FieldValues = Partial<Record<InvoiceFieldName, string>>

export interface CorrectionChange {
  field: ValidationField
  previous: string
  next: string
}

export interface ReviewCaseCapabilities {
  canAssign: boolean
  canCancel: boolean
  canCorrect: boolean
  canVerify: boolean
  canReadIssues: boolean
  canPreviewDocument: boolean
}

export function isClosedReviewCase(status: string): boolean {
  return status === 'resolved' || status === 'cancelled'
}

export function isActiveReviewCaseStatus(status: string): boolean {
  return status === 'open' || status === 'in_review'
}

export function filterReviewCases(
  cases: ReviewCaseSummary[],
  filters: { status: string; priority: string },
): ReviewCaseSummary[] {
  return cases.filter(
    (item) =>
      (filters.status !== 'active' || isActiveReviewCaseStatus(item.status)) &&
      (filters.priority === 'all' || item.priority === filters.priority),
  )
}

export function fieldOriginalValue(field: ValidationField): string {
  return field.validated_value ?? field.value ?? ''
}

export function initialFieldValues(detail: ReviewCaseDetail): FieldValues {
  const values: FieldValues = {}
  for (const field of detail.current_run?.validation?.fields ?? []) {
    values[field.field] = fieldOriginalValue(field)
  }
  return values
}

export function buildCorrectionChanges(
  fields: ValidationField[],
  values: FieldValues,
): CorrectionChange[] {
  return fields.flatMap((field) => {
    const previous = fieldOriginalValue(field)
    const next = (values[field.field] ?? previous).trim()
    return next && next !== previous ? [{ field, previous, next }] : []
  })
}

export function hasBlankCorrection(fields: ValidationField[], values: FieldValues): boolean {
  return fields.some((field) => {
    const previous = fieldOriginalValue(field)
    const next = values[field.field] ?? previous
    return next !== previous && !next.trim()
  })
}

export function reviewCaseCapabilities(user: PermissionSubject): ReviewCaseCapabilities {
  return {
    canAssign: hasPermission(user, Permission.reviewCasesAssign),
    canCancel: hasPermission(user, Permission.reviewCasesCancel),
    canCorrect: hasPermission(user, Permission.documentsCorrect),
    canVerify: hasPermission(user, Permission.processingRunsVerify),
    canReadIssues: hasPermission(user, Permission.processingIssuesRead),
    canPreviewDocument:
      hasPermission(user, Permission.documentsReadAll) ||
      hasPermission(user, Permission.documentsReadOwn),
  }
}

export function isReviewCaseActionDisabled(status: string, saving: boolean): boolean {
  return isClosedReviewCase(status) || saving
}
