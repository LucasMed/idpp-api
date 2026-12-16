import type { AuditEvent } from '../../types'
import { httpClient } from '../http/client'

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

export const auditApi = {
  list(query: AuditEventQuery = {}): Promise<AuditEvent[]> {
    const params = new URLSearchParams({
      limit: String(query.limit ?? 50),
      offset: String(query.offset ?? 0),
    })
    const action = query.action?.trim()
    const targetType = query.targetType?.trim()
    const actorUserId = query.actorUserId?.trim()
    const targetId = query.targetId?.trim()
    if (action) params.set('action', action)
    if (targetType) params.set('target_type', targetType)
    if (actorUserId) params.set('actor_user_id', actorUserId)
    if (targetId) params.set('target_id', targetId)
    if (query.from) params.set('from', new Date(query.from).toISOString())
    if (query.to) params.set('to', new Date(`${query.to}T23:59:59.999`).toISOString())
    return httpClient.get<AuditEvent[]>(`/admin/audit-events?${params}`)
  },
}
