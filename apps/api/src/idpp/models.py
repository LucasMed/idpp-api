from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from idpp.db import Base
from idpp.domain.enums import (
    ActorType,
    IntakeAttemptStatus,
    IntakeChannel,
    IntakeStage,
    ProcessingIssueSeverity,
    ProcessingIssueStage,
    ProcessingRunKind,
    ProcessingRunStatus,
    ReviewCaseStatus,
    ReviewPriority,
    UserRole,
    enum_values,
)
from idpp.domain.enums import (
    role_code as role_code,
)


class UserRoleType(TypeDecorator[UserRole | str]):
    impl = String(64)
    cache_ok = True

    def process_bind_param(
        self,
        value: UserRole | str | None,
        dialect: Dialect,
    ) -> str | None:
        if value is None:
            return None
        return value.value if isinstance(value, UserRole) else value

    def process_result_value(
        self,
        value: str | None,
        dialect: Dialect,
    ) -> UserRole | str | None:
        if value is None:
            return None
        try:
            return UserRole(value)
        except ValueError:
            return value


role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column(
        "role_code",
        String(64),
        ForeignKey("roles.code", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "permission_code",
        String(80),
        ForeignKey("permissions.code", ondelete="RESTRICT"),
        primary_key=True,
    ),
)


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint("length(code) BETWEEN 1 AND 64", name="ck_roles_code_length"),
        UniqueConstraint("name", name="uq_roles_name"),
    )

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    permissions: Mapped[list[Permission]] = relationship(
        secondary=role_permissions,
        back_populates="roles",
        lazy="selectin",
    )
    users: Mapped[list[User]] = relationship(back_populates="role_definition")


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (
        CheckConstraint("length(code) BETWEEN 1 AND 80", name="ck_permissions_code_length"),
    )

    code: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    roles: Mapped[list[Role]] = relationship(
        secondary=role_permissions,
        back_populates="permissions",
        lazy="selectin",
    )


