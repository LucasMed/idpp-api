import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { AuditPagePorts } from '../../application/ports/audit'
import type { AuditEvent } from '../../types'
import { useAuditLogPage } from './useAuditLogPage'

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

function createPorts(list: ReturnType<typeof vi.fn>): AuditPagePorts {
  return { audit: { list } } as unknown as AuditPagePorts
}

describe('useAuditLogPage', () => {
  it('loads events, applies filters, paginates, and resets filters', async () => {
    const list = vi.fn().mockResolvedValueOnce([event]).mockResolvedValue([])
    const ports = createPorts(list)
    const { result } = renderHook(() => useAuditLogPage(ports))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(list).toHaveBeenNthCalledWith(1, { limit: 50, offset: 0 })
    expect(result.current.events).toEqual([event])
    expect(result.current.offset).toBe(0)
    expect(result.current.pageNumber).toBe(1)
    expect(result.current.error).toBe('')

    act(() => {
      result.current.setFilter('action', 'user_updated')
      result.current.setFilter('targetType', 'user')
    })
    await act(async () => {
      await result.current.applyFilters()
    })
    expect(list).toHaveBeenLastCalledWith({
      limit: 50,
      offset: 0,
      action: 'user_updated',
      targetType: 'user',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })

    await act(async () => {
      await result.current.goToNextPage()
    })
    expect(list).toHaveBeenLastCalledWith({
      limit: 50,
      offset: 50,
      action: 'user_updated',
      targetType: 'user',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })
    expect(result.current.offset).toBe(50)
    expect(result.current.pageNumber).toBe(2)

    await act(async () => {
      await result.current.goToPreviousPage()
    })
    expect(list).toHaveBeenLastCalledWith({
      limit: 50,
      offset: 0,
      action: 'user_updated',
      targetType: 'user',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })
    expect(result.current.offset).toBe(0)
    expect(result.current.pageNumber).toBe(1)

    await act(async () => {
      await result.current.resetFilters()
    })
    expect(list).toHaveBeenLastCalledWith({
      limit: 50,
      offset: 0,
      action: '',
      targetType: '',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })
    expect(result.current.filters).toEqual({
      action: '',
      targetType: '',
      actorUserId: '',
      targetId: '',
      from: '',
      to: '',
    })
    expect(result.current.offset).toBe(0)
    expect(result.current.pageNumber).toBe(1)
  })

  it('reports load errors and keeps the previous offset', async () => {
    const list = vi
      .fn()
      .mockResolvedValueOnce([event])
      .mockRejectedValueOnce(new Error('Audit failed'))
    const ports = createPorts(list)
    const { result } = renderHook(() => useAuditLogPage(ports))

    await waitFor(() => expect(result.current.loading).toBe(false))
    await act(async () => {
      await result.current.goToNextPage()
    })

    expect(result.current.error).toBe('Audit failed')
    expect(result.current.offset).toBe(0)
    expect(result.current.loading).toBe(false)
  })
})
