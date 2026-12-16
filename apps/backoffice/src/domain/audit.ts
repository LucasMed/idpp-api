export const AUDIT_PAGE_SIZE = 50

export interface AuditFilters {
  action: string
  targetType: string
  actorUserId: string
  targetId: string
  from: string
  to: string
}

export function emptyAuditFilters(): AuditFilters {
  return {
    action: '',
    targetType: '',
    actorUserId: '',
    targetId: '',
    from: '',
    to: '',
  }
}

export function auditPageNumber(offset: number, limit: number): number {
  return Math.floor(offset / limit) + 1
}
