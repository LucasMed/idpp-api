import { useEffect, useState } from 'react'
import { documentsApi } from '../infrastructure/api/documents'
import type { DocumentSummary } from '../types'
import { errorMessage } from '../utils'

export default function DocumentsPage({
  openRun,
  canReadProcessingRuns,
}: {
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
}) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    documentsApi.list()
      .then((data) => {
        if (active) setDocuments(data)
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

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div><p className="eyebrow">DOCUMENT REGISTER</p><h1>Documents</h1><p className="muted">Processed documents and version history.</p></div>
        <span className="count-pill">{documents.length} recent</span>
      </section>
      <section className="panel">
        {error && <div className="notice notice-error">{error}</div>}
        {loading ? (
          <p className="muted">Loading documents…</p>
        ) : (
          <DocumentTable
            canReadProcessingRuns={canReadProcessingRuns}
            documents={documents}
            openRun={openRun}
          />
        )}
      </section>
    </div>
  )
}

function DocumentTable({
  documents,
  openRun,
  canReadProcessingRuns,
}: {
  documents: DocumentSummary[]
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
}) {
  if (!documents.length) return <p className="empty-state">No documents have been processed yet.</p>
  return (
    <div className="table-scroll">
      <table>
        <thead><tr><th>Document</th><th>Submitted by</th><th>Processing</th><th>Runs</th><th>Corrections</th><th>Received</th><th>Details</th></tr></thead>
        <tbody>
          {documents.map((document) => (
            <tr key={document.document_id}>
              <td><strong>{document.original_filename || 'Untitled document'}</strong></td>
              <td>{document.submitted_by_username || '—'}</td>
              <td>{document.latest_run ? <span className={`status-badge status-${document.latest_run.status}`}>{document.latest_run.status.replaceAll('_', ' ')}</span> : '—'}</td>
              <td>{document.run_count}</td>
              <td>{document.has_corrections ? (document.ai_value_modified ? 'AI value modified' : 'Recorded') : '—'}</td>
              <td>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(document.created_at))}</td>
              <td>
                {canReadProcessingRuns && document.latest_run && (
                  <button
                    className="button button-secondary button-small"
                    onClick={() => openRun(document.latest_run!.processing_run_id)}
                    type="button"
                  >
                    Inspect
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

