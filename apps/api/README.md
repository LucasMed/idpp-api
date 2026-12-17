# IDPP API

IDPP is an internal accounts-payable platform for receiving invoice documents, managing user access, and building an auditable processing workflow.

This application lives in `apps/api` within the IDPP monorepo. Unless noted
otherwise, run the commands below from the monorepo root so the root `.env` and
workspace Docker Compose files are found.

> **Current status:** The first vertical delivers local accounts, role-based access, private document intake, per-run page-text extraction with OCR evidence, an Ollama-backed structured-extraction path, and a standalone React backoffice. Extractions are validated deterministically per field, persisted as versioned field/validation rows, and exposed through review, correction, and hash-verification endpoints. The backoffice domain adds submitter/reviewer/admin roles with read access to intake attempts, processing issues, and review cases. The bounded local evaluation completes all three included cases with schema-valid results; it is not a production-accuracy claim.

## What is implemented

- Local administrator, reviewer, and submitter accounts with Argon2id password hashing.
- Revocable, server-side sessions using secure cookies and CSRF protection.
- Device Bearer sessions with opaque access and rotating refresh tokens, reuse detection, throttling, and server-side revocation.
- Administrator-only user management, including protection against disabling or demoting the last active administrator.
- PDF, JPEG, and PNG invoice intake with a configurable size limit, content-signature checks, SHA-256 metadata, and private local filesystem storage.
- Native PDF text extraction and Tesseract 5.5.5 OCR for scanned PDF pages and images.
- Pydantic-validated invoice-header and totals proposals through local Ollama using `qwen3.5:4b`.
- PostgreSQL records for users, cookie and device sessions, refresh-token rotation chains, login throttling, audit events, documents, processing runs, extracted pages, and evidence fragments.
- Alembic schema migrations and Docker Compose development/test database configurations.
- Standalone React + TypeScript + Vite backoffice in [`../backoffice/`](../backoffice/) for login, invoice intake, case review, corrections, verification, audit history, and user management.
- Backoffice read endpoints for intake attempts, processing issues, and the reviewer case queue.
- Deterministic recovery of unambiguous fields and taxes from explicitly labeled extracted text, without overriding provider proposals.

An upload creates a document and processing run, extracts and persists page text/evidence, then asks the configured local Ollama model for structured header and total candidates. Complete evidence with at least one candidate produces a `completed` run; partial page evidence can produce candidates from available pages but ends in `needs_review`. No usable evidence, an empty model response, or an unavailable/invalid provider response also ends in `needs_review`. Each returned candidate cites evidence references resolved to persisted page text or evidence fragments. Candidates are then validated deterministically per field and amount, persisted with an `accepted`, `needs_review`, or `not_found` state, and linked to a canonical validation snapshot. Human corrections create a new versioned processing run that preserves the original extraction.

## Technology

- Python 3.12
- FastAPI and Pydantic
- SQLAlchemy and PostgreSQL 17
- pypdf and pypdfium2 for PDF processing
- Tesseract OCR 5.5.5 for scanned content
- Ollama for local structured invoice extraction
- Alembic
- Argon2id (`argon2-cffi`)
- Docker Compose for local PostgreSQL services

## Quick start

### Prerequisites

- Python 3.12
- Docker with the Compose plugin
- Tesseract CLI 5.5.5 with the `spa` and `eng` language data installed and available on `PATH`
- Ollama running locally with the `qwen3.5:4b` model available

### 1. Configure the environment

Create a local environment file from the example:

```sh
cp .env.example .env
```

Edit `.env` before starting the database:

- Set `IDPP_DB_PASSWORD`.
- Set the same password in the credentials portion of `IDPP_DATABASE_URL`.
- Set `IDPP_CSRF_SECRET` to a secret of at least 32 characters.

`.env` is ignored by Git. Do not commit real credentials or secrets.

### 2. Install the project

```sh
python3.12 -m venv .venv
(cd apps/api && ../../.venv/bin/python -m pip install -e '.[dev]')
```

### 3. Start PostgreSQL and apply migrations

The development database listens on `127.0.0.1:55432` by default and stores data in a persistent Docker volume.

```sh
docker compose up -d --wait db
.venv/bin/alembic -c apps/api/alembic.ini upgrade head
```

### 4. Create the first administrator and run the API

The bootstrap command prompts for a username and password. It only creates an administrator when one is not already active.

