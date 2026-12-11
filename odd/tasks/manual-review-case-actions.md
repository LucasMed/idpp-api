# Manual Review Case Actions

Objective: Add explicit authenticated manual resolve/reopen operations for review cases.
Branch: feat/manual-review-case-actions
Delivery strategy: work units, one feature branch
Test runner: .venv/bin/pytest apps/api/tests/test_review_case_actions.py apps/api/tests/test_review_case_lifecycle.py

## Specs

S1: GitHub issue #16 remains the authorized scope: "Add explicit manual reviewer actions for resolving and reopening review cases."
S2: Manual resolve/reopen operations are available only to reviewer or administrator actors and require CSRF.
S3: A resolve request may transition only `open` or `in_review` cases to `resolved`.
S4: A reopen request may transition only `resolved` cases to `open`.
S5: Cancelled cases cannot be resolved or reopened.
S6: Resolve accepts only resolution codes `manual_review`, `duplicate`, `false_positive`, or `other`.
S7: Reopen accepts only reasons `correction_needed`, `incorrect_resolution`, or `new_evidence`.
S8: Resolve accepts an optional safe note stripped of surrounding whitespace and capped at 500 characters; reopen accepts an optional safe note under the same limit.
S9: Resolve/reopen require `expected_run_id` and `expected_updated_at`; stale run or case timestamps return HTTP 409.
S10: Successful resolve/reopen operations preserve case history and current run linkage, set actor identity and timestamps, and append audit events.
S11: Invalid transitions and missing/invalid payload fields return clear HTTP 409/422 errors.
S12: Add focused PostgreSQL-backed tests and update the API README and Postman collection.
S13: Automatic synchronization with correction outcomes remains authoritative: a needs-review correction reopens the current case and a completed correction resolves it.

## Tasks

- [x] T1: Add RED tests for manual resolve/reopen contracts. Linked S2-S12. Commit 86a968aa1edfbf77bbd9186d9fe299fbc7a0b9d9.
- [x] T2: Add persisted resolution/reopen fields and migration. Linked S8-S10. Commit 86a968aa1edfbf77bbd9186d9fe299fbc7a0b9d9.
- [x] T3: Implement resolve/reopen endpoints and audit events. Linked S2-S11. Commit 86a968aa1edfbf77bbd9186d9fe299fbc7a0b9d9.
- [x] T4: Update README and Postman collection. Linked S12. Commit 86a968aa1edfbf77bbd9186d9fe299fbc7a0b9d9.
- [x] T5: Run focused and full API verification. Linked S1-S13. Commit 86a968aa1edfbf77bbd9186d9fe299fbc7a0b9d9.

## Log
L1: "podes revisar si el issue #16 todavía sigue vigente"
L2: "ok sigamos con esa"
L3: "Recomendada: reviewers; resolve desde open/in_review; reopen solo desde resolved; controlled codes; note 500; expected_run_id + updated_at stale protection"
L4: RED confirmed before implementation: 4 new tests failed with 404 because resolve/reopen endpoints were absent.
L5: GREEN: focused review-case action tests passed 11/11.
L6: Verification: Ruff passed; full API suite passed 188/188; independent verifier found no blockers across S1-S13.
