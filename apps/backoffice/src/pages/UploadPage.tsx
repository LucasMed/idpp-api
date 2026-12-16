import type { UploadPagePorts } from '../application/ports/uploads'
import StatusBadge from '../components/StatusBadge'
import { useUploadPage } from '../interfaces/hooks/useUploadPage'

export default function UploadPage({
  openRun,
  canReadProcessingRuns,
  ports,
}: {
  openRun: (runId: string) => void
  canReadProcessingRuns: boolean
  ports: UploadPagePorts
}) {
  const { file, result, error, uploading, setFile, submit } = useUploadPage(ports)

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="eyebrow">DOCUMENT INTAKE</p>
          <h1>Upload an invoice</h1>
          <p className="muted">Files are stored privately and processed by the IDPP workflow.</p>
        </div>
      </section>
      <section className="panel upload-panel">
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void submit(event.currentTarget)
          }}
        >
          <label className="dropzone">
            <span className="upload-mark" aria-hidden="true">↑</span>
            <strong>{file ? file.name : 'Choose a document to upload'}</strong>
            <span className="muted">PDF, JPEG or PNG</span>
            <input
              accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              type="file"
            />
          </label>
          {error && <div className="notice notice-error">{error}</div>}
          <button className="button button-primary" disabled={!file || uploading} type="submit">
            {uploading ? 'Uploading and processing…' : 'Upload and process'}
          </button>
        </form>
        {result && (
          <section className="upload-result" aria-live="polite">
            <p className="eyebrow">UPLOAD ACCEPTED</p>
            <h2>{result.original_filename}</h2>
            <p>
              Run #{result.run_number} · <StatusBadge status={result.status} />
            </p>
            <p className="muted">
              {result.validation.fields.length} invoice fields validated. The record is available
              in the review queue when attention is needed.
            </p>
            <dl className="definition-list">
              <div><dt>Document ID</dt><dd>{result.id}</dd></div>
              <div><dt>Processing run</dt><dd>{result.processing_run_id}</dd></div>
              <div><dt>Validation result</dt><dd>{result.validation.outcome}</dd></div>
            </dl>
            {canReadProcessingRuns && <button
              className="button button-secondary"
              onClick={() => openRun(result.processing_run_id)}
              type="button"
            >
              View processing details
            </button>}
          </section>
        )}
      </section>
    </div>
  )
}
