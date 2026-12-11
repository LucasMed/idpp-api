# IDPP

IDPP is a monorepo for invoice document processing. Applications live under
`apps/`; the API is the first application migrated into the workspace.

| Application | Path | Status |
|---|---|---|
| API | [`apps/api/`](apps/api/) | Implemented |
| Backoffice | `apps/backoffice/` | Planned |
| Client portal | `apps/client-portal/` | Planned |
| Mobile | `apps/mobile/` | Planned |

The API's features, setup instructions, and test commands are documented in
[`apps/api/README.md`](apps/api/README.md). Workspace-level Docker Compose files,
`.env.example`, and the PostgreSQL test runner remain at the repository root.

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

See the API guide for environment configuration and prerequisites, including
PostgreSQL, Tesseract, and Ollama.
