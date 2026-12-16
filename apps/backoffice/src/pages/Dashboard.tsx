import { useEffect, useState } from 'react'
import StatusBadge from '../components/StatusBadge'
import { documentsApi } from '../infrastructure/api/documents'
import { intakeAttemptsApi } from '../infrastructure/api/intakeAttempts'
import { reviewCasesApi } from '../infrastructure/api/reviewCases'
import type { AuthenticatedUser, DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../types'
import { hasPermission, Permission } from '../domain/permissions'
import { errorMessage, formatDate } from '../utils'

interface DashboardProps {
  user: AuthenticatedUser
  openQueue: () => void
  openUpload: () => void
}

export default function Dashboard({ user, openQueue, openUpload }: DashboardProps) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [cases, setCases] = useState<ReviewCaseSummary[]>([])
  const [attempts, setAttempts] = useState<IntakeAttempt[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const canReadOwnAttempts = hasPermission(user, Permission.intakeAttemptsReadOwn)
  const canReadAllAttempts = hasPermission(user, Permission.intakeAttemptsReadAll)
  const canReadDocuments = hasPermission(user, Permission.documentsReadAll)
  const canReadCases = hasPermission(user, Permission.reviewCasesRead)
  const submitterView = canReadOwnAttempts && !canReadAllAttempts && !canReadDocuments && !canReadCases

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [attemptData, documentData, caseData] = await Promise.all([
          canReadOwnAttempts || canReadAllAttempts
            ? intakeAttemptsApi.list(8)
            : Promise.resolve([]),
          canReadDocuments
            ? documentsApi.list({ limit: 8, offset: 0 })
            : Promise.resolve([]),
          canReadCases
            ? reviewCasesApi.list({ limit: 100 })
            : Promise.resolve([]),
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
  }, [canReadAllAttempts, canReadCases, canReadDocuments, canReadOwnAttempts])

  const activeCases = cases.filter((item) => item.status === 'open' || item.status === 'in_review')
  const needsReview = documents.filter((item) => item.latest_run?.status === 'needs_review').length

  return (
    <div className="page-stack">
      <section className="welcome-panel">
        <div>
          <p className="eyebrow">OPERATIONS OVERVIEW</p>
          <h1>Good work starts with a clear queue.</h1>
          <p className="muted">
            {submitterView
              ? 'Track your document submissions and send new invoices securely.'
              : canReadCases || canReadDocuments
                ? 'Review incoming invoices, resolve exceptions, and keep every decision traceable.'
                : 'Use your available workspace capabilities to process invoice intake.'}
          </p>
        </div>
        {hasPermission(user, Permission.documentsUpload) && (
          <button className="button button-primary" onClick={openUpload} type="button">
            Upload invoice
          </button>
        )}
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {loading ? (
        <p className="muted">Loading your workspace…</p>
      ) : (
        <>
          {submitterView ? (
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
              {canReadCases && <Metric label="Open cases" value={activeCases.length} note="Awaiting review" />}
              {canReadDocuments && <Metric label="Needs review" value={needsReview} note="Latest documents" />}
              {canReadDocuments && (
                <Metric
                  label="Recently processed"
                  value={documents.length}
                  note="Latest document records"
                />
              )}
              {canReadAllAttempts && (
                <Metric label="Intake attempts" value={attempts.length} note="Recent intake activity" />
              )}
            </section>
          )}

          <section className="panel">
            <div className="section-heading">
              <div>
                <p className="eyebrow">RECENT ACTIVITY</p>
                <h2>
                  {submitterView
                    ? 'Your submissions'
                    : canReadDocuments
                      ? 'Latest documents'
                      : 'Recent intake activity'}
                </h2>
              </div>
              {canReadCases && (
                <button className="button button-secondary" onClick={openQueue} type="button">
                  Open review queue
                </button>
              )}
            </div>
            {submitterView || (!canReadDocuments && (canReadOwnAttempts || canReadAllAttempts)) ? (
              <AttemptList attempts={attempts} />
            ) : canReadDocuments ? (
              <DocumentList documents={documents} />
            ) : (
              <p className="empty-state">No overview data is available for this account.</p>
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
