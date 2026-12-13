# Configurable Roles and Permissions
Objective: Implement the role and permission administration scope from issue #15.
Branch: `feat/issue-15-role-permissions` | Delivery strategy: `exception-ok` (maintainer approved `size:exception` for PR 7 on 2026-12-13) | Forecast: approximately 2,100 authored lines across seven review slices | Chain strategy: `stacked-to-main` | Tests: `scripts/test-postgres.sh apps/api/tests`; backoffice `typecheck`, `lint`, and `build`

## Specs

### S1 — Role and permission administration
Issue #15 requirement:
> "Configurable roles and permissions, including role creation, update, deactivation, and permission assignment."

Acceptance:
- Administrators can create, update, and deactivate roles and assign permissions from the application-defined catalog.
- Administrators can assign active built-in or custom roles to user accounts when creating or updating them.
- This task covers role and permission administration only; operational settings, monitoring, and reviewer workload management remain separate issue #15 increments.

### S2 — Fixed permission catalog and protected administrator
Approved design:
> "un catálogo de permisos definido por la aplicación (no permisos arbitrarios creados desde UI)"
> "el rol `admin` quedaría protegido contra desactivación o pérdida de permisos administrativos, además de conservarse la salvaguarda del último admin activo."
> "Solo el rol integrado admin (recomendado)"

Acceptance:
- Permission identifiers and descriptions come from a fixed application catalog; administrators cannot create arbitrary permissions.
- The catalog includes `roles:manage`, `users:read`, `users:manage`, `audit:read`, `documents:upload`, `documents:read_all`, `documents:read_own`, `documents:correct`, `processing_runs:read`, `processing_runs:verify`, `processing_issues:read`, `intake_attempts:read_all`, `intake_attempts:read_own`, `review_cases:read`, `review_cases:assign`, `review_cases:resolve`, `review_cases:reopen`, and `review_cases:cancel`.
- Only the built-in `admin` role receives `roles:manage`; built-in role assignments preserve the documented administrator, reviewer, and submitter capabilities.
- The built-in administrator role cannot be deactivated or lose the permissions required to manage roles and permissions.
- Existing protection against disabling or demoting the last active administrator remains enforced.

### S3 — Authorization and compatibility
Issue #15 requirements:
> "Preserve server-side identity derivation and default-deny authorization."
> "Do not expose passwords, session secrets, provider credentials, or other sensitive values."

Acceptance:
- API authorization checks the authenticated actor's assigned role permissions; missing permissions are denied by default.
- Existing `admin`, `reviewer`, and `submitter` account behavior and user-facing role identifiers remain compatible.
- Submitter document-content and intake-attempt access remains own-record scoped; role permissions do not bypass ownership checks.
- Role assignment cannot escalate beyond the assigning actor: an account may only assign a role whose permissions it also holds, and a rejected assignment returns HTTP 403 deterministically.
- Responses and audit events never expose credentials or session secrets.

### S4 — Audited administrative operations
Issue #15 requirement:
> "Provide server-authorized, CSRF-protected, auditable API operations for the approved administrative capabilities."

Acceptance:
- Role creation, update, deactivation, and permission assignment are administrator-authorized, CSRF-protected where state-changing, and audited.
- Validation and conflict responses are deterministic and documented.
- Deactivating a role with active assigned users returns HTTP 409; administrators must reassign those users first.

### S5 — Migration, tests, and docs
Issue #15 requirements:
> "Define the permission model, validation rules, conflict handling, sensitive-value exposure rules, and documentation/Postman coverage before implementation."
> "Preserve the last-active-administrator safeguard."

Acceptance:
- Existing user accounts and their effective authorization are preserved by any schema/data migration.
- PostgreSQL-backed tests cover permissions, default-deny behavior, protected administrator invariants, validation, audit events, and migration behavior.
- API documentation and Postman examples describe the role-management contract and its security rules.

## Tasks
- T1a — Create the role/permission schema, seed the fixed catalog, and preserve existing users; linked S1-S3, S5; route: inline; status: done; commit: `8f95791`.
- T1b — Add ORM models, application catalog, and backward-compatible role serialization; linked S1-S3; route: inline; status: done; depends on T1a; commit: `ebb2765`.
- T2 — Enforce catalog permissions across existing API operations while preserving current behavior; linked S2-S3, S5; route: inline; status: done; depends on T1b; commit: `d170e4a`.
- T3a — Add the permission catalog/role listing and audited role creation API; linked S1-S5; route: inline; status: done; depends on T2; commit: `88a530d`.
- T3b — Add role update/deactivation APIs, validation, conflict handling, and audit tests; linked S1-S5; route: inline; status: done; depends on T3a; commit: `b8d19c2`.
- T3c — Allow active custom roles on user create/update and add Postman/API documentation coverage; linked S1-S5; route: inline; status: done; depends on T3b; commit: `ed14714`, correction `404f444`.
- T4 — Add the administrator role-management UI and update backoffice documentation; linked S1-S5; route: inline; status: done; depends on T3c; commit: `3cf08a0`, follow-up `f1238c3`.

