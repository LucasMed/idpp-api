import { describe, expect, it, vi } from 'vitest'
import type { AuditEvent } from '../../types'
import type { AuditGateway } from '../ports/audit'
import { loadAuditEvents } from './audit'

const event: AuditEvent = {
  id: 'event-1',
  actor_type: 'human',
  actor_user_id: 'user-1',
  actor_username: 'alice',
  actor_system: null,
  action: 'user_updated',
  target_type: 'user',
  target_id: 'user-2',
  details: {},
  occurred_at: '2026-01-01T00:00:00Z',
}

function createAuditGateway(overrides: Partial<AuditGateway> = {}): AuditGateway {
  return {
    list: vi.fn().mockResolvedValue([event]),
    ...overrides,
  }
}

describe('audit use cases', () => {
  it('delegates the audit query to the gateway', async () => {
    const audit = createAuditGateway()
    const query = {
      limit: 50,
      offset: 100,
      action: 'user_updated',
      targetType: 'user',
      actorUserId: 'user-1',
      targetId: 'user-2',
      from: '2026-01-01',
      to: '2026-01-02',
    }

    const events = await loadAuditEvents(audit, query)

    expect(audit.list).toHaveBeenCalledWith(query)
    expect(events).toEqual([event])
  })
})
