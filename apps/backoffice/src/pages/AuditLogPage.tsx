import type { AuditPagePorts } from '../application/ports/audit'
import { useAuditLogPage } from '../interfaces/hooks/useAuditLogPage'
import { formatDate } from '../utils'

export default function AuditLogPage({ ports }: { ports: AuditPagePorts }) {
  const {
    events,
    filters,
    limit,
    offset,
    pageNumber,
    loading,
    error,
    setFilter,
    applyFilters,
    resetFilters,
    goToPreviousPage,
    goToNextPage,
  } = useAuditLogPage(ports)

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
        <form
          className="audit-filter-grid"
          onSubmit={(event) => {
            event.preventDefault()
            void applyFilters()
          }}
        >
          <label>
            <span>Action</span>
            <input
              onChange={(event) => setFilter('action', event.target.value)}
              placeholder="user_updated"
              value={filters.action}
            />
          </label>
          <label>
            <span>Target type</span>
            <input
              onChange={(event) => setFilter('targetType', event.target.value)}
              placeholder="user"
              value={filters.targetType}
            />
          </label>
          <label>
            <span>Actor user ID</span>
            <input
              onChange={(event) => setFilter('actorUserId', event.target.value)}
              placeholder="UUID"
              value={filters.actorUserId}
            />
          </label>
          <label>
            <span>Target ID</span>
            <input
              onChange={(event) => setFilter('targetId', event.target.value)}
              placeholder="UUID"
              value={filters.targetId}
            />
          </label>
          <label>
            <span>From</span>
            <input
              onChange={(event) => setFilter('from', event.target.value)}
              type="date"
              value={filters.from}
            />
          </label>
          <label>
            <span>To</span>
            <input
              onChange={(event) => setFilter('to', event.target.value)}
              type="date"
              value={filters.to}
            />
          </label>
          <div className="audit-filter-actions">
            <button className="button button-primary" disabled={loading} type="submit">
              {loading ? 'Loading…' : 'Apply filters'}
            </button>
            <button
              className="button button-secondary"
              onClick={() => void resetFilters()}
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
            onClick={() => void goToPreviousPage()}
            type="button"
          >
            Previous
          </button>
          <span className="muted">Page {pageNumber}</span>
          <button
            className="button button-secondary"
            disabled={loading || events.length < limit}
            onClick={() => void goToNextPage()}
            type="button"
          >
            Next
          </button>
        </div>
      </section>
    </div>
  )
}
