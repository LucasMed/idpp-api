import type { DocumentsPagePorts } from '../application/ports/documents'
import StatusBadge from '../components/StatusBadge'
import { useDocumentsPage } from '../interfaces/hooks/useDocumentsPage'
import type { DocumentSummary } from '../types'

export default function DocumentsPage({
  openRun,
  canReadProcessingRuns,
  ports,
}: {
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
  ports: DocumentsPagePorts
}) {
  const { documents, error, loading } = useDocumentsPage(ports)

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
              <td>{document.latest_run ? <StatusBadge status={document.latest_run.status} /> : '—'}</td>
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
