"""Session-scoped cleanup callbacks executed when a transaction rolls back."""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_ROLLBACK_CLEANUPS_KEY = "rollback_cleanups"


def register_rollback_cleanup(session: Session, cleanup: Callable[[], None]) -> None:
    callbacks: list[Callable[[], None]] = session.info.setdefault(_ROLLBACK_CLEANUPS_KEY, [])
    callbacks.append(cleanup)


def run_rollback_cleanups(session: Session) -> None:
    cleanups: list[Callable[[], None]] = session.info.pop(_ROLLBACK_CLEANUPS_KEY, [])
    for cleanup in reversed(cleanups):
        try:
            cleanup()
        except Exception:
            logger.exception("Could not clean up an object after transaction rollback.")


def discard_rollback_cleanups(session: Session) -> None:
    session.info.pop(_ROLLBACK_CLEANUPS_KEY, None)