USERNAME_UNIQUE_CONSTRAINT = "uq_users_username_normalized"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username_normalized", name=USERNAME_UNIQUE_CONSTRAINT),
        CheckConstraint(
            "length(username_normalized) BETWEEN 1 AND 120",
            name="ck_users_normalized_username_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    username_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[UserRole | str] = mapped_column(
        UserRoleType(),
        ForeignKey("roles.code", ondelete="RESTRICT"),
        nullable=False,
    )
    role_definition: Mapped[Role] = relationship(back_populates="users")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_active", "user_id", "revoked_at"),
        CheckConstraint(
            "session_type IN ('cookie', 'device')",
            name="ck_auth_sessions_session_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    session_type: Mapped[str] = mapped_column(String(16), nullable=False, default="cookie")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceRefreshToken(Base):
    __tablename__ = "device_refresh_tokens"
    __table_args__ = (
        CheckConstraint(
            "length(token_hash) = 64",
            name="ck_device_refresh_tokens_token_hash_length",
        ),
        Index("ix_device_refresh_tokens_session_id", "session_id"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("auth_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceLoginAttempt(Base):
    __tablename__ = "device_login_attempts"
    __table_args__ = (
        CheckConstraint("failed_attempts > 0", name="ck_device_login_attempts_positive"),
        CheckConstraint(
            "length(username_normalized) BETWEEN 1 AND 120",
            name="ck_device_login_attempts_username_length",
        ),
    )

    username_normalized: Mapped[str] = mapped_column(String(120), primary_key=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "(actor_type = 'human' AND actor_user_id IS NOT NULL AND actor_system IS NULL) "
            "OR (actor_type = 'system' AND actor_user_id IS NULL AND actor_system IS NOT NULL)",
            name="ck_audit_events_actor_identity",
        ),
        Index("ix_audit_events_target", "target_type", "target_id", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(
            ActorType,
            name="audit_actor_type",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    actor_system: Mapped[str | None] = mapped_column(String(80))
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    details: Mapped[dict[str, object]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=dict
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_documents_storage_key"),
        CheckConstraint("byte_size > 0", name="ck_documents_positive_size"),
        CheckConstraint("length(sha256) = 64", name="ck_documents_sha256_length"),
        Index("ix_documents_uploaded_by_created_at", "uploaded_by_user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    storage_key: Mapped[str] = mapped_column(String(80), nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProcessingRun(Base):
    __tablename__ = "processing_runs"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "run_number",
            name="uq_processing_runs_document_number",
        ),
        CheckConstraint("run_number > 0", name="ck_processing_runs_positive_number"),
        CheckConstraint(
            "length(source_document_sha256) = 64",
            name="ck_processing_runs_source_sha256_length",
        ),
        Index("ix_processing_runs_document_created_at", "document_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[ProcessingRunKind] = mapped_column(
        Enum(
            ProcessingRunKind,
            name="processing_run_kind",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ProcessingRunKind.AUTOMATED,
    )
    status: Mapped[ProcessingRunStatus] = mapped_column(
        Enum(
            ProcessingRunStatus,
            name="processing_run_status",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ProcessingRunStatus.RECEIVED,
    )
    parent_run_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
    )
    source_document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pipeline_version: Mapped[str | None] = mapped_column(String(120))
    ocr_engine_version: Mapped[str | None] = mapped_column(String(120))
    llm_provider: Mapped[str | None] = mapped_column(String(80))
    llm_model: Mapped[str | None] = mapped_column(String(160))
    validation_version: Mapped[str | None] = mapped_column(String(120))
    canonicalization_version: Mapped[str | None] = mapped_column(String(80))
    extraction_sha256: Mapped[str | None] = mapped_column(String(64))
    validation_sha256: Mapped[str | None] = mapped_column(String(64))
    manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    extracted_pages: Mapped[list[ExtractedPage]] = relationship(
        back_populates="processing_run",
    )


class ExtractedPage(Base):
    __tablename__ = "extracted_pages"
    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            "page_number",
            name="uq_extracted_pages_run_page",
        ),
        UniqueConstraint(
            "id",
            "processing_run_id",
            name="uq_extracted_pages_id_run",
        ),
        CheckConstraint("page_number > 0", name="ck_extracted_pages_positive_page"),
        CheckConstraint(
            "method IN ('pdf_text', 'ocr')",
            name="ck_extracted_pages_method",
        ),
        Index(
            "ix_extracted_pages_run_page",
            "processing_run_id",
            "page_number",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    engine: Mapped[str] = mapped_column(String(80), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(120), nullable=False)
    processing_run: Mapped[ProcessingRun] = relationship(back_populates="extracted_pages")


class EvidenceFragment(Base):
    __tablename__ = "evidence_fragments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["extracted_page_id", "processing_run_id"],
            ["extracted_pages.id", "extracted_pages.processing_run_id"],
            ondelete="RESTRICT",
            name="fk_evidence_fragments_page_run",
        ),
        UniqueConstraint(
            "processing_run_id",
            "extracted_page_id",
            "fragment_index",
            name="uq_evidence_fragments_page_index",
        ),
        CheckConstraint("fragment_index >= 0", name="ck_evidence_fragments_nonnegative_index"),
        CheckConstraint(
            "method IN ('pdf_text', 'ocr')",
            name="ck_evidence_fragments_method",
        ),
        CheckConstraint(
            "(bbox_left IS NULL AND bbox_top IS NULL AND bbox_width IS NULL "
            "AND bbox_height IS NULL) OR "
            "(bbox_left IS NOT NULL AND bbox_top IS NOT NULL AND bbox_width IS NOT NULL "
            "AND bbox_height IS NOT NULL AND bbox_left >= 0 AND bbox_top >= 0 "
            "AND bbox_width > 0 AND bbox_height > 0 "
            "AND bbox_left + bbox_width <= 1 AND bbox_top + bbox_height <= 1)",
            name="ck_evidence_fragments_normalized_coordinates",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_evidence_fragments_confidence_range",
        ),
        Index(
            "ix_evidence_fragments_run_page",
            "processing_run_id",
            "extracted_page_id",
            "fragment_index",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    extracted_page_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    fragment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    left: Mapped[float | None] = mapped_column("bbox_left", Float)
    top: Mapped[float | None] = mapped_column("bbox_top", Float)
    width: Mapped[float | None] = mapped_column("bbox_width", Float)
    height: Mapped[float | None] = mapped_column("bbox_height", Float)
    confidence: Mapped[float | None] = mapped_column(Float)


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            "field_name",
            name="uq_extracted_fields_run_name",
        ),
        CheckConstraint(
            "state IN ('accepted', 'needs_review', 'not_found')",
            name="ck_extracted_fields_state",
        ),
        CheckConstraint(
            "source IN ('provider', 'human', 'derived_accepted')",
            name="ck_extracted_fields_source",
        ),
        Index(
            "ix_extracted_fields_run_state",
            "processing_run_id",
            "state",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(40), nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    validated_value: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(60))
    evidence_refs: Mapped[list[str]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=list
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="provider")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExtractedTax(Base):
    __tablename__ = "extracted_taxes"
    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            "tax_index",
            name="uq_extracted_taxes_run_index",
        ),
        CheckConstraint("tax_index >= 0", name="ck_extracted_taxes_nonnegative_index"),
        CheckConstraint(
            "state IN ('accepted', 'needs_review', 'not_found')",
            name="ck_extracted_taxes_state",
        ),
        CheckConstraint(
            "source IN ('provider', 'human')",
            name="ck_extracted_taxes_source",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    tax_index: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_label: Mapped[str] = mapped_column(Text, nullable=False)
    taxable_base: Mapped[str | None] = mapped_column(Text)
    rate: Mapped[str | None] = mapped_column(String(40))
    amount: Mapped[str] = mapped_column(Text, nullable=False)
    validated_amount: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(60))
    evidence_refs: Mapped[list[str]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=list
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="provider")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ValidationResult(Base):
    __tablename__ = "validation_results"
    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            name="uq_validation_results_run",
        ),
        CheckConstraint(
            "outcome IN ('completed', 'needs_review')",
            name="ck_validation_results_outcome",
        ),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    issue_reason_code: Mapped[str | None] = mapped_column(String(60))
    validation_version: Mapped[str] = mapped_column(String(120), nullable=False)
    manifest_version: Mapped[str] = mapped_column(String(120), nullable=False)
    details: Mapped[dict[str, object]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IntakeAttempt(Base):
    """One submission attempt, persisted even when the upload fails."""

    __tablename__ = "intake_attempts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'failed')",
            name="ck_intake_attempts_status",
        ),
        CheckConstraint(
            "channel IN ('web', 'mobile', 'api')",
            name="ck_intake_attempts_channel",
        ),
        CheckConstraint(
            "failed_stage IS NULL OR failed_stage IN ('receive', 'validate', 'store', "
            "'extract', 'invoice_extract', 'validate_invoice', 'persist')",
            name="ck_intake_attempts_failed_stage",
        ),
        CheckConstraint(
            "(status = 'accepted' AND document_id IS NOT NULL AND failed_stage IS NULL) "
            "OR (status <> 'accepted' AND document_id IS NULL)",
            name="ck_intake_attempts_accepted_document",
        ),
        Index("ix_intake_attempts_submitter_created_at", "submitted_by_user_id", "created_at"),
        Index("ix_intake_attempts_status_created_at", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    submitted_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    document_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="RESTRICT"),
    )
    channel: Mapped[IntakeChannel] = mapped_column(
        Enum(
            IntakeChannel,
            name="intake_channel",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=IntakeChannel.WEB,
    )
    status: Mapped[IntakeAttemptStatus] = mapped_column(
        Enum(
            IntakeAttemptStatus,
            name="intake_attempt_status",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=IntakeAttemptStatus.PENDING,
    )
    failed_stage: Mapped[IntakeStage | None] = mapped_column(
        Enum(
            IntakeStage,
            name="intake_stage",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
    )
    error_code: Mapped[str | None] = mapped_column(String(60))
    display_message: Mapped[str | None] = mapped_column(Text)
    retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    original_filename: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingIssue(Base):
    """A problem detected while processing one run, without invoice text."""

    __tablename__ = "processing_issues"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('intake', 'text_extraction', 'ocr', 'invoice_extraction', "
            "'validation', 'persistence')",
            name="ck_processing_issues_stage",
        ),
        CheckConstraint(
            "severity IN ('info', 'warning', 'error')",
            name="ck_processing_issues_severity",
        ),
        Index("ix_processing_issues_run_created_at", "processing_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    processing_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    stage: Mapped[ProcessingIssueStage] = mapped_column(
        Enum(
            ProcessingIssueStage,
            name="processing_issue_stage",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    severity: Mapped[ProcessingIssueSeverity] = mapped_column(
        Enum(
            ProcessingIssueSeverity,
            name="processing_issue_severity",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReviewCase(Base):
    """The reviewer queue entry for one document that needs attention."""

    __tablename__ = "review_cases"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_review_cases_document"),
        CheckConstraint(
            "status IN ('open', 'in_review', 'resolved', 'cancelled')",
            name="ck_review_cases_status",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high')",
            name="ck_review_cases_priority",
        ),
        CheckConstraint(
            "(status = 'resolved' AND resolved_at IS NOT NULL) "
            "OR (status <> 'resolved' AND resolved_at IS NULL)",
            name="ck_review_cases_resolved_timestamp",
        ),
        Index("ix_review_cases_status_priority_created_at", "status", "priority", "created_at"),
        Index("ix_review_cases_assignee_status", "assigned_reviewer_user_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    current_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("processing_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[ReviewCaseStatus] = mapped_column(
        Enum(
            ReviewCaseStatus,
            name="review_case_status",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ReviewCaseStatus.OPEN,
    )
    priority: Mapped[ReviewPriority] = mapped_column(
        Enum(
            ReviewPriority,
            name="review_priority",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ReviewPriority.NORMAL,
    )
    assigned_reviewer_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
    )
    resolution_code: Mapped[str | None] = mapped_column(String(60))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    reopen_reason: Mapped[str | None] = mapped_column(String(60))
    reopen_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
