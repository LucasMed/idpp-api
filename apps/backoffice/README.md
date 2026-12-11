# IDPP Backoffice

The backoffice is a React + TypeScript application built with Vite. It uses the
API's existing server-side sessions and CSRF protection; session credentials
are held in HttpOnly cookies, and the CSRF token is kept in memory only.

## Local development

Start the API by following the setup guide in [`../api/README.md`](../api/README.md),
then run the backoffice from this directory:

```sh
npm ci
npm run dev
```

Vite proxies `/auth`, `/admin`, `/documents`, `/processing-runs`,
`/review-cases`, `/intake-attempts`, and `/healthz` to
`http://127.0.0.1:8000`. Set `VITE_API_PROXY_TARGET` in the environment to use a
different local API address.

The production deployment must serve the compiled Vite assets and reverse
proxy those same API paths to FastAPI on the same origin. This preserves the
existing cookie and CSRF model without storing authentication tokens in browser
storage.

## Checks

```sh
npm run typecheck
npm run lint
npm run build
```

## Included workflows

- Role-aware overview, document register, review queue, and account navigation.
- Private PDF/image previews, deterministic validation details, and integrity
  verification.
- Versioned batch corrections with a confirmation preview and expected-run
  concurrency check.
- Auditable case assignment/cancellation, processing history, and administrator
  account management.