Review slices, each targeting `main` after its prerequisite PR is merged:
- PR 1 — T1a schema, catalog seed, and data-preservation tests; estimate ~325/400 authored lines; depends on none.
- PR 2 — T1b ORM models, catalog, and compatibility tests; estimate ~275/400 authored lines; depends on PR 1.
- PR 3 — T2 permission enforcement and compatibility tests; estimate ~300/400 authored lines; depends on PR 2.
- PR 4 — T3a permission catalog, role listing/creation, and audit tests; estimate ~350/400 authored lines; depends on PR 3.
- PR 5 — T3b role update/deactivation, validation, conflict handling, and audit tests; estimate ~360/400 authored lines; depends on PR 4.
- PR 6 — T3c user assignment to active custom roles, Postman coverage, API docs, and the anti-escalation correction; estimate ~365/400 authored lines; depends on PR 5.
- PR 7 — T4 administrator role-management UI and backoffice documentation; estimate ~530/400 authored lines; maintainer-approved `size:exception` (2026-12-13); depends on PR 6.

## Log
- L1 — User request, verbatim: "de la issue 15, nos faltaba completar"
- L2 — User authorized starting with configurable roles and permissions and approved a fixed application permission catalog, protecting the built-in `admin` role and retaining the last-active-administrator safeguard.
- L3 — Read issue #15 from `LucasMed/idpp-api`: the issue is closed and its remaining scope also includes operational configuration, monitoring, and reviewer workload management. This feature tracks only the role/permission increment.
- L4 — Baseline after authorized fetch: `main` at `c5bbec4`; working tree was clean. Existing `UserRole` is a fixed `StrEnum` (`admin`, `reviewer`, `submitter`); `AuthenticatedActor` carries that enum and API guards use role checks. User-facing role identifiers must remain compatible.
- L5 — Initial risk classification: items 1, 2, and 3 (persisted role migration, authorization/security changes, and shared API role behavior). Independent verification is required after implementation checks.
- L6 — User approved HTTP 409 for deactivating a role while active accounts remain assigned; those accounts must be reassigned first.
- L7 — User selected "Solo el rol integrado admin (recomendado)": custom roles cannot receive role-management authority.
- L8 — Forecast approximately 1,050 authored changed lines; sliced once into persistence, authorization, role API, and UI/doc work units.
- L9 — User selected `stacked-to-main`: create sequential review slices, each targeting `main` after its prerequisite PR is merged. This records delivery strategy only; no PR or push is authorized.
- L10 — Defined the initial fixed permission catalog from current API capability boundaries; own/all permissions remain distinct where the existing API scopes records.
- L11 — Re-estimated T1 at more than 400 authored lines and split it into two cohesive sequential slices: T1a migration/seed/data-preservation tests and T1b ORM/catalog compatibility. Revised forecast is approximately 1,450 lines across five slices; scope and `stacked-to-main` remain unchanged.
- L12 — T1a committed as `8f95791` (322 changed lines). `scripts/test-postgres.sh apps/api/tests` passed (201 tests); Ruff lint and formatting for changed files passed. Independent verification in a scratch worktree also passed the full API suite (201 tests) with no blockers.
- L13 — The independent reviewer noted the migration preservation test uses a submitter example rather than all three built-in roles. No migration defect was found; this is a coverage advisory, not a blocker.
- L14 — T1b committed as `ebb2765` (316 changed lines). The focused role test passed (2 tests), the full API suite passed (202 tests), Ruff lint/changed-file formatting passed, and Pylance reported no diagnostics for the role test. Independent verification in a clean scratch worktree also passed the full API suite (202 tests) and both Ruff checks.
- L15 — The independent reviewer found no blocking T1b issues. It confirmed the catalog matches migration seeds, only built-in admin has `roles:manage`, and custom role codes round-trip; T2 remains responsible for permission-based route authorization.
- L16 — T2 observed RED against the prior role-only guards: a custom role with `documents:read_all` was incorrectly denied, and a reviewer missing `review_cases:read` was incorrectly allowed. A separate baseline-worktree probe also confirmed inactive reviewer roles were allowed before T2.
- L17 — T2 committed as `d170e4a` (260 changed lines). `scripts/test-postgres.sh apps/api/tests` passed (205 tests), Ruff lint and changed-file formatting passed, and Pylance reported no new diagnostics in the changed test. Independent verification in a scratch worktree also passed the full API suite (205 tests) and both Ruff checks.
- L18 — The independent reviewer found no blocking T2 issues. It confirmed route-to-permission mappings, active-role enforcement, ownership scoping, CSRF dependencies, and built-in compatibility.
- L19 — User approved the decision to let administrators assign active custom roles to accounts during creation or updates: `true`.
- L20 — Re-estimated the remaining role API and account-assignment work; split T3 into three sequential slices (read/create, update/deactivate, and user assignment/Postman/docs) to keep each review slice below the 400-line budget. Revised forecast is approximately 2,100 authored lines across seven slices; no feature scope was removed.
- L21 — T3a adds `GET /admin/permissions`, `GET /admin/roles`, and CSRF-protected `POST /admin/roles`, with `roles:manage` authorization, fixed-catalog validation, duplicate conflict handling, and `role_created` audit events. Since audit `target_id` is UUID while role codes are strings, the event stores a stable UUIDv5 derived from the role code and includes the code in its details; no schema migration was needed. Focused PostgreSQL tests passed (8), the full API suite passed (208), Ruff lint/format checks passed, and the independent verifier found no blockers. Parent spot-check passed (8 focused tests). Risk: items 2 and 3 (authorization/security and shared API behavior); work-unit commit: `88a530d`.
- L22 — Started T3b to add validated role updates/deactivation, enforce protected-admin invariants and active-user HTTP 409 conflicts, and audit changes. The implementation remains inline on the existing feature branch.
- L23 — T3b adds `PATCH /admin/roles/{code}` for role updates, permission changes, deactivation, and reactivation. It preserves `roles:manage` on built-in `admin`, prevents its deactivation, rejects `roles:manage` on other roles, returns 409 for duplicate names or active-user deactivation, and audits successful mutations with stable role UUIDv5 targets. The role row is selected `FOR UPDATE`; future T3c account-role assignment must also lock the role row to serialize assignment against deactivation. Four new tests failed against the baseline because PATCH was absent; focused tests then passed (12), the API suite passed (212), Ruff lint/format passed, and independent verification found no blockers. Added direct reactivation/audit coverage after review and reran the focused tests (12 passed). Risk: items 2 and 3 (authorization/security and shared API behavior); work-unit commit: `b8d19c2`.
- L24 — T3c accepts string role codes on `POST /admin/users` and `PATCH /admin/users/{id}`, resolves the role with `SELECT ... FOR UPDATE`, and returns 422 for unknown or inactive roles. Role assignment locks the role row before the active check, so it serializes against role deactivation; reactivating a previously inactive account also requires its role to be active. README and Postman now document custom-role assignment and role endpoints; the Postman create-user test treats every non-admin role as receiving a generated temporary password. Three new tests cover create/update with a custom role, inactive/unknown rejection, and the reactivation guard. Focused tests passed (15), the full API suite passed (215), and Ruff lint/format plus Postman JSON validation passed. Work-unit commit: `ed14714`. The independent verifier launch failed because the provider reported its weekly usage limit, so independent verification remains pending and T3c is not yet closed.
- L25 — T4 adds the administrator role-management UI at `#/roles`: it lists the role catalog with each role's permissions and status, creates custom roles from the fixed permission catalog, renames roles, edits descriptions, assigns or removes permissions, and activates or deactivates roles. Built-in roles keep their fixed permission assignments and the admin role is shown as protected, so the UI cannot deactivate it or remove `roles:manage`. The user-management page now loads active roles from `GET /admin/roles` for account creation and role assignment, marks an account's deactivated role as unavailable, and defaults new accounts to an active non-admin role. Backoffice README documents the role-management workflow and conflict rules. `npm run typecheck`, `npm run lint`, and `npm run build` all passed; the backoffice has no behavioral test runner, so those are the applicable checks. Risk: none (UI and docs only; no API, persistence, or authorization change). Work-unit commit: `3cf08a0` (530 changed lines). This exceeds the 400-line review budget for PR 7, so publishing must either split T4 into two review slices or record a maintainer size exception before opening the PR. T3c independent verification remains pending because the verifier provider quota was exhausted.
- L26 — The T3c independent verifier found a real blocker: a custom role holding only `users:manage` could assign the built-in `admin` role to an account (observed 200 promotion and subsequent `GET /admin/roles` 200 on `ed14714`), violating the L7 rule that custom roles cannot receive role-management authority. Correction `404f444` adds `ensure_actor_can_grant_role`: a non-system actor may only assign a role whose permissions are a subset of its own. The guard runs on create, on role change during update, and on account reactivation; `SystemActor` (initial admin bootstrap) is exempt. Both assignment routes map the rejection to a deterministic HTTP 403 (`Cannot assign a role that grants permissions you do not hold.`). Two tests cover the escalation paths and the positive admin path. Observed: focused role tests 17 passed, full API suite 217 passed, Ruff lint passed, Ruff format clean on the four changed files, `git diff --check` clean. S3 gained an explicit anti-escalation acceptance bullet. Risk: items 2 and 3 (authorization/security and shared API behavior). Work-unit commit: `404f444` (114 changed lines). A bounded independent recheck of only this blocker is running.
- L27 — Bounded independent recheck of the T3c blocker passed. The verifier's original end-to-end security probe now reports 403 for self-promotion to `admin`, 403 for `GET /admin/roles`, and an unchanged stored role; an independent admin probe confirmed admin creation (201) and submitter promotion (200) still work, so the guard does not over-restrict. The recheck also observed 217 API tests passed, Ruff lint passed, and the four changed files already formatted. No new blocker was introduced by `404f444`. T3c is closed. Scratch paths `/private/var/folders/c9/xd5qkyms321dyds73h2tp42h0000gp/T/opencode/t3c-verify.CRhxmO` and `.../t3c-recheck.C3MsWv` were removed by the parent after review.
- L28 — User request, verbatim: "resgistrar size:exception". The maintainer explicitly accepts `size:exception` for PR 7 (T4 administrator role-management UI, ~530/400 authored lines). The feature delivery strategy moves from `ask-on-risk` to `exception-ok`; PR 7 no longer needs to be split into two review slices. This records the delivery decision only: no push, PR creation, or merge is authorized by it. The repository has no size-label automation, so the exception is recorded in this feature document and will be stated in the PR description when publishing is authorized.
- L29 — User reported, verbatim: "estoy probando los permisos, pero estoy viendo que no tengo la opción de editar los permisos de un role existente, es así o me equivoco?" Finding: the UI hid the permission picker for every `is_system` role, while `PATCH /admin/roles/{code}` already allowed editing `reviewer` and `submitter` permissions and only protected `admin`. The user chose to enable editing in the UI. Follow-up `f1238c3` shows the picker for every role except the protected `admin` role (which keeps its unchanged note and always retains `roles:manage`), and `saveRole` now sends `permission_codes` for built-in `reviewer`/`submitter` too. Backoffice README updated to match. `npm run typecheck`, `npm run lint`, and `npm run build` passed. Risk: none (UI and docs only; the API contract is unchanged). PR 7 grew by 12 authored lines, still covered by the recorded `size:exception`.
- L30 — Publishing preparation. The T3c correction was recorded after the T4 commit, so a slice ending at T3c would have shipped account role assignment without its privilege-escalation fix while pushing that fix into the T4 slice. Because nothing had been pushed, the local branch was reordered so the correction (`404f444`, formerly `c1fcae8`) directly follows the T3c implementation and precedes T4 (`3cf08a0`, formerly `118f772`). The resulting tree is byte-identical to the verified head (`git diff 7c6c118 HEAD` empty), so the independent recheck evidence still applies to the same content; only the commit identities after T3c changed, and the references in this document were refreshed. Slice branches for delivery: `feat/issue-15-role-permissions-01-schema` (T1a), `-02-model` (T1b), `-03-enforcement` (T2), `-04-role-api` (T3a), `-05-role-update` (T3b), `-06-assignment` (T3c plus correction), `-07-admin-ui` (T4 plus follow-up). Delivery remains `stacked-to-main`: each PR targets `main` and is opened only after its predecessor merges, because this repository squash-merges and a pre-opened stack would show accumulated diffs instead of one review slice.
- L31 — Publication. Pushed seven slice branches and opened the stacked sequence: #26 (schema) ready for review, and #27–#32 as drafts in dependency order (ORM model, enforcement, role API, role update/deactivation, account assignment, admin UI). Every PR carries the `type:feature` label, references #15 (`Closes #15` only on #32), and includes Chain Context with its position, dependency, review budget, and scope. The drafts intentionally show the accumulated diff until their predecessor merges; after each merge the next branch is rebased onto `main`, force-pushed, and marked ready, so every review sees a single slice. PR #32 is 564/400 authored lines and states the maintainer-approved `size:exception` from L28 in its body. No merge was performed; merging remains the maintainer's decision.
