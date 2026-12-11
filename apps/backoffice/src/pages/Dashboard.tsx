import { useEffect, useState } from 'react'
import { apiGet, errorMessage } from '../api'
import StatusBadge from '../components/StatusBadge'
import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary, User } from '../types'
import { formatDate } from '../utils'

interface DashboardProps {
  user: User
  openQueue: () => void
  openUpload: () => void
}

export default function Dashboard({ user, openQueue, openUpload }: DashboardProps) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [cases, setCases] = useState<ReviewCaseSummary[]>([])
  const [attempts, setAttempts] = useState<IntakeAttempt[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [attemptData, documentData, caseData] = await Promise.all([
          apiGet<IntakeAttempt[]>('/intake-attempts?limit=8'),
          user.role === 'submitter'
            ? Promise.resolve([])
            : apiGet<DocumentSummary[]>('/documents?limit=8&offset=0'),
          user.role === 'submitter'
            ? Promise.resolve([])
            : apiGet<ReviewCaseSummary[]>('/review-cases?limit=100'),
        ])
        if (active) {
          setAttempts(attemptData)
          setDocuments(documentData)
          setCases(caseData)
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
  }, [user.role])

  const activeCases = cases.filter((item) => item.status === 'open' || item.status === 'in_review')
  const needsReview = documents.filter((item) => item.latest_run?.status === 'needs_review').length

  return (
    <div className="page-stack">
      <section className="welcome-panel">
        <div>
          <p className="eyebrow">OPERATIONS OVERVIEW</p>
          <h1>Good work starts with a clear queue.</h1>
          <p className="muted">
            {user.role === 'submitter'
              ? 'Track your document submissions and send new invoices securely.'
              : 'Review incoming invoices, resolve exceptions, and keep every decision traceable.'}
          </p>
        </div>
        <button className="button button-primary" onClick={openUpload} type="button">
          Upload invoice
        </button>
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {loading ? (
        <p className="muted">Loading your workspace…</p>
      ) : (
        <>
          {user.role === 'submitter' ? (
            <section className="metric-grid metric-grid-two">
              <Metric label="Submissions" value={attempts.length} note="Recent intake activity" />
              <Metric
                label="Needs attention"
                value={attempts.filter((item) => item.status === 'failed').length}
                note="Failed or rejected attempts"
              />
            </section>
          ) : (
            <section className="metric-grid">
              <Metric label="Open cases" value={activeCases.length} note="Awaiting review" />
              <Metric label="Needs review" value={needsReview} note="Latest documents" />
              <Metric
                label="Recently processed"
                value={documents.length}
                note="Latest document records"
              />
            </section>
          )}

          <section className="panel">
            <div className="section-heading">
              <div>
                <p className="eyebrow">RECENT ACTIVITY</p>
                <h2>{user.role === 'submitter' ? 'Your submissions' : 'Latest documents'}</h2>
              </div>
              {user.role !== 'submitter' && (
                <button className="button button-secondary" onClick={openQueue} type="button">
                  Open review queue
                </button>
              )}
            </div>
            {user.role === 'submitter' ? (
              <AttemptList attempts={attempts} />
            ) : (
              <DocumentList documents={documents} />
            )}
          </section>
        </>
      )}
    </div>
  )
}
function Metric({ label, value, note }: { label: string; value: number; note: string }) {
  return (
    <article className="metric-card">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </article>
  )
}

function DocumentList({ documents }: { documents: DocumentSummary[] }) {
  if (!documents.length) return <p className="empty-state">No documents have been processed yet.</p>
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Document</th>
            <th>Submitted by</th>
            <th>Latest run</th>
            <th>Updated</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((document) => (
            <tr key={document.document_id}>
              <td>
                <strong>{document.original_filename || 'Untitled document'}</strong>
                {document.ai_value_modified && (
                  <span className="subtle-line">AI value adjusted</span>
                )}
              </td>
              <td>{document.submitted_by_username || '—'}</td>
              <td>
                {document.latest_run ? (
                  <StatusBadge status={document.latest_run.status} />
                ) : (
                  'No run'
                )}
              </td>
              <td>{formatDate(document.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function AttemptList({ attempts }: { attempts: IntakeAttempt[] }) {
  if (!attempts.length) return <p className="empty-state">No submissions yet.</p>
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>File</th>
            <th>Status</th>
            <th>Message</th>
            <th>Submitted</th>
          </tr>
        </thead>
        <tbody>
          {attempts.map((attempt) => (
            <tr key={attempt.id}>
              <td>{attempt.original_filename || 'Untitled document'}</td>
              <td><StatusBadge status={attempt.status} /></td>
              <td>{attempt.display_message || attempt.error_code || '—'}</td>
              <td>{formatDate(attempt.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