```sh
.venv/bin/python -m idpp.bootstrap_admin
.venv/bin/uvicorn idpp.app:create_app --factory --reload
```

The API's health endpoint is `GET /healthz`.

## Configuration

Application settings use the `IDPP_` environment-variable prefix and are loaded from `.env`.

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `IDPP_DATABASE_URL` | Yes | — | SQLAlchemy PostgreSQL connection URL. |
| `IDPP_CSRF_SECRET` | Yes | — | Secret used to sign CSRF tokens; at least 32 characters. |
| `IDPP_STORAGE_ROOT` | No | `data/private-documents` | Root directory for private uploaded files. |
| `IDPP_MAX_UPLOAD_BYTES` | No | `26214400` (25 MiB) | Maximum size of one uploaded document. Must be positive. |
| `IDPP_SESSION_TTL_SECONDS` | No | `28800` | Session lifetime in seconds; accepted range is 300–86400. |
| `IDPP_COOKIE_SAMESITE` | No | `lax` | Session-cookie policy: `lax` or `strict`. |
| `IDPP_SESSION_COOKIE_NAME` | No | `idpp_session` | Name of the authenticated session cookie. |
| `IDPP_LOGIN_NONCE_COOKIE_NAME` | No | `idpp_login_nonce` | Name of the pre-login CSRF nonce cookie. |
| `IDPP_DEVICE_ACCESS_TOKEN_TTL_SECONDS` | No | `900` | Device Bearer access-token lifetime in seconds; accepted range is 30–3600. |
| `IDPP_DEVICE_REFRESH_TOKEN_TTL_SECONDS` | No | `2592000` (30 days) | Device refresh-token lifetime in seconds; accepted range is 300–31536000. |
| `IDPP_DEVICE_LOGIN_MAX_ATTEMPTS` | No | `5` | Failed device logins per username allowed in one throttling window; accepted range is 1–100. |
| `IDPP_DEVICE_LOGIN_WINDOW_SECONDS` | No | `900` | Device login throttling window in seconds; accepted range is 1–86400. |
| `IDPP_INVOICE_PROVIDER` | No | `ollama` | Invoice extraction provider selection. Only `ollama` is supported today; an unknown value fails at startup. |
| `IDPP_OLLAMA_BASE_URL` | No | `http://localhost:11434` | Local Ollama HTTP endpoint; only loopback hosts are accepted, and redirects are rejected. |
| `IDPP_OLLAMA_MODEL` | No | `qwen3.5:4b` | Ollama model used to propose structured invoice fields. |
| `IDPP_OLLAMA_TIMEOUT_SECONDS` | No | `120` | Maximum wait for one structured extraction request; accepted range is 1–600 seconds. |
| `IDPP_DB_PASSWORD` | Compose | — | Password required by the development PostgreSQL service. |
| `IDPP_DB_PORT` | Compose | `55432` | Host port for the development database. |
| `IDPP_TEST_DB_PORT` | Test Compose | `55433` | Host port for the disposable test database. |
| `TEST_DATABASE_URL` | Tests | — | Connection URL for the disposable PostgreSQL test database. |

See [`../../.env.example`](../../.env.example) for the workspace's local-development variables. The test database has a separate Compose file and does not use the development database's persistent volume.

