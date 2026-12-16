import type { AuditEvent } from '../../types'
import type { AuditEventQuery, AuditGateway } from '../ports/audit'

export async function loadAuditEvents(
  port: AuditGateway,
  query: AuditEventQuery,
): Promise<AuditEvent[]> {
  return port.list(query)
}
