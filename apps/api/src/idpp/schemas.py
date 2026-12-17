from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from idpp.domain.enums import UserRole
from idpp.invoice_extraction import InvoiceFieldName


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginInput(StrictInput):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class RefreshTokenInput(StrictInput):
    refresh_token: str = Field(min_length=1, max_length=512)


class UserCreateInput(StrictInput):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)
    role: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")


class AdminUserCreateInput(StrictInput):
    username: str = Field(min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=1, max_length=1024)
    role: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")

    @model_validator(mode="after")
    def validate_password_for_role(self) -> AdminUserCreateInput:
        if self.role == UserRole.ADMIN and self.password is None:
            raise ValueError("Administrator accounts require a password.")
        if self.role != UserRole.ADMIN and self.password is not None and len(self.password) < 12:
            raise ValueError("Temporary passwords must contain at least 12 characters.")
        return self


class RoleCreateInput(StrictInput):
    code: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    permission_codes: list[str] = Field(max_length=18)

    @model_validator(mode="after")
    def validate_permissions(self) -> RoleCreateInput:
        if len(set(self.permission_codes)) != len(self.permission_codes):
            raise ValueError("Permission codes must not contain duplicates.")
        if "roles:manage" in self.permission_codes:
            raise ValueError("Custom roles cannot manage roles.")
        return self


class RoleUpdateInput(StrictInput):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    permission_codes: list[str] | None = Field(default=None, max_length=18)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> RoleUpdateInput:
        if not self.model_fields_set:
            raise ValueError("At least one role field must be provided.")
        if any(
            getattr(self, field) is None
            for field in self.model_fields_set
            if field != "description"
        ):
            raise ValueError("Provided role fields must not be null.")
        if self.permission_codes is not None:
            if len(set(self.permission_codes)) != len(self.permission_codes):
                raise ValueError("Permission codes must not contain duplicates.")
        return self


class UserUpdateInput(StrictInput):
    username: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$"
    )
    is_active: bool | None = None

    @model_validator(mode="after")
    def require_an_update(self) -> UserUpdateInput:
        if not self.model_fields_set:
            raise ValueError("At least one account field must be provided.")
        if any(
            getattr(self, field) is None
            for field in self.model_fields_set
            if field in {"username", "role", "is_active"}
        ):
            raise ValueError("At least one account field must be provided.")
        return self


class PasswordResetInput(StrictInput):
    temporary_password: str = Field(min_length=12, max_length=1024)


class PasswordChangeInput(StrictInput):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class InvoiceCorrectionInput(StrictInput):
    field: InvoiceFieldName
    value: str = Field(min_length=1, max_length=500)
    source: Literal["human", "derived_accepted"] = "human"
    expected_run_id: UUID | None = None


class InvoiceCorrectionsInput(StrictInput):
    corrections: list[InvoiceCorrectionInput] = Field(min_length=1, max_length=32)
    expected_run_id: UUID | None = None

    @model_validator(mode="after")
    def reject_item_expected_run_ids(self) -> InvoiceCorrectionsInput:
        if any(
            correction.expected_run_id != self.expected_run_id
            for correction in self.corrections
            if correction.expected_run_id is not None
        ):
            raise ValueError("Batch expected_run_id must be provided at the top level.")
        return self


class ReviewCaseResolveInput(StrictInput):
    resolution_code: Literal["manual_review", "duplicate", "false_positive", "other"]
    note: str | None = Field(default=None, max_length=500)
    expected_run_id: UUID
    expected_updated_at: datetime


class ReviewCaseReopenInput(StrictInput):
    reason: Literal["correction_needed", "incorrect_resolution", "new_evidence"]
    note: str | None = Field(default=None, max_length=500)
    expected_run_id: UUID
    expected_updated_at: datetime
