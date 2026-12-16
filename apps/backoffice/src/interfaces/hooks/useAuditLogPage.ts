import { useCallback, useEffect, useState } from 'react'
import type { AuditPagePorts } from '../../application/ports/audit'
import { loadAuditEvents } from '../../application/useCases/audit'
import {
  AUDIT_PAGE_SIZE,
  auditPageNumber,
  emptyAuditFilters,
  type AuditFilters,
} from '../../domain/audit'
import type { AuditEvent } from '../../types'
import { errorMessage } from '../../utils'

export interface UseAuditLogPageResult {
  events: AuditEvent[]
  filters: AuditFilters
  limit: number
  offset: number
  pageNumber: number
  loading: boolean
  error: string
  setFilter: (field: keyof AuditFilters, value: string) => void
  applyFilters: () => Promise<void>
  resetFilters: () => Promise<void>
  goToPreviousPage: () => Promise<void>
  goToNextPage: () => Promise<void>
}

export function useAuditLogPage(ports: AuditPagePorts): UseAuditLogPageResult {
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [filters, setFilters] = useState<AuditFilters>(emptyAuditFilters)
  const [limit, setLimit] = useState(AUDIT_PAGE_SIZE)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const auditGateway = ports.audit

  const loadEvents = useCallback(
    async (nextOffset: number, nextFilters: AuditFilters) => {
      setLoading(true)
      setError('')
      try {
        setEvents(
          await loadAuditEvents(auditGateway, {
            limit,
            offset: nextOffset,
            action: nextFilters.action,
            targetType: nextFilters.targetType,
            actorUserId: nextFilters.actorUserId,
            targetId: nextFilters.targetId,
            from: nextFilters.from,
            to: nextFilters.to,
          }),
        )
        setOffset(nextOffset)
      } catch (loadError) {
        setError(errorMessage(loadError))
      } finally {
        setLoading(false)
      }
    },
    [auditGateway, limit],
  )

  useEffect(() => {
    let active = true
    loadAuditEvents(auditGateway, { limit: AUDIT_PAGE_SIZE, offset: 0 })
      .then((data) => {
        if (active) setEvents(data)
      })
      .catch((loadError: unknown) => {
        if (active) setError(errorMessage(loadError))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [auditGateway])

  function setFilter(field: keyof AuditFilters, value: string): void {
    setFilters((current) => ({ ...current, [field]: value }))
  }

  async function applyFilters(): Promise<void> {
    await loadEvents(0, filters)
  }

  async function resetFilters(): Promise<void> {
    const empty = emptyAuditFilters()
    setFilters(empty)
    setLimit(AUDIT_PAGE_SIZE)
    setOffset(0)
    await loadEvents(0, empty)
  }

  async function goToPreviousPage(): Promise<void> {
    await loadEvents(Math.max(0, offset - limit), filters)
  }

  async function goToNextPage(): Promise<void> {
    await loadEvents(offset + limit, filters)
  }

  return {
    events,
    filters,
    limit,
    offset,
    pageNumber: auditPageNumber(offset, limit),
    loading,
    error,
    setFilter,
    applyFilters,
    resetFilters,
    goToPreviousPage,
    goToNextPage,
  }
}
