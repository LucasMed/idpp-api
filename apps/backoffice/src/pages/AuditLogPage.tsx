import { useEffect, useState, type FormEvent } from 'react'
import { apiGet, errorMessage } from '../api'
import type { AuditEvent } from '../types'
import { formatDate } from '../utils'

export default function AuditLogPage() {
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [action, setAction] = useState('')
  const [targetType, setTargetType] = useState('')
  const [actorUserId, setActorUserId] = useState('')
  const [targetId, setTargetId] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [limit, setLimit] = useState(50)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  async function loadEvents(
    nextOffset = offset,
    filters: {
      action?: string
      targetType?: string
      actorUserId?: string
      targetId?: string
      from?: string
      to?: string
    } = {},
  ) {
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams({ limit: String(limit), offset: String(nextOffset) })
      const filterAction = filters.action ?? action
      const filterTargetType = filters.targetType ?? targetType
      const filterActorUserId = filters.actorUserId ?? actorUserId
      const filterTargetId = filters.targetId ?? targetId
      const filterFrom = filters.from ?? from
      const filterTo = filters.to ?? to
      if (filterAction.trim()) params.set('action', filterAction.trim())
      if (filterTargetType.trim()) params.set('target_type', filterTargetType.trim())
      if (filterActorUserId.trim()) params.set('actor_user_id', filterActorUserId.trim())
      if (filterTargetId.trim()) params.set('target_id', filterTargetId.trim())
      if (filterFrom) params.set('from', new Date(filterFrom).toISOString())
      if (filterTo) params.set('to', new Date(`${filterTo}T23:59:59.999`).toISOString())
      setEvents(await apiGet<AuditEvent[]>(`/admin/audit-events?${params}`))
      setOffset(nextOffset)
    } catch (loadError) {
      setError(errorMessage(loadError))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    apiGet<AuditEvent[]>('/admin/audit-events?limit=50&offset=0')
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
  }, [])

  function submitFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void loadEvents(0)
  }

  function resetFilters() {
    setAction('')
    setTargetType('')
    setActorUserId('')
    setTargetId('')
    setFrom('')
    setTo('')
    setLimit(50)
    setOffset(0)
  }

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="eyebrow">ADMINISTRATION</p>
          <h1>Audit log</h1>
          <p className="muted">Review authenticated actions, targets, actors, and timestamps.</p>
        </div>
        <span className="count-pill">{events.length} events</span>
      </section>

      {error && <div className="notice notice-error">{error}</div>}

      <section className="panel">
        <form className="audit-filter-grid" onSubmit={submitFilters}>
          <label>
            <span>Action</span>
            <input onChange={(event) => setAction(event.target.value)} placeholder="user_updated" value={action} />
          </label>
          <label>
            <span>Target type</span>
            <input onChange={(event) => setTargetType(event.target.value)} placeholder="user" value={targetType} />
          </label>
          <label>
            <span>Actor user ID</span>
            <input onChange={(event) => setActorUserId(event.target.value)} placeholder="UUID" value={actorUserId} />
          </label>
          <label>
            <span>Target ID</span>
            <input onChange={(event) => setTargetId(event.target.value)} placeholder="UUID" value={targetId} />
          </label>
          <label>
            <span>From</span>
            <input onChange={(event) => setFrom(event.target.value)} type="date" value={from} />
          </label>
          <label>
            <span>To</span>
            <input onChange={(event) => setTo(event.target.value)} type="date" value={to} />
          </label>
          <div className="audit-filter-actions">
            <button className="button button-primary" disabled={loading} type="submit">
              {loading ? 'Loading…' : 'Apply filters'}
            </button>
            <button
              className="button button-secondary"
              onClick={() => {
                resetFilters()
                void loadEvents(0, {
                  action: '',
                  targetType: '',
                  actorUserId: '',
                  targetId: '',
                  from: '',
                  to: '',
                })
              }}
              type="button"
            >
              Reset
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">ACTIVITY</p><h2>Recent events</h2></div>
        </div>
        {loading ? (
          <p className="muted">Loading audit events…</p>
        ) : events.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Action</th>
                  <th>Actor</th>
                  <th>Target</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {events.map((item) => (
                  <tr key={item.id}>
                    <td>{formatDate(item.occurred_at)}</td>
                    <td><code>{item.action}</code></td>
                    <td>{item.actor_username || item.actor_system || 'Unknown actor'}</td>
                    <td>
                      <strong>{item.target_type}</strong>
                      <span className="audit-target-id">{item.target_id}</span>
                    </td>
                    <td>
                      {Object.keys(item.details).length
                        ? <code className="audit-details">{JSON.stringify(item.details)}</code>
                        : <span className="muted">No details</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty-state">No audit events match these filters.</p>
        )}
        <div className="audit-pagination">
          <button
            className="button button-secondary"
            disabled={loading || offset === 0}
            onClick={() => void loadEvents(Math.max(0, offset - limit))}
            type="button"
          >
            Previous
          </button>
          <span className="muted">Page {Math.floor(offset / limit) + 1}</span>
          <button
            className="button button-secondary"
            disabled={loading || events.length < limit}
            onClick={() => void loadEvents(offset + limit)}
            type="button"
          >
            Next
          </button>
        </div>
      </section>
    </div>
  )
}
