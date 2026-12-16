import { describe, expect, it } from 'vitest'
import { AUDIT_PAGE_SIZE, auditPageNumber, emptyAuditFilters } from './audit'

describe('audit domain rules', () => {
  it('provides empty filters and pagination labels', () => {
    expect(emptyAuditFilters()).toEqual({
      action: '',
      targetType: '',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })
    expect(emptyAuditFilters()).not.toBe(emptyAuditFilters())
    expect(AUDIT_PAGE_SIZE).toBe(50)
    expect(auditPageNumber(0, AUDIT_PAGE_SIZE)).toBe(1)
    expect(auditPageNumber(50, AUDIT_PAGE_SIZE)).toBe(2)
    expect(auditPageNumber(120, AUDIT_PAGE_SIZE)).toBe(3)
  })
})
