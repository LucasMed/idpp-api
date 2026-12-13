export type UserRole = string

export interface User {
  id: string
  username: string
  role: UserRole
  is_active: boolean
  must_change_password: boolean
}

export interface AuthenticatedUser extends User {
  permissions: string[]
}

export interface RoleDefinition {
  code: string
  name: string
  description: string | null
  is_system: boolean
  is_active: boolean
  permission_codes: string[]
}

export interface PermissionDefinition {
  code: string
  name: string
  description: string
}

export type InvoiceFieldName =
  | 'issuer_name'
  | 'issuer_tax_id'
  | 'invoice_type'
  | 'invoice_variant'
  | 'point_of_sale'
  | 'invoice_number'
  | 'issue_date'
  | 'service_date'
  | 'due_date'
  | 'currency'
  | 'subtotal'
  | 'tax_total'
  | 'total'
  | 'legend'

export interface ValidationField {
  field: InvoiceFieldName
  required: boolean
  value: string | null
  validated_value: string | null
  state: string
  reason_code: string | null
  evidence_refs: string[]
  source: string
}

export interface ValidationTax {
  tax_index: number
  tax_label: string
  taxable_base: string | null
  rate: string | null
  amount: string | null
  validated_amount: string | null
  state: string
  reason_code: string | null
  evidence_refs: string[]
  source: string
}

export interface ValidationResult {
  outcome: string
  reason_code: string | null
  required_fields: InvoiceFieldName[]
  missing_fields: Array<{ field: InvoiceFieldName; required: boolean }>
  needs_review_fields: Array<{
    field: InvoiceFieldName
    required: boolean
    reason_code: string | null
  }>
  fields: ValidationField[]
  taxes: ValidationTax[]
}

export interface DocumentSummary {
  document_id: string
  original_filename: string | null
  mime_type: string
  byte_size: number
  sha256: string
  created_at: string
  submitted_by_user_id: string
  submitted_by_username: string | null
  run_count: number
  latest_run: {
    processing_run_id: string
    run_number: number
    kind: string
    status: string
    created_at: string
  } | null
  has_corrections: boolean
  ai_value_modified: boolean
}

export interface ReviewCaseSummary {
  id: string
  document_id: string
  current_run_id: string
  status: string
  priority: string
  assigned_reviewer_user_id: string | null
  resolution_code: string | null
  created_at: string
  updated_at: string
  resolved_at: string | null
}

export interface ReviewCaseDetail extends ReviewCaseSummary {
  document: {
    document_id: string
    original_filename: string | null
    mime_type: string
    byte_size: number
    sha256: string
    created_at: string
    submitted_by_username: string | null
  } | null
  current_run: {
    processing_run_id: string
    run_number: number
    kind: string
    status: string
    created_at: string
    validation: ValidationResult | null
  } | null
  run_history: Array<{
    processing_run_id: string
    run_number: number
    kind: string
    status: string
    parent_run_id: string | null
    created_at: string
  }>
  corrections: Array<{
    field: string
    source: string
    detected_value: string | null
    corrected_value: string | null
    value_changed: boolean
    corrected_by_username: string | null
    corrected_at: string
  }>
  issues: Array<{
    id: string
    stage: string
    severity: string
    code: string
    message: string
    retryable: boolean
    created_at: string
  }>
}

export interface VerificationResult {
  processing_run_id: string
  extraction_sha256: string | null
  validation_sha256: string | null
  manifest_sha256: string | null
  extraction_verified: boolean | null
  validation_verified: boolean
  manifest_verified: boolean
}

export interface ProcessingRun {
  processing_run_id: string
  document_id: string
  parent_run_id: string | null
  run_number: number
  kind: string
  status: string
  original_filename: string | null
  validation: ValidationResult
  validation_sha256: string | null
  manifest_sha256: string | null
}

export interface AuditEvent {
  id: string
  actor_type: 'human' | 'system'
  actor_user_id: string | null
  actor_username: string | null
  actor_system: string | null
  action: string
  target_type: string
  target_id: string
  details: Record<string, unknown>
  occurred_at: string
}

export interface IntakeAttempt {
  id: string
  document_id: string | null
  channel: string
  status: string
  failed_stage: string | null
  error_code: string | null
  display_message: string | null
  retryable: boolean
  original_filename: string | null
  created_at: string
  completed_at: string | null
}

export interface UploadResult {
  id: string
  processing_run_id: string
  run_number: number
  status: string
  original_filename: string
  byte_size: number
  mime_type: string
  sha256: string
  validation: ValidationResult
  validation_sha256: string | null
  manifest_sha256: string | null
  intake_attempt_id: string
}
