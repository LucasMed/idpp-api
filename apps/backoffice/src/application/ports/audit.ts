import type { AuditEvent } from '../../types'

export interface AuditEventQuery {
  limit?: number
  offset?: number
  action?: string
  targetType?: string
  actorUserId?: string
  targetId?: string
  from?: string
  to?: string
}

export interface AuditGateway {
  list(query?: AuditEventQuery): Promise<AuditEvent[]>
}

export interface AuditPagePorts {
  audit: AuditGateway
}
