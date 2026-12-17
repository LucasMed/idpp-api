# IDPP Backoffice

The backoffice is the internal operations interface for invoice intake and
review. Run it alongside the FastAPI service; Vite proxies API requests so the
browser uses one origin for the app, session cookies, and CSRF-protected actions.

## Quick start

### Prerequisites

- Node.js `20.19+` or `22.12+`, with npm.
- Python 3.12 and Docker Compose for the API and PostgreSQL.
- Tesseract 5.5.5 with `spa` and `eng` language data, plus Ollama with the
  configured invoice model, to process uploaded documents.

For backend details and all configuration options, see the
[API setup guide](../api/README.md).

### 1. Configure and start the API

Run these commands from the **repository root**. On a first setup, copy the
example environment file only if `.env` does not already exist:

```sh
cp .env.example .env
```

Set `IDPP_DB_PASSWORD`, the matching password in `IDPP_DATABASE_URL`, and a
private `IDPP_CSRF_SECRET` of at least 32 characters in `.env` before starting
the database.

Then install the API, start PostgreSQL, apply migrations, and create the first
administrator:

```sh
python3.12 -m venv .venv
(cd apps/api && ../../.venv/bin/python -m pip install -e '.[dev]')
docker compose up -d --wait db
.venv/bin/alembic -c apps/api/alembic.ini upgrade head
.venv/bin/python -m idpp.bootstrap_admin
```

The bootstrap command prompts you to create the first administrator; use that
account to sign in.

In this terminal, start the API and leave it running:

```sh
.venv/bin/uvicorn idpp.app:create_app --factory --reload
```

Confirm that the API is ready at `http://127.0.0.1:8000/healthz` and returns
`{"status":"ok"}`.

### 2. Start the backoffice

Open a second terminal:

```sh
cd apps/backoffice
npm ci
npm run dev
```

Open the local URL printed by Vite (by default
[`http://localhost:5173`](http://localhost:5173)) and sign in with the
administrator created above.

## Architecture and layer boundaries

The backoffice follows a lightweight layered structure adapted from Clean
Architecture:

| Layer | Location | Responsibility |
|---|---|---|
| Domain | `src/domain/` | Pure rules, permission policy, view models, and formatting helpers. No React, browser/fetch APIs, or infrastructure imports. |
| Application | `src/application/` | Plain-function use cases, gateway ports, and payload types. Depends only inward on domain and shared types. |
| Interfaces | `src/interfaces/`, `src/pages/`, `src/components/` | React pages, controller hooks, presenters, and status components. Calls use cases through ports; no direct infrastructure imports. |
| Infrastructure | `src/infrastructure/` | Typed HTTP client plus feature gateways and DTO mapping. |
| App | `src/App.tsx` | Composition root that wires infrastructure gateways into page ports and owns the shell and routing. |

Dependencies point inward: `app -> interfaces -> application -> domain` and
`app -> infrastructure -> application`. `src/App.tsx` stays the only wiring
point that composes infrastructure gateways with pages. The API remains the
authorization and validation boundary; frontend domain rules are presentation
and UX helpers, not server-side security controls.

`npm run check:boundaries` runs `scripts/check-boundaries.mjs`. It fails if
production files under `src/domain/` or `src/application/` import React, fetch
libraries, browser globals, or infrastructure/presentation layers, or if
presentation folders import `src/infrastructure/`. `npm test` includes the same
boundary test alongside unit tests for domain rules, use cases, and controller
hooks using fake gateways.

## Development commands

Run these from `apps/backoffice/`:

| Command | Purpose |
|---|---|
| `npm run dev` | Start the Vite development server. |
| `npm run typecheck` | Run the TypeScript project check. |
| `npm run lint` | Lint the React and TypeScript source. |
| `npm run check:boundaries` | Verify layer dependency boundaries. |
| `npm test` | Run the boundary check and Vitest test suite once. |
| `npm run build` | Type-check and create production assets in `dist/`. |
| `npm run preview` | Preview the production build locally. |

## API connection

In development, Vite proxies `/auth`, `/admin`, `/documents`,
`/processing-runs`, `/review-cases`, `/intake-attempts`, and `/healthz` to
`http://127.0.0.1:8000`. To use another API address, set
`VITE_API_PROXY_TARGET`, for example:

```sh
VITE_API_PROXY_TARGET=http://127.0.0.1:9000 npm run dev
```

Production must serve the compiled frontend and reverse proxy those same paths
to FastAPI on the **same origin**. The repository does not currently include a
production web-server configuration; the hosting environment must provide this
proxy.

## Workflows and access

| Effective permissions | Main workflows |
|---|---|
| `documents:upload`, `intake_attempts:read_own` | Upload documents and review their own intake attempts. |
| `review_cases:read`, `documents:read_all`, `documents:correct`, `processing_runs:verify` | Work the review queue, inspect documents, make versioned corrections, and verify processing integrity. Each capability can be assigned independently. |
| `users:read`, `users:manage`, `roles:manage`, `audit:read` | View/manage accounts, configure roles, and read the administrative audit log. New reviewer/submitter accounts receive a generated password that is shown once and can be copied from the account-creation screen. |

The login response and `GET /auth/me` return the authenticated user's effective
permission codes. The backoffice uses those codes to show permitted navigation
and actions instead of inferring access from role names. The API remains the
authorization boundary; frontend visibility is only a usability aid.

### Role and permission management

Administrators manage the role catalog from **Roles & permissions** (`#/roles`).
The page lists every role with its permissions and status, and lets an
administrator:

- create a custom role from the fixed application permission catalog;
- rename a role, change its description, and assign or remove its permissions;
- activate or deactivate a role.

Permissions are defined by the API; the backoffice cannot create arbitrary
permission identifiers. The built-in `admin` role keeps `roles:manage` and
cannot be deactivated, and no other role can receive `roles:manage`. The page
lets an administrator edit the permissions of custom roles and of the built-in
`reviewer` and `submitter` roles; the protected `admin` role's permission set is
not editable from this page. A role can only be deactivated after every active
account assigned to it has been moved to another role; otherwise the API rejects
the change with a conflict and the page shows the error.

**User management** only offers active roles for new or updated accounts. An
account that still points at a deactivated role shows that role as unavailable
until an administrator assigns an active one.

## Session and document security

- Session credentials use the API's HttpOnly cookie; the frontend does not put
  session tokens in `localStorage` or `sessionStorage`.
- The CSRF token is kept in application memory and sent with state-changing API
  requests.
- Uploaded files remain private and are displayed through authenticated API
  routes.
- The default local file-storage path is `data/private-documents`; keep `.env`,
  database credentials, and uploaded files out of version control.

## Troubleshooting

| Symptom | Check |
|---|---|
| Backoffice reports it cannot reach the API | Verify the API is running and `GET http://127.0.0.1:8000/healthz` responds. If needed, set `VITE_API_PROXY_TARGET`. |
| Login is rejected | Use the administrator account created by `idpp.bootstrap_admin`; check that the database is running and migrations were applied. |
| Upload processing fails | Check that Tesseract and the required language data are installed, and that Ollama is running with the configured model. |
| Dependencies or build are out of date | From this directory, run `npm ci`, then `npm run typecheck`, `npm run lint`, and `npm run build`. |

For PostgreSQL, OCR, Ollama, and API test setup, continue with the
[API setup guide](../api/README.md).
