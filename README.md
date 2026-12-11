# IDPP

IDPP is a monorepo for invoice document processing. Applications live under
`apps/`; the API and operations backoffice are implemented in the workspace.

| Application | Path | Status |
|---|---|---|
| API | [`apps/api/`](apps/api/) | Implemented |
| Backoffice | [`apps/backoffice/`](apps/backoffice/) | Implemented |
| Client portal | `apps/client-portal/` | Planned |
| Mobile | `apps/mobile/` | Planned |

The API's features, setup instructions, and test commands are documented in
[`apps/api/README.md`](apps/api/README.md). Workspace-level Docker Compose files,
`.env.example`, and the PostgreSQL test runner remain at the repository root.
For backoffice-specific startup steps and development commands, see
[`apps/backoffice/README.md`](apps/backoffice/README.md).

## Local setup

Run commands from the repository root unless a step says otherwise:

```sh
cp .env.example .env
python3.12 -m venv .venv
(cd apps/api && ../../.venv/bin/python -m pip install -e '.[dev]')
docker compose up -d --wait db
.venv/bin/alembic -c apps/api/alembic.ini upgrade head
.venv/bin/python -m idpp.bootstrap_admin
.venv/bin/uvicorn idpp.app:create_app --factory --reload
```

In a second terminal, start the backoffice development server:

```sh
cd apps/backoffice
npm ci
npm run dev
```

The Vite server proxies authenticated API requests to `http://127.0.0.1:8000`
so the backoffice and API share an origin during development.

See the API guide for environment configuration and prerequisites, including
PostgreSQL, Tesseract, and Ollama.
