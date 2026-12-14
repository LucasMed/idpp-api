"""Domain enumerations shared across the application layers.

This module must stay free of framework and persistence imports so inner layers
can depend on it without pulling in SQLAlchemy or FastAPI.
"""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    REVIEWER = "reviewer"
    SUBMITTER = "submitter"


class ActorType(StrEnum):
    HUMAN = "human"
    SYSTEM = "system"


class ProcessingRunKind(StrEnum):
    AUTOMATED = "automated"
    HUMAN_CORRECTION = "human_correction"


class ProcessingRunStatus(StrEnum):
    RECEIVED = "received"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    COMPLETED = "completed"
    FAILED = "failed"


class IntakeChannel(StrEnum):
    WEB = "web"
    MOBILE = "mobile"
    API = "api"


class IntakeStage(StrEnum):
    RECEIVE = "receive"
    VALIDATE = "validate"
    STORE = "store"
    EXTRACT = "extract"
    INVOICE_EXTRACT = "invoice_extract"
    VALIDATE_INVOICE = "validate_invoice"
    PERSIST = "persist"


class IntakeAttemptStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FAILED = "failed"


class ProcessingIssueStage(StrEnum):
    INTAKE = "intake"
    TEXT_EXTRACTION = "text_extraction"
    OCR = "ocr"
    INVOICE_EXTRACTION = "invoice_extraction"
    VALIDATION = "validation"
    PERSISTENCE = "persistence"


class ProcessingIssueSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ReviewCaseStatus(StrEnum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


class ReviewPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


def role_code(role: UserRole | str) -> str:
    return role.value if isinstance(role, UserRole) else role


def enum_values(enum_type: type[StrEnum]) -> list[str]:
    return [member.value for member in enum_type]
