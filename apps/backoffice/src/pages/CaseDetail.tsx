import type { CaseDetailPorts } from '../application/ports/reviewCases'
import StatusBadge from '../components/StatusBadge'
import { useCaseDetail } from '../interfaces/hooks/useCaseDetail'
import type { InvoiceFieldName, ValidationField } from '../types'
import { formatDate, humanize } from '../utils'

interface CaseDetailProps {
  caseId: string
  currentUserId: string
  goBack: () => void
  permissions: string[]
  ports: CaseDetailPorts
}

const fieldLabels: Record<InvoiceFieldName, string> = {
  issuer_name: 'Issuer name',
  issuer_tax_id: 'Issuer tax ID',
  invoice_type: 'Invoice type',
  invoice_variant: 'Invoice variant',
  point_of_sale: 'Point of sale',
  invoice_number: 'Invoice number',
  issue_date: 'Issue date',
  service_date: 'Service date',
  due_date: 'Due date',
  currency: 'Currency',
  subtotal: 'Subtotal',
  tax_total: 'Tax total',
  total: 'Total',
  legend: 'Legend',
}

export default function CaseDetail({
  caseId,
  currentUserId,
  goBack,
  permissions,
  ports,
}: CaseDetailProps) {
  const {
    detail,
    verification,
    values,
    changes,
    hasBlankCorrection,
    previewOpen,
    loading,
    saving,
    error,
    notice,
    capabilities,
    actionDisabled,
    setFieldValue,
    setPreviewOpen,
    assignToMe,
    cancelCase,
    confirmCorrections,
    documentContentUrl,
  } = useCaseDetail(ports, { caseId, permissions })

  if (loading) return <p className="muted">Loading case…</p>
  if (!detail) {
    return (
      <div className="page-stack">
        <button className="button button-secondary" onClick={goBack} type="button">← Back to queue</button>
        {error && <div className="notice notice-error">{error}</div>}
      </div>
    )
  }

  const document = detail.document
  const validation = detail.current_run?.validation

  return (
    <div className="page-stack">
      <button className="back-link" onClick={goBack} type="button">← Back to review queue</button>
      <section className="case-title">
        <div>
          <p className="eyebrow">REVIEW CASE · {detail.id.slice(0, 8).toUpperCase()}</p>
          <h1>{document?.original_filename || 'Document review'}</h1>
          <p className="muted">
            Submitted by {document?.submitted_by_username || 'Unknown'} · Created{' '}
            {formatDate(detail.created_at)}
          </p>
        </div>
        <div className="case-title-meta">
          <StatusBadge status={detail.status} />
          <span className={`priority priority-${detail.priority}`}>{detail.priority} priority</span>
        </div>
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {notice && <div className="notice notice-success">{notice}</div>}

      <div className="case-layout">
        <div className="page-stack">
          <section className="panel document-preview">
            <div className="section-heading">
              <div><p className="eyebrow">SOURCE DOCUMENT</p><h2>Invoice preview</h2></div>
              <span className="muted">{document ? formatBytes(document.byte_size) : ''}</span>
            </div>
          {document && capabilities.canPreviewDocument ? (
              document.mime_type.startsWith('image/') ? (
                <img
                  className="image-preview"
                  src={documentContentUrl(document.document_id)}
                  alt={document.original_filename || 'Uploaded invoice'}
                />
              ) : (
                <iframe
                  className="pdf-preview"
                  src={documentContentUrl(document.document_id)}
                  title={`Preview of ${document.original_filename || 'invoice'}`}
                />
              )
            ) : <p className="empty-state">The source document is unavailable.</p>}
          </section>

          <section className="panel">
            <div className="section-heading">
              <div><p className="eyebrow">EXTRACTION REVIEW</p><h2>Invoice fields</h2></div>
            {validation && <StatusBadge status={validation.outcome} />}
            </div>
            {!validation?.fields.length ? (
              <p className="empty-state">No validated fields are available for this run.</p>
            ) : (
              <div className="field-list">
                {validation.fields.map((field) => (
                  <FieldEditor
                    disabled={!capabilities.canCorrect || actionDisabled || previewOpen}
                    field={field}
                    key={field.field}
                    onChange={(value) => setFieldValue(field.field, value)}
                    value={values[field.field] ?? field.validated_value ?? field.value ?? ''}
                  />
                ))}
              </div>
            )}

            {capabilities.canCorrect && hasBlankCorrection && (
              <p className="notice notice-error">
                Corrections cannot be blank. Enter a value or restore the detected value.
              </p>
            )}
            {capabilities.canCorrect && changes.length > 0 && !previewOpen && !hasBlankCorrection && (
              <div className="action-row">
                <span className="muted">{changes.length} unsaved correction(s)</span>
                <button className="button button-primary" onClick={() => setPreviewOpen(true)} type="button">
                  Review changes
                </button>
              </div>
            )}
            {capabilities.canCorrect && previewOpen && changes.length > 0 && (
              <div className="correction-preview">
                <div className="section-heading">
                  <div><p className="eyebrow">CONFIRMATION</p><h3>Review corrections</h3></div>
                </div>
                <div className="table-scroll">
                  <table>
                    <thead><tr><th>Field</th><th>Detected</th><th>Correction</th></tr></thead>
                    <tbody>
                      {changes.map(({ field, previous, next }) => (
                        <tr key={field.field}>
                          <td>{fieldLabels[field.field]}</td><td>{previous || '—'}</td><td><strong>{next}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="muted">Confirming creates a new, versioned processing run and preserves the previous result.</p>
                <div className="action-row">
                  <button className="button button-secondary" onClick={() => setPreviewOpen(false)} type="button">Continue editing</button>
                  <button className="button button-primary" disabled={saving} onClick={() => void confirmCorrections()} type="button">
                    {saving ? 'Saving…' : 'Confirm corrections'}
                  </button>
                </div>
              </div>
            )}
          </section>

          {validation?.taxes.length ? (
            <section className="panel">
              <p className="eyebrow">TAX BREAKDOWN</p>
              <h2>Detected taxes</h2>
              <div className="table-scroll">
                <table>
                  <thead><tr><th>Tax</th><th>Base</th><th>Rate</th><th>Amount</th><th>State</th></tr></thead>
                  <tbody>{validation.taxes.map((tax) => (
                    <tr key={tax.tax_index}>
                      <td>{tax.tax_label}</td><td>{tax.taxable_base || '—'}</td><td>{tax.rate || '—'}</td>
                      <td>{tax.validated_amount || tax.amount || '—'}</td><td><StatusBadge status={tax.state} /></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            </section>
          ) : null}
        </div>

        <aside className="page-stack">
          <section className="panel action-panel">
            <p className="eyebrow">CASE ACTIONS</p>
            <h2>Manage review</h2>
            {detail.assigned_reviewer_user_id && (
              <p className="muted">
                {detail.assigned_reviewer_user_id === currentUserId
                  ? 'Assigned to you'
                  : 'Assigned to a reviewer'}
              </p>
            )}
            {capabilities.canAssign && (
              <button
                className="button button-secondary button-full"
                disabled={actionDisabled}
                onClick={() => void assignToMe()}
                type="button"
              >
                Assign to me
              </button>
            )}
            {capabilities.canCancel && (
              <button
                className="button button-danger button-full"
                disabled={actionDisabled}
                onClick={() => void cancelCase()}
                type="button"
              >
                Cancel case
              </button>
            )}
            {(capabilities.canAssign || capabilities.canCancel) && (
              <p className="form-hint">Case actions are recorded in the audit history.</p>
            )}
          </section>

          {capabilities.canVerify && (
            <section className="panel">
              <p className="eyebrow">INTEGRITY</p>
              <h2>Verification</h2>
              {verification ? (
              <ul className="verification-list">
                <VerificationItem label="Extraction snapshot" value={verification.extraction_verified} />
                <VerificationItem label="Validation snapshot" value={verification.validation_verified} />
                <VerificationItem label="Processing manifest" value={verification.manifest_verified} />
              </ul>
              ) : <p className="muted">Verification is not available for this case.</p>}
            </section>
          )}

          <section className="panel">
            <p className="eyebrow">AUDIT TRAIL</p>
            <h2>Processing history</h2>
            <ol className="timeline">
              {detail.run_history.map((run) => (
                <li key={run.processing_run_id}>
                  <strong>Run #{run.run_number} · {humanize(run.kind)}</strong>
                  <span><StatusBadge status={run.status} /></span>
                  <small>{formatDate(run.created_at)}</small>
                  {run.parent_run_id && <small>Parent: {run.parent_run_id.slice(0, 8)}</small>}
                </li>
              ))}
            </ol>
            {detail.corrections.length > 0 && (
              <div className="audit-corrections">
                <h3>Human corrections</h3>
                {detail.corrections.map((correction, index) => (
                  <p key={`${correction.corrected_at}-${correction.field}-${index}`}>
                    <strong>{humanize(correction.field)}</strong>: {correction.detected_value || '—'} →{' '}
                    {correction.corrected_value || '—'}
                    <small>                    {correction.corrected_by_username || 'Reviewer'} · {formatDate(correction.corrected_at)}</small>
                  </p>
                ))}
              </div>
            )}
          </section>

          {capabilities.canReadIssues && detail.issues.length > 0 && (
            <section className="panel">
              <p className="eyebrow">PROCESSING NOTES</p>
              <h2>Issues</h2>
              {detail.issues.map((issue) => (
                <div className="issue-item" key={issue.id}>
                  <strong>{humanize(issue.severity)} · {humanize(issue.stage)}</strong>
                  <p>{issue.message}</p><small>{issue.code}</small>
                </div>
              ))}
            </section>
          )}
        </aside>
      </div>
    </div>
  )
}

function FieldEditor({
  field,
  value,
  disabled,
  onChange,
}: {
  field: ValidationField
  value: string
  disabled: boolean
  onChange: (value: string) => void
}) {
  const original = field.validated_value ?? field.value ?? ''
  return (
    <label className="field-editor">
      <span className="field-label">
        <strong>{fieldLabels[field.field]}</strong>
        <StatusBadge status={field.state} />
        {field.required && <small>Required</small>}
      </span>
      <input disabled={disabled} onChange={(event) => onChange(event.target.value)} required value={value} />
      <span className="field-meta">
        Source: {humanize(field.source)}{field.reason_code ? ` · ${humanize(field.reason_code)}` : ''}
        {original && value !== original ? <span className="changed-label">Changed</span> : null}
      </span>
    </label>
  )
}

function VerificationItem({ label, value }: { label: string; value: boolean | null }) {
  return (
    <li>
      <span>{label}</span>
      <strong className={value === false ? 'text-danger' : value ? 'text-success' : 'muted'}>
        {value === null ? 'Not available' : value ? 'Verified' : 'Mismatch'}
      </strong>
    </li>
  )
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
