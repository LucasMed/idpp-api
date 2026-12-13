import { useEffect, useMemo, useState } from 'react'
import { apiGet, errorMessage } from '../api'
import StatusBadge from '../components/StatusBadge'
import type { DocumentSummary, ReviewCaseSummary } from '../types'
import { hasPermission, Permission } from '../utils'
import { formatDate } from '../utils'

interface ReviewQueueProps {
  openCase: (caseId: string) => void
  currentUserId: string
  permissions: string[]
}

export default function ReviewQueue({ openCase, currentUserId, permissions }: ReviewQueueProps) {
  const [cases, setCases] = useState<ReviewCaseSummary[]>([])
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [status, setStatus] = useState('active')
  const [priority, setPriority] = useState('all')
  const [assignedOnly, setAssignedOnly] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const canReadDocuments = hasPermission({ permissions }, Permission.documentsReadAll)

  useEffect(() => {
    let active = true
    async function load() {
      setLoading(true)
      setError('')
      try {
        const params = new URLSearchParams({ limit: '100' })
        if (status !== 'all' && status !== 'active') params.set('status', status)
        if (assignedOnly) params.set('assigned_to_me', 'true')
        const [caseData, documentData] = await Promise.all([
          apiGet<ReviewCaseSummary[]>(`/review-cases?${params}`),
          canReadDocuments
            ? apiGet<DocumentSummary[]>('/documents?limit=100&offset=0')
            : Promise.resolve([]),
        ])
        if (active) {
          setCases(caseData)
          setDocuments(documentData)
        }
      } catch (loadError) {
        if (active) setError(errorMessage(loadError))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [assignedOnly, canReadDocuments, status])

  const documentById = useMemo(
    () => new Map(documents.map((document) => [document.document_id, document])),
    [documents],
  )
  const visibleCases = cases.filter((item) => {
    const activeStatus = item.status === 'open' || item.status === 'in_review'
    return (status !== 'active' || activeStatus) && (priority === 'all' || item.priority === priority)
  })

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="eyebrow">WORK QUEUE</p>
          <h1>Review cases</h1>
          <p className="muted">Triage exceptions and work through the oldest decisions first.</p>
        </div>
        <span className="count-pill">{visibleCases.length} cases</span>
      </section>

      <section className="panel">
        <div className="filter-bar">
          <label>
            <span>Status</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="active">Open and in review</option>
              <option value="all">All cases</option>
              <option value="open">Open</option>
              <option value="in_review">In review</option>
              <option value="resolved">Resolved</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
          <label>
            <span>Priority</span>
            <select value={priority} onChange={(event) => setPriority(event.target.value)}>
              <option value="all">All priorities</option>
              <option value="high">High</option>
              <option value="normal">Normal</option>
              <option value="low">Low</option>
            </select>
          </label>
          <label className="check-label">
            <input
              checked={assignedOnly}
              onChange={(event) => setAssignedOnly(event.target.checked)}
              type="checkbox"
            />
            Assigned to me
          </label>
        </div>

        {error && <div className="notice notice-error">{error}</div>}
        {loading ? (
          <p className="muted">Loading review cases…</p>
        ) : visibleCases.length ? (
          <div className="case-list">
            {visibleCases.map((item) => {
              const document = documentById.get(item.document_id)
              const assignedToMe = item.assigned_reviewer_user_id === currentUserId
              return (
                <button
                  className="case-row"
                  key={item.id}
                  onClick={() => openCase(item.id)}
                  type="button"
                >
                  <span className="case-row-main">
                    <strong>{document?.original_filename || `Case ${item.id.slice(0, 8)}`}</strong>
                    <span className="subtle-line">
                      {document?.submitted_by_username || 'Unknown submitter'} · Opened{' '}
                      {formatDate(item.created_at)}
                    </span>
                  </span>
                  <span className="case-row-meta">
                    {assignedToMe && <span className="assigned-pill">Assigned to you</span>}
                    <span className={`priority priority-${item.priority}`}>
                      {item.priority} priority
                    </span>
                    <StatusBadge status={item.status} />
                  </span>
                  <span className="case-arrow" aria-hidden="true">→</span>
                </button>
              )
            })}
          </div>
        ) : (
          <p className="empty-state">No cases match these filters.</p>
        )}
      </section>
    </div>
  )
}
