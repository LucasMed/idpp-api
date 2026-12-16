import { describe, expect, it } from 'vitest'
import type { ReviewCaseDetail, ReviewCaseSummary, ValidationField } from '../types'
import { Permission } from './permissions'
import {
  buildCorrectionChanges,
  filterReviewCases,
  hasBlankCorrection,
  initialFieldValues,
  isActiveReviewCaseStatus,
  isClosedReviewCase,
  isReviewCaseActionDisabled,
  reviewCaseCapabilities,
} from './reviewCases'

function summary(overrides: Partial<ReviewCaseSummary> = {}): ReviewCaseSummary {
  return {
    id: 'case-1',
    document_id: 'document-1',
    current_run_id: 'run-1',
    status: 'open',
    priority: 'normal',
    assigned_reviewer_user_id: null,
    resolution_code: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    resolved_at: null,
    ...overrides,
  }
}

function field(name: ValidationField['field'], overrides: Partial<ValidationField> = {}): ValidationField {
  return {
    field: name,
    required: true,
    value: 'original',
    validated_value: 'original',
    state: 'accepted',
    reason_code: null,
    evidence_refs: [],
    source: 'human',
    ...overrides,
  }
}

function detailWithCurrentRun(): ReviewCaseDetail {
  return {
    ...summary(),
    document: null,
    current_run: {
      processing_run_id: 'run-1',
      run_number: 1,
      kind: 'automated',
      status: 'needs_review',
      created_at: '2026-01-01T00:00:00Z',
      validation: null,
    },
    run_history: [],
    corrections: [],
    issues: [],
  }
}

describe('review case domain rules', () => {
  it('filters the queue by active status and priority', () => {
    const cases = [
      summary({ id: 'open-high', status: 'open', priority: 'high' }),
      summary({ id: 'review-normal', status: 'in_review', priority: 'normal' }),
      summary({ id: 'resolved-high', status: 'resolved', priority: 'high' }),
      summary({ id: 'cancelled-low', status: 'cancelled', priority: 'low' }),
    ]

    expect(filterReviewCases(cases, { status: 'active', priority: 'all' }).map((item) => item.id)).toEqual([
      'open-high',
      'review-normal',
    ])
    expect(filterReviewCases(cases, { status: 'all', priority: 'high' }).map((item) => item.id)).toEqual([
      'open-high',
      'resolved-high',
    ])
    expect(
      filterReviewCases(cases, { status: 'all', priority: 'low' }).map((item) => item.id),
    ).toEqual(['cancelled-low'])
  })

  it('classifies closed and active statuses and disabled actions', () => {
    expect(isClosedReviewCase('resolved')).toBe(true)
    expect(isClosedReviewCase('cancelled')).toBe(true)
    expect(isClosedReviewCase('open')).toBe(false)
    expect(isActiveReviewCaseStatus('open')).toBe(true)
    expect(isActiveReviewCaseStatus('in_review')).toBe(true)
    expect(isActiveReviewCaseStatus('resolved')).toBe(false)
    expect(isReviewCaseActionDisabled('resolved', false)).toBe(true)
    expect(isReviewCaseActionDisabled('open', true)).toBe(true)
    expect(isReviewCaseActionDisabled('open', false)).toBe(false)
  })

  it('derives capabilities from permission codes', () => {
    const capabilities = reviewCaseCapabilities({
      permissions: [
        Permission.reviewCasesAssign,
        Permission.documentsCorrect,
        Permission.processingRunsVerify,
        Permission.documentsReadOwn,
      ],
    })

    expect(capabilities).toEqual({
      canAssign: true,
      canCancel: false,
      canCorrect: true,
      canVerify: true,
      canReadIssues: false,
      canPreviewDocument: true,
    })
    expect(reviewCaseCapabilities({ permissions: [] })).toEqual({
      canAssign: false,
      canCancel: false,
      canCorrect: false,
      canVerify: false,
      canReadIssues: false,
      canPreviewDocument: false,
    })
  })

  it('initializes values and derives correction changes and blank corrections', () => {
    const fields = [
      field('issuer_name', { validated_value: 'Acme SA', value: 'Old Acme' }),
      field('issuer_tax_id', { validated_value: null, value: '30-1' }),
      field('total', { validated_value: '121.00', value: '121.00' }),
    ]

    const base = detailWithCurrentRun()
    const detail = {
      ...base,
      current_run: {
        ...base.current_run!,
        validation: {
          outcome: 'needs_review',
          reason_code: null,
          required_fields: [],
          missing_fields: [],
          needs_review_fields: [],
          fields,
          taxes: [],
        },
      },
    }
    expect(initialFieldValues(detail)).toEqual({
      issuer_name: 'Acme SA',
      issuer_tax_id: '30-1',
      total: '121.00',
    })

    const values = { issuer_name: '  New Co  ', issuer_tax_id: '30-1', total: '121.00' }
    const changes = buildCorrectionChanges(fields, values)
    expect(changes).toHaveLength(1)
    expect(changes[0].field.field).toBe('issuer_name')
    expect(changes[0].previous).toBe('Acme SA')
    expect(changes[0].next).toBe('New Co')
    expect(hasBlankCorrection(fields, values)).toBe(false)
    expect(hasBlankCorrection(fields, { issuer_name: '   ' })).toBe(true)
  })
})
