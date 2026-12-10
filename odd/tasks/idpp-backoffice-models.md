# IDPP Backoffice Domain Models

Objective: Define the persistence model for submitter/reviewer/admin backoffice flows: intake attempts (including failures), processing issues, and review cases.
Branch: `feat/backoffice-submitter-review-models` | Delivery strategy: `ask-on-risk` | Chain strategy: `feature-branch-chain` | Tests: `pytest` | Static checks: `ruff`

## Specs

### S1 — Roles
User requirements:
> "en vez de uploader usemos submiter"

Acceptance:
- `UserRole` supports `submitter`, `reviewer`, and `admin`.
- Existing `admin` and `reviewer` behavior is unchanged.
- The role check constraint accepts `submitter`.

### S2 — Intake attempts
User requirements:
> "el reviewer tendría que revisar los procesos que serían los que el usuario fue cargando las facturas, por si se necesita revision o carga manual, digamos que el usuario haya tenido inconveniente para cargarlo, ahí tendríamos que tener en detalle los problemas que hayan surgido."

Acceptance:
- Each upload attempt is persisted, including failed attempts.
- An attempt records submitter, channel, stage, status, error code, a safe display message, retryability, and timestamps.
- A successful attempt can link to the created document.

### S3 — Processing issues
Acceptance:
- A processing run can have multiple issues.
- Each issue records stage, severity, code, a safe message, and retryability.
- No issue field stores complete invoice text.

### S4 — Review cases
Acceptance:
- A processing run can have one review case.
- A review case records status, priority, assigned reviewer, resolution, and timestamps.

## Tasks
- T1 — Domain enums and ORM models plus migration; linked S1-S4; route: inline; status: complete; evidence: migration `f4a9c1d7b2e6`, `alembic check` clean.
- T2 — Persistence tests for constraints and relationships; linked S1-S4; route: inline; status: complete; evidence: `tests/test_backoffice_models.py` 8 passed; full suite 139 passed; Ruff and format clean.
- T3 — Role authorization and backoffice read endpoints; linked S1-S4; route: inline; status: complete; evidence: `tests/test_backoffice_endpoints.py` 12 passed; full suite 151 passed; Ruff, format, `alembic check`, and `git diff --check` clean.
- T4 — Processed document listing with submitter and correction detail; linked S1-S4; route: inline; status: complete; commit `b931b80`; evidence: `tests/test_backoffice_documents.py` 7 passed; full suite 158 passed.
- T5 — Intake write side: attempts, processing issues, and review cases during ingestion; linked S2-S4; route: inline; status: complete; evidence: `tests/test_intake_recording.py` 9 passed; full suite 167 passed; Ruff and format clean.
- T6 — Review fixture invoice and Postman coverage for the review flow; linked S2-S4; route: inline; status: complete; evidence: `tests/test_review_fixture.py` 2 passed; full suite 169 passed; Ruff, format, and `git diff --check` clean.
- T7 — Corrections apply on the latest run and review cases follow the document; linked S2-S4; route: inline; status: complete; evidence: migration `a1c7e5d93f20`, `tests/test_review_case_lifecycle.py` 4 passed; full suite 173 passed; Ruff, format, `alembic check`, and `git diff --check` clean.
- T8 — Review case detail context and reviewer actions (assign/cancel); linked S2-S4; route: inline; status: complete; commit `c55ae35`; evidence: `tests/test_review_case_actions.py` 7 passed; full suite 180 passed; Ruff and format clean.

## Log
- L1 — User request, verbatim:
  > "en vez de uploader usemos submiter, empecemos definiendo los modelos que necesitamos, crea una rama nueva para aplicar estos cambios"
