# Administrative Audit Log Access

Objective: Add read-only, administrator-only audit log access for issue #15.
Branch: feat/audit-log-access
Delivery strategy: work units, one feature branch
Test runner: .venv/bin/pytest apps/api/tests/test_admin_audit_events.py

## Specs

S1: GitHub issue #15 is the authorized epic; this increment implements its administrative audit-log access scope only.
S2: `GET /admin/audit-events` is available only to administrators.
S3: The endpoint supports filters for `actor_user_id`, `target_type`, `target_id`, `action`, `from`, `to`, and pagination with `limit`/`offset`.
S4: `action` filters `AuditEvent.event_type`; `target_type` and `target_id` filter the target fields; `from`/`to` filter `occurred_at` inclusively.
S5: `from` must be earlier than or equal to `to`; otherwise return HTTP 422.
S6: Results are ordered by `occurred_at` descending and return `limit` 1-100, default 50; `offset` is non-negative.
S7: Each event exposes stable identity and audit fields: `id`, `actor_type`, `actor_user_id`, `actor_username`, `actor_system`, `action`, `target_type`, `target_id`, `details`, and `occurred_at`.
S8: Human actors resolve to usernames without exposing password hashes or session tokens; system actors expose only `actor_system`.
S9: Authentication and authorization remain server-derived and default-deny; reviewers and submitters receive HTTP 403.
S10: README and Postman document the endpoint and filters.
S11: PostgreSQL-backed tests cover authorization, each filter family, date range validation, pagination, ordering, and safe actor representation.

## Tasks

- [x] T1: Add RED tests for administrator audit-log access. Linked S2-S9, S11.
- [x] T2: Implement query filtering and response payload. Linked S3-S8.
- [x] T3: Update API README and Postman collection. Linked S10.
- [x] T4: Run focused and full verification. Linked S1-S11.
- [x] T5: Add an administrator-only Audit log backoffice page. Linked S2, S9-S10.

## Log

L2: "Audit log access: endpoints filtrables por actor, target, action y date"
L3: RED confirmed: 3 audit-log tests failed with 404 because the endpoint was absent.
L4: GREEN: focused audit-log tests passed 3/3 after implementing the endpoint.
L5: Ruff passed; Postman JSON validated; the full API suite passed 191/191.
L6: Independent recheck found and fixed nested sensitive-detail redaction, mixed timezone comparison, and missing Postman filters.
L7: Backoffice audit UI added as a separate administrator-only navigation entry; typecheck, lint, and build passed.
