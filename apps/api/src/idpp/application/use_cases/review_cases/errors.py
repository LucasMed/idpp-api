"""Typed errors raised by review-case use cases."""

from __future__ import annotations


class ReviewCaseNotFound(Exception):
    """The requested review case does not exist."""


class StaleReviewCase(Exception):
    """The review case changed since the client loaded it."""
