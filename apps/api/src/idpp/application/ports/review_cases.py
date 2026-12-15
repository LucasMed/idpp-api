"""Ports required by the review-case use cases."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from idpp.domain.review_case import ReviewCase


class ReviewCaseRepository(Protocol):
    def get(self, case_id: UUID) -> ReviewCase | None: ...

    def save(self, case: ReviewCase) -> ReviewCase: ...
