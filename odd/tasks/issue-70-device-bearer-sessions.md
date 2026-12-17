# Device Bearer Sessions (issue #70)

Objective: deliver Phase 0A issue #70 from epic #69: device Bearer sessions with rotating refresh tokens, revocation integration, CSRF exemption, throttling, audit events, tests, and docs.
Branch: feat/issue-70-device-bearer-sessions
Delivery strategy: single feature branch, work-unit commits
Test runner: scripts/test-postgres.sh apps/api/tests

## Specs

S1: Implement GitHub issue #70; cookie session and CSRF behavior plus backoffice behavior stay unchanged.
S2: Add separate device endpoints `/auth/device/login`, `/auth/device/refresh`, and `/auth/device/logout`; tokens are opaque random values stored only as SHA-256 hashes. Default access ~15 minutes and refresh ~30 days, configurable through `IDPP_*` settings.
S3: Single-use refresh rotation issues a new pair and invalidates the previous refresh token; presenting an already-rotated refresh token revokes the whole session family and records an audit event.
S4: Server-side revocation is wired into device logout, password change, admin session revocation, and account disabling.
S5: Resolve `AuthenticatedActor` from `Authorization: Bearer` in addition to the session cookie, reusing use cases, permission checks, and role logic. CSRF is required only for cookie-authenticated mutating requests; Bearer requests are exempt.
S6: Preserve `must_change_password` restrictions for device tokens: only `/auth/me`, `/auth/change-password`, `/auth/device/logout`, and `/auth/device/refresh` are allowed until the password is changed.
S7: Add device login throttling and audit events for device login, refresh, refresh-reuse detection, and logout. Tokens and secrets never appear in logs, audit details, or error payloads.
S8: Pytest coverage for login, refresh, rotation, reuse detection, expiry, revocation integration, must-change-password restrictions, and CSRF exemption for Bearer requests.
S9: Update OpenAPI (route schemas) and `apps/api/README.md` with flow, endpoints, and configuration.

## Tasks

- [x] T1: Add feature doc and migration/model changes for device sessions, refresh tokens, and login throttle. Linked S2-S3, S7. Commit `c37c826`.
- [x] T2: Add application ports and device auth use cases (login, refresh, logout, bearer authentication). Linked S2-S7. Commit `c37c826`.
- [x] T3: Wire HTTP endpoints, Bearer resolution, CSRF exemption, and revocation integration. Linked S2-S6. Commit `a61ed58`.
- [x] T4: Add integration and use-case tests for all required flows. Linked S8.
- [x] T5: Update README and verify focused plus full suites. Linked S9.

## Log

L1: "ok podemos empezar con la API, afecta en algo las otras issues de la API, digamos si es mejor empezar con esta implementación o es conveniente terminar las issues de la API que ya estaban?"
L2: Decision: start with issue #70; no other open API issue is pending or blocking (issue #35 layered architecture roadmap is delivered; #67/#68 are backoffice-only; #33/#19 are independent backlog).
L3: Delivered persistence/application core in `c37c826` and HTTP endpoints/Bearer resolution/CSRF exemption in `a61ed58`.
L4: Focused RED/GREEN: `apps/api/tests/test_device_sessions.py` 11 passed; full API suite 296 passed; `ruff check` and `ruff format --check` clean.
L5: Risk: item 2 (Bearer auth, token rotation, revocation, and throttling security behavior).