- L2 — Branch `feat/backoffice-submitter-review-models` created from `main`. Proposed model set agreed: roles `submitter`/`reviewer`/`admin`, `IntakeAttempt`, `ProcessingIssue`, `ReviewCase`, and document channel context.
- L3 — Implementation complete. Added `UserRole.SUBMITTER` and widened `users.role` to `varchar(32)`; added `IntakeChannel`, `IntakeStage`, `IntakeAttemptStatus`, `ProcessingIssueStage`, `ProcessingIssueSeverity`, `ReviewCaseStatus`, and `ReviewPriority`. New tables: `intake_attempts` (persists failed attempts with stage, error code, safe display message, and retryability), `processing_issues` (stage/severity/code without invoice text), and `review_cases` (one per processing run, with status, priority, assignee, resolution, and timestamps). Channel is stored on the intake attempt rather than the document because a retry can arrive through a different channel. Migration `f4a9c1d7b2e6`; upgrade, downgrade, and `alembic check` verified against PostgreSQL. Committed as `914eb95`.
- L4 — Added `require_reviewer` (reviewer or admin) and read endpoints: `GET /intake-attempts` and `GET /intake-attempts/{id}` (submitters see only their own attempts), `GET /processing-runs/{id}/issues`, `GET /review-cases` with `status` and `assigned_to_me` filters, and `GET /review-cases/{id}` including its issues. Submitter access to review cases and processing issues returns 403; unauthenticated requests return 401. Full suite 151 passed; Ruff, format, `alembic check`, and `git diff --check` clean. Writing side (recording attempts, issues, and review cases during ingest) was still pending at this point.
- L5 — Documentation updated: `README.md` now lists the new endpoints, the three roles, and the backoffice domain tables. The Postman collection gained a `05 - Backoffice` folder with six requests and two new variables (`intake_attempt_id`, `review_case_id`), mirrored as request YAML under `postman/collections/IDPP API/05 - Backoffice/`.
- L6 — Added `GET /documents` for reviewers and administrators, backed by `src/idpp/backoffice.py`. Each entry reports the submitting user, the latest run, and every correction with `detected_value`, `corrected_value`, `value_changed`, reviewer, and timestamp, plus `has_corrections` and `ai_value_modified` flags. A field the pipeline never detected reports `detected_value: null`. Supports `limit` and `offset`. Submitters receive 403. Tests: `tests/test_backoffice_documents.py` 7 passed; full suite 158 passed; Ruff, format, and `git diff --check` clean. README and Postman updated with the new request.
- L7 — Implemented the intake write side in `src/idpp/intake.py` and wired it into `POST /documents`. The attempt opens in its own transaction before ingestion, so a failure survives the request rollback and stays readable by the submitter with failed stage, error code, display-safe message, and retryability. On success the attempt is marked accepted inside the ingest transaction and linked to the document. A `needs_review` run opens a review case and records processing issues for the extraction and validation reason codes. `POST /documents` accepts an optional `channel` query parameter and returns `intake_attempt_id`. Tests: `tests/test_intake_recording.py` 9 passed; full suite 167 passed; Ruff and format clean.
- L8 — Added a review fixture invoice `tests/fixtures/documents/synthetic-review-invoice.pdf`, generated reproducibly by `scripts/make_review_fixture.py` with no extra dependencies. It has no issuer tax id and incoherent totals, so deterministic validation keeps the run in `needs_review` and a review case opens. Postman gained `Upload document needing review`, the `review_upload_file` variable, the `channel=web` query parameter on both upload requests, and `intake_attempt_id` capture. Tests: `tests/test_review_fixture.py` 2 passed; full suite 169 passed; Ruff, format, and `git diff --check` clean.
- L9 — Postman testing exposed lost corrections: every correction targeted the automated run, so each new run started from the original validation and earlier corrections disappeared. User approved anchoring review to the document. Migration `a1c7e5d93f20` moves `review_cases` from `processing_run_id` to `document_id` + `current_run_id` (unique per document, backfilled, duplicates dropped). Both correction endpoints now resolve the latest run of the document, accept optional `expected_run_id` and answer `409` when it is stale, and call `sync_review_case`, which resolves the case with `validation_completed` or reopens it. `GET /review-cases` returns `document_id` and `current_run_id`. Tests: `tests/test_review_case_lifecycle.py` 4 passed; full suite 173 passed; Ruff, format, `alembic check`, and `git diff --check` clean. Note: the local test database is the same database the dev server uses, so running the suite clears the data created through Postman.
- L10 — Added review case operation detail and actions. `GET /review-cases/{id}` now returns document/submitter context, `current_run` (validation included), `run_history`, `corrections`, and current-run issues. Added `POST /review-cases/{id}/assign` (CSRF, reviewer/admin, moves `open -> in_review`, audits `review_case_assigned`) and `POST /review-cases/{id}/cancel` (CSRF, audits `review_case_cancelled`; closed cases return 409). Postman correction request now includes optional `expected_run_id` (default `null`) so stale-run 409 can be exercised. Tests: `tests/test_review_case_actions.py` 7 passed; full suite 180 passed; Ruff and format clean. Admin “configuration” beyond user management and manual case resolve/reopen endpoints remain out of scope (not requested). Committed as `c55ae35`.
- L11 — Postman/YAML housekeeping: added `queryParams` to review/upload list requests and committed as `dc870cf`; synced ODD notes to reflect commits (no code changes).