## API

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/healthz` | Public | Health check. |
| `GET` | `/auth/login-csrf` | Public | Issues the pre-login CSRF token and nonce cookie. |
| `POST` | `/auth/login` | Public + pre-login CSRF | Authenticates a user and creates a cookie session. The returned `user` includes its effective `permissions` as permission-code strings. |
| `POST` | `/auth/device/login` | Public | Authenticates a user and creates a device Bearer session. Returns `token_type`, `user`, `access_token`, `access_expires_at`, `refresh_token`, and `refresh_expires_at`; sets no cookie and requires no CSRF token. Repeated failures return `429` with `Retry-After`. |
| `POST` | `/auth/device/refresh` | Public | Accepts `refresh_token` and rotates the device session to a new access/refresh pair. Returns the same shape as device login. Invalid, expired, revoked, or reused tokens return `401`. |
| `POST` | `/auth/device/logout` | Bearer-authenticated | Revokes the current device session family and its refresh tokens and records an audit event. |
| `GET` | `/auth/csrf` | Authenticated | Returns the CSRF token for the current cookie session. |
| `GET` | `/auth/me` | Authenticated | Returns the current user's public account details and effective `permissions` as permission-code strings, recalculated from the active assigned role. Accepts a cookie session or Bearer token. |
| `POST` | `/auth/logout` | Authenticated + CSRF (cookie) | Revokes the current session. |
| `POST` | `/documents` | Authenticated + CSRF | Uploads a document, persists page text/evidence, validates structured invoice candidates, and returns field states with canonical hashes. Optional `channel` query parameter; the response includes `intake_attempt_id`. |
| `POST` | `/processing-runs/{id}/corrections` | Authenticated + CSRF | Records a reviewer correction as a new versioned processing run. The correction is always applied on the latest run of the document, so successive corrections accumulate. Optional `source` is `human` (default) or `derived_accepted`; optional `expected_run_id` returns `409` when the document changed since it was loaded. |
| `POST` | `/processing-runs/{id}/corrections/batch` | Authenticated + CSRF | Previews are confirmed by the browser through one request that records multiple field corrections in one linked versioned run. Same latest-run and `expected_run_id` behavior. |
| `GET` | `/processing-runs/{id}` | Authenticated | Returns the current processing status, validation fields, correction version, and canonical hashes. |
| `GET` | `/processing-runs/{id}/verification` | Authenticated | Recomputes extraction, validation, and manifest digests and reports whether each snapshot matches. |
| `GET` | `/admin/users` | Administrator | Lists user accounts. |
| `POST` | `/admin/users` | Administrator (`users:manage`) | Creates a user account with an active built-in or custom role. Reviewer/submitter and custom-role passwords are generated when omitted and returned once as `temporary_password`; supplied temporary passwords must be at least 12 characters. Administrator accounts still require a password. Assigning a role that grants permissions the actor does not hold returns `403`. |
| `GET` | `/admin/audit-events` | Administrator | Lists audit events newest first. Supports `actor_user_id`, `target_type`, `target_id`, `action`, inclusive `from`/`to` ISO-8601 date filters, `limit` (1-100), and `offset`. |
| `GET` | `/admin/permissions` | Administrator | Lists the application-defined permission catalog. |
| `GET` | `/admin/roles` | Administrator | Lists built-in and custom roles with active status and assigned permissions. |
| `POST` | `/admin/roles` | Administrator + CSRF | Creates a custom role from fixed catalog permission codes. Custom roles cannot receive `roles:manage`. |
| `PATCH` | `/admin/roles/{code}` | Administrator + CSRF | Updates a role name, description, permissions, or active status. The built-in `admin` role cannot lose `roles:manage` or be deactivated; deactivation with active assigned users returns `409`. |
| `PATCH` | `/admin/users/{id}` | Administrator (`users:manage`) | Updates a user's account, role, or active status. A role must exist and be active before it can be assigned, reactivating an account also requires its role to be active, and assigning a role that grants permissions the actor does not hold returns `403`. |
| `POST` | `/admin/users/{id}/revoke-sessions` | Administrator + CSRF | Revokes every active session for the target account and records an audit event. |
| `POST` | `/admin/users/{id}/reset-password` | Administrator + CSRF | Sets a temporary password of at least 12 characters, enables forced change, revokes sessions, and records an audit event. |
| `POST` | `/auth/change-password` | Authenticated + CSRF (cookie) | Verifies the current password, sets a new password of at least 12 characters, clears forced-change state, revokes all cookie and device sessions, and clears the current session cookie; sign in again with the new password. |
| `GET` | `/intake-attempts` | Authenticated | Lists upload attempts. Submitters see only their own; reviewers and administrators see all. Optional `status` filter and `limit`. |
| `GET` | `/intake-attempts/{id}` | Authenticated | Returns one upload attempt, including the failed stage, error code, safe display message, and retryability. |
| `GET` | `/processing-runs/{id}/issues` | Reviewer or administrator | Lists the problems detected for a processing run. |
| `GET` | `/review-cases` | Reviewer or administrator | Lists review cases. Optional `status` and `assigned_to_me` filters. |
| `GET` | `/review-cases/{id}` | Reviewer or administrator | Returns one review case with document/submitter context, `current_run` (including validation), run history, corrections, and current-run issues. |
| `POST` | `/review-cases/{id}/assign` | Reviewer or administrator + CSRF | Assigns the case to the current reviewer and moves `open` cases to `in_review`. Closed cases return `409`. |
| `POST` | `/review-cases/{id}/cancel` | Reviewer or administrator + CSRF | Cancels an open/in-review case. Closed cases return `409`. |
| `POST` | `/review-cases/{id}/resolve` | Reviewer or administrator + CSRF | Manually resolves an open/in-review case with a controlled resolution code and optional 500-character note. Requires `expected_run_id` and `expected_updated_at`; stale state returns `409`. |
| `POST` | `/review-cases/{id}/reopen` | Reviewer or administrator + CSRF | Reopens a resolved case with a controlled reason and optional 500-character note. Requires `expected_run_id` and `expected_updated_at`; stale state or a non-resolved case returns `409`. |
| `GET` | `/documents` | Reviewer or administrator | Lists processed documents with the submitting user, run summary, and every correction, including whether the corrected value differs from the value the pipeline detected. Supports `limit` and `offset`. |

All state-changing authenticated operations derive the actor from the validated server-side session. The client cannot choose the audit actor.

Mutating endpoints marked `+ CSRF` require `X-CSRF-Token` only for cookie-authenticated requests. Requests authenticated with `Authorization: Bearer <access_token>` are exempt and must not use the cookie/CSRF flow. When an `Authorization` header is present, the API resolves the actor from that header instead of the session cookie.

A ready-to-run Postman collection is included in `postman/idpp.postman_collection.json`. It stores cookie-session/CSRF values and device Bearer tokens in collection variables and covers the cookie and device auth flows, upload, correction, verification, and backoffice read flows.

## Authentication and authorization

- Passwords are hashed with Argon2id; raw passwords are not stored.
- Cookie session tokens are random, stored in the database as hashes, expire according to `IDPP_SESSION_TTL_SECONDS`, and can be revoked.
- Device sessions use opaque random Bearer tokens (no JWT), stored only as SHA-256 hashes. Access tokens expire after `IDPP_DEVICE_ACCESS_TOKEN_TTL_SECONDS` (default 15 minutes) and refresh tokens after `IDPP_DEVICE_REFRESH_TOKEN_TTL_SECONDS` (default 30 days). Device tokens and secrets are never written to logs, audit details, or error payloads.
- Device refresh rotation is single-use: each refresh issues a new access/refresh pair, marks the previous refresh token rotated, and invalidates the previous access token. Presenting an already-rotated refresh token returns `401`, revokes the whole session family (including its current access and refresh tokens), and records a `device_refresh_reuse_detected` audit event.
- Device login success, refresh, refresh-reuse detection, and logout record `device_login`, `device_refresh`, `device_refresh_reuse_detected`, and `device_logout` audit events for the user.
- Device login throttles repeated failures per normalized username: after `IDPP_DEVICE_LOGIN_MAX_ATTEMPTS` failed logins within `IDPP_DEVICE_LOGIN_WINDOW_SECONDS`, attempts return `429` with `Retry-After` until the window expires. A successful login clears the failure count.
- Device logout, password change, admin session revocation, password reset, and account disabling revoke device session families and their refresh tokens in addition to cookie sessions.
- Device sessions with `must_change_password=true` can only call `/auth/me`, `/auth/change-password`, `/auth/device/logout`, and `/auth/device/refresh` until the temporary password is changed; after a successful password change all sessions are revoked and the user must sign in again.
- Session cookies are `Secure` and `HttpOnly`; the session cookie's `SameSite` policy is configurable.
- Mutating authenticated requests require a valid `X-CSRF-Token` only for cookie sessions; Bearer requests are exempt.
- Accounts carry one built-in or custom active role: built-ins are `submitter`, `reviewer`, and `admin`.
- Submitters upload documents and can read only their own intake attempts.
- Reviewers and administrators read processing issues and review cases.
- Administrators manage accounts. Reviewers and submitters cannot manage users or roles.
- Role assignment never escalates beyond the actor: an account holding `users:manage` can only assign roles whose permissions it also holds, so a custom role cannot grant `admin` or any broader role.
- New reviewer and submitter accounts must replace the system-generated temporary password before using other authenticated API operations. The creation response returns it once; it is not included in user listings or public account responses. Password-change-required sessions can only access the password-change flow, session information, or logout.
- Disabling an account revokes its active sessions. The last active administrator cannot be disabled or demoted.
- Audit events distinguish authenticated human actors from system actions such as initial administrator bootstrap.

## Backoffice domain

- `intake_attempts` records every submission attempt, including failed ones, with channel (`web`, `mobile`, `api`), status, failed stage, error code, a display-safe message, and retryability.
- `processing_issues` records problems per processing run with stage, severity, code, and a display-safe message. No issue field stores complete invoice text.
- `review_cases` holds one reviewer queue entry per document with `document_id`, `current_run_id`, status, priority, assigned reviewer, resolution code, and timestamps. The case follows the latest run: it resolves with `validation_completed` when the current run completes and reopens when a later correction needs review again. A confirmed human correction can clear source-extraction blockers once all required fields and validation checks pass; unresolved fields or tax checks keep the run and case in review.
- Manual resolution is limited to `open` and `in_review` cases. Resolution codes are `manual_review`, `duplicate`, `false_positive`, and `other`; notes are limited to 500 characters. Manual reopening is limited to `resolved` cases and accepts `correction_needed`, `incorrect_resolution`, or `new_evidence` as the controlled reason. Successful actions append audit events and include `resolution_note`, `reopen_reason`, and `reopen_note` in case responses.
- `GET /documents` lists processed documents for reviewers and administrators. Each entry reports the submitting user, the latest run, and every correction with its `detected_value`, `corrected_value`, `value_changed` flag, reviewer, and timestamp. A field the pipeline never detected reports `detected_value: null`.
- `POST /documents` accepts an optional `channel` query parameter (`web` by default) and returns `intake_attempt_id`. The attempt is opened in its own transaction before ingestion, so a failed upload stays visible to the submitter with its failed stage, error code, safe message, and retryability.
- A run that ends in `needs_review` opens a review case and records processing issues for the extraction reason code and the validation reason code.

## Document intake and storage

- Accepted extensions are `.pdf`, `.jpg`, `.jpeg`, and `.png`.
- The detected file signature must match the extension; the client-declared MIME type is not trusted.
- Uploads are bounded by `IDPP_MAX_UPLOAD_BYTES` and oversized requests return HTTP `413`.
- Files receive server-generated UUID-based storage keys; uploaded filenames are metadata, not storage paths.
- Files are stored outside public application assets under `IDPP_STORAGE_ROOT`. Directories are created with owner-only permissions, and storage symlinks are rejected.
- The original-byte SHA-256 digest, detected MIME type, size, filename, uploader, and storage reference are recorded.
- Native-text PDF pages use pypdf directly; pages without useful native text and image uploads use Tesseract 5.5.5.
- Extracted page text and evidence fragments are stored per processing run in PostgreSQL. OCR word evidence includes normalized page coordinates and confidence; native PDF evidence does not invent coordinates.
- Each run's canonical extraction snapshot includes its pages and evidence. `processing_runs.extraction_sha256` detects later changes to the persisted snapshot.
- Structured extraction reads the persisted run evidence and never reopens the original or invokes PDF/OCR libraries again. The model can return only field values and evidence-reference IDs; page numbers, source text, and coordinates in the API response are resolved from stored evidence.
- The Ollama adapter disables proxy auto-detection and rejects all HTTP redirects so invoice evidence stays on the configured loopback endpoint.
- A mixed document with any page lacking usable text remains `needs_review`, even when candidates can be extracted from other pages. No usable evidence, an empty model response, or provider failure is a terminal review outcome, not a lingering `processing` run.
- Candidate fields are validated deterministically before acceptance. Each field carries an `accepted`, `needs_review`, or `not_found` state; monetary values are parsed in Argentine or US notation into decimal strings, and `subtotal + tax_total == total` plus the tax breakdown sum must be coherent. The validation payload also exposes `required_fields`, `missing_fields` (absent required data a reviewer must complete), and `needs_review_fields` (values obtained but rejected with a reason code), and every field row carries a `required` flag. A missing monetary field includes an advisory `suggestion` derived deterministically from an accepted tax breakdown (`tax_breakdown_taxable_base_sum`, `tax_breakdown_amount_sum`, `subtotal_plus_tax_total`), carrying its `basis`, `based_on`, and inherited `evidence_refs`; suggestions never change the run outcome and are persisted only when a reviewer confirms them.
- Validated fields, tax breakdowns, and validation results are persisted per processing run with their evidence references. A human correction creates a linked `human_correction` run with its own validation snapshot; the original run and its fields remain unchanged. Corrections accept an optional `source`: `human` (default) for a typed value, `derived_accepted` when the reviewer confirms a derived suggestion; the recorded source is carried on the corrected field and the audit event.
- Each validation snapshot and run manifest has a versioned SHA-256 digest. `GET /processing-runs/{id}/verification` recomputes them to detect later changes; this is tamper detection, not immutability or protection from privileged database access.
- Direct image uploads are decoded with an explicit 40M-pixel ceiling, in addition to Pillow's decompression-bomb guard.
- Extraction records contain source text. The application does not write complete extracted text to logs or error messages, and no automatic retention policy is applied.
- A failed database write triggers cleanup of the newly stored file.

There is not yet a public endpoint for reading extracted pages. Later extraction stages can load the stored evidence by processing run without reopening the original file.

## Bounded evaluation

The current evaluation uses the dataset in [`evaluation/invoice_dataset.json`](evaluation/invoice_dataset.json) and the evaluator in [`scripts/evaluate_invoice_dataset.py`](scripts/evaluate_invoice_dataset.py).

The latest run is recorded in [`evaluation/reports/t6-native-fallback-2026-12-08.json`](evaluation/reports/t6-native-fallback-2026-12-08.json):

- Native-text PDF: 9/9 expected fields, `completed`.
- Scanned PDF: 7/7 expected fields, `completed`.
- Scanned image: 7/7 expected fields, `completed`.
- Schema-valid cases: 3/3.
- Average field accuracy: 1.0.
- Average latency: 9,271.66 ms.

This is a bounded local result over one native-text PDF and two OCR inputs. It does not establish production accuracy or production readiness.

## Database and migrations

The current schema covers:

- `users` and `auth_sessions` (cookie and device sessions)
- `device_refresh_tokens` — each token references its device session, which acts as the rotation family; rows track expiry, `rotated_at`, and `revoked_at`.
- `device_login_attempts` — per-username failed login count and window start for device login throttling.
- `audit_events`
- `documents`
- `processing_runs`
- `extracted_pages`
- `evidence_fragments`
- `intake_attempts`
- `processing_issues`
- `review_cases`

Schema changes are managed with Alembic. Apply migrations with:

```sh
.venv/bin/alembic -c apps/api/alembic.ini upgrade head
```

## Tests and checks

The test suite requires PostgreSQL. **Only use a disposable test database:** the test fixtures run migrations and clear all tables in the database named by `TEST_DATABASE_URL`. Never point this variable at a development or production database.

The easiest way to run tests is the wrapper script. It starts the existing isolated PostgreSQL 17 Compose service under a unique project name, allocates a localhost port, sets `TEST_DATABASE_URL` only for pytest, and removes the container and its data when the test process exits:

```sh
scripts/test-postgres.sh
```

Pass pytest arguments to run a subset:

```sh
scripts/test-postgres.sh apps/api/tests/test_auth_rbac_edges.py -k csrf
```

The script requires a local Docker context, the `postgres:17-alpine` image already present locally, and dependencies installed in `.venv`. It does not pull images automatically; if needed, fetch the image explicitly with `docker pull postgres:17-alpine`.

For manual runs, start the isolated test database. It binds to localhost and has no persistent volume:

```sh
docker compose -f compose.test.yaml up -d --wait
```

If you override `IDPP_TEST_DB_PORT`, use the same port in `TEST_DATABASE_URL` below.

Run the tests:

```sh
TEST_DATABASE_URL=postgresql+psycopg://idpp_test:idpp-test-only@127.0.0.1:55433/idpp_test \
  .venv/bin/python -m pytest -c apps/api/pyproject.toml
```

Remove the test database container and discard its data:

```sh
docker compose -f compose.test.yaml down --volumes
```

Static checks:

```sh
(cd apps/api && ../../.venv/bin/ruff check .)
(cd apps/api && ../../.venv/bin/ruff format --check .)
```

## Scope and roadmap

The current MVP targets one internal accounts-payable team. Multi-organization support, OIDC/SSO, cloud object storage, and immutable storage are not included.

Future work includes expanding the evaluation dataset and establishing production-readiness criteria. The current bounded evaluation does not establish production accuracy.

Planned next backoffice features:

- Admin configuration beyond user management (no configuration endpoints yet).
- Manual reviewer endpoint/action to resolve or reopen a review case. Cases currently resolve or reopen automatically from validation/correction outcomes; cancellation is already available.

## License

See [`../../LICENSE`](../../LICENSE) for license terms.
