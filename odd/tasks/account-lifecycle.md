# Administrative Account Lifecycle

Objective: Add account lifecycle controls and temporary-password forced change for issue #15.
Branch: feat/account-lifecycle
Delivery strategy: work units, one feature branch
Test runner: scripts/test-postgres.sh apps/api/tests

## Specs

S1: GitHub issue #15 remains the authorized epic; this increment implements account lifecycle and password change controls.
S2: Administrators can activate/deactivate accounts while preserving the last-active-administrator safeguard.
S3: Administrators can revoke all active sessions for a user.
S4: Administrators can reset a user password to a supplied temporary password.
S5: A password reset sets `must_change_password=true`, updates the password hash, and revokes all active sessions.
S6: Password reset and session revocation return 404 for unknown users and require CSRF plus administrator authorization.
S7: Any authenticated user can change their own password with current-password verification and CSRF.
S8: A successful password change clears `must_change_password`, revokes every active session including the current session, clears the session cookie, and requires a fresh login with the new password.
S9: Password changes reject incorrect current passwords with 401 and weak/new passwords with 422.
S10: Login and public account responses expose `must_change_password` without password hashes or session tokens.
S11: Password reset and session revocation append auditable human-actor events.
S12: PostgreSQL-backed tests cover authorization, revocation, reset, forced-change state, actor identity, and last-admin protection.
S13: README and Postman document lifecycle endpoints.
S14:  The admin defines this temporary password during account creation; newly created reviewer and submitter accounts must change it before using other authenticated API operations. Only `/auth/me`, `/auth/csrf`, `/auth/change-password`, and `/auth/logout` remain available until the change.

## Tasks

- [x] T1: Add RED tests for reset, revoke, and password change. Linked S2-S12.
- [x] T2: Add migration and password-change state. Linked S4-S10.
- [x] T3: Implement lifecycle endpoints and audit events. Linked S2-S11.
- [x] T4: Update UI and docs. Linked S13.
- [x] T5: Run focused and full verification. Linked S1-S13.
- [x] T6: Enforce temporary-password change on first login and require reauthentication after password change. Linked S8, S14. Commit `ba6c2a6`.

## Log

L2: "Admin account lifecycle: activate/deactivate, revoke sessions y password reset/change"
L3: "Admin-set temporary password: replace password, revoke sessions, force password change at next login"
L4: RED confirmed: 4 lifecycle tests failed with 404 before endpoints existed.
L5: GREEN: lifecycle tests passed 4/4.
L6: Final verification: 192 API tests passed; Ruff, frontend typecheck, lint, and build passed.
L8 (2026-12-12): User decision: the admin defines the temporary password during account creation, as with the existing reset flow.
L9 (2026-12-12): The initial direct pytest attempt could not execute because `TEST_DATABASE_URL` was unset; the isolated PostgreSQL wrapper then passed the targeted tests and all 195 API tests.
L10 (2026-12-12): Independent verification passed S8 and S14, all 195 API tests, Ruff, and backoffice typecheck/lint/build; the scratch-run Docker cleanup emitted a warning but exited successfully.
L11 (2026-12-12): T6 completed and committed as `ba6c2a6`.
