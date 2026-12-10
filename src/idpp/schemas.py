from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from idpp.invoice_extraction import InvoiceFieldName
from idpp.models import UserRole


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginInput(StrictInput):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class UserCreateInput(StrictInput):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)
    role: UserRole


class UserUpdateInput(StrictInput):
    username: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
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
