"""Optimistic-concurrency guard shared by review-case actions."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from idpp.domain.review_case import ReviewCase

from .errors import StaleReviewCase


def ensure_expected_state(
    case: ReviewCase,
    *,
    expected_run_id: UUID,
    expected_updated_at: datetime,
) -> None:
    if expected_run_id != case.current_run_id or expected_updated_at != case.updated_at:
        raise StaleReviewCase
