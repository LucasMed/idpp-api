from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PermissionCode(StrEnum):
    ROLES_MANAGE = "roles:manage"
    USERS_READ = "users:read"
    USERS_MANAGE = "users:manage"
    AUDIT_READ = "audit:read"
    DOCUMENTS_UPLOAD = "documents:upload"
    DOCUMENTS_READ_ALL = "documents:read_all"
    DOCUMENTS_READ_OWN = "documents:read_own"
    DOCUMENTS_CORRECT = "documents:correct"
    PROCESSING_RUNS_READ = "processing_runs:read"
    PROCESSING_RUNS_VERIFY = "processing_runs:verify"
    PROCESSING_ISSUES_READ = "processing_issues:read"
    INTAKE_ATTEMPTS_READ_ALL = "intake_attempts:read_all"
    INTAKE_ATTEMPTS_READ_OWN = "intake_attempts:read_own"
    REVIEW_CASES_READ = "review_cases:read"
    REVIEW_CASES_ASSIGN = "review_cases:assign"
    REVIEW_CASES_RESOLVE = "review_cases:resolve"
    REVIEW_CASES_REOPEN = "review_cases:reopen"
    REVIEW_CASES_CANCEL = "review_cases:cancel"


@dataclass(frozen=True)
class PermissionDefinition:
    code: PermissionCode
    name: str
    description: str


PERMISSION_CATALOG = (
    PermissionDefinition(PermissionCode.ROLES_MANAGE, "Manage roles", "Create and manage roles."),
    PermissionDefinition(PermissionCode.USERS_READ, "Read users", "View user accounts."),
    PermissionDefinition(
        PermissionCode.USERS_MANAGE, "Manage users", "Create and manage user accounts."
    ),
    PermissionDefinition(
        PermissionCode.AUDIT_READ, "Read audit log", "View administrative audit events."
    ),
    PermissionDefinition(
        PermissionCode.DOCUMENTS_UPLOAD,
        "Upload documents",
        "Upload documents for processing.",
    ),
    PermissionDefinition(
        PermissionCode.DOCUMENTS_READ_ALL,
        "Read all documents",
        "List and read any document.",
    ),
    PermissionDefinition(
        PermissionCode.DOCUMENTS_READ_OWN,
        "Read own documents",
        "Read documents submitted by the current user.",
    ),
    PermissionDefinition(
        PermissionCode.DOCUMENTS_CORRECT,
        "Correct documents",
        "Correct extracted document fields.",
    ),
    PermissionDefinition(
        PermissionCode.PROCESSING_RUNS_READ,
        "Read processing runs",
        "Read processing run details.",
    ),
    PermissionDefinition(
        PermissionCode.PROCESSING_RUNS_VERIFY,
        "Verify processing runs",
        "Verify processing run integrity.",
    ),
    PermissionDefinition(
        PermissionCode.PROCESSING_ISSUES_READ,
        "Read processing issues",
        "View processing issues.",
    ),
    PermissionDefinition(
        PermissionCode.INTAKE_ATTEMPTS_READ_ALL,
        "Read all intake attempts",
        "View intake attempts for all users.",
    ),
    PermissionDefinition(
        PermissionCode.INTAKE_ATTEMPTS_READ_OWN,
        "Read own intake attempts",
        "View intake attempts submitted by the current user.",
    ),
    PermissionDefinition(
        PermissionCode.REVIEW_CASES_READ,
        "Read review cases",
        "View the review queue and review case details.",
    ),
    PermissionDefinition(
        PermissionCode.REVIEW_CASES_ASSIGN,
        "Assign review cases",
        "Assign review cases to the current reviewer.",
    ),
    PermissionDefinition(
        PermissionCode.REVIEW_CASES_RESOLVE,
        "Resolve review cases",
        "Resolve review cases.",
    ),
    PermissionDefinition(
        PermissionCode.REVIEW_CASES_REOPEN,
        "Reopen review cases",
        "Reopen resolved review cases.",
    ),
    PermissionDefinition(
        PermissionCode.REVIEW_CASES_CANCEL,
        "Cancel review cases",
        "Cancel review cases.",
    ),
)

ALL_PERMISSION_CODES = frozenset(permission.code.value for permission in PERMISSION_CATALOG)

BUILTIN_ROLE_PERMISSION_CODES: dict[str, frozenset[str]] = {
    "admin": ALL_PERMISSION_CODES,
    "reviewer": frozenset(
        {
            PermissionCode.DOCUMENTS_UPLOAD.value,
            PermissionCode.DOCUMENTS_READ_ALL.value,
            PermissionCode.DOCUMENTS_CORRECT.value,
            PermissionCode.PROCESSING_RUNS_READ.value,
            PermissionCode.PROCESSING_RUNS_VERIFY.value,
            PermissionCode.PROCESSING_ISSUES_READ.value,
            PermissionCode.INTAKE_ATTEMPTS_READ_ALL.value,
            PermissionCode.REVIEW_CASES_READ.value,
            PermissionCode.REVIEW_CASES_ASSIGN.value,
            PermissionCode.REVIEW_CASES_RESOLVE.value,
            PermissionCode.REVIEW_CASES_REOPEN.value,
            PermissionCode.REVIEW_CASES_CANCEL.value,
        }
    ),
    "submitter": frozenset(
        {
            PermissionCode.DOCUMENTS_UPLOAD.value,
            PermissionCode.DOCUMENTS_READ_OWN.value,
            PermissionCode.PROCESSING_RUNS_READ.value,
            PermissionCode.PROCESSING_RUNS_VERIFY.value,
            PermissionCode.INTAKE_ATTEMPTS_READ_OWN.value,
        }
    ),
}
