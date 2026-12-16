import { useEffect, useState } from 'react'
import StatusBadge from '../components/StatusBadge'
import { processingRunsApi } from '../infrastructure/api/processingRuns'
import type { ProcessingRun, VerificationResult } from '../types'
import { hasPermission, Permission } from '../domain/permissions'
import { errorMessage, humanize } from '../utils'

interface ProcessingRunPageProps {
  runId: string
  openRun: (runId: string) => void
  goBack: () => void
  permissions: string[]
}

export default function ProcessingRunPage({
  runId,
  openRun,
  goBack,
  permissions,
}: ProcessingRunPageProps) {
  const [run, setRun] = useState<ProcessingRun | null>(null)
  const [verification, setVerification] = useState<VerificationResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await processingRunsApi.get(runId)
        const integrity = hasPermission({ permissions }, Permission.processingRunsVerify)
          ? await processingRunsApi.verify(runId)
          : null
        if (active) {
          setRun(data)
          setVerification(integrity)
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
  }, [permissions, runId])

  if (loading) return <p className="muted">Loading processing run…</p>
  if (!run) {
    return (
      <div className="page-stack">
        <button className="back-link" onClick={goBack} type="button">← Back to documents</button>
        {error && <div className="notice notice-error">{error}</div>}
      </div>
    )
  }

  return (
    <div className="page-stack">
      <button className="back-link" onClick={goBack} type="button">← Back to documents</button>
      <section className="page-heading">
        <div>
          <p className="eyebrow">PROCESSING RUN · #{run.run_number}</p>
          <h1>{run.original_filename || 'Document processing details'}</h1>
          <p className="muted">Review the deterministic validation result and integrity checks.</p>
        </div>
        <StatusBadge status={run.status} />
      </section>
      {error && <div className="notice notice-error">{error}</div>}

      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">RUN SUMMARY</p><h2>Processing record</h2></div>
          <StatusBadge status={run.validation.outcome} />
        </div>
        <dl className="definition-list run-identifiers">
          <div><dt>Processing run</dt><dd>{run.processing_run_id}</dd></div>
          <div><dt>Document</dt><dd>{run.document_id}</dd></div>
          <div><dt>Run type</dt><dd>{humanize(run.kind)}</dd></div>
          {run.parent_run_id && (
            <div>
              <dt>Parent run</dt>
              <dd>
                <button className="text-link" onClick={() => openRun(run.parent_run_id!)} type="button">
                  {run.parent_run_id}
                </button>
              </dd>
            </div>
          )}
        </dl>
      </section>

      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">VALIDATION</p><h2>Extracted invoice fields</h2></div>
          <span className="count-pill">{run.validation.fields.length} fields</span>
        </div>
        {run.validation.fields.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Field</th><th>Value</th><th>Validated value</th><th>State</th><th>Source</th></tr></thead>
              <tbody>
                {run.validation.fields.map((field) => (
                  <tr key={field.field}>
                    <td><strong>{humanize(field.field)}</strong>{field.required && <small className="subtle-line">Required</small>}</td>
                    <td>{field.value || '—'}</td>
                    <td>{field.validated_value || '—'}</td>
                    <td><StatusBadge status={field.state} /></td>
                    <td>{humanize(field.source)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="empty-state">No fields were returned for this processing run.</p>}
      </section>

      {run.validation.taxes.length > 0 && (
        <section className="panel">
          <p className="eyebrow">TAX BREAKDOWN</p>
          <h2>Validated amounts</h2>
          <div className="table-scroll">
            <table>
              <thead><tr><th>Tax</th><th>Taxable base</th><th>Rate</th><th>Amount</th><th>State</th></tr></thead>
              <tbody>{run.validation.taxes.map((tax) => (
                <tr key={tax.tax_index}>
                  <td>{tax.tax_label}</td><td>{tax.taxable_base || '—'}</td><td>{tax.rate || '—'}</td>
                  <td>{tax.validated_amount || tax.amount || '—'}</td><td><StatusBadge status={tax.state} /></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      )}

      {hasPermission({ permissions }, Permission.processingRunsVerify) && (
      <section className="panel">
        <p className="eyebrow">INTEGRITY AND TRACEABILITY</p>
        <h2>Snapshot verification</h2>
      {verification && (
          <>
            <ul className="verification-list verification-grid">
              <Verification label="Extraction snapshot" value={verification.extraction_verified} />
              <Verification label="Validation snapshot" value={verification.validation_verified} />
              <Verification label="Processing manifest" value={verification.manifest_verified} />
            </ul>
            <dl className="definition-list hash-list">
              <div><dt>Extraction SHA-256</dt><dd>{verification.extraction_sha256 || '—'}</dd></div>
              <div><dt>Validation SHA-256</dt><dd>{verification.validation_sha256 || run.validation_sha256 || '—'}</dd></div>
              <div><dt>Manifest SHA-256</dt><dd>{verification.manifest_sha256 || run.manifest_sha256 || '—'}</dd></div>
            </dl>
          </>
        )}
      </section>
      )}
    </div>
  )
}

function Verification({ label, value }: { label: string; value: boolean | null }) {
  return (
    <li>
      <span>{label}</span>
      <strong className={value === false ? 'text-danger' : value ? 'text-success' : 'muted'}>
        {value === null ? 'Not available' : value ? 'Verified' : 'Mismatch'}
      </strong>
    </li>
  )
}
